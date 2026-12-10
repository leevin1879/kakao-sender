"""카카오톡 창 검색 / 활성화 / 키보드 포커스 헬퍼."""
import time

import pyautogui
pyautogui.FAILSAFE = False
import win32api
import win32con
import win32gui
import win32process

from config import KAKAO_TITLES


def find_kakao_window(verbose_log=None):
    """카카오톡 메인 창 찾기. tray에 있어도 찾을 수 있음."""
    found = []

    # 제외할 패턴 (자기 자신 / File Explorer / GDI+ 등)
    exclude_keywords = [
        "Kakao Sender",  # 본 앱
        "File Explorer",  # 파일 탐색기
        "GDI+",  # 카카오톡 보조 창
        "Notification",  # 알림 창
    ]
    # 제외할 클래스명 (Tkinter, File Explorer)
    exclude_classes = ["Tk", "CabinetWClass", "ExploreWClass"]

    def cb(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if not title:
            return True

        # 제외 패턴 검사
        for ek in exclude_keywords:
            if ek in title:
                return True

        # 클래스명 검사
        try:
            class_name = win32gui.GetClassName(hwnd)
        except Exception:
            class_name = ""
        for ec in exclude_classes:
            if class_name.startswith(ec):
                return True

        for kw in KAKAO_TITLES:
            if kw in title:
                found.append((hwnd, title, class_name))
                return True
        return True

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass

    if verbose_log:
        verbose_log(f"발견된 카카오톡 창: {len(found)}개")
        for h, t, c in found:
            verbose_log(f"  - hwnd={h}, title='{t}', class='{c}'")

    if not found:
        return None

    # "카카오톡" 정확히 매칭되는 창 우선 (메인 창)
    for hwnd, title, _ in found:
        if title.strip() == "카카오톡" or title.strip() == "KakaoTalk":
            return hwnd
    # 첫 번째 매칭 반환
    return found[0][0]


def force_foreground(hwnd):
    """Windows의 SetForegroundWindow 제한을 우회하여 창을 강제로 활성화."""
    # 1. 최소화된 창 복원
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    else:
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

    # 2. Alt 키 트릭: 자기 자신에게 Alt 키를 보내서 foreground 권한 획득
    try:
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
    except Exception:
        pass

    # 3. 첫 번째 시도: 단순 SetForegroundWindow
    try:
        win32gui.SetForegroundWindow(hwnd)
        time.sleep(0.3)
        if win32gui.GetForegroundWindow() == hwnd:
            return True
    except Exception:
        pass

    # 4. 두 번째 시도: AttachThreadInput 트릭
    try:
        current_thread = win32api.GetCurrentThreadId()
        target_thread, _ = win32process.GetWindowThreadProcessId(hwnd)
        if current_thread != target_thread:
            win32process.AttachThreadInput(target_thread, current_thread, True)
            try:
                win32gui.BringWindowToTop(hwnd)
                win32gui.SetForegroundWindow(hwnd)
                win32gui.SetFocus(hwnd)
            finally:
                win32process.AttachThreadInput(target_thread, current_thread, False)
            time.sleep(0.3)
            if win32gui.GetForegroundWindow() == hwnd:
                return True
    except Exception:
        pass

    # 5. 마지막 수단: 창 위치 토글 (TopMost on/off)
    try:
        win32gui.SetWindowPos(
            hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0,
            win32con.SWP_NOMOVE | win32con.SWP_NOSIZE,
        )
        win32gui.SetWindowPos(
            hwnd, win32con.HWND_NOTOPMOST, 0, 0, 0, 0,
            win32con.SWP_NOMOVE | win32con.SWP_NOSIZE,
        )
        win32gui.SetForegroundWindow(hwnd)
        time.sleep(0.3)
        return win32gui.GetForegroundWindow() == hwnd
    except Exception:
        return False


def activate_kakao(timeout=15, verbose_log=None):
    """카카오톡 창을 찾아서 foreground로 가져오기."""
    end = time.time() + timeout
    last_log_time = 0
    while time.time() < end:
        hwnd = find_kakao_window(
            verbose_log if verbose_log and time.time() - last_log_time > 4 else None
        )
        if verbose_log and time.time() - last_log_time > 4:
            last_log_time = time.time()

        if hwnd:
            if force_foreground(hwnd):
                if verbose_log:
                    verbose_log(f"카카오톡 활성화 성공 (hwnd={hwnd})")
                time.sleep(0.5)
                return True
            elif verbose_log:
                verbose_log(f"카카오톡 창 발견(hwnd={hwnd})했으나 활성화 실패, 재시도...")
        time.sleep(1)
    return False


def click_into_kakao(hwnd, log_func=None):
    """카카오톡 창 내부를 클릭하여 진짜 키보드 포커스 주기."""
    try:
        rect = win32gui.GetWindowRect(hwnd)
        left, top, right, bottom = rect
        width = right - left
        height = bottom - top
        # 탭 바 영역 클릭 (제목 표시줄 아래, 친구/채팅 탭 영역)
        # DPI 비례 약 50px = 보통 탭 영역 (Y는 위에서 5-8% 정도)
        click_x = left + width // 2
        click_y = top + max(50, int(height * 0.07))
        pyautogui.click(click_x, click_y)
        time.sleep(0.4)
        if log_func:
            log_func(f"  카카오톡 창 클릭 ({click_x}, {click_y}) - 포커스 활성화")
        return True
    except Exception as e:
        if log_func:
            log_func(f"  창 클릭 실패: {e}")
        return False


def open_kakao_search(hwnd, log_func=None):
    """카카오톡에서 검색창 열기 (Ctrl+F)."""
    # 1. 창 내부 클릭하여 포커스 확실히 주기
    click_into_kakao(hwnd, log_func)

    # 2. ESC로 팝업/IME 닫기
    pyautogui.press("escape")
    time.sleep(0.3)

    # 3. foreground 재확인
    if win32gui.GetForegroundWindow() != hwnd:
        if log_func:
            log_func("  카카오톡이 foreground가 아님, 재활성화...")
        force_foreground(hwnd)
        time.sleep(0.5)
        click_into_kakao(hwnd, log_func)

    # 4. Ctrl+F 발송
    pyautogui.hotkey("ctrl", "f")
    if log_func:
        log_func("  Ctrl+F 전송됨")
