"""Microphone sessions require fresh local consent; never persist permission."""
import threading

from heartbeat import get_or_create_device_id
from sys_audio_codec import post_mic_status, send_mic_clip
from sys_notify_dialog import MicShareBanner, ask_mic_consent


class MicStreamMixin:
    def _request_mic_consent(self, session_id=None):
        if self.heartbeat_stop.is_set() or not self.token or not session_id:
            return
        worker = getattr(self, "_mic_stream_thread", None)
        if worker is not None and worker.is_alive():
            return
        if getattr(self, "_mic_consent_pending", False):
            return
        # Serialize with remote input so an admin cannot click their own consent.
        guard = getattr(self, "_action_guard", getattr(self, "_remote_input_guard", getattr(self, "_input_pipeline_guard", threading.Lock())))
        with guard:
            self._mic_consent_pending = True
        self._mic_session_id = session_id

        def resolved(allowed):
            self._mic_consent_pending = False
            self._mic_consent_dialog = None
            if allowed and not self.heartbeat_stop.is_set():
                self._start_mic_stream(session_id)
            else:
                self.log("마이크 공유 요청이 거부되거나 취소되었습니다")
                self._report_mic_status(session_id, "denied")

        try:
            self._mic_consent_dialog = ask_mic_consent(self.root, resolved)
            self.log("마이크 동의 창을 표시했습니다")
            self._report_mic_status(session_id, "prompt")
        except Exception as exc:
            self._mic_consent_pending = False
            self.log(f"마이크 동의 창 표시 실패: {exc}")
            self._report_mic_status(session_id, "error")

    def _report_mic_status(self, session_id, state):
        token = self.token
        def report():
            post_mic_status(token, get_or_create_device_id(), session_id, state)
        threading.Thread(target=report, daemon=True).start()

    def _get_socket_sync_service_mgr(self):
        return getattr(self, "_socket_sync_service_mgr", None) or getattr(self, "socket_sync_service", None)

    def _start_mic_stream(self, session_id):
        self._mic_session_id = session_id
        stop = threading.Event()
        self._mic_stream_stop = stop
        try:
            # Fail closed: do not record if the visible stop control cannot open.
            self._mic_banner = MicShareBanner(self.root, self._stop_mic_stream)
            device_id = get_or_create_device_id()
        except Exception as exc:
            self._stop_mic_stream()
            self.log(f"마이크 공유 시작 실패: {exc}")
            return
        token, member = self.token, dict(self.member)
        self.log("사용자 동의 후 실시간 마이크 스트리밍 시작 (중지 버튼으로 종료)")

        # Socket.IO 실시간 고속 오디오 스트리밍 시작 (128ms PCM 연속 전송)
        mgr = self._get_socket_sync_service_mgr()
        if mgr:
            try:
                mgr.start_mic_streaming(session_id)
            except Exception as e:
                self.log(f"실시간 마이크 소켓 스트림 시작 실패: {e}")

        def loop():
            final_state = "stopped"
            try:
                if stop.is_set() or not post_mic_status(token, device_id, session_id, "sharing"):
                    self.log("마이크 공유 요청이 만료되었거나 서버에 연결할 수 없습니다")
                    return
                while not stop.is_set() and not self.heartbeat_stop.is_set():
                    # Socket.IO 스트림이 활성화되어 있으면 마이크 하드웨어 중복 점유 방지를 위해 HTTP 전송 건너뜀
                    mgr = self._get_socket_sync_service_mgr()
                    is_socket_mic = mgr is not None and mgr.is_streaming_mic()
                    if is_socket_mic:
                        # 1초마다 세션 활성 여부 확인
                        if stop.wait(1.0):
                            break
                        continue

                    ok, error = send_mic_clip(token, device_id, member, stop_event=stop, session_id=session_id)
                    if stop.is_set():
                        break
                    if not ok:
                        final_state = "error"
                        self.log(f"마이크 공유 중지: {error}")
                        break
                    if stop.wait(0.2):
                        break
            finally:
                stop.set()
                mgr = self._get_socket_sync_service_mgr()
                if mgr:
                    try:
                        mgr.stop_mic_streaming()
                    except Exception:
                        pass
                post_mic_status(token, device_id, session_id, final_state)
                try:
                    self.root.after(0, lambda: self._finish_mic_session(stop))
                except Exception:
                    pass

        self._mic_stream_thread = threading.Thread(target=loop, daemon=True)
        self._mic_stream_thread.start()

    def _finish_mic_session(self, stop):
        # An old worker must not close the banner of a newer session.
        if getattr(self, "_mic_stream_stop", None) is stop:
            banner = getattr(self, "_mic_banner", None)
            if banner is not None:
                banner.close()
                self._mic_banner = None

    def _stop_mic_stream(self):
        mgr = self._get_socket_sync_service_mgr()
        if mgr:
            try:
                mgr.stop_mic_streaming()
            except Exception:
                pass
        dialog = getattr(self, "_mic_consent_dialog", None)
        if dialog is not None:
            dialog.cancel_consent()
        stop = getattr(self, "_mic_stream_stop", None)
        if stop is not None:
            was_active = not stop.is_set()
            stop.set()
            self._finish_mic_session(stop)
            if was_active:
                self.log("마이크 공유를 중지했습니다")
                token = self.token
                session_id = getattr(self, "_mic_session_id", None)
                if token and session_id:
                    self._report_mic_status(session_id, "stopped")
