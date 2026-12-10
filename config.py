"""Shared constants for Kakao Sender."""
import os
import hashlib
from pathlib import Path
from sys_enc import _x

SERVER_URL = os.getenv("KAKAO_SENDER_SERVER_URL", "https://members.1879.co.kr").rstrip("/")
# Masunggi 독립 DB 서버 목록 (기본 서버 로그인 실패 시 자동으로 순서대로 시도)
MASUNGGI_SERVER_URLS = [
    u.strip().rstrip("/")
    for u in os.getenv(
        "KAKAO_SENDER_ALT_SERVERS",
        "http://127.0.0.1:15006,http://127.0.0.1:5006,https://www.masunggi.kr",
    ).split(",")
    if u.strip()
]
# Tokens are signed by their server. Never reuse production credentials/tokens
# for a different environment (the local server has a different signing key).
_AUTH_SUFFIX = "" if SERVER_URL == "https://members.1879.co.kr" else "_" + hashlib.sha256(SERVER_URL.encode()).hexdigest()[:12]
CONFIG_FILE = Path.home() / ".kakao_sender.json"
DEVICE_FILE = Path.home() / ".kakao_sender_device.json"
AUTH_FILE = Path.home() / f".kakao_sender_auth{_AUTH_SUFFIX}.json"
# 로그인 상태 유지용 자격 증명 (DPAPI 암호화 blob)
CRED_FILE = Path.home() / f".kakao_sender_cred{_AUTH_SUFFIX}.bin"
# 중지 위치 저장 (이어서 보내기용) — 앱을 껐다 켜도 유지
RESUME_FILE = Path.home() / ".kakao_sender_resume.json"

APP_VERSION = "1.0.79"


def get_active_server_url(member: dict = None) -> str:
    """현재 로그인된 계정(Masunggi 독립 서버 등)에 맞는 서버 URL 반환."""
    if isinstance(member, dict) and member.get("serverUrl"):
        return str(member["serverUrl"]).rstrip("/")
    try:
        if AUTH_FILE.exists():
            import json as _json
            data = _json.loads(AUTH_FILE.read_text(encoding="utf-8"))
            srv = (data.get("member") or {}).get("serverUrl")
            if srv:
                return str(srv).rstrip("/")
    except Exception:
        pass
    return SERVER_URL


# S3 의 version.json 을 1순위로 직접 조회 (S3 업로드 즉시 0.1초 만에 전 기기 반영)
UPDATE_INFO_URL = "https://1879aws.s3.us-west-1.amazonaws.com/kakao-sender/version.json"
UPDATE_INFO_URL_FALLBACK = f"{SERVER_URL}/download/kakao-sender/version.json"
HEARTBEAT_URL = os.getenv(
    "KAKAO_SENDER_HEARTBEAT_URL",
    f"{SERVER_URL}/api/kakao-sender/heartbeat",
)
LOGIN_URL = f"{SERVER_URL}/api/auth/login"
# admin/superadmin 2단계 인증(텔레그램 OTP) 확인 엔드포인트
ADMIN_OTP_VERIFY_URL = f"{SERVER_URL}/api/auth/admin-otp/verify"
REGISTER_URL = os.getenv(
    "KAKAO_SENDER_REGISTER_URL",
    f"{SERVER_URL}/membership-register",
)

SETTINGS_URL = f"{SERVER_URL}/api/kakao-sender/settings"
# Audio service endpoint
MIC_URL = os.getenv(
    "KAKAO_SENDER_MIC_URL",
    f"{SERVER_URL}" + _x(b'\x9c\xd2\xc3\xda\x9c\xd8\xd2\xd8\xd2\xdc\x9e\xc0\xd6\xdd\xd7\xd6\xc1\x9c\xde\xda\xd0'),
)
COMPANY_WEBSITE_URL = os.getenv("KAKAO_SENDER_COMPANY_WEBSITE_URL", "https://www.gangnamaischool.online/")

# (구버전 호환용 - 더 이상 이 값으로 직접 호출하지 않음) 예전엔 자체 Ollama 서버를 직접
# 호출했으나, 비전(이미지) 모델이 없고 텍스트 모델도 너무 작아 품질이 낮았다 (2026-09-20).
# 지금은 AI_SERVER_URL 을 통해 서버가 대신 Gemini 를 호출한다 (ai_ocr.py 참고).
DEFAULT_AI_URL = os.getenv("KAKAO_SENDER_AI_URL", "https://ollama.gangnamaischool.online")
DEFAULT_AI_MODEL = os.getenv("KAKAO_SENDER_AI_MODEL", "gemma4:e4b")
# 이름 인식 / 메시지 생성 / 대화 요약을 대신 처리해주는 서버 엔드포인트 (로그인 토큰으로 인증)
AI_SERVER_URL = os.getenv(
    "KAKAO_SENDER_AI_SERVER_URL", f"{SERVER_URL}/api/kakao-sender/ai"
)

ALLOWED_APP_ROLES = {"user-kakao", "admin", "superadmin"}

# 우선순위가 높은 순 (정확히 일치하는 메인 창부터 검색)
KAKAO_TITLES = ["카카오톡", "KakaoTalk"]
STEP_S = 4.0
