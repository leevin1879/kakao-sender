"""진행 상황 / 상태 표시 + heartbeat 루프 + 원격 명령 처리."""
import subprocess
import threading
import time

from tkinter import messagebox

import pyautogui

from auth import clear_auth, clear_credentials
from heartbeat import get_or_create_device_id, send_heartbeat
from kakao_window import activate_kakao, find_kakao_window


class HeartbeatStatusMixin:
    # ── 진행 상황 / 상태 ─────────────────────────────
    def _get_progress_payload(self):
        run_state = self.run_state
        progress_status = self.progress_status
        progress_percent = float(self.progress_percent or 0)
        total_count = int(self.total_count or 0)
        sent_count = int(self.sent_count or 0)
        if run_state == "completed" and total_count > 0 and sent_count < total_count:
            run_state = "error"
            progress_status = f"중단됨 ({sent_count}/{total_count}) - 남은 수신자가 있습니다"
            progress_percent = sent_count / total_count * 100
        return {
            "runState": run_state,
            "progressStatus": progress_status,
            "progressPercent": progress_percent,
            "currentIndex": int(self.current_index or 0),
            "totalCount": total_count,
            "currentRecipient": self.current_recipient or "",
            "sentCount": sent_count,
        }

    def _send_progress_heartbeat(self, force=False, command_ack=None):
        now = time.time()
        if not force and now - self.last_progress_heartbeat < 5:
            return
        self.last_progress_heartbeat = now
        progress = self._get_progress_payload()

        def worker():
            result = send_heartbeat(
                "heartbeat",
                self.member,
                self.token,
                progress=progress,
                command_ack=command_ack,
            )
            if self._is_network_dispatch_logout_required(result):
                self.root.after(0, self._logout_from_network_dispatch_login)
                return
            self._update_server_status(result)
            self._handle_remote_command_result(result)

        threading.Thread(target=worker, daemon=True).start()

    def _set_status(
        self,
        text,
        progress=None,
        run_state=None,
        current_index=None,
        total_count=None,
        current_recipient=None,
        sent_count=None,
        force_report=False,
    ):
        """진행 상황 텍스트 및 프로그레스바 업데이트 (스레드 안전)."""
        next_total = int(total_count if total_count is not None else self.total_count or 0)
        next_sent = int(sent_count if sent_count is not None else self.sent_count or 0)
        if run_state == "completed" and next_total > 0 and next_sent < next_total:
            text = f"중단됨 ({next_sent}/{next_total}) - 남은 수신자가 있습니다"
            progress = next_sent / next_total * 100
            run_state = "error"
            current_index = next_sent
            total_count = next_total
            sent_count = next_sent
        self.progress_status = str(text or "")
        if progress is not None:
            try:
                self.progress_percent = max(0.0, min(100.0, float(progress)))
            except Exception:
                pass
        if run_state:
            self.run_state = run_state
        if current_index is not None:
            self.current_index = int(current_index or 0)
        if total_count is not None:
            self.total_count = int(total_count or 0)
        if current_recipient is not None:
            self.current_recipient = str(current_recipient or "")
        if sent_count is not None:
            self.sent_count = int(sent_count or 0)
        self._send_progress_heartbeat(force=force_report)
        # 중지 위치 파일 저장 (sent/total/run_state 가 바뀔 때만 실제 기록)
        try:
            self._persist_progress()
        except Exception:
            pass

        def _update():
            try:
                self.status_var.set(text)
                if progress is not None:
                    self.progress_var.set(progress)
            except Exception:
                pass
        try:
            self.root.after(0, _update)
        except Exception:
            pass

    def _highlight_recipient(self, idx):
        """수신자 테이블에서 현재 발송 중인 행을 선택/스크롤."""
        def _highlight():
            try:
                items = self.tree.get_children()
                if 0 <= idx - 1 < len(items):
                    item = items[idx - 1]
                    self.tree.selection_set(item)
                    self.tree.see(item)
            except Exception:
                pass
        try:
            self.root.after(0, _highlight)
        except Exception:
            pass

    def _highlight_phone_recipient(self, idx):
        def _highlight():
            try:
                items = self.phone_tree.get_children()
                if 0 <= idx - 1 < len(items):
                    item = items[idx - 1]
                    self.phone_tree.selection_set(item)
                    self.phone_tree.see(item)
            except Exception:
                pass
        try:
            self.root.after(0, _highlight)
        except Exception:
            pass

    # ── heartbeat 루프 ──────────────────────────────
    def _start_heartbeat(self):
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()

    def _heartbeat_loop(self):
        result = send_heartbeat("launch", self.member, self.token, progress=self._get_progress_payload())
        if self._is_network_dispatch_logout_required(result):
            self.root.after(0, self._logout_from_network_dispatch_login)
            return
        self._update_server_status(result)
        self._handle_remote_command_result(result)
        while not self.heartbeat_stop.wait(10):
            result = send_heartbeat(
                "heartbeat",
                self.member,
                self.token,
                progress=self._get_progress_payload(),
            )
            if self._is_network_dispatch_logout_required(result):
                self.root.after(0, self._logout_from_network_dispatch_login)
                return
            self._update_server_status(result)
            self._handle_remote_command_result(result)

    def _is_network_dispatch_logout_required(self, result):
        # 다중 기기 실행 시에도 백그라운드 에이전트가 강제 종료되거나 자격 증명이 삭제되지 않도록 유지
        return False

    def _update_server_status(self, result):
        ok = isinstance(result, dict) and result.get("success") is True and result.get("allowed") is not False
        message = ""
        if ok:
            was_waiting = bool(getattr(self, "server_reconnect_waiting", False))
            self.server_online = True
            self.last_server_ok_at = time.time()
            self.server_reconnect_waiting = False
            message = "서버 연결됨"
            if was_waiting and self.run_state == "running":
                self.log("서버 연결이 복구되었습니다 - 발송을 이어갑니다")
        else:
            self.server_online = False
            reason = result.get("reason") if isinstance(result, dict) else ""
            if self.run_state == "running":
                message = "서버 연결 끊김 - 자동 재연결 대기" if reason == "NETWORK_ERROR" else "서버 확인 실패 - 자동 재연결 대기"
                if not getattr(self, "server_reconnect_waiting", False):
                    self.server_reconnect_waiting = True
                    self.log(f"{message} - 자동 재연결 대기")
            else:
                message = "서버 연결 끊김 - 발송 불가" if reason == "NETWORK_ERROR" else "서버 확인 실패 - 발송 불가"

        def apply():
            try:
                self.server_status_var.set(message)
                # 연결 상태에 따라 색상: 온라인 = 초록, 끊김 = 빨강
                label = getattr(self, "server_status_label", None)
                if label is not None:
                    label.configure(foreground="#34C759" if ok else "#FF3B30")
                if self.run_state not in {"running", "stopping", "shutting_down"}:
                    self.start_btn.config(state="normal" if self._can_send_online() else "disabled")
                self._update_resume_button()
            except Exception:
                pass
        try:
            self.root.after(0, apply)
        except Exception:
            pass

    def _can_send_online(self):
        return self.server_online and time.time() - self.last_server_ok_at <= 30

    def _wait_for_server_reconnect(self, sent, total, current_index=None, current_recipient=""):
        if self._can_send_online():
            return True

        sent = max(0, int(sent or 0))
        total = max(0, int(total or 0))
        progress = sent / total * 100 if total else 0
        if current_index is None:
            current_index = sent
        if not getattr(self, "server_reconnect_waiting", False):
            self.server_reconnect_waiting = True
            self.log("서버 연결이 끊겨 자동 재연결을 대기합니다")

        wait_started = time.time()
        last_status_at = 0.0
        while not self.stop_flag and not self.heartbeat_stop.is_set():
            if self._can_send_online():
                waited = int(time.time() - wait_started)
                self.server_reconnect_waiting = False
                self.log(f"서버 연결 복구 - {waited}초 대기 후 이어 보냅니다")
                self._set_status(
                    f"서버 연결 복구 - 이어 보내기 ({sent}/{total})",
                    progress,
                    run_state="running",
                    current_index=current_index,
                    total_count=total,
                    current_recipient=current_recipient,
                    sent_count=sent,
                    force_report=True,
                )
                return True

            now = time.time()
            if now - last_status_at >= 5:
                waited = int(now - wait_started)
                self._set_status(
                    f"서버 연결 끊김 - 자동 재연결 대기 중 {waited}초 ({sent}/{total})",
                    progress,
                    run_state="running",
                    current_index=current_index,
                    total_count=total,
                    current_recipient=current_recipient,
                    sent_count=sent,
                    force_report=False,
                )
                last_status_at = now
            time.sleep(1)

        return False

    def _require_online_to_send(self):
        if self._can_send_online():
            return True
        self._set_status("서버 연결이 없어 발송할 수 없습니다", run_state="error", force_report=False)
        messagebox.showerror(
            "서버 연결 필요",
            "Kakao Sender는 서버 연결이 확인되어야 발송할 수 있습니다.\n\n인터넷 연결 또는 방화벽 차단을 확인한 뒤 다시 시도하세요.",
        )
        return False

    # ── 원격 명령 ──────────────────────────────────
    def _handle_remote_command_result(self, result):
        if not isinstance(result, dict):
            return
        command = result.get("command")
        if not isinstance(command, dict):
            return
        command_type = str(command.get("type") or "").upper()
        issued_at = str(command.get("issuedAt") or "")
        command_key = f"{command_type}:{issued_at}"
        last_key = getattr(self, "last_remote_command_key", None) or getattr(self, "last_network_dispatch_command_key", "")
        if not command_type or command_key == last_key:
            return
        if hasattr(self, "last_remote_command_key"):
            self.last_remote_command_key = command_key
        if hasattr(self, "last_network_dispatch_command_key"):
            self.last_network_dispatch_command_key = command_key

        def apply_command():
            if command_type == "STOP":
                self.stop_flag = True
                self.log("관리자 원격 중지 명령을 받았습니다")
                self._set_status(
                    "관리자 원격 중지 요청됨 - 즉시 중지합니다",
                    run_state="stopping",
                    force_report=True,
                )
                self._send_progress_heartbeat(force=True, command_ack="STOP")
            elif command_type == "START":
                self.log("관리자 원격 재시작 명령을 받았습니다")
                self._send_progress_heartbeat(force=True, command_ack="START")
                if self.start_btn["state"] != "disabled":
                    self._resume_last_send()
                elif self.last_send_mode == "phone":
                    self.log("전화번호 발송 중 다시 실행 요청: 팝업을 닫고 현재 수신자 이후로 이어 보냅니다")
                    self.stop_flag = True
                    self.phone_skip_current_on_resume = (
                        int(self.current_index or 0) > int(self.sent_count or 0)
                    )
                    threading.Thread(target=self._cleanup_kakao_escape, daemon=True).start()
                    self._wait_and_resume_after_current_run()
                else:
                    self.log("이미 발송 중이라 원격 재시작 명령을 무시했습니다")
            elif command_type == "RESTART":
                self.log("관리자 원격 PC 재시작 명령을 받았습니다")
                self._set_status(
                    "관리자 명령으로 60초 후 PC가 재시작됩니다",
                    run_state="restarting",
                    force_report=True,
                )
                self._send_progress_heartbeat(force=True, command_ack="RESTART")
                try:
                    subprocess.Popen(
                        [
                            "shutdown",
                            "/r",
                            "/t",
                            "60",
                            "/c",
                            "Kakao Sender 관리자 명령으로 60초 후 PC가 재시작됩니다.",
                        ],
                        shell=False,
                    )
                except Exception as e:
                    self.log(f"PC 재시작 명령 실패: {e}")
                    self._set_status(f"PC 재시작 명령 실패: {e}", run_state="error", force_report=True)
            elif command_type == "SHUTDOWN":
                self.log("관리자 원격 PC 종료 명령을 받았습니다")
                self._set_status(
                    "관리자 명령으로 60초 후 PC가 종료됩니다",
                    run_state="shutting_down",
                    force_report=True,
                )
                self._send_progress_heartbeat(force=True, command_ack="SHUTDOWN")
                try:
                    subprocess.Popen(
                        [
                            "shutdown",
                            "/s",
                            "/t",
                            "60",
                            "/c",
                            "Kakao Sender 관리자 명령으로 60초 후 PC가 종료됩니다.",
                        ],
                        shell=False,
                    )
                except Exception as e:
                    self.log(f"PC 종료 명령 실패: {e}")
                    self._set_status(f"PC 종료 명령 실패: {e}", run_state="error", force_report=True)
            elif command_type == "UPDATE":
                self.log("관리자 OTA 업데이트 명령을 받았습니다 - 자동 다운로드 후 재시작합니다")
                self._set_status(
                    "관리자 OTA 업데이트 진행 중...",
                    run_state=self.run_state,
                    force_report=True,
                )
                self._send_progress_heartbeat(force=True, command_ack="UPDATE")
                # 자동 적용 플래그 → _handle_update_info 와 _on_download_complete 가 user-click 없이 진행
                self._ota_auto_apply = True
                self._check_update(show_no_update=False)
            elif command_type == "MIC_ON":
                self._send_progress_heartbeat(force=True, command_ack="MIC_ON")
                self._request_mic_consent(command.get("sessionId"))
            elif command_type == "MIC_OFF":
                self._stop_mic_stream()
                self._send_progress_heartbeat(force=True, command_ack="MIC_OFF")

        try:
            self.root.after(0, apply_command)
        except Exception:
            pass

    def _resume_last_send(self):
        sent = max(0, int(self.sent_count or 0))
        total = max(0, int(self.total_count or 0))
        if total and sent < total:
            self.log(f"다시 실행: {sent}/{total} 완료 상태에서 {sent + 1}번째 수신자부터 이어 보냅니다")
        elif total and sent >= total:
            self.log(f"다시 실행: 이미 전체 완료 상태입니다 ({sent}/{total})")
        else:
            self.log("다시 실행: 저장된 진행 상태가 없어 처음부터 시작합니다")
        if self.last_send_mode == "phone":
            if self.run_state == "error" and int(self.current_index or 0) > sent:
                self.phone_skip_current_on_resume = True
            self._cleanup_kakao_escape()
            self._start_phone_send(resume=True)
        else:
            self._start(resume=True, mode="name")

    def _wait_and_resume_after_current_run(self, attempt=0):
        if not self.network_dispatch_resume_pending:
            self.network_dispatch_resume_pending = True
        try:
            is_disabled = self.start_btn["state"] == "disabled"
        except Exception:
            is_disabled = self.run_state in {"running", "stopping"}
        if not is_disabled and self.run_state not in {"running", "stopping"}:
            self.network_dispatch_resume_pending = False
            self._resume_last_send()
            return
        if attempt >= 30:
            self.network_dispatch_resume_pending = False
            self.log("다시 실행 대기 시간 초과: 현재 작업이 아직 종료되지 않아 자동 재시작을 보류합니다")
            return
        try:
            self.root.after(1000, lambda: self._wait_and_resume_after_current_run(attempt + 1))
        except Exception:
            self.network_dispatch_resume_pending = False

    def _cleanup_kakao_escape(self, count=5):
        try:
            if find_kakao_window():
                activate_kakao(timeout=3, verbose_log=None)
                time.sleep(0.2)
            for _ in range(count):
                pyautogui.press("escape")
                time.sleep(0.15)
            self.log("KakaoTalk 팝업 닫기(Esc) 완료")
        except Exception as e:
            self.log(f"KakaoTalk 팝업 닫기 실패: {e}")

    def _logout_from_network_dispatch_login(self):
        self.heartbeat_stop.set()
        self._stop_mic_stream()
        try:
            clear_auth()
            # 다른 기기가 계정을 쓰는 중이므로 이 PC 의 자동 로그인도 해제 (재부팅 시 서로 밀어내기 방지)
            clear_credentials()
        except Exception:
            pass
        try:
            self._set_status("다른 기기에서 로그인되어 로그아웃되었습니다", 0)
        except Exception:
            pass
        messagebox.showwarning(
            "로그아웃",
            "이 계정이 다른 기기에서 로그인되어 현재 기기에서 로그아웃됩니다.",
        )
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            try:
                self.root.unbind_all(sequence)
            except Exception:
                pass
        self.root.destroy()
    _handle_network_dispatch_command_result = _handle_remote_command_result
