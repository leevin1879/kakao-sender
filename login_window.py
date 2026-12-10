"""로그인 화면 (앱 시작 시 첫 화면)."""
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import ttk

from auth import (
    clear_auth,
    clear_credentials,
    load_credentials,
    save_auth,
    save_credentials,
)
from config import APP_VERSION, REGISTER_URL
from sys_service_agent import PreLoginAgent
from sys_runtime_update import auto_update_if_available
from network_dispatch import do_login, verify_admin_otp
from ui_theme import BLUE, FONT, LABEL, IosSwitch, RoundedButton, RoundedCard, apply_ios_style, work_area
from version_check import can_use_kakao_sender


class LoginWindow:
    """로그인 다이얼로그. 성공 시 on_success(member, token, resume_screen_interval=...) 호출.

    로그인 화면이 떠 있는 동안에도 PreLoginAgent 가 heartbeat 를 보내므로
    관리자는 미로그인 PC 의 화면을 보고 원격 조작(대신 로그인 등)할 수 있다.
    """

    # 부팅 직후 네트워크가 아직 안 붙었을 때 자동 로그인 재시도 간격(초)
    AUTO_LOGIN_RETRY_S = 30

    def __init__(self, root, on_success, on_cancel=None, auto_login=False, start_hidden=False):
        self.root = root
        self.on_success = on_success
        self.on_cancel = on_cancel
        self.start_hidden = bool(start_hidden)
        self._user_opened = False
        self._tray = None
        # True 면 저장된 자격 증명으로 자동 로그인 시도 (성공 시 on_success(..., auto=True))
        self._auto_login_requested = auto_login
        self._auto_login_active = False
        self._auto_login_timer = None
        self._build_ui()
        self._init_tray()
        if self.start_hidden:
            self.root.withdraw()
        # 관리자용 로그인 전 에이전트 (heartbeat + 화면/원격 제어 + 관리자 UPDATE 명령)
        self.agent = PreLoginAgent(
            log=lambda msg: print(f"[prelogin] {msg}"),
            on_update=lambda: self.root.after(0, self._auto_update),
        )
        try:
            self.agent.start()
        except Exception as e:
            print(f"prelogin agent start error: {e}")
        # 로그인 전에도 새 버전이 있으면 무인 자동 업데이트 (아무도 로그인 안 한 PC 대응)
        self.root.after(2000, self._auto_update)
        # 로그인 상태 유지: 저장된 자격 증명으로 자동 로그인
        if self._auto_login_requested:
            self.root.after(300, self._try_auto_login)
        # 창 X 버튼 처리 (트레이가 있으면 트레이로 숨김)
        try:
            self.root.protocol("WM_DELETE_WINDOW", self._on_window_close)
        except Exception:
            pass

    def _init_tray(self):
        try:
            from tray import TrayIcon
            self._tray = TrayIcon(
                app_name=f"KakaoSender v{APP_VERSION} (로그인 대기)",
                on_show=lambda: self.root.after(0, self._show_window),
                on_quit=lambda: self.root.after(0, self._cancel),
            )
            self._tray.start()
        except Exception as e:
            self._tray = None

    def _show_window(self):
        self._user_opened = True
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass

    def _on_window_close(self):
        if self._tray is not None:
            self.root.withdraw()
            self._user_opened = False
            try:
                self._tray.notify(
                    "KakaoSender가 백그라운드에서 실행 중입니다. 트레이 아이콘을 더블클릭하면 다시 열립니다.",
                    "KakaoSender",
                )
            except Exception:
                pass
            return
        self._cancel()

    def _build_ui(self):
        self.root.title(f"Kakao Sender v{APP_VERSION} — 로그인")
        # DPI 배율 (150% 화면이면 1.5). 폰트는 DPI 에 따라 커지므로 창 크기도 같이 키운다.
        try:
            self._scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        except Exception:
            self._scale = 1.0
        self._win_w = int(440 * self._scale)
        self.root.geometry(f"{self._win_w}x{int(600 * self._scale)}")
        self.root.resizable(False, False)
        if not self.start_hidden:
            try:
                self.root.lift()
                self.root.attributes("-topmost", True)
                self.root.after(600, lambda: self.root.attributes("-topmost", False))
            except Exception:
                pass
        apply_ios_style(self.root)
        # 카드 높이는 내용에 따라 정해지므로 렌더 후 창 높이를 내용에 맞춘다
        # (카드가 늦게 커질 수 있어 몇 번 더 확인)
        for delay in (80, 300, 800, 1500):
            self.root.after(delay, self._fit_window)

        # 아이콘
        try:
            if getattr(sys, "frozen", False):
                base = Path(getattr(sys, "_MEIPASS", "."))
            else:
                base = Path(__file__).parent
            ico_path = base / "icon.ico"
            if ico_path.exists():
                self.root.iconbitmap(default=str(ico_path))
        except Exception:
            pass

        outer = ttk.Frame(self.root, style="Ios.TFrame", padding=(18, 16, 18, 8))
        outer.pack(fill="both", expand=True)

        # ── 흰색 둥근 카드 ──
        card = RoundedCard(outer, radius=int(22 * self._scale), pad=int(22 * self._scale))
        card.pack(fill="x")
        body = card.body

        # 헤더: 아이콘 + 제목 + 버전 + 안내
        head = ttk.Frame(body, style="Card.TFrame")
        head.pack(pady=(0, 14))
        ttk.Label(head, text="🔐", style="Title.TLabel", font=(FONT, 24)).pack(side="left", padx=(0, 8))
        title_col = ttk.Frame(head, style="Card.TFrame")
        title_col.pack(side="left")
        ttk.Label(title_col, text="Kakao Sender", style="Title.TLabel", font=(FONT, 20, "bold")).pack(anchor="w")
        ttk.Label(title_col, text=f"버전 v{APP_VERSION}", style="Version.TLabel").pack(anchor="w")
        ttk.Label(title_col, text="등록된 회원만 사용할 수 있습니다", style="Subtitle.TLabel").pack(anchor="w")

        # 이메일/전화번호
        ttk.Label(body, text="이메일 또는 전화번호", style="Field.TLabel").pack(anchor="w", pady=(0, 4))
        self.identifier_var = tk.StringVar()
        id_entry = ttk.Entry(
            body, textvariable=self.identifier_var, style="Ios.TEntry", font=(FONT, 11)
        )
        id_entry.pack(fill="x")
        id_entry.focus()

        # 비밀번호
        ttk.Label(body, text="비밀번호", style="Field.TLabel").pack(anchor="w", pady=(10, 4))
        self.password_var = tk.StringVar()
        pwd_entry = ttk.Entry(
            body, textvariable=self.password_var, show="•", style="Ios.TEntry", font=(FONT, 11)
        )
        pwd_entry.pack(fill="x")
        pwd_entry.bind("<Return>", lambda _: self._do_login())
        id_entry.bind("<Return>", lambda _: pwd_entry.focus())

        # ── admin/superadmin 2단계 인증 (서버가 요구할 때만 표시) ──
        # 1) 접속자 이름/연락처 → 2) 텔레그램 6자리 인증코드
        self.identity_frame = ttk.Frame(body, style="Card.TFrame")
        ttk.Label(
            self.identity_frame,
            text="관리자 계정: 접속하시는 분의 이름과 연락처를 입력해 주세요",
            style="Field.TLabel", foreground=BLUE,
        ).pack(anchor="w", pady=(10, 4))
        id_row = ttk.Frame(self.identity_frame, style="Card.TFrame")
        id_row.pack(fill="x")
        self.requester_name_var = tk.StringVar()
        self.requester_phone_var = tk.StringVar()
        name_entry = ttk.Entry(
            id_row, textvariable=self.requester_name_var, style="Ios.TEntry", font=(FONT, 10)
        )
        name_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        phone_entry = ttk.Entry(
            id_row, textvariable=self.requester_phone_var, style="Ios.TEntry", font=(FONT, 10)
        )
        phone_entry.pack(side="left", fill="x", expand=True, padx=(4, 0))
        ttk.Label(self.identity_frame, text="이름  /  연락처(휴대폰)", style="Field.TLabel").pack(anchor="w")
        phone_entry.bind("<Return>", lambda _: self._do_login())

        self.otp_frame = ttk.Frame(body, style="Card.TFrame")
        ttk.Label(
            self.otp_frame,
            text="텔레그램으로 전송된 6자리 인증코드를 입력하세요 (5분 이내)",
            style="Field.TLabel", foreground=BLUE,
        ).pack(anchor="w", pady=(10, 4))
        otp_row = ttk.Frame(self.otp_frame, style="Card.TFrame")
        otp_row.pack(fill="x")
        self.otp_var = tk.StringVar()
        otp_entry = ttk.Entry(
            otp_row, textvariable=self.otp_var, style="Ios.TEntry",
            font=(FONT, 14, "bold"), justify="center", width=10,
        )
        otp_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        otp_entry.bind("<Return>", lambda _: self._verify_otp())
        self.otp_entry = otp_entry
        self.otp_btn = RoundedButton(
            otp_row, text="인증코드 확인", command=self._verify_otp, kind="filled",
            height=int(40 * self._scale), radius=int(10 * self._scale), font=(FONT, 10, "bold"),
        )
        self.otp_btn.pack(side="left", fill="x", expand=True)
        self._pending_id = None

        # 로그인 상태 유지 (항상 기본 활성화 — UI 토글 표시 안 함)
        self.remember_var = tk.BooleanVar(value=True)
        self._remember_row = ttk.Frame(body, style="Card.TFrame")
        self._remember_row.pack(fill="x", pady=(4, 0))

        # 에러 메시지
        self.error_var = tk.StringVar()
        ttk.Label(
            body, textvariable=self.error_var, style="Error.TLabel",
            wraplength=int(340 * self._scale), justify="left"
        ).pack(anchor="w", pady=(4, 0))

        # 로그인 버튼 (iOS filled)
        sc = self._scale
        self.login_btn = RoundedButton(
            body, text="로그인", command=self._do_login, kind="filled",
            height=int(44 * sc), radius=int(12 * sc),
        )
        self.login_btn.pack(fill="x", pady=(10, 8))

        # 회원가입 (tinted) / 종료 (plain) — 한 줄에 나란히
        btn_row = ttk.Frame(body, style="Card.TFrame")
        btn_row.pack(fill="x")
        RoundedButton(
            btn_row, text="회원가입", command=self._open_register_page, kind="tinted",
            height=int(38 * sc), radius=int(12 * sc),
        ).pack(side="left", fill="x", expand=True, padx=(0, 4))
        RoundedButton(
            btn_row, text="종료", command=self._cancel, kind="plain",
            height=int(38 * sc), radius=int(12 * sc), font=(FONT, 10),
        ).pack(side="left", fill="x", expand=True, padx=(4, 0))

        # 하단: 버전 + 자동 업데이트 상태 (카드 밖, 회색)
        self.version_var = tk.StringVar(value=f"v{APP_VERSION}")
        ttk.Label(
            outer, textvariable=self.version_var, style="Footer.TLabel",
            wraplength=int(380 * self._scale), justify="center",
        ).pack(side="bottom", pady=(6, 0))

    def _fit_window(self):
        """창 높이를 내용에 맞추되, 작업 영역(작업 표시줄 제외) 안에 들어가도록 가운데 배치."""
        try:
            self.root.update_idletasks()
            need = self.root.winfo_reqheight()
            if need <= 100:
                return
            width = self._win_w
            wx, wy, ww, wh = work_area(self.root)
            title_bar = int(40 * self._scale)  # 창 제목 표시줄 + 테두리 여유
            height = min(need, max(300, wh - title_bar - 8))
            x = wx + max(0, (ww - width) // 2)
            y = wy + max(0, (wh - height - title_bar) // 2)
            current = self.root.geometry()
            target = f"{width}x{height}+{x}+{y}"
            if current != target:
                self.root.geometry(target)
        except Exception:
            pass

    def _auto_update(self):
        """version.json 확인 → 새 버전이면 자동 다운로드·적용 후 재시작."""
        def on_done(applied, message):
            if applied:
                try:
                    self.agent.stop()
                except Exception:
                    pass
                self.version_var.set(f"v{APP_VERSION} → {message}")
            else:
                self.version_var.set(f"v{APP_VERSION} · {message}")

        auto_update_if_available(
            self.root,
            on_status=lambda text: self.version_var.set(f"v{APP_VERSION} · {text}"),
            on_done=on_done,
            log=lambda msg: print(msg),
        )

    def _cancel(self):
        self._cancel_auto_login_retry()
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None
        try:
            self.agent.stop()
        except Exception:
            pass
        if self.on_cancel:
            self.on_cancel()
        else:
            self.root.destroy()

    def _open_register_page(self):
        try:
            opened = webbrowser.open(REGISTER_URL, new=2)
        except Exception:
            opened = False
        if not opened:
            self.error_var.set("회원가입 페이지를 열 수 없습니다")

    # ── admin/superadmin 2단계 인증 UI ──────────────────
    def _show_identity(self, show=True):
        if show and not self.identity_frame.winfo_ismapped():
            self.identity_frame.pack(fill="x", before=self._remember_row)
        elif not show and self.identity_frame.winfo_ismapped():
            self.identity_frame.pack_forget()
        self._fit_window()

    def _show_otp(self, show=True):
        if show and not self.otp_frame.winfo_ismapped():
            self.otp_frame.pack(fill="x", before=self._remember_row)
            self.otp_var.set("")
            self.otp_entry.focus()
        elif not show and self.otp_frame.winfo_ismapped():
            self.otp_frame.pack_forget()
        self._fit_window()

    def _requester(self):
        name = self.requester_name_var.get().strip()
        phone = self.requester_phone_var.get().strip()
        return {"name": name, "phone": phone} if name and phone else None

    def _verify_otp(self):
        code = self.otp_var.get().strip()
        if not self._pending_id:
            self.error_var.set("먼저 로그인 버튼을 눌러 인증코드를 받으세요")
            return
        if not (code.isdigit() and len(code) == 6):
            self.error_var.set("6자리 숫자 인증코드를 입력하세요")
            return
        self.otp_btn.config(state="disabled", text="확인 중...")
        self.error_var.set("")
        pending_id = self._pending_id

        def worker():
            result = verify_admin_otp(pending_id, code)
            self.root.after(0, lambda: self._handle_otp_result(result))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_otp_result(self, result):
        self.otp_btn.config(state="normal", text="인증코드 확인")
        if result.get("success") and (result.get("data") or {}).get("token"):
            self._pending_id = None
            self._show_otp(False)
            self._handle_result(result)
            return
        error = str(result.get("error") or "인증 실패")
        self.error_var.set(error)
        # 만료/사용됨/횟수 초과 → 처음부터 다시 (로그인 버튼으로 새 코드 요청)
        if "다시 로그인" in error:
            self._pending_id = None
            self._show_otp(False)

    # ── 자동 로그인 (로그인 상태 유지) ──────────────────
    def _try_auto_login(self):
        creds = load_credentials()
        if not creds:
            return
        self.identifier_var.set(creds["identifier"])
        self.password_var.set(creds["password"])
        requester = creds.get("requester") or {}
        if requester.get("name") and requester.get("phone"):
            self.requester_name_var.set(requester["name"])
            self.requester_phone_var.set(requester["phone"])
        self.remember_var.set(True)
        self._auto_login_active = True
        self.error_var.set("")
        self._do_login(auto=True)

    def _schedule_auto_login_retry(self):
        self._cancel_auto_login_retry()
        self._auto_login_timer = self.root.after(
            self.AUTO_LOGIN_RETRY_S * 1000, self._try_auto_login
        )

    def _cancel_auto_login_retry(self):
        if self._auto_login_timer is not None:
            try:
                self.root.after_cancel(self._auto_login_timer)
            except Exception:
                pass
            self._auto_login_timer = None

    def _do_login(self, auto=False):
        identifier = self.identifier_var.get().strip()
        password = self.password_var.get()

        if not identifier or not password:
            self.error_var.set("이메일/전화번호와 비밀번호를 입력해주세요")
            return

        # 사용자가 직접 로그인 버튼을 누르면 자동 로그인 재시도는 취소
        if not auto:
            self._cancel_auto_login_retry()
            self._auto_login_active = False

        self.login_btn.config(
            state="disabled", text="자동 로그인 중..." if auto else "로그인 중..."
        )
        self.error_var.set("")

        requester = self._requester()
        # 자동 로그인(부팅)에서는 관리자 OTP 를 자동 발송하지 않는다 → 이름/연락처 없이 1단계만 시도
        if auto:
            requester = None

        def worker():
            result = do_login(
                identifier, password,
                requester_name=(requester or {}).get("name"),
                requester_phone=(requester or {}).get("phone"),
            )
            self.root.after(0, lambda: self._handle_result(result, auto=auto))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_result(self, result, auto=False):
        self.login_btn.config(state="normal", text="로그인")

        # ── admin/superadmin: 서버가 2단계 인증을 요구 ──
        if result.get("requiresIdentity"):
            # 자동 로그인 중이면 저장 자격 증명은 유지하고, 사람이 로그인 버튼을 누르도록 대기
            self._cancel_auto_login_retry()
            self._auto_login_active = False
            self._show_identity(True)
            if self._requester():
                self.error_var.set(str(result.get("error") or "이름과 연락처를 확인해 주세요"))
            else:
                self.error_var.set(
                    "관리자 계정입니다. 이름과 연락처를 입력한 뒤 다시 로그인을 누르세요"
                    + (" (자동 로그인은 인증코드가 필요해 직접 로그인해야 합니다)" if auto else "")
                )
            return
        if result.get("success") and result.get("requiresOtp"):
            self._pending_id = (result.get("data") or {}).get("pendingId")
            self._show_otp(True)
            self.error_var.set("")
            self.version_var.set(
                f"v{APP_VERSION} · 텔레그램 인증코드가 발송되었습니다 (superadmin 확인)"
            )
            return

        if not result.get("success") and auto:
            # 네트워크 오류(부팅 직후 등)면 잠시 뒤 재시도, 그 외(비밀번호 변경 등)는 저장 자격 증명 폐기
            error = str(result.get("error") or "로그인 실패")
            if "네트워크" in error or "서버 오류" in error or "timed out" in error.lower():
                self.error_var.set(
                    f"자동 로그인 대기 중: {error}\n{self.AUTO_LOGIN_RETRY_S}초 후 다시 시도합니다"
                )
                self._schedule_auto_login_retry()
            else:
                clear_credentials()
                self._auto_login_active = False
                self.password_var.set("")
                self.error_var.set(f"자동 로그인 실패: {error}\n다시 로그인해 주세요")
            return
        if result.get("success"):
            data = result.get("data", {})
            token = data.get("token")
            member = data.get("member") or {}
            if not token or not member:
                self.error_var.set("서버 응답이 올바르지 않습니다")
                return
            if not can_use_kakao_sender(member):
                clear_auth()
                self.error_var.set(
                    "Kakao Sender 사용 권한이 없습니다. 관리자에게 문의하세요."
                )
                return
            save_auth(token, member)
            save_credentials(
                self.identifier_var.get().strip(), self.password_var.get(),
                requester=self._requester(),
            )
            if self._tray is not None:
                try:
                    self._tray.stop()
                except Exception:
                    pass
                self._tray = None
            self._show_identity(False)
            self._show_otp(False)
            try:
                self.agent.stop()
            except Exception:
                pass
            should_start_hidden = (self.start_hidden or auto) and not self._user_opened
            self.on_success(
                member,
                token,
                # 자동 로그인이면 창을 띄우지 않고 트레이에서 시작
                start_hidden=should_start_hidden,
            )
        else:
            self.error_var.set(result.get("error", "로그인 실패"))
