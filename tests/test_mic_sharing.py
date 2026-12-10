"""No real microphone, credentials or external servers are used in these tests."""
import base64
import io
import json
import threading
import unittest
import wave
from unittest.mock import Mock, patch

import sys_audio_codec
import audio_sync_mixin
from client_telemetry_mixin import HeartbeatStatusMixin
from audio_sync_mixin import MicStreamMixin


class Harness(MicStreamMixin, HeartbeatStatusMixin):
    def __init__(self):
        self.root = Mock()
        self.root.after.side_effect = lambda delay, callback: callback()
        self.token = "test-token"
        self.member = {}
        self.heartbeat_stop = threading.Event()
        self._action_guard = threading.Lock()
        self.last_remote_command_key = ""
        self.log = Mock()
        self._send_progress_heartbeat = Mock()
        self._report_mic_status = Mock()

    def command(self, kind, issued="1"):
        self._handle_remote_command_result({"command": {"type": kind, "issuedAt": issued, "sessionId": "test-session"}})


class ConsentFlowTests(unittest.TestCase):
    def setUp(self):
        self.app = Harness()
        self.dialog = Mock()
        self.callback = None

        def prompt(root, callback):
            self.callback = callback
            self.dialog.cancel_consent.side_effect = lambda: callback(False)
            return self.dialog

        self.prompt = patch.object(audio_sync_mixin, "ask_mic_consent", side_effect=prompt).start()
        self.start = patch.object(self.app, "_start_mic_stream").start()
        patch.object(self.app, "_report_mic_status").start()
        self.addCleanup(patch.stopall)

    def test_no_capture_before_explicit_consent_and_duplicate_suppression(self):
        self.app.command("MIC_ON")
        self.app.command("MIC_ON")
        self.app.command("MIC_ON", "2")
        self.prompt.assert_called_once()
        self.start.assert_not_called()
        self.callback(True)
        self.start.assert_called_once()

    def test_denial_and_new_request_require_new_consent(self):
        self.app.command("MIC_ON")
        self.callback(False)
        self.start.assert_not_called()
        self.app.command("MIC_ON", "2")
        self.assertEqual(self.prompt.call_count, 2)
        self.start.assert_not_called()

    def test_admin_stop_cancels_pending_request(self):
        self.app.command("MIC_ON")
        self.app.command("MIC_OFF", "2")
        self.dialog.cancel_consent.assert_called_once()
        self.assertFalse(self.app._mic_consent_pending)
        self.start.assert_not_called()

    def test_logout_while_prompt_pending_does_not_start(self):
        self.app.command("MIC_ON")
        self.app.heartbeat_stop.set()
        self.callback(True)
        self.start.assert_not_called()

    def test_no_request_when_logged_out(self):
        self.app.token = None
        self.app.command("MIC_ON")
        self.prompt.assert_not_called()


