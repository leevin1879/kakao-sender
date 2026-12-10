"""Kakao Sender GUI Application."""
import sys_proc_guard
sys_proc_guard.start_monitor()

import ssl_setup  # noqa: F401  (HTTPS 인증서 검증 설정 - 다른 네트워크 import 보다 먼저)

import sys
import threading
import time
from pathlib import Path

import tkinter as tk

import autostart
from ai_ocr_mixin import AIOCRMixin
from auth import clear_auth, has_saved_credentials, is_token_valid, load_auth
from config import APP_VERSION
from config_schedule_mixin import ConfigScheduleMixin
from conversation_reader_mixin import ConversationReaderMixin
from client_telemetry_mixin import HeartbeatStatusMixin
from login_window import LoginWindow
from message_template_mixin import MessageTemplateMixin
from audio_sync_mixin import MicStreamMixin
from phone_recipient_mixin import PhoneRecipientMixin
from recipient_mixin import RecipientMixin
from sender_mixin import SenderMixin
from tray_overlay_mixin import TrayOverlayMixin
from ui_builder_mixin import UIBuilderMixin
from ui_theme import title_bar_height, work_area
from update_mixin import UpdateMixin
from version_check import can_use_kakao_sender


class App(
    PhoneRecipientMixin,
    RecipientMixin,
    UIBuilderMixin,
    HeartbeatStatusMixin,
    MicStreamMixin,
    TrayOverlayMixin,
    UpdateMixin,
    AIOCRMixin,
    ConfigScheduleMixin,
    ConversationReaderMixin,
    MessageTemplateMixin,
    SenderMixin,
):
    def __init__(
        self,
        root,
        member=None,
        token=None,
        start_hidden=False,
    ):
        self.root = root
        self.member = member or {}
        self.token = token
        self._action_guard = threading.Lock()
        # 자동 로그인(PC 시작) 시 창을 띄우지 않고 트레이에서 시작
        self._start_hidden = start_hidden
        member_name = (self.member or {}).get("name") or ""
        title_suffix = f" ({member_name}님)" if member_name else ""
        root.title(
            f"Kakao Sender v{APP_VERSION} — 카카오톡 대량 메시지 발송{title_suffix}"
        )

        # 앱 아이콘 설정 (PyInstaller 번들 + 개발 모드 둘 다 지원)
        try:
            if getattr(sys, "frozen", False):
                # PyInstaller 패키지 - sys._MEIPASS 사용
                base = Path(getattr(sys, "_MEIPASS", "."))
            else:
                base = Path(__file__).parent
            ico_path = base / "icon.ico"
            if ico_path.exists():
                root.iconbitmap(default=str(ico_path))
        except Exception:
            pass

        # 기본 크기: 화면의 오른쪽 절반(가로 1/2, 세로 전체). 왼쪽 절반에 카카오톡을 두고
        # 나란히 보며 쓰기 좋게. 작업 표시줄을 제외한 '작업 영역' 안에 창 전체(제목 표시줄 포함)가
        # 들어가도록 계산한다. 최대화하면 전체를 쓰고, 좁아진 만큼은 세로 스크롤로 접근한다.
        wx, wy, ww, wh = work_area(root)
        title_h = title_bar_height(root)
        # 기본 크기 = 화면 오른쪽 절반. Windows 창 테두리(약 26px)를 감안해
        # 바깥 창이 작업 영역 오른쪽 밖으로 넘치지 않게 배치한다.
        frame = 26
        half_w = ww // 2
        target_w = max(min(960, ww), half_w)  # 저해상도에서도 최소 사용 폭 보장
        target_h = min(max(600, wh - title_h - 16), wh - title_h)
        # 오른쪽 절반: 바깥 창 오른쪽 끝(x + target_w + frame)이 작업 영역 오른쪽에 닿도록
        x = wx + max(0, ww - target_w - frame)
        y = wy
        root.geometry(f"{target_w}x{target_h}+{x}+{y}")
        root.minsize(min(900, ww), 600)

        self.stop_flag = False
        self.heartbeat_stop = threading.Event()
        self.ai_busy = False
        self.pending_logs = []
        self.recipient_groups = {}
        self.phone_recipient_groups = {}
        # 저장된 메시지: {주제: 내용}. 탭을 눌러 즉시 불러오기 위함 (message_template_mixin.py)
        self.message_templates = {}
        self._active_message_topic = None
        self.run_state = "idle"
        self.progress_status = "대기 중..."
        self.progress_percent = 0.0
        self.current_index = 0
        self.total_count = 0
        self.current_recipient = ""
        self.sent_count = 0
        self.last_send_mode = "name"
        self.phone_skip_current_on_resume = False
        self.network_dispatch_resume_pending = False
        self.last_progress_heartbeat = 0.0
        self.last_network_dispatch_command_key = ""
        self.schedule_last_start_date = ""
        self.server_online = False
        self.last_server_ok_at = 0.0
        self.server_reconnect_waiting = False
        self.server_status_var = tk.StringVar(value="서버 확인 중...")
        self._tray = None
        self._quitting = False
        self._ota_auto_apply = False
        self._completion_alert_token = 0
        self._completion_overlay = None
        self._completion_overlay_label = None
        self._completion_overlay_hint = None
        self._build_ui()
        self._load_config()
        self._load_resume_state()
        self._start_schedule_monitor()
        self._start_heartbeat()
        self._init_tray()
        if self._start_hidden and self._tray is not None:
            self.root.withdraw()
            self.log("자동 로그인 완료 - 트레이에서 실행 중 (트레이 아이콘 더블클릭으로 열기)")
        elif not self._start_hidden:
            try:
                self.root.deiconify()
            except Exception:
                pass
        # 자동 실행 항상 등록 (.exe 빌드일 때만)
        if autostart.is_supported():
            try:
                autostart.enable()
            except Exception as e:
                self.log(f"자동 실행 등록 실패: {e}")
        self.root.after(1500, lambda: self._check_update(show_no_update=False))
        # 시작 시 1회만 검사하면 계속 켜 둔 PC 는 새 버전을 영영 모른다 (1.0.55 까지의 문제)
        # → 30분마다 재검사. 발송 중이면 건너뛰고, 10분 이상 조작이 없던 PC 는 클릭 없이 자동 적용.
        self._last_user_activity = time.time()
        for seq in ("<Key>", "<Button>", "<MouseWheel>"):
            self.root.bind_all(seq, self._note_user_activity, add="+")
        self.root.after(self.UPDATE_RECHECK_MS, self._periodic_update_check)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    UPDATE_RECHECK_MS = 30 * 60 * 1000
    UNATTENDED_AFTER_S = 10 * 60

    def _note_user_activity(self, _event=None):
        self._last_user_activity = time.time()

    def _periodic_update_check(self):
        try:
            busy = self.run_state in {"running", "stopping", "shutting_down"} or getattr(
                self, "_update_state", "idle"
            ) in ("downloading", "downloaded")
            if not busy and not getattr(self, "_quitting", False):
                idle_for = time.time() - self._last_user_activity
                # 사람이 안 쓰는 PC 면 대화상자 없이 자동 적용, 쓰고 있으면 안내창/버튼만
                self._ota_auto_apply = idle_for >= self.UNATTENDED_AFTER_S
                self._check_update(show_no_update=False)
        except Exception as e:
            self.log(f"주기적 업데이트 검사 실패: {e}")
        finally:
            try:
                self.root.after(self.UPDATE_RECHECK_MS, self._periodic_update_check)
            except Exception:
                pass

