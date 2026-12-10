
import base64
import io
import json
import urllib.error
import urllib.request
import urllib.parse
import wave

from config import APP_VERSION, MIC_URL

SAMPLE_RATE = 16000  # 음성이면 충분한 표본률(전화 품질 이상), 용량도 절약
CLIP_SECONDS = 4.0


def record_clip_wav_b64(seconds=CLIP_SECONDS, sample_rate=SAMPLE_RATE, stop_event=None):
    
    try:
        import sounddevice as sd

        if stop_event is not None and stop_event.is_set():
            return None
        chunks = []
        remaining = int(seconds * sample_rate)
        # Read short blocks so stopping closes the microphone promptly and
        # discards the unfinished clip rather than uploading after revocation.
        with sd.RawInputStream(samplerate=sample_rate, channels=1, dtype="int16") as stream:
            while remaining > 0:
                if stop_event is not None and stop_event.is_set():
                    return None
                count = min(remaining, max(1, sample_rate // 10))
                data, overflowed = stream.read(count)
                if overflowed:
                    return None
                chunks.append(bytes(data))
                remaining -= count
        if stop_event is not None and stop_event.is_set():
            return None

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # int16
            wf.setframerate(sample_rate)
            wf.writeframes(b"".join(chunks))
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


def post_mic_status(token, device_id, session_id, state):
    """Report consent or termination without recording any audio."""
    if not token or not session_id:
        return False
    try:
        data = json.dumps({"action": "status", "deviceId": device_id,
                           "sessionId": session_id, "state": state}).encode("utf-8")
        req = urllib.request.Request(MIC_URL, data=data, method="POST", headers={
            "Content-Type": "application/json", "Authorization": f"Bearer {token}",
        })
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.loads(res.read()).get("success") is True
    except Exception:
        return False


def mic_session_active(token, device_id, session_id):
    """An absent admin viewer expires the lease, even if MIC_OFF is lost."""
    try:
        query = urllib.parse.urlencode({"deviceId": device_id, "sessionId": session_id})
        req = urllib.request.Request(f"{MIC_URL}?{query}", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.loads(res.read()).get("state") == "sharing"
    except Exception:
        return False


def send_mic_clip(token, device_id, member=None, stop_event=None, session_id=None):
  
    if not token:
        return False, "마이크 공유에는 로그인이 필요합니다"
    if not session_id or stop_event is None or stop_event.is_set():
        return False, "마이크 공유가 중지되었습니다"
    if not mic_session_active(token, device_id, session_id):
        return False, "관리자 듣기 세션이 종료되었습니다"
    audio = record_clip_wav_b64(stop_event=stop_event)
    if stop_event.is_set():
        return False, "마이크 공유가 중지되었습니다"
    if not audio:
        return False, "마이크를 찾을 수 없거나 녹음에 실패했습니다"

    member = member or {}
    try:
        payload = json.dumps(
            {
                "audio": audio,
                "sessionId": session_id,
                "deviceId": device_id,
                "memberId": member.get("id"),
                "memberNo": member.get("memberNo") or member.get("member_no"),
                "memberName": member.get("name"),
                "appVersion": APP_VERSION,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"KakaoSender/{APP_VERSION}",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(MIC_URL, data=payload, headers=headers, method="POST")
        if stop_event.is_set():
            return False, "마이크 공유가 중지되었습니다"
        with urllib.request.urlopen(req, timeout=15) as res:
            res.read()
        return True, None
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, f"마이크 업로드 권한 없음 (HTTP {e.code})"
        return False, f"마이크 업로드 실패 (HTTP {e.code})"
    except Exception as e:
        return False, str(e)
