"""로그인 전(로그인 화면) 무인 자동 업데이트.

부팅 후 앱이 자동 실행됐지만 아무도 로그인하지 않은 PC 는 예전엔 업데이트 검사를 전혀
하지 않았다(검사가 메인 App 에만 있었음). 여기서는 로그인 화면이 뜬 직후와 관리자
UPDATE 명령 시 version.json 을 확인하고, 새 버전이 있으면 사용자 조작 없이
다운로드 → 업데이터 .bat 실행 → 앱 종료(재시작은 .bat 이 담당) 까지 자동으로 한다.

update_mixin 과 같은 파일 검증(10MB 이상) / 같은 .bat(updater_script) 을 사용한다.
"""
import json
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from pathlib import Path

from config import APP_VERSION, UPDATE_INFO_URL, UPDATE_INFO_URL_FALLBACK
from updater_script import launch_updater, write_updater_bat
from version_check import is_newer_version

_MIN_EXE_BYTES = 10 * 1024 * 1024
_lock = threading.Lock()
_in_progress = False


def fetch_update_info():
    """version.json 읽기. (data, error) — data 의 url 은 절대 URL 로 보정됨."""
    last_error = None
    for url in (UPDATE_INFO_URL, UPDATE_INFO_URL_FALLBACK):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": f"KakaoSender/{APP_VERSION}"})
            with urllib.request.urlopen(req, timeout=10) as res:
                data = json.loads(res.read().decode("utf-8"))
            download_url = str(data.get("url") or data.get("filePath") or "").strip()
            if download_url:
                data["url"] = urllib.parse.urljoin(url, download_url)
            return data, None
        except Exception as e:
            last_error = e
    return None, str(last_error) if last_error else "알 수 없는 오류"


def _download_and_prepare(download_url, latest, on_status):
    """새 exe 다운로드 + 검증 + 업데이터 .bat 작성. 성공 시 .bat 경로 반환."""
    current_exe = Path(sys.executable).resolve()
    temp_dir = Path(tempfile.mkdtemp(prefix="kakao_sender_update_"))
    new_exe = temp_dir / "KakaoSender_new.exe"
    new_exe_partial = temp_dir / "KakaoSender_new.exe.part"
    updater = temp_dir / "update_kakao_sender.bat"
    backup_exe = current_exe.parent / f"{current_exe.stem}.backup{current_exe.suffix}"

    req = urllib.request.Request(download_url, headers={"User-Agent": f"KakaoSender/{APP_VERSION}"})
    last_reported = -1
    with urllib.request.urlopen(req, timeout=30) as res:
        total = int(res.headers.get("Content-Length") or 0)
        downloaded = 0
        with open(new_exe_partial, "wb") as out:
            while True:
                chunk = res.read(64 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if total > 0:
                    percent = int(downloaded * 100 / total)
                    if percent != last_reported and percent % 5 == 0:
                        last_reported = percent
                        on_status(f"v{latest} 자동 업데이트 다운로드 중... {percent}%")

    file_size = new_exe_partial.stat().st_size
    if file_size < _MIN_EXE_BYTES:
        raise Exception(f"다운로드된 파일이 너무 작습니다 ({file_size:,} 바이트)")
    new_exe_partial.rename(new_exe)
    write_updater_bat(updater, latest, new_exe, current_exe, backup_exe)
    return updater


def auto_update_if_available(root, on_status=None, on_done=None, log=None):
    """백그라운드에서 업데이트 검사 → 새 버전이면 자동 다운로드·적용 후 root 종료.

    - .exe(frozen) 가 아니면 검사만 하고 적용하지 않는다 (개발 모드).
    - 최신 버전이 현재보다 높을 때만 적용. 이미 진행 중이면(관리자 UPDATE 명령 중복 등) 무시.
    - on_status(text): UI 스레드에서 호출되는 상태 문구 콜백.
    - on_done(applied: bool, message: str): 검사가 끝났을 때 호출 (적용 시 True, 이후 앱 종료됨).
    """
    global _in_progress
    log = log or (lambda *_: None)
    on_status = on_status or (lambda *_: None)
    on_done = on_done or (lambda *_: None)

    def ui(fn, *args):
        try:
            root.after(0, lambda: fn(*args))
        except Exception:
            pass

    def worker():
        global _in_progress
        with _lock:
            if _in_progress:
                return
            _in_progress = True
        try:
            data, error = fetch_update_info()
            if not data:
                ui(on_done, False, f"업데이트 확인 실패: {error}")
                return
            latest = str(data.get("version", "")).strip()
            download_url = str(data.get("url", "")).strip()
            if not latest or not download_url:
                ui(on_done, False, "업데이트 정보 오류")
                return
            if not is_newer_version(latest, APP_VERSION):
                ui(on_done, False, "최신 버전입니다")
                return
            if not getattr(sys, "frozen", False):
                log(f"[prelogin-update] 개발 모드: v{latest} 자동 적용 생략")
                ui(on_done, False, f"새 버전 v{latest} 있음 (개발 모드라 적용 안 함)")
                return

            log(f"[prelogin-update] 새 버전 v{latest} 자동 업데이트 시작 (현재 v{APP_VERSION})")
            ui(on_status, f"v{latest} 자동 업데이트 준비 중...")
            updater = _download_and_prepare(download_url, latest, lambda t: ui(on_status, t))
            ui(on_status, f"v{latest} 적용 중... 잠시 후 자동 재시작됩니다")
            log(f"[prelogin-update] 업데이터 실행: {updater}")

            def apply():
                on_done(True, f"v{latest} 적용")
                launch_updater(updater)
                try:
                    root.destroy()
                except Exception:
                    pass

            ui(apply)
        except Exception as e:
            log(f"[prelogin-update] 실패: {e}")
            ui(on_done, False, f"자동 업데이트 실패: {e}")
        finally:
            with _lock:
                _in_progress = False

    threading.Thread(target=worker, daemon=True).start()