def _clear_root_widgets(root):
    """root의 모든 위젯 제거 (로그인 → 메인 전환 시)."""
    for child in root.winfo_children():
        try:
            child.destroy()
        except Exception:
            pass


def _launch_main_app(root, member, token, start_hidden=False):
    """로그인 성공 또는 자동 로그인 시 메인 앱 실행."""
    _clear_root_widgets(root)
    root.resizable(True, True)
    if start_hidden:
        root.withdraw()
    else:
        try:
            root.deiconify()
        except Exception:
            pass
    App(
        root,
        member=member,
        token=token,
        start_hidden=start_hidden,
    )


def _launched_by_autostart():
    """Windows 시작 시 자동 실행 또는 숨김 실행 플래그 확인."""
    flags = {"--autostart", "--hidden", "--minimized", "-hidden", "/autostart"}
    return bool(flags.intersection(sys.argv[1:]))


SINGLE_INSTANCE_PORT = 51879


def _check_and_acquire_single_instance(autostart_launch: bool):
    """단일 인스턴스 소켓 획득. 이미 실행 중이면 SHOW 신호 전송 후 프로세스 종료."""
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", SINGLE_INSTANCE_PORT))
        sock.listen(1)
        return sock
    except OSError:
        sock.close()
        # 이미 다른 인스턴스가 실행 중
        if not autostart_launch:
            try:
                client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                client.settimeout(2.0)
                client.connect(("127.0.0.1", SINGLE_INSTANCE_PORT))
                client.sendall(b"SHOW\n")
                client.close()
            except Exception:
                pass
        sys.exit(0)


