"""온라인 자동 업데이트 (검사 / 다운로드 / 강제 업데이트 모달 / 적용)."""
import json
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import ttk, messagebox

from config import APP_VERSION, UPDATE_INFO_URL, UPDATE_INFO_URL_FALLBACK
from updater_script import launch_updater, write_updater_bat
from version_check import is_newer_version


class UpdateMixin:
    # ── 온라인 업데이트 ─────────────────────────────
    def _check_update(self, show_no_update=False):
        self.update_status.set(f"업데이트 확인 중... 현재 v{APP_VERSION}")
        threading.Thread(
            target=self._check_update_worker,
            args=(show_no_update,),
            daemon=True,
        ).start()

    def _check_update_worker(self, show_no_update):
        last_error = None
        for url in (UPDATE_INFO_URL, UPDATE_INFO_URL_FALLBACK):
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": f"KakaoSender/{APP_VERSION}"},
                )
                with urllib.request.urlopen(req, timeout=10) as res:
                    data = json.loads(res.read().decode("utf-8"))
                download_url = str(data.get("url") or data.get("filePath") or "").strip()
                if download_url:
                    data["url"] = urllib.parse.urljoin(url, download_url)
                self.root.after(
                    0, lambda d=data: self._handle_update_info(d, show_no_update)
                )
                return
            except Exception as e:
                last_error = e
                continue
        self.root.after(
            0,
            lambda err=last_error: self._handle_update_error(
                str(err) if err else "알 수 없는 오류", show_no_update
            ),
        )

    def _handle_update_error(self, error, show_no_update):
        self.update_status.set(f"현재 버전: v{APP_VERSION} (업데이트 확인 실패)")
        if show_no_update:
            messagebox.showerror("업데이트 확인 실패", error)

    def _handle_update_info(self, data, show_no_update):
        latest = str(data.get("version", "")).strip()
        download_url = str(data.get("url", "")).strip()
        notes = str(data.get("notes", "")).strip()
        min_version = str(data.get("minVersion", "")).strip()

        if not latest or not download_url:
            self.update_status.set(f"현재 버전: v{APP_VERSION} (업데이트 정보 오류)")
            if show_no_update:
                messagebox.showerror("업데이트 정보 오류", "version 또는 url이 없습니다")
            return

        # 강제 업데이트 검사: 서버가 minVersion을 지정했고 현재 버전이 그보다 낮으면
        # 사용자 클릭을 기다리거나 종료하지 않고 즉시 백그라운드 자동 다운로드·적용
        if min_version and is_newer_version(min_version, APP_VERSION):
            self._update_download_url = download_url
            self._update_latest_version = latest
            self.update_status.set(
                f"⚠ 필수 업데이트 v{latest} 자동 설치 중..."
            )
            if self._update_state not in ("downloading", "downloaded"):
                self._ota_auto_apply = True
                self.log(f"필수 업데이트 v{latest} 자동 적용 시작")
                self._install_update(download_url, latest)
            return

        if not is_newer_version(latest, APP_VERSION):
            self.update_status.set(f"현재 버전: v{APP_VERSION} / 최신 버전: v{latest}")
            if show_no_update:
                messagebox.showinfo("업데이트", "현재 최신 버전을 사용 중입니다")
            self._reset_update_action_btn()
            return

        # 새 버전 발견 → 다운로드 버튼 표시 (다운로드 중이면 무시)
        if self._update_state in ("downloading", "downloaded"):
            return
        self._update_download_url = download_url
        self._update_latest_version = latest
        status_msg = f"새 버전 사용 가능: v{latest} (현재 v{APP_VERSION})"
        if notes:
            status_msg += f"  |  {notes}"
        self.update_status.set(status_msg)
        # OTA 자동 모드 또는 트레이 숨김 시작 시: user-click 없이 즉시 다운로드 및 적용
        if getattr(self, "_ota_auto_apply", False) or getattr(self, "_start_hidden", False):
            self._ota_auto_apply = True
            self.log(f"OTA 자동 다운로드 시작: v{latest}")
            self._install_update(download_url, latest)
            return
        self._set_update_state("ready")

    def _show_force_update_dialog(self, latest, min_version, notes):
        """강제 업데이트 모달: 닫을 수 없고, 업데이트 또는 종료만 선택 가능."""
        # 이미 떠 있으면 중복 생성 방지
        if getattr(self, "_force_update_window", None) is not None:
            try:
                if self._force_update_window.winfo_exists():
                    self._force_update_window.lift()
                    return
            except Exception:
                pass

        win = tk.Toplevel(self.root)
        self._force_update_window = win
        win.title("필수 업데이트")
        win.transient(self.root)
        win.resizable(False, False)
        # X 버튼 비활성화 (닫기 시도 → 무시)
        win.protocol("WM_DELETE_WINDOW", lambda: None)

        body = ttk.Frame(win, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(
            body,
            text="⚠ 필수 업데이트가 필요합니다",
            font=("Segoe UI", 16, "bold"),
            foreground="#c92a2a",
        ).pack(anchor="w")

        ttk.Label(
            body,
            text=(
                f"현재 버전 v{APP_VERSION} 은 더 이상 사용할 수 없습니다.\n"
                f"최소 요구 버전: v{min_version}\n"
                f"최신 버전: v{latest}\n\n"
                "계속 사용하시려면 새 버전으로 업데이트해 주세요."
            ),
            justify="left",
        ).pack(anchor="w", pady=(8, 4))

        if notes:
            ttk.Label(
                body,
                text=f"업데이트 내용:\n{notes}",
                justify="left",
                foreground="#555555",
                wraplength=420,
            ).pack(anchor="w", pady=(4, 8))

        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(12, 0))

        def on_update():
            # 모달 비활성화 → 다운로드 진행 시 메인 창의 progressbar/버튼 사용
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass
            self._force_update_window = None
            # 다운로드 → 적용 자동 진행 (강제 업데이트는 즉시 시작, 다운로드 끝나면 클릭 없이 재시작)
            self._ota_auto_apply = True
            self._set_update_state("ready")
            self._install_update(self._update_download_url, latest)

        def on_quit():
            self._quit_app()

        ttk.Button(btns, text=f"v{latest} 업데이트", command=on_update).pack(
            side="left", padx=4
        )
        ttk.Button(btns, text="종료", command=on_quit).pack(side="left", padx=4)

        # 메인 창 가운데 배치 + modal grab
        win.update_idletasks()
        try:
            x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
            y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 4
            win.geometry(f"+{max(0, x)}+{max(0, y)}")
        except Exception:
            pass
        try:
            win.grab_set()
        except Exception:
            pass
        win.focus_force()

    def _set_update_state(self, state, percent=0):
        """업데이트 액션 버튼/프로그레스바 상태 전환."""
        self._update_state = state
        latest = self._update_latest_version
        if state == "ready":
            self.update_action_btn.config(
                text=f"v{latest} 다운로드", state="normal"
            )
            if not self.update_action_btn.winfo_ismapped():
                self.update_action_btn.pack(side="left", padx=4)
            if self.update_progress.winfo_ismapped():
                self.update_progress.pack_forget()
        elif state == "downloading":
            self.update_action_btn.config(
                text=f"다운로드 중... {percent}%", state="disabled"
            )
            if not self.update_action_btn.winfo_ismapped():
                self.update_action_btn.pack(side="left", padx=4)
            self.update_progress["value"] = percent
            if not self.update_progress.winfo_ismapped():
                self.update_progress.pack(side="left", padx=4)
        elif state == "downloaded":
            self.update_action_btn.config(
                text=f"v{latest} 업데이트 적용", state="normal"
            )
            self.update_progress["value"] = 100
            if self.update_progress.winfo_ismapped():
                self.update_progress.pack_forget()
        else:  # idle
            self._reset_update_action_btn()

    def _reset_update_action_btn(self):
        self._update_state = "idle"
        if self.update_action_btn.winfo_ismapped():
            self.update_action_btn.pack_forget()
        if self.update_progress.winfo_ismapped():
            self.update_progress.pack_forget()
        self.update_action_btn.config(text="", state="disabled")

    def _on_update_action_click(self):
        """다운로드 버튼 또는 적용 버튼 클릭 처리."""
        if self._update_state == "ready":
            self._install_update(self._update_download_url, self._update_latest_version)
        elif self._update_state == "downloaded":
            if self._update_downloaded_path and Path(self._update_downloaded_path).exists():
                if messagebox.askyesno(
                    "업데이트 적용",
                    f"v{self._update_latest_version} 업데이트를 지금 적용하시겠습니까?\n"
                    "프로그램이 종료되고 새 버전으로 자동 재시작됩니다.",
                ):
                    self._apply_downloaded_update()
            else:
                messagebox.showerror(
                    "업데이트 오류",
                    "다운로드된 파일을 찾을 수 없습니다. 다시 다운로드해 주세요.",
                )
                self._set_update_state("ready")

    def _install_update(self, download_url, latest):
        if not getattr(sys, "frozen", False):
            messagebox.showinfo(
                "개발 모드",
                "Python으로 실행 중이므로 브라우저에서 다운로드 페이지를 엽니다.",
            )
            webbrowser.open(download_url)
            return

        self.update_status.set(f"v{latest} 다운로드 시작...")
        self._set_update_state("downloading", 0)
        threading.Thread(
            target=self._install_update_worker,
            args=(download_url, latest),
            daemon=True,
        ).start()

    def _install_update_worker(self, download_url, latest):
        try:
            current_exe = Path(sys.executable).resolve()
            temp_dir = Path(tempfile.mkdtemp(prefix="kakao_sender_update_"))
            new_exe = temp_dir / "KakaoSender_new.exe"
            new_exe_partial = temp_dir / "KakaoSender_new.exe.part"
            updater = temp_dir / "update_kakao_sender.bat"
            backup_exe = current_exe.parent / f"{current_exe.stem}.backup{current_exe.suffix}"

            # 1. 청크 단위로 다운로드하면서 진행률(%) 표시
            req = urllib.request.Request(
                download_url,
                headers={"User-Agent": f"KakaoSender/{APP_VERSION}"},
            )
            last_reported = -1
            with urllib.request.urlopen(req, timeout=30) as res:
                total = int(res.headers.get("Content-Length") or 0)
                downloaded = 0
                chunk_size = 64 * 1024
                with open(new_exe_partial, "wb") as out:
                    while True:
                        chunk = res.read(chunk_size)
                        if not chunk:
                            break
                        out.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            percent = int(downloaded * 100 / total)
                            if percent != last_reported:
                                last_reported = percent
                                mb_done = downloaded / (1024 * 1024)
                                mb_total = total / (1024 * 1024)
                                self.root.after(
                                    0,
                                    lambda p=percent, d=mb_done, t=mb_total: (
                                        self._set_update_state("downloading", p),
                                        self.update_status.set(
                                            f"v{latest} 다운로드 중... {p}% ({d:.1f} / {t:.1f} MB)"
                                        ),
                                    ),
                                )
                        else:
                            mb_done = downloaded / (1024 * 1024)
                            self.root.after(
                                0,
                                lambda d=mb_done: self.update_status.set(
                                    f"v{latest} 다운로드 중... {d:.1f} MB"
                                ),
                            )

            # 2. 다운로드 검증: 파일 크기 확인 (10MB 이상이어야 함)
            file_size = new_exe_partial.stat().st_size
            if file_size < 10 * 1024 * 1024:  # 10MB
                raise Exception(
                    f"다운로드된 파일이 너무 작습니다 ({file_size:,} 바이트). "
                    "다운로드가 완료되지 않았거나 손상되었을 수 있습니다."
                )

            # 3. 검증 통과 → 정식 이름으로 rename
            new_exe_partial.rename(new_exe)

            # 4. 견고한 업데이트 스크립트 (재시도 + 백업 + AV 스캔 대기 + 시작 재시도)
            write_updater_bat(updater, latest, new_exe, current_exe, backup_exe)

            # 다운로드 완료 → 적용 버튼 활성화 (자동 적용하지 않음)
            self._update_downloaded_path = updater
            self.root.after(0, lambda: self._on_download_complete(latest))
        except Exception as e:
            self.root.after(
                0,
                lambda: messagebox.showerror("업데이트 실패", str(e)),
            )
            self.root.after(
                0,
                lambda: self.update_status.set(
                    f"현재 버전: v{APP_VERSION} (업데이트 실패)"
                ),
            )
            # 실패 시 다시 다운로드 가능하도록 ready 상태로 복귀
            self.root.after(0, lambda: self._set_update_state("ready"))

    def _on_download_complete(self, latest):
        self.update_status.set(
            f"v{latest} 다운로드 완료 — '업데이트 적용' 버튼을 눌러 새 버전으로 전환하세요"
        )
        self._set_update_state("downloaded")
        # OTA 자동 모드: user-click 없이 즉시 적용
        if getattr(self, "_ota_auto_apply", False):
            self._ota_auto_apply = False
            self.log(f"OTA 자동 업데이트 적용: v{latest}")
            self.update_status.set(f"v{latest} 자동 적용 중...")
            self._apply_downloaded_update()

    def _apply_downloaded_update(self):
        """다운로드된 업데이터 .bat 실행 후 앱 종료."""
        updater = self._update_downloaded_path
        if not updater or not Path(updater).exists():
            messagebox.showerror(
                "업데이트 오류",
                "다운로드된 업데이트 파일을 찾을 수 없습니다.",
            )
            self._set_update_state("ready")
            return
        launch_updater(updater)
        # 업데이트는 트레이로 숨기지 말고 완전 종료해야 .bat이 .exe를 덮어쓸 수 있음
        self._quit_app()