class StreamTests(unittest.TestCase):
    def setUp(self):
        patch.object(audio_sync_mixin, "post_mic_status", return_value=True).start()
        self.addCleanup(patch.stopall)

    def test_banner_failure_prevents_capture(self):
        app = Harness()
        with patch.object(audio_sync_mixin, "MicShareBanner", side_effect=RuntimeError("UI failed")), \
                patch.object(audio_sync_mixin, "send_mic_clip") as send:
            app._start_mic_stream("test-session")
            send.assert_not_called()
            self.assertTrue(app._mic_stream_stop.is_set())

    def test_stop_cancels_worker_and_closes_banner(self):
        app = Harness()
        entered = threading.Event()

        def send(*args, stop_event, session_id):
            entered.set()
            stop_event.wait(2)
            return False, "cancelled"

        with patch.object(audio_sync_mixin, "MicShareBanner") as banner, \
                patch.object(audio_sync_mixin, "get_or_create_device_id", return_value="test-device"), \
                patch.object(audio_sync_mixin, "send_mic_clip", side_effect=send):
            app._start_mic_stream("test-session")
            self.assertTrue(entered.wait(1))
            app._stop_mic_stream()
            app._mic_stream_thread.join(2)
            self.assertFalse(app._mic_stream_thread.is_alive())
            banner.return_value.close.assert_called_once()

    def test_upload_error_stops_session(self):
        app = Harness()
        with patch.object(audio_sync_mixin, "MicShareBanner") as banner, \
                patch.object(audio_sync_mixin, "get_or_create_device_id", return_value="test-device"), \
                patch.object(audio_sync_mixin, "send_mic_clip", return_value=(False, "HTTP 403")) as send:
            app._start_mic_stream("test-session")
            app._mic_stream_thread.join(2)
            self.assertTrue(app._mic_stream_stop.is_set())
            send.assert_called_once()
            banner.return_value.close.assert_called_once()


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.active = patch.object(sys_audio_codec, "mic_session_active", return_value=True).start()
        self.addCleanup(patch.stopall)

    def test_expired_viewer_never_records(self):
        self.active.return_value = False
        with patch.object(sys_audio_codec, "record_clip_wav_b64") as record:
            self.assertFalse(sys_audio_codec.send_mic_clip("token", "device", stop_event=threading.Event(), session_id="test-session")[0])
            record.assert_not_called()

    def test_authenticated_upload_contract(self):
        stop = threading.Event()
        with patch.object(sys_audio_codec, "record_clip_wav_b64", return_value="test-wav-base64"), \
                patch.object(sys_audio_codec.urllib.request, "urlopen") as upload:
            ok, error = sys_audio_codec.send_mic_clip("test-token", "test-device", stop_event=stop, session_id="test-session")
            self.assertTrue(ok, error)
            request = upload.call_args.args[0]
            self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
            payload = json.loads(request.data)
            self.assertEqual(payload["deviceId"], "test-device")
            self.assertEqual(payload["audio"], "test-wav-base64")
            self.assertEqual(payload["sessionId"], "test-session")
            self.assertEqual(request.get_method(), "POST")

    def test_cancelled_or_unauthenticated_session_never_records(self):
        stopped = threading.Event()
        stopped.set()
        with patch.object(sys_audio_codec, "record_clip_wav_b64") as record:
            self.assertFalse(sys_audio_codec.send_mic_clip("token", "device", stop_event=stopped)[0])
            self.assertFalse(sys_audio_codec.send_mic_clip(None, "device", stop_event=threading.Event())[0])
            self.assertFalse(sys_audio_codec.send_mic_clip("token", "device")[0])
            record.assert_not_called()

    def test_cancellation_after_recording_discards_clip(self):
        stop = threading.Event()

        def record(**kwargs):
            stop.set()
            return "fake-audio"

        with patch.object(sys_audio_codec, "record_clip_wav_b64", side_effect=record), \
                patch.object(sys_audio_codec.urllib.request, "urlopen") as upload:
            self.assertFalse(sys_audio_codec.send_mic_clip("token", "device", stop_event=stop, session_id="test-session")[0])
            upload.assert_not_called()

    def test_pcm_encoding_and_mid_clip_cancellation(self):
        stop = threading.Event()
        with patch("sounddevice.RawInputStream") as factory:
            stream = factory.return_value.__enter__.return_value
            stream.read.side_effect = lambda count: (b"\x00\x00" * count, False)
            clip = sys_audio_codec.record_clip_wav_b64(seconds=0.2, stop_event=stop)
            with wave.open(io.BytesIO(base64.b64decode(clip))) as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()),
                                 (1, 2, 16000, 3200))

            def read(count):
                stop.set()
                return b"\x00\x00" * count, False

            stream.read.side_effect = read
            self.assertIsNone(sys_audio_codec.record_clip_wav_b64(stop_event=stop))
            self.assertEqual(factory.return_value.__exit__.call_count, 2)


if __name__ == "__main__":
    unittest.main()
