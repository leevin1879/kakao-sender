"""Windows 시작 시 자동 실행 토글 (HKCU Run 레지스트리 + 작업 스케줄러 워치독)."""
import subprocess
import sys
import winreg

_RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE_NAME = "KakaoSender"
_TASK_NAME = "KakaoSenderWatchdog"


def _exe_path() -> str:
    """현재 실행 중인 .exe 절대경로 (PyInstaller 번들 기준)."""
    return sys.executable


def is_supported() -> bool:
    """PyInstaller 번들로 실행 중일 때만 자동 실행 등록을 지원."""
    return bool(getattr(sys, "frozen", False))


def is_enabled() -> bool:
    """현재 자동 실행이 등록되어 있는지 확인."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, _VALUE_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def enable() -> None:
    """현재 .exe 경로를 HKCU Run 및 Windows 작업 스케줄러(10분 주기 자동 복구)에 등록.

    --autostart 플래그를 붙여 두어 앱이 'PC 시작/백그라운드 복구로 켜졌음' 을 알 수 있게 한다
    (이때 자동 로그인 후 창을 띄우지 않고 트레이로 감).
    """
    exe = _exe_path()
    quoted = f'"{exe}" --autostart'
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
    ) as key:
        winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_SZ, quoted)

    # 절전 복귀 / 비정상 종료 시에도 10분마다 백그라운드 자동 재실행 보장 (이미 켜져 있으면 0.01초 내 조용히 종료됨)
    try:
        subprocess.Popen(
            [
                "schtasks",
                "/Create",
                "/F",
                "/SC",
                "MINUTE",
                "/MO",
                "10",
                "/TN",
                _TASK_NAME,
                "/TR",
                quoted,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


def disable() -> None:
    """HKCU Run 및 작업 스케줄러에서 등록 해제 (없으면 무시)."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, _VALUE_NAME)
    except FileNotFoundError:
        pass
    except OSError:
        pass
    try:
        subprocess.Popen(
            ["schtasks", "/Delete", "/F", "/TN", _TASK_NAME],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass
