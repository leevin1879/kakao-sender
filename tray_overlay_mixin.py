"""시스템 트레이 + 발송 완료 시 강조 오버레이 + 창 닫기/종료."""
import sys

import tkinter as tk

from config import APP_VERSION
from tray import TrayIcon


class TrayOverlayMixin:
    # ── 시스템 트레이 / 자동 실행 ─────────────────────
    def _init_tray(self):
        """트레이 아이콘 초기화 (백그라운드 스레드)."""
        try:
            self._tray = TrayIcon(
                app_name=f"KakaoSender v{APP_VERSION}",
                on_show=lambda: self.root.after(0, self._show_window),
                on_quit=lambda: self.root.after(0, self._on_close),
            )
            self._tray.start()
        except Exception as e:
            self.log(f"트레이 아이콘 초기화 실패: {e}")
            self._tray = None

    def _show_window(self):
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass

    def _notify_completion(self):
        """전체 발송 완료 시 사용자가 알아차리도록 창/진행 상황을 강조."""
        self._completion_alert_token += 1
        token = self._completion_alert_token
        self._show_window()
        try:
            self.root.attributes("-topmost", True)
            self.root.after(700, lambda: self.root.attributes("-topmost", False))
        except Exception:
            pass
        try:
            self.root.bell()
        except Exception:
            pass
        self._flash_taskbar()
        self._show_completion_overlay(token)
        self._animate_completion_rainbow(token)

    def _flash_taskbar(self):
        if sys.platform != "win32":
            return
        try:
            import ctypes

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_uint),
                    ("hwnd", ctypes.c_void_p),
                    ("dwFlags", ctypes.c_uint),
                    ("uCount", ctypes.c_uint),
                    ("dwTimeout", ctypes.c_uint),
                ]

            flash_info = FLASHWINFO(
                ctypes.sizeof(FLASHWINFO),
                ctypes.c_void_p(self.root.winfo_id()),
                0x00000003,  # FLASHW_CAPTION | FLASHW_TRAY
                7,
                0,
            )
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(flash_info))
        except Exception:
            pass

    def _show_completion_overlay(self, token):
        try:
            if self._completion_overlay and self._completion_overlay.winfo_exists():
                self._completion_overlay.destroy()
        except Exception:
            pass
        try:
            self.root.update_idletasks()
            x = self.root.winfo_rootx()
            y = self.root.winfo_rooty()
            w = max(640, self.root.winfo_width())
            h = max(360, self.root.winfo_height())
            overlay = tk.Toplevel(self.root)
            overlay.overrideredirect(True)
            overlay.geometry(f"{w}x{h}+{x}+{y}")
            overlay.attributes("-topmost", True)
            overlay.configure(bg="#ef4444")
            overlay.bind("<Escape>", lambda _event: self._dismiss_completion_overlay(token))
            overlay.bind("<Button-1>", lambda _event: self._dismiss_completion_overlay(token))

            label = tk.Label(
                overlay,
                text="전체 발송 완료!\n완료",
                font=("Malgun Gothic", 42, "bold"),
                fg="#ffffff",
                bg="#ef4444",
                justify="center",
            )
            label.place(relx=0.5, rely=0.5, anchor="center")
            label.bind("<Button-1>", lambda _event: self._dismiss_completion_overlay(token))
            hint = tk.Label(
                overlay,
                text="클릭하거나 Esc를 누르면 닫힙니다",
                font=("Malgun Gothic", 13, "bold"),
                fg="#ffffff",
                bg="#ef4444",
            )
            hint.place(relx=0.5, rely=0.72, anchor="center")
            hint.bind("<Button-1>", lambda _event: self._dismiss_completion_overlay(token))
            self._completion_overlay = overlay
            self._completion_overlay_label = label
            self._completion_overlay_hint = hint
            overlay.lift()
            overlay.focus_force()
        except Exception as e:
            self.log(f"완료 알림 화면 표시 실패: {e}")

    def _dismiss_completion_overlay(self, token=None):
        if token is not None and token != self._completion_alert_token:
            return
        self._completion_alert_token += 1
        try:
            if self._completion_overlay and self._completion_overlay.winfo_exists():
                self._completion_overlay.destroy()
        except Exception:
            pass
        self._completion_overlay = None
        self._completion_overlay_label = None
        self._completion_overlay_hint = None
        try:
            self.status_label.config(bg="#ffffff", fg="#0066cc")
            self.ui_style.configure(
                "Completion.Horizontal.TProgressbar",
                troughcolor="#e5e7eb",
                background="#2563eb",
            )
        except Exception:
            pass

    def _animate_completion_rainbow(self, token, step=0):
        rainbow = [
            ("#ef4444", "#ffffff"),
            ("#f97316", "#ffffff"),
            ("#facc15", "#111827"),
            ("#22c55e", "#ffffff"),
            ("#06b6d4", "#ffffff"),
            ("#3b82f6", "#ffffff"),
            ("#8b5cf6", "#ffffff"),
        ]
        if token != self._completion_alert_token:
            return
        bg, fg = rainbow[step % len(rainbow)]
        try:
            self.status_label.config(bg=bg, fg=fg)
            self.ui_style.configure(
                "Completion.Horizontal.TProgressbar",
                troughcolor="#f8fafc",
                background=bg,
            )
            if self._completion_overlay and self._completion_overlay.winfo_exists():
                self._completion_overlay.configure(bg=bg)
                self._completion_overlay_label.config(bg=bg, fg=fg)
                if getattr(self, "_completion_overlay_hint", None):
                    self._completion_overlay_hint.config(bg=bg, fg=fg)
        except Exception:
            pass
        try:
            self.root.after(180, lambda: self._animate_completion_rainbow(token, step + 1))
        except Exception:
            pass

    def _on_close(self):
        """창 X 클릭 시: 트레이로 숨김 (트레이 사용 불가 시 종료)."""
        if not self._quitting and self._tray is not None:
            self.root.withdraw()
            self._tray.notify(
                "백그라운드에서 실행 중입니다. 트레이 아이콘을 더블클릭하면 다시 열립니다.",
                "KakaoSender",
            )
            return
        self._quit_app()

    def _quit_app(self):
        """완전 종료 (트레이 메뉴 / 업데이트 적용 / 로그아웃 등)."""
        self._quitting = True
        self._stop_mic_stream()
        try:
            self.heartbeat_stop.set()
        except Exception:
            pass
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            try:
                self.root.unbind_all(sequence)
            except Exception:
                pass
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None
        try:
            self.root.destroy()
        except Exception:
            pass
