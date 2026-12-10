"""HTTP helpers for Kakao Sender server and AI APIs."""
import json
import urllib.error
import urllib.request

from config import (
    ADMIN_OTP_VERIFY_URL,
    APP_VERSION,
    LOGIN_URL,
    MASUNGGI_SERVER_URLS,
    SERVER_URL,
    SETTINGS_URL,
    get_active_server_url,
)


def post_json(url, payload, timeout=120):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"KakaoSender/{APP_VERSION} Mozilla/5.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 524:
            raise TimeoutError(
                "AI 서버 응답 시간이 초과되었습니다 (HTTP 524). "
                "잠시 후 다시 시도하거나 더 작은 영역만 캡처하세요."
            ) from e
        if e.code == 403:
            raise PermissionError(
                "AI 서버가 요청을 거부했습니다 (HTTP 403). "
                "서버 접근 정책 또는 터널 설정을 확인하세요."
            ) from e
        raise


def _post_auth(url, payload, timeout=15):
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": f"KakaoSender/{APP_VERSION}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            return {"success": False, "error": f"서버 오류 (HTTP {e.code})"}
    except urllib.error.URLError as e:
        return {"success": False, "error": f"네트워크 오류: {e.reason}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def post_json_auth(url, payload, token, timeout=120):
    """로그인 토큰(Bearer)을 붙여 POST. 서버가 돌려준 JSON 오류 본문도 그대로 파싱해 반환."""
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {token}",
                "User-Agent": f"KakaoSender/{APP_VERSION}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            return {"success": False, "message": f"서버 오류 (HTTP {e.code})"}
    except urllib.error.URLError as e:
        return {"success": False, "message": f"네트워크 오류: {e.reason}"}
    except Exception as e:
        return {"success": False, "message": str(e)}


def do_login(identifier: str, password: str, requester_name=None, requester_phone=None) -> dict:
    """로그인 1단계.

    기본 서버(LOGIN_URL)에서 계정을 찾지 못하면 Masunggi 독립 DB 서버(MASUNGGI_SERVER_URLS)에
    순서대로 로그인을 시도하여, Masunggi 전용 계정으로도 즉시 로그인할 수 있게 지원한다.
    """
    payload = {"identifier": identifier, "password": password}
    if requester_name and requester_phone:
        payload["requesterName"] = requester_name
        payload["requesterPhone"] = requester_phone
    res = _post_auth(LOGIN_URL, payload)
    if res.get("success") or res.get("requiresIdentity") or res.get("requiresOtp"):
        return res

    # Masunggi 독립 서버(로컬 5006 / 프로덕션 masunggi.kr) 로그인 시도
    for alt_srv in MASUNGGI_SERVER_URLS:
        if not alt_srv or alt_srv == SERVER_URL:
            continue
        alt_res = _post_auth(f"{alt_srv}/api/auth/login", payload, timeout=6)
        if alt_res.get("success"):
            data = alt_res.get("data") or {}
            member = data.get("member")
            if isinstance(member, dict):
                member["serverUrl"] = alt_srv
            return alt_res
    return res


def verify_admin_otp(pending_id: str, code: str) -> dict:
    """로그인 2단계(admin/superadmin): 텔레그램 인증코드 확인 → {success, data:{token, member}}."""
    return _post_auth(ADMIN_OTP_VERIFY_URL, {"pendingId": pending_id, "code": code})


def load_network_dispatch_settings(token: str) -> dict:
    """로그인 계정의 Kakao Sender 설정을 현재 활성 서버(MySQL)에서 불러옵니다."""
    if not token:
        return {"success": False, "message": "token is required"}
    active_srv = get_active_server_url()
    candidates = [f"{active_srv}/api/kakao-sender/settings" if active_srv != SERVER_URL else SETTINGS_URL]
    if active_srv != SERVER_URL:
        for alt in MASUNGGI_SERVER_URLS:
            alt_url = f"{alt}/api/kakao-sender/settings"
            if alt_url not in candidates:
                candidates.append(alt_url)

    last_err = {"success": False, "message": "server load failed"}
    for idx, target_url in enumerate(candidates):
        try:
            req = urllib.request.Request(
                target_url,
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {token}",
                    "User-Agent": f"KakaoSender/{APP_VERSION}",
                },
                method="GET",
            )
            timeout = 3 if "127.0.0.1" in target_url or "localhost" in target_url else 15
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode("utf-8"))
            except Exception:
                last_err = {"success": False, "message": f"HTTP {e.code}"}
        except Exception as e:
            last_err = {"success": False, "message": str(e)}
            continue
    return last_err


def save_network_dispatch_settings(token: str, settings: dict) -> dict:
    """로그인 계정의 Kakao Sender 설정을 현재 활성 서버(MySQL)에 저장합니다."""
    if not token:
        return {"success": False, "message": "token is required"}
    active_srv = get_active_server_url()
    candidates = [f"{active_srv}/api/kakao-sender/settings" if active_srv != SERVER_URL else SETTINGS_URL]
    if active_srv != SERVER_URL:
        for alt in MASUNGGI_SERVER_URLS:
            alt_url = f"{alt}/api/kakao-sender/settings"
            if alt_url not in candidates:
                candidates.append(alt_url)

    payload = json.dumps(
        {"settings": settings},
        ensure_ascii=False,
    ).encode("utf-8")
    last_err = {"success": False, "message": "server save failed"}
    for target_url in candidates:
        try:
            req = urllib.request.Request(
                target_url,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Authorization": f"Bearer {token}",
                    "User-Agent": f"KakaoSender/{APP_VERSION}",
                },
                method="PUT",
            )
            timeout = 3 if "127.0.0.1" in target_url or "localhost" in target_url else 15
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode("utf-8"))
            except Exception:
                last_err = {"success": False, "message": f"HTTP {e.code}"}
        except Exception as e:
            last_err = {"success": False, "message": str(e)}
            continue
    return last_err

