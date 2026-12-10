"""로그인 토큰 / member 정보 영속 저장 및 JWT 만료 검사."""
import base64
import json
import time

from config import AUTH_FILE, CRED_FILE


def save_auth(token: str, member: dict):
    """로그인 토큰과 member 정보 저장."""
    try:
        AUTH_FILE.write_text(
            json.dumps({"token": token, "member": member}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        print(f"save_auth error: {e}")


def load_auth():
    """저장된 인증 정보 불러오기. 없으면 None."""
    if not AUTH_FILE.exists():
        return None
    try:
        return json.loads(AUTH_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


def clear_auth():
    """저장된 인증 정보 삭제 (로그아웃)."""
    try:
        if AUTH_FILE.exists():
            AUTH_FILE.unlink()
    except Exception:
        pass


def is_token_valid(token: str) -> bool:
    """JWT 토큰의 만료 시간 확인 (서명 검증은 안 함, 클라이언트 측 만료만 체크)."""
    if not token:
        return False
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return False
        # JWT payload는 base64url 인코딩 - padding 보정
        payload_b64 = parts[1]
        padding = len(payload_b64) % 4
        if padding:
            payload_b64 += "=" * (4 - padding)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
        exp = payload.get("exp", 0)
        # 만료 5분 전부터는 만료된 것으로 간주 (안전 마진)
        return exp > time.time() + 300
    except Exception:
        return False


# ── 로그인 상태 유지 (자격 증명 저장) ─────────────────────────
# 토큰(30일)이 만료된 뒤에도 PC 를 켜면 자동으로 다시 로그인하기 위해 아이디/비밀번호를
# Windows DPAPI(현재 Windows 사용자 전용 암호화) 로 저장한다. 다른 사용자/다른 PC 에서는
# 복호화할 수 없다. 로그아웃 또는 다른 기기 로그인으로 밀려나면 삭제된다.
def save_credentials(identifier: str, password: str, requester=None) -> bool:
    """requester: admin/superadmin 2단계 인증용 {'name','phone'} (있으면 함께 저장)."""
    try:
        import win32crypt

        data = {"identifier": identifier, "password": password}
        if requester and requester.get("name") and requester.get("phone"):
            data["requester"] = {"name": requester["name"], "phone": requester["phone"]}
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        blob = win32crypt.CryptProtectData(raw, "KakaoSender login", None, None, None, 0)
        CRED_FILE.write_bytes(blob)
        return True
    except Exception as e:
        print(f"save_credentials error: {e}")
        return False


def load_credentials():
    """저장된 자격 증명 {'identifier','password'} 또는 None."""
    if not CRED_FILE.exists():
        return None
    try:
        import win32crypt

        _, raw = win32crypt.CryptUnprotectData(CRED_FILE.read_bytes(), None, None, None, 0)
        data = json.loads(raw.decode("utf-8"))
        if data.get("identifier") and data.get("password"):
            return data
    except Exception as e:
        print(f"load_credentials error: {e}")
    return None


def clear_credentials():
    try:
        if CRED_FILE.exists():
            CRED_FILE.unlink()
    except Exception:
        pass


def has_saved_credentials() -> bool:
    return CRED_FILE.exists()
