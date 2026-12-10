"""기기 ID 관리 및 heartbeat 서버 전송."""
import getpass
import hashlib
import json
import platform
import sys
import urllib.request
import uuid
from pathlib import Path

from config import APP_VERSION, DEVICE_FILE, HEARTBEAT_URL, SERVER_URL, get_active_server_url

try:
    import win32gui
    import win32process
    _HAS_WIN32 = True
except ImportError:
    _HAS_WIN32 = False

# 자기 자신 / 시스템 창 등 제외 (heartbeat 페이로드에서 노이즈 제거)
_WINDOW_EXCLUDE_KEYWORDS = (
    "Kakao Sender",
    "KakaoSender",
    "Program Manager",
    "Default IME",
    "MSCTFIME UI",
    "Windows Input Experience",
    "Windows Shell Experience Host",
    "Search",
)
# 한 번에 보낼 수 있는 최대 창 수 (페이로드 폭주 방지)
_MAX_WINDOWS = 50


_CACHED_WINDOW_TITLES = []
_CACHED_WINDOWS_AT = 0.0
_CACHED_DEVICE_ID = None
_CACHED_STATIC_INFO = None


def _list_visible_window_titles():
    """현재 보이는 top-level 창 제목 목록 반환 (30초 캐시 + 자기 프로세스 제외)."""
    global _CACHED_WINDOW_TITLES, _CACHED_WINDOWS_AT
    if not _HAS_WIN32:
        return []
    import time
    import os
    now = time.time()
    if _CACHED_WINDOW_TITLES and (now - _CACHED_WINDOWS_AT < 30.0):
        return _CACHED_WINDOW_TITLES

    my_pid = os.getpid()
    seen = set()
    titles = []

    def cb(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if pid == my_pid:
                    return True
            except Exception:
                pass
            title = win32gui.GetWindowText(hwnd)
            if not title or title in seen:
                return True
            for kw in _WINDOW_EXCLUDE_KEYWORDS:
                if kw in title:
                    return True
            seen.add(title)
            titles.append(title)
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        return _CACHED_WINDOW_TITLES
    _CACHED_WINDOW_TITLES = titles[:_MAX_WINDOWS]
    _CACHED_WINDOWS_AT = now
    return _CACHED_WINDOW_TITLES


def _get_foreground_window_info():
    """현재 foreground 창의 (title, process_pid) 반환."""
    if not _HAS_WIN32:
        return ("", None)
    try:
        import os
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return ("", None)
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
        except Exception:
            pid = None
        if pid == os.getpid():
            return ("Kakao Sender", pid)
        title = win32gui.GetWindowText(hwnd) or ""
        return (title, pid)
    except Exception:
        return ("", None)


def get_or_create_device_id():
    """기기 고유 ID. 한 번 생성하면 DEVICE_FILE에 영속 저장 및 메모리 캐시."""
    global _CACHED_DEVICE_ID
    if _CACHED_DEVICE_ID:
        return _CACHED_DEVICE_ID
    try:
        if DEVICE_FILE.exists():
            data = json.loads(DEVICE_FILE.read_text(encoding="utf-8"))
            device_id = str(data.get("device_id", "")).strip()
            if device_id:
                _CACHED_DEVICE_ID = device_id
                return device_id
    except Exception:
        pass

    seed = "|".join(
        [
            platform.node(),
            getpass.getuser(),
            str(uuid.getnode()),
            str(Path.home()),
        ]
    )
    device_id = hashlib.sha256(seed.encode("utf-8", errors="ignore")).hexdigest()[:32]
    try:
        DEVICE_FILE.write_text(
            json.dumps({"device_id": device_id}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass
    _CACHED_DEVICE_ID = device_id
    return device_id


def _get_static_machine_info():
    global _CACHED_STATIC_INFO
    if _CACHED_STATIC_INFO is None:
        _CACHED_STATIC_INFO = {
            "deviceId": get_or_create_device_id(),
            "appVersion": APP_VERSION,
            "machineName": platform.node(),
            "windowsUser": getpass.getuser(),
            "osName": platform.system(),
            "osVersion": platform.platform(),
            "architecture": platform.machine(),
            "processor": platform.processor(),
            "pythonVersion": platform.python_version(),
            "executablePath": sys.executable
            if getattr(sys, "frozen", False)
            else str(Path(__file__).resolve()),
        }
    return _CACHED_STATIC_INFO


def collect_machine_info(event_type, member=None, progress=None, command_ack=None):
    """heartbeat payload 구성."""
    member = member or {}
    progress = progress or {}
    fg_title, fg_pid = _get_foreground_window_info()
    info = dict(_get_static_machine_info())
    info.update(
        {
            "eventType": event_type,
            "runState": progress.get("runState"),
            "progressStatus": progress.get("progressStatus"),
            "progressPercent": progress.get("progressPercent"),
            "currentIndex": progress.get("currentIndex"),
            "totalCount": progress.get("totalCount"),
            "currentRecipient": progress.get("currentRecipient"),
            "sentCount": progress.get("sentCount"),
            "openWindows": _list_visible_window_titles(),
            "foregroundWindow": fg_title,
            "foregroundPid": fg_pid,
        }
    )
    if command_ack:
        info["commandAck"] = command_ack
    if member:
        info.update(
            {
                "memberId": member.get("id"),
                "memberNo": member.get("memberNo") or member.get("member_no"),
                "memberName": member.get("name"),
                "memberEmail": member.get("email"),
                "memberPhone": member.get("phone") or member.get("phone_number"),
                "memberRole": member.get("role"),
            }
        )
    return info


def _post_heartbeat_target(url, payload, headers, timeout=6, allow_unauth_retry=False):
    import urllib.error

    try:
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 401 and allow_unauth_retry and "Authorization" in headers:
            no_auth_headers = {k: v for k, v in headers.items() if k != "Authorization"}
            req2 = urllib.request.Request(url, data=payload, headers=no_auth_headers, method="POST")
            with urllib.request.urlopen(req2, timeout=timeout) as res2:
                return json.loads(res2.read().decode("utf-8"))
        raise


def send_heartbeat(event_type="heartbeat", member=None, token=None, progress=None, command_ack=None):
    """서버에 heartbeat 전송. 응답 JSON 또는 실패 시 에러 정보 반환."""
    try:
        payload = json.dumps(
            collect_machine_info(event_type, member, progress, command_ack),
            ensure_ascii=False,
        ).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"KakaoSender/{APP_VERSION}",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        active_srv = get_active_server_url(member)
        is_masunggi = bool(active_srv and active_srv != SERVER_URL) or (
            isinstance(member, dict) and (int(member.get("id") or 0) >= 1000000 or str(member.get("memberNo") or "").startswith("MSG-"))
        )

        results = []
        # 1. Masunggi 독립 서버 계정인 경우 Masunggi DB 에도 heartbeat 기록을 미러링
        if active_srv and active_srv != SERVER_URL:
            try:
                r_alt = _post_heartbeat_target(
                    f"{active_srv}/api/kakao-sender/heartbeat",
                    payload,
                    headers,
                    timeout=3,
                )
                if isinstance(r_alt, dict) and r_alt.get("success"):
                    results.append(r_alt)
            except Exception:
                pass

        # 2. 로컬 Super Admin 서버(http://localhost:13005)가 열려 있으면 즉시 전송
        local_hb_url = "http://localhost:13005/api/kakao-sender/heartbeat"
        if HEARTBEAT_URL != local_hb_url:
            try:
                r_local = _post_heartbeat_target(
                    local_hb_url,
                    payload,
                    headers,
                    timeout=2,
                    allow_unauth_retry=True,
                )
                if isinstance(r_local, dict) and r_local.get("success"):
                    results.append(r_local)
            except Exception:
                pass

        # 3. 중앙 서버(HEARTBEAT_URL) 전송 (Masunggi 토큰으로 401 발생 시 무인증 페이로드로 재전송하여 RDS 기록 보장)
        try:
            r_main = _post_heartbeat_target(
                HEARTBEAT_URL,
                payload,
                headers if not is_masunggi else {k: v for k, v in headers.items() if k != "Authorization"},
                timeout=6,
                allow_unauth_retry=True,
            )
            if isinstance(r_main, dict):
                results.append(r_main)
        except Exception as e:
            if not results:
                raise e

        if not results:
            return {"success": True, "allowed": True}

        # 명령(command)이 있는 응답을 최우선으로 선택
        chosen = results[0]
        for r in results:
            if isinstance(r, dict) and r.get("allowed") is False and not is_masunggi:
                return r
            if isinstance(r, dict) and r.get("command"):
                chosen = r
                break
        return chosen
    except Exception as e:
        return {"success": False, "allowed": False, "reason": "NETWORK_ERROR", "message": str(e)}
