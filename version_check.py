"""버전 비교 및 사용 권한 검사."""
from config import ALLOWED_APP_ROLES


def parse_version(version):
    """'1.0.21' → (1, 0, 21) 튜플로 변환. 빈 부분은 0."""
    parts = []
    for part in str(version).strip().split("."):
        try:
            parts.append(int(part))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def is_newer_version(latest, current):
    """latest > current 인지 비교."""
    return parse_version(latest) > parse_version(current)


def can_use_kakao_sender(member):
    """member의 role이 허용된 역할인지 확인."""
    role = str((member or {}).get("role") or "").strip()
    return role in ALLOWED_APP_ROLES
