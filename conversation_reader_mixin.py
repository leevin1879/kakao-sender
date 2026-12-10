"""대화 자동 수집 + AI 분석 Mixin.

카카오톡 대화방을 순서대로 열어 "대화 내보내기(저장)"를 자동 실행하고,
내보낸 .txt 를 읽어 새로 올라온 내용만 AI(Ollama)에게 분석시킵니다.

안전 원칙 (매우 중요):
  - Enter/저장 키는 "저장 대화상자(#32770)가 실제로 foreground 인지 확인한 뒤"에만
    보냅니다. 채팅 입력창에 Enter 가 들어가 메시지가 잘못 발송되는 것을 막기 위함입니다.
  - 저장 파일명은 항상 타임스탬프를 붙여 유니크하게 만들어 "덮어쓰기 확인" 팝업을 피합니다.
  - 대화방을 여는 방식은 기존 발송 로직과 동일하게 Ctrl+F 검색 → 붙여넣기 → Enter 를 씁니다.
"""
import json
import threading
import time
from datetime import datetime
from pathlib import Path

import pyautogui
pyautogui.FAILSAFE = False
import win32con
import win32gui

from ai_ocr import analyze_conversation
from config import STEP_S
from file_utils import copy_clipboard
from kakao_window import activate_kakao, find_kakao_window, open_kakao_search

# 저장 대화상자(공통 대화상자) 클래스명
_SAVE_DIALOG_CLASS = "#32770"
# 내보내기 단축키 (사용자 카카오톡 환경 기준. 필요 시 UI 에서 변경 가능)
_DEFAULT_EXPORT_HOTKEY = ("ctrl", "s")

_DEFAULT_EXPORT_DIR = str(Path.home() / "KakaoExports")

def _find_save_dialogs():
    """현재 화면에 떠 있는 저장/공통 대화상자(#32770) 목록 반환."""
    dialogs = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return True
        try:
            if win32gui.GetClassName(hwnd) == _SAVE_DIALOG_CLASS:
                title = win32gui.GetWindowText(hwnd)
                dialogs.append((hwnd, title))
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass
    return dialogs


def _wait_for_save_dialog(exclude_hwnds, timeout=8.0, log=None):
    """Ctrl+S 이후 새로 뜬 저장 대화상자를 기다렸다가 (hwnd, title) 반환. 없으면 None."""
    end = time.time() + timeout
    while time.time() < end:
        for hwnd, title in _find_save_dialogs():
            if hwnd not in exclude_hwnds:
                if log:
                    log(f"  저장 대화상자 감지: hwnd={hwnd}, title='{title}'")
                return hwnd, title
        time.sleep(0.3)
    return None


