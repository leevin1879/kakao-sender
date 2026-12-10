"""로그인 전(로그인 화면 표시 중) 상태 보고 및 업데이트 에이전트.

동작:
  - 토큰/회원 정보 없이 deviceId 만으로 heartbeat 를 10초마다 전송 (runState=login_required)
  - heartbeat 응답의 원격 명령 처리: UPDATE / RESTART / SHUTDOWN (STOP / START 는 ack 만)
  - 로그인 성공 또는 앱 종료 시 stop() → 모든 스레드 정지.
"""
import subprocess
import threading

from heartbeat import get_or_create_device_id, send_heartbeat

HEARTBEAT_INTERVAL_S = 10


class PreLoginAgent:
    def __init__(self, log=None, on_update=None):
        self.log = log or (lambda *_: None)
        # 관리자 UPDATE 명령 시 호출 (LoginWindow 가 sys_runtime_update 로 연결)
        self.on_update = on_update
        self._stop = threading.Event()
        self._heartbeat_thread = None
        self._last_command_key = ""
        self.device_id = get_or_create_device_id()

    # ── 수명 주기 ───────────────────────────────────
    def start(self):
        if self._heartbeat_thread is not None and self._heartbeat_thread.is_alive():
            return
        self._stop.clear()
        self._heartbeat_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._heartbeat_thread.start()

    def stop(self):
        """모든 백그라운드 작업 정지."""
        self._stop.set()
        return None

    # ── heartbeat ───────────────────────────────────
    def _progress_payload(self):
        return {
            "runState": "login_required",
            "progressStatus": "로그인 대기 중 (앱 실행됨, 미로그인)",
            "progressPercent": 0,
            "currentIndex": 0,
            "totalCount": 0,
            "currentRecipient": "",
            "sentCount": 0,
        }

    def _heartbeat_loop(self):
        event_type = "launch"
        while not self._stop.is_set():
            result = send_heartbeat(
                event_type,
                member=None,
                token=None,
                progress=self._progress_payload(),
            )
            event_type = "heartbeat"
            self._handle_network_dispatch_command_result(result)
            if self._stop.wait(HEARTBEAT_INTERVAL_S):
                break

    def _ack(self, command_type):
        """명령 수신 확인 heartbeat (서버가 admin_command 를 지우도록)."""
        def worker():
            send_heartbeat(
                "heartbeat",
                member=None,
                token=None,
                progress=self._progress_payload(),
                command_ack=command_type,
            )
        threading.Thread(target=worker, daemon=True).start()

    # ── 원격 명령 ───────────────────────────────────
    def _handle_network_dispatch_command_result(self, result):
        if not isinstance(result, dict):
            return
        command = result.get("command")
        if not isinstance(command, dict):
            return
        command_type = str(command.get("type") or "").upper()
        issued_at = str(command.get("issuedAt") or "")
        command_key = f"{command_type}:{issued_at}"
        if not command_type or command_key == self._last_command_key:
            return
        self._last_command_key = command_key

        if command_type == "RESTART":
            self.log("[로그인 전] 관리자 PC 재시작 명령")
            self._ack(command_type)
            try:
                subprocess.Popen(
                    [
                        "shutdown", "/r", "/t", "60", "/c",
                        "Kakao Sender 관리자 명령으로 60초 후 PC가 재시작됩니다.",
                    ],
                    shell=False,
                )
            except Exception as e:
                self.log(f"PC 재시작 명령 실패: {e}")
        elif command_type == "SHUTDOWN":
            self.log("[로그인 전] 관리자 PC 종료 명령")
            self._ack(command_type)
            try:
                subprocess.Popen(
                    [
                        "shutdown", "/s", "/t", "60", "/c",
                        "Kakao Sender 관리자 명령으로 60초 후 PC가 종료됩니다.",
                    ],
                    shell=False,
                )
            except Exception as e:
                self.log(f"PC 종료 명령 실패: {e}")
        elif command_type == "UPDATE":
            self.log("[로그인 전] OTA 업데이트 명령")
            self._ack(command_type)
            if self.on_update:
                try:
                    self.on_update()
                except Exception as e:
                    self.log(f"업데이트 시작 실패: {e}")
        elif command_type in ("STOP", "START"):
            self.log(f"[로그인 전] {command_type} 명령은 로그인 후에만 실행됩니다")
            self._ack(command_type)