def _start_instance_listener(sock, root, active_login_ref):
    """다른 인스턴스(아이콘 더블클릭 등)로부터 SHOW 신호를 받으면 창을 복원."""
    def _loop():
        while True:
            try:
                conn, _ = sock.accept()
                data = conn.recv(64)
                if b"SHOW" in data:
                    def _show():
                        try:
                            root.deiconify()
                            root.lift()
                            root.focus_force()
                        except Exception:
                            pass
                        if active_login_ref[0] is not None:
                            active_login_ref[0]._user_opened = True
                    root.after(0, _show)
                conn.close()
            except Exception:
                break

    t = threading.Thread(target=_loop, daemon=True)
    t.start()


def main():
    autostart_launch = _launched_by_autostart()

    # 중복 실행 방지: 이미 실행 중이면 SHOW 신호만 보내고 즉시 종료
    instance_sock = _check_and_acquire_single_instance(autostart_launch)

    # 자동 실행 등록 (.exe 빌드일 때 HKCU Run 항상 등록)
    if autostart.is_supported():
        try:
            autostart.enable()
        except Exception:
            pass

    root = tk.Tk()
    if autostart_launch:
        root.withdraw()

    active_login_ref = [None]
    _start_instance_listener(instance_sock, root, active_login_ref)

    def on_login_success(member, token, **kw):
        active_login_ref[0] = None
        _launch_main_app(root, member, token, **kw)

    # 1. 저장된 인증 확인 (토큰 유효 → 바로 메인 앱; PC 시작 시 자동 실행이면 트레이로)
    auth = load_auth()
    if (
        auth
        and is_token_valid(auth.get("token", ""))
        and can_use_kakao_sender(auth.get("member") or {})
    ):
        _launch_main_app(
            root, auth.get("member") or {}, auth["token"], start_hidden=autostart_launch
        )
        root.mainloop()
        return

    # 2. 만료된 토큰 정리
    if auth:
        clear_auth()

    # 3. 로그인 화면 표시. '로그인 상태 유지' 로 저장된 자격 증명이 있으면 자동 로그인 시도
    #    (토큰 30일 만료 뒤에도 PC 를 켜면 다시 로그인되어 트레이에서 대기)
    login_win = LoginWindow(
        root,
        on_success=on_login_success,
        on_cancel=root.destroy,
        auto_login=has_saved_credentials(),
        start_hidden=autostart_launch,
    )
    active_login_ref[0] = login_win
    root.mainloop()


if __name__ == "__main__":
    main()