class ConversationReaderMixin:
    # ── UI ────────────────────────────────────────────
    def _build_reader_section(self, parent):
        import tkinter as tk
        from tkinter import ttk

        self.reader_stop_flag = False
        self.reader_running = False

        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=4, pady=4)

        ttk.Label(
            frame,
            text="대화 자동 수집 + AI 분석 (베타)",
            font=("Malgun Gothic", 11, "bold"),
        ).pack(anchor="w", padx=6, pady=(6, 0))

        hint = ttk.Label(
            frame,
            text=(
                "확인할 대화방 이름을 한 줄에 하나씩 입력하세요. 순서대로 열어 대화를 저장하고 "
                "새 내용만 AI가 요약/할 일 정리합니다.  ※ 실행 중에는 마우스/키보드를 사용하지 마세요."
            ),
            foreground="#666666",
            wraplength=900,
            justify="left",
        )
        hint.pack(fill="x", padx=6, pady=(2, 2))

        body = ttk.Frame(frame)
        body.pack(fill="x", padx=6, pady=4)

        # 왼쪽: 대화방 목록 입력
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        ttk.Label(left, text="대화방 이름 (한 줄에 하나):").pack(anchor="w")
        self.reader_rooms = tk.Text(left, height=6, width=40)
        self.reader_rooms.pack(fill="both", expand=True, pady=(2, 4))

        # 오른쪽: 설정
        right = ttk.Frame(body)
        right.pack(side="left", fill="y", padx=(10, 0))
        row_f = ttk.Frame(right)
        row_f.pack(fill="x", pady=2)
        ttk.Label(row_f, text="저장 폴더:").pack(side="left")
        self.reader_folder = tk.StringVar(value=_DEFAULT_EXPORT_DIR)
        ttk.Entry(row_f, textvariable=self.reader_folder, width=32).pack(side="left", padx=4)
        ttk.Button(row_f, text="폴더 선택...", command=self._reader_pick_folder).pack(side="left")

        row_h = ttk.Frame(right)
        row_h.pack(fill="x", pady=2)
        ttk.Label(row_h, text="내보내기 단축키:").pack(side="left")
        self.reader_hotkey = tk.StringVar(value="ctrl+s")
        ttk.Entry(row_h, textvariable=self.reader_hotkey, width=12).pack(side="left", padx=4)
        ttk.Label(row_h, text="(방을 연 뒤 저장 대화상자를 여는 키)", foreground="#888888").pack(side="left")

        row_o = ttk.Frame(right)
        row_o.pack(fill="x", pady=2)
        self.reader_open_delay = tk.IntVar(value=3)
        ttk.Label(row_o, text="방 열기 대기:").pack(side="left")
        ttk.Entry(row_o, textvariable=self.reader_open_delay, width=5).pack(side="left", padx=4)
        ttk.Label(row_o, text="초").pack(side="left")

        # 매일 자동 수집 예약
        row_a = ttk.Frame(right)
        row_a.pack(fill="x", pady=2)
        self.reader_auto_enabled = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            row_a,
            text="매일 자동 수집 (서울 시간)",
            variable=self.reader_auto_enabled,
            command=self._reader_autosave_config,
        ).pack(side="left")
        row_a2 = ttk.Frame(right)
        row_a2.pack(fill="x", pady=2)
        ttk.Label(row_a2, text="실행 시각:").pack(side="left")
        self.reader_auto_times = tk.StringVar(value="09:00")
        ttk.Entry(row_a2, textvariable=self.reader_auto_times, width=18).pack(side="left", padx=4)
        ttk.Label(
            row_a2,
            text="(HH:MM, 쉼표로 여러 개 가능: 09:00, 18:00)",
            foreground="#888888",
        ).pack(side="left")

        # 버튼
        btns = ttk.Frame(frame)
        btns.pack(fill="x", padx=6, pady=4)
        self.reader_test_btn = ttk.Button(
            btns, text="1개 방 테스트", command=self._reader_test_one
        )
        self.reader_test_btn.pack(side="left", padx=2)
        self.reader_start_btn = ttk.Button(
            btns, text="수집 + AI 분석 시작", command=self._reader_start
        )
        self.reader_start_btn.pack(side="left", padx=2)
        self.reader_stop_btn = ttk.Button(
            btns, text="중지", command=self._reader_stop, state="disabled"
        )
        self.reader_stop_btn.pack(side="left", padx=2)
        self.reader_status = tk.StringVar(value="대기 중")
        ttk.Label(btns, textvariable=self.reader_status, foreground="#0066cc").pack(
            side="left", padx=12
        )

        # 결과 출력
        ttk.Label(frame, text="AI 분석 결과:").pack(anchor="w", padx=6)
        self.reader_result = tk.Text(frame, height=10, state="disabled")
        self.reader_result.pack(fill="both", expand=True, padx=6, pady=(2, 8))

        # 매일 자동 수집 모니터 시작
        self._start_reader_schedule_monitor()

    def _reader_pick_folder(self):
        from tkinter import filedialog

        d = filedialog.askdirectory(initialdir=self.reader_folder.get() or _DEFAULT_EXPORT_DIR)
        if d:
            self.reader_folder.set(d)
            self._reader_autosave_config()

    # ── 설정 자동 저장 + 매일 자동 실행 ────────────────
    def _reader_autosave_config(self):
        """대화방 목록/예약 설정을 서버 계정 설정에 조용히 저장."""
        try:
            self._save_config(show_message=False)
        except Exception as e:
            self.log(f"[대화수집] 설정 자동 저장 실패: {e}")

    def _reader_auto_time_list(self):
        """'09:00, 18:00' → [dt_time(9,0), dt_time(18,0)]. 형식 오류는 무시."""
        from scheduler import parse_hhmm

        times = []
        raw = str(self.reader_auto_times.get() or "")
        for part in raw.replace(";", ",").split(","):
            parsed = parse_hhmm(part.strip())
            if parsed:
                times.append(parsed)
        return times

    def _start_reader_schedule_monitor(self):
        self._reader_auto_done = {}  # "HH:MM" -> "YYYY-MM-DD" (그날 실행 완료 표시)

        def tick():
            try:
                self._reader_schedule_tick()
            except Exception as e:
                self.log(f"[대화수집] 자동 실행 체크 오류: {e}")
            finally:
                try:
                    self.root.after(30000, tick)
                except Exception:
                    pass

        try:
            self.root.after(10000, tick)
        except Exception:
            pass

    def _reader_schedule_tick(self):
        from scheduler import seoul_now

        try:
            if not bool(self.reader_auto_enabled.get()):
                return
        except Exception:
            return
        if self.reader_running:
            return
        # 발송 작업이 돌고 있으면 카카오톡 창을 두고 경쟁하므로 실행하지 않음
        if getattr(self, "run_state", "idle") in {"running", "stopping"}:
            return

        now = seoul_now()
        today = now.strftime("%Y-%m-%d")
        current_hm = now.strftime("%H:%M")
        for t in self._reader_auto_time_list():
            key = f"{t.hour:02d}:{t.minute:02d}"
            if key == current_hm and self._reader_auto_done.get(key) != today:
                self._reader_auto_done[key] = today
                rooms = self._reader_room_list()
                if not rooms:
                    self.log("[대화수집] 자동 실행 시각이지만 대화방 목록이 비어 있습니다")
                    return
                self.log(f"[대화수집] 예약 시각({key}) 도달 - 자동 수집을 시작합니다")
                self._reader_run_async(rooms, analyze=True)
                return

    # ── 상태/헬퍼 ─────────────────────────────────────
    def _reader_set_status(self, text):
        try:
            self.reader_status.set(text)
        except Exception:
            pass
        self.log(f"[대화수집] {text}")

    def _reader_append_result(self, text):
        def _do():
            try:
                self.reader_result.config(state="normal")
                self.reader_result.insert("end", text + "\n")
                self.reader_result.see("end")
                self.reader_result.config(state="disabled")
            except Exception:
                pass

        try:
            self.root.after(0, _do)
        except Exception:
            _do()

    def _reader_room_list(self):
        raw = self.reader_rooms.get("1.0", "end-1c")
        return [ln.strip() for ln in raw.splitlines() if ln.strip()]

    def _reader_hotkey_keys(self):
        raw = (self.reader_hotkey.get() or "ctrl+s").lower()
        keys = [k.strip() for k in raw.replace("-", "+").split("+") if k.strip()]
        return keys or list(_DEFAULT_EXPORT_HOTKEY)

    def _reader_export_dir(self):
        d = Path(self.reader_folder.get() or _DEFAULT_EXPORT_DIR)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _reader_marker_path(self):
        return self._reader_export_dir() / "_markers.json"

    def _reader_load_markers(self):
        p = self._reader_marker_path()
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _reader_save_markers(self, markers):
        try:
            self._reader_marker_path().write_text(
                json.dumps(markers, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as e:
            self.log(f"[대화수집] 마커 저장 실패: {e}")

    # ── 저장 대화상자 자동 처리 ────────────────────────
    def _reader_drive_save_dialog(self, dialog_hwnd, target_path):
        """저장 대화상자가 foreground 임을 확인한 뒤 경로 입력 후 저장.

        채팅창에 Enter 가 새는 것을 막기 위해, 반드시 #32770 이 foreground 일 때만 진행한다.
        """
        try:
            win32gui.SetForegroundWindow(dialog_hwnd)
        except Exception:
            pass
        time.sleep(0.5)

        fg = win32gui.GetForegroundWindow()
        try:
            fg_class = win32gui.GetClassName(fg)
        except Exception:
            fg_class = ""
        if fg_class != _SAVE_DIALOG_CLASS:
            self.log(
                f"  [안전중단] 저장 대화상자가 foreground 가 아님(class={fg_class}). "
                "Enter 를 보내지 않고 건너뜁니다."
            )
            return False

        # 파일명 입력란에 전체 경로 붙여넣기 (기본 포커스가 파일명 란)
        copy_clipboard(str(target_path))
        time.sleep(0.4)
        pyautogui.hotkey("ctrl", "a")
        time.sleep(0.2)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.4)

        # foreground 재확인 후에만 저장 실행
        fg = win32gui.GetForegroundWindow()
        try:
            fg_class = win32gui.GetClassName(fg)
        except Exception:
            fg_class = ""
        if fg_class != _SAVE_DIALOG_CLASS:
            self.log("  [안전중단] 저장 직전 foreground 변경 감지. 중단합니다.")
            return False

        pyautogui.press("enter")
        time.sleep(1.0)

        # 혹시 남아있는 확인 대화상자(덮어쓰기 등) 처리: 유니크 파일명이라 보통 안 뜸
        for hwnd, title in _find_save_dialogs():
            if hwnd == dialog_hwnd:
                # 아직 저장 대화상자가 남아있으면 한 번 더 Enter
                try:
                    win32gui.SetForegroundWindow(hwnd)
                    time.sleep(0.3)
                    if win32gui.GetClassName(win32gui.GetForegroundWindow()) == _SAVE_DIALOG_CLASS:
                        pyautogui.press("enter")
                        time.sleep(0.6)
                except Exception:
                    pass
        return True

    def _find_room_window(self, room_name):
        """열려 있는 채팅방 창(제목이 방 이름으로 시작)의 hwnd 반환. 없으면 None."""
        matches = []

        def cb(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return True
            try:
                title = win32gui.GetWindowText(hwnd) or ""
            except Exception:
                return True
            # 방 제목 창은 보통 "방이름" 또는 "방이름 N" 형태
            if title == room_name or title.startswith(room_name):
                if "Kakao Sender" not in title:
                    matches.append(hwnd)
            return True

        try:
            win32gui.EnumWindows(cb, None)
        except Exception:
            pass
        return matches[0] if matches else None

    def _close_room_window(self, room_name):
        """저장이 끝난 채팅방 창을 확실히 닫는다 (WM_CLOSE → 실패 시 ESC)."""
        # 남아있는 저장 대화상자가 완전히 사라질 때까지 대기
        for _ in range(10):
            if not _find_save_dialogs():
                break
            time.sleep(0.4)

        room_hwnd = self._find_room_window(room_name)
        if not room_hwnd:
            return  # 이미 닫혀 있음

        # 1차: WM_CLOSE (X 버튼과 동일, 포커스와 무관해서 안전)
        try:
            win32gui.PostMessage(room_hwnd, win32con.WM_CLOSE, 0, 0)
        except Exception:
            pass
        time.sleep(1.0)

        # 2차: 아직 열려 있으면 창을 앞으로 가져와 ESC
        if self._find_room_window(room_name):
            try:
                win32gui.SetForegroundWindow(room_hwnd)
                time.sleep(0.4)
                if win32gui.GetForegroundWindow() == room_hwnd:
                    pyautogui.press("escape")
                    time.sleep(0.6)
            except Exception:
                pass

        if self._find_room_window(room_name):
            self.log(f"  '{room_name}' 창이 닫히지 않았습니다 (수동으로 닫아주세요)")
        else:
            self.log(f"  '{room_name}' 창 닫기 완료")

    def _reader_export_one_room(self, room_name):
        """방을 열고 대화를 파일로 저장. 저장된 Path 또는 None 반환."""
        hwnd = find_kakao_window()
        if not hwnd:
            self.log("  카카오톡 창을 찾을 수 없습니다")
            return None

        # 1. 검색 → 방 열기
        open_kakao_search(hwnd, self.log)
        time.sleep(STEP_S)
        copy_clipboard(room_name)
        time.sleep(1.0)
        # 주의: 여기서 Ctrl+A 를 쓰면 카카오톡이 "친구 추가" 창을 열어버려
        # 검색이 되지 않는다. 검색창은 열면 비어 있으므로 바로 붙여넣는다.
        pyautogui.hotkey("ctrl", "v")
        time.sleep(STEP_S)
        pyautogui.press("enter")  # 검색 결과의 방으로 진입
        try:
            open_delay = max(1, int(self.reader_open_delay.get()))
        except Exception:
            open_delay = 3
        time.sleep(open_delay)

        # 2. 내보내기 단축키 → 저장 대화상자 대기
        before = {h for h, _ in _find_save_dialogs()}
        pyautogui.hotkey(*self._reader_hotkey_keys())
        found = _wait_for_save_dialog(before, timeout=8.0, log=self.log)
        if not found:
            self.log(
                f"  '{room_name}': 저장 대화상자가 뜨지 않았습니다. "
                "단축키가 맞는지 확인하세요(설정에서 변경 가능). 건너뜁니다."
            )
            self._close_room_window(room_name)
            return None

        dialog_hwnd, _title = found
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe = "".join(c for c in room_name if c not in '\\/:*?"<>|').strip() or "room"
        target = self._reader_export_dir() / f"{safe}_{ts}.txt"

        ok = self._reader_drive_save_dialog(dialog_hwnd, target)
        if not ok:
            return None

        # 파일 생성 대기
        for _ in range(20):
            if target.exists() and target.stat().st_size > 0:
                break
            time.sleep(0.4)

        # 저장 완료 후 채팅방 창 닫기 (WM_CLOSE → 필요 시 ESC)
        self._close_room_window(room_name)

        if target.exists():
            self.log(f"  저장 완료: {target.name} ({target.stat().st_size} bytes)")
            return target
        self.log(f"  '{room_name}': 저장 파일이 생성되지 않았습니다")
        return None

    # ── 새 내용 추출 ──────────────────────────────────
    def _reader_new_content(self, room_name, export_path, markers):
        """이전 실행 이후 새로 추가된 줄만 반환. markers 를 갱신한다."""
        try:
            lines = export_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception as e:
            self.log(f"  파일 읽기 실패: {e}")
            return ""
        prev = int(markers.get(room_name, 0) or 0)
        # 카카오톡은 항상 전체 히스토리를 내보내므로 이전 줄 수 이후만 새 내용
        new_lines = lines[prev:] if prev <= len(lines) else lines
        markers[room_name] = len(lines)
        content = "\n".join(new_lines).strip()
        # 컨텍스트 폭주 방지: 너무 길면 최근 부분만
        if len(content) > 12000:
            content = content[-12000:]
        return content

    # ── AI 분석 ───────────────────────────────────────
    def _reader_analyze(self, room_name, content):
        """카카오톡 대화 내용을 요약/할 일 정리 (서버 경유 Gemini, ai_ocr.py 참고)."""
        return analyze_conversation(room_name, content, self.token)

    # ── 실행 진입점 ───────────────────────────────────
    def _reader_test_one(self):
        rooms = self._reader_room_list()
        if not rooms:
            self._reader_set_status("대화방 이름을 먼저 입력하세요")
            return
        self._reader_autosave_config()  # 입력한 방 목록을 계정에 저장
        self._reader_run_async([rooms[0]], analyze=True, test=True)

    def _reader_start(self):
        rooms = self._reader_room_list()
        if not rooms:
            self._reader_set_status("대화방 이름을 먼저 입력하세요")
            return
        self._reader_autosave_config()  # 입력한 방 목록을 계정에 저장
        self._reader_run_async(rooms, analyze=True, test=False)

    def _reader_stop(self):
        self.reader_stop_flag = True
        self._reader_set_status("중지 요청됨 - 현재 방 완료 후 멈춥니다")

    def _reader_run_async(self, rooms, analyze=True, test=False):
        if self.reader_running:
            self._reader_set_status("이미 실행 중입니다")
            return
        self.reader_stop_flag = False
        self.reader_running = True
        try:
            self.reader_start_btn.config(state="disabled")
            self.reader_test_btn.config(state="disabled")
            self.reader_stop_btn.config(state="normal")
        except Exception:
            pass

        def worker():
            markers = self._reader_load_markers()
            try:
                self._reader_set_status("카카오톡 활성화 중...")
                if not activate_kakao(verbose_log=self.log):
                    self._reader_set_status("오류: 카카오톡을 활성화할 수 없습니다")
                    return
                time.sleep(1)

                total = len(rooms)
                for idx, room in enumerate(rooms, 1):
                    if self.reader_stop_flag:
                        self._reader_set_status("중지됨")
                        break
                    self._reader_set_status(f"[{idx}/{total}] '{room}' 대화 저장 중...")
                    if not activate_kakao(verbose_log=self.log):
                        self._reader_set_status("오류: 카카오톡 창을 잃었습니다")
                        break
                    time.sleep(0.5)

                    export_path = self._reader_export_one_room(room)
                    if not export_path:
                        self._reader_append_result(f"■ {room}: 저장 실패(건너뜀)")
                        continue

                    prev_marker = markers.get(room)
                    content = self._reader_new_content(room, export_path, markers)
                    if not content:
                        self._reader_save_markers(markers)
                        self._reader_append_result(f"■ {room}: 새 대화 없음")
                        continue

                    if analyze:
                        self._reader_set_status(f"[{idx}/{total}] '{room}' AI 분석 중...")
                        try:
                            result = self._reader_analyze(room, content)
                        except Exception as e:
                            result = f"(AI 분석 실패: {e})"
                            # 분석 실패 시 마커를 되돌려 다음 실행에서 같은 내용을 다시 분석
                            if prev_marker is None:
                                markers.pop(room, None)
                            else:
                                markers[room] = prev_marker
                        self._reader_save_markers(markers)
                        self._reader_append_result(
                            f"\n══════ {room} ══════\n{result}"
                        )
                        # 분석 결과도 파일로 저장
                        try:
                            out = self._reader_export_dir() / f"_analysis_{datetime.now():%Y%m%d}.md"
                            with out.open("a", encoding="utf-8") as f:
                                f.write(f"\n\n## {room} ({datetime.now():%H:%M})\n{result}\n")
                        except Exception:
                            pass
                    else:
                        self._reader_save_markers(markers)
                        self._reader_append_result(f"■ {room}: {len(content)}자 새 내용 저장")

                if not self.reader_stop_flag:
                    self._reader_set_status(f"완료 ({total}개 방 처리)")
            except Exception as e:
                self._reader_set_status(f"오류: {e}")
                self.log(f"[대화수집] 예외: {e}")
            finally:
                self.reader_running = False
                self._reader_save_markers(markers)

                def _restore():
                    try:
                        self.reader_start_btn.config(state="normal")
                        self.reader_test_btn.config(state="normal")
                        self.reader_stop_btn.config(state="disabled")
                    except Exception:
                        pass

                try:
                    self.root.after(0, _restore)
                except Exception:
                    _restore()

        threading.Thread(target=worker, daemon=True).start()
