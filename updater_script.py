"""OTA 업데이트 적용용 .bat 스크립트 생성 + 실행 (로그인 전/후 공용).

update_mixin(로그인 후, 버튼/진행률 UI 있음)과 sys_runtime_update(로그인 전, 무인 자동 적용)
양쪽에서 같은 스크립트를 쓴다. 로직 변경은 여기 한 곳에서만.
"""
import os
import subprocess
from pathlib import Path


def build_updater_bat(latest, new_exe, current_exe, backup_exe):
    """다운로드된 새 exe 를 현재 exe 에 덮어쓰고 재시작하는 .bat 내용."""
    new_exe = Path(new_exe)
    current_exe = Path(current_exe)
    backup_exe = Path(backup_exe)
    return f"""@echo off
chcp 65001 > nul
echo ========================================
echo   KakaoSender v{latest} 업데이트 중...
echo ========================================
echo.

REM PyInstaller onefile parent app에서 상속된 환경변수를 제거합니다.
REM 이 값을 남겨두면 새 EXE가 이미 삭제된 이전 _MEI 폴더를 재사용하려고 하며
REM "Failed to load Python DLL ... _MEI...\\python313.dll" 오류가 날 수 있습니다.
for /f "tokens=1 delims==" %%E in ('set _PYI_ 2^>nul') do set "%%E="
set "_MEIPASS2="
set "PYINSTALLER_RESET_ENVIRONMENT=1"

REM 이전 프로세스 종료 대기 (5초)
timeout /t 5 /nobreak > nul

REM 다운로드 파일 검증
if not exist "{new_exe}" (
    echo [오류] 다운로드된 파일을 찾을 수 없습니다
    pause
    exit /b 1
)

REM 이전 버전 백업
echo [1/3] 현재 버전 백업 중...
copy /Y "{current_exe}" "{backup_exe}" > nul 2>&1

REM 새 파일 복사 (최대 10번 재시도, 각 3초 간격)
echo [2/3] 새 버전 적용 중...
set RETRIES=0
:copyretry
copy /Y "{new_exe}" "{current_exe}" > nul 2>&1
if not errorlevel 1 goto copysuccess
set /a RETRIES+=1
if %RETRIES% geq 10 goto copyfail
echo   재시도 %RETRIES%/10...
timeout /t 3 /nobreak > nul
goto copyretry

:copyfail
echo [오류] 새 버전을 적용하지 못했습니다 (파일이 잠겨있을 수 있음)
echo 백업에서 복원합니다...
if exist "{backup_exe}" copy /Y "{backup_exe}" "{current_exe}" > nul 2>&1
echo.
echo 수동으로 업데이트하시려면:
echo   1. 이 창을 닫고 KakaoSender를 완전히 종료하세요
echo   2. 다음 파일을 직접 복사하세요:
echo      복사 원본: {new_exe}
echo      복사 대상: {current_exe}
pause
exit /b 1

:copysuccess
REM AV(Windows Defender 등)가 새 EXE를 스캔할 시간 확보
echo [3/3] 새 버전 검증 및 시작 중...
timeout /t 5 /nobreak > nul

REM 새 버전 실행 후 프로세스가 살아있는지 확인 (PyInstaller 부트로더가
REM _MEI 폴더에 python DLL을 추출하다가 AV에 의해 격리되면 즉시 크래시함)
REM start "" 자체는 spawn만 하고 errorlevel을 항상 0으로 반환하므로,
REM tasklist로 실제 프로세스 생존 여부를 검사해야 함.
set STARTRETRIES=0
:startretry
set "PYINSTALLER_RESET_ENVIRONMENT=1"
start "" /D "{current_exe.parent}" "{current_exe}"
REM 부트로더가 DLL 추출 + Python 초기화 완료까지 시간 부여
timeout /t 7 /nobreak > nul
tasklist /FI "IMAGENAME eq KakaoSender.exe" 2>nul | find /I "KakaoSender.exe" >nul
if %ERRORLEVEL%==0 goto startsuccess
set /a STARTRETRIES+=1
if %STARTRETRIES% geq 5 goto startfail
echo   첫 실행이 AV 차단으로 실패한 것 같습니다. 추가 대기 후 재시도 %STARTRETRIES%/5...
REM 첫 시도로 AV가 모든 DLL을 스캔/캐싱했으므로 재시도는 통과될 가능성 높음
timeout /t 10 /nobreak > nul
goto startretry

:startfail
echo [경고] 새 버전 자동 시작에 5번 모두 실패했습니다.
echo 바탕화면 또는 시작 메뉴에서 KakaoSender를 직접 실행해 주세요.
echo (안티바이러스가 첫 실행을 차단했을 수 있습니다 - 'Run anyway' 선택)
pause
exit /b 1

:startsuccess
REM 성공 시 백업 삭제
del "{backup_exe}" > nul 2>&1
exit
"""


def write_updater_bat(updater_path, latest, new_exe, current_exe, backup_exe):
    Path(updater_path).write_text(
        build_updater_bat(latest, new_exe, current_exe, backup_exe), encoding="utf-8"
    )


def launch_updater(updater_path):
    """업데이터 .bat 실행 (콘솔 창 표시). 호출 측은 곧바로 앱을 완전 종료해야 한다."""
    env = None
    try:
        env = os.environ.copy()
        # PyInstaller onefile 부모의 _MEI 환경변수를 지우지 않으면 새 exe 가 삭제된 폴더를 재사용하려 함
        for key in list(env.keys()):
            if key.startswith("_PYI_") or key == "_MEIPASS2":
                env.pop(key, None)
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    except Exception:
        env = None
    subprocess.Popen(
        ["cmd", "/c", str(updater_path)],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
        env=env,
    )
