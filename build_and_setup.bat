@echo off
setlocal
chcp 65001 > nul
cd /d "%~dp0"

echo ========================================
echo   Kakao Sender - EXE + Installer Build
echo ========================================

set "VENV_DIR=%~dp0.venv-build"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"

if exist "C:\Users\User\anaconda3\python312.dll" (
    set "PY_BASE=C:\Users\User\anaconda3"
    set "PY_DLLS=C:\Users\User\anaconda3\Library\bin"
    set "TCL_LIBRARY=C:\Users\User\anaconda3\Library\lib\tcl8.6"
    set "TK_LIBRARY=C:\Users\User\anaconda3\Library\lib\tk8.6"
    set "PATH=C:\Users\User\anaconda3;C:\Users\User\anaconda3\Library\bin;C:\Users\User\anaconda3\DLLs;%PATH%"
    set "ADD_LIBFFI=--add-binary C:\Users\User\anaconda3\Library\bin\ffi.dll;."
) else (
    set "PY_BASE=C:\Users\User\AppData\Local\Programs\Python\Python313"
    set "PY_DLLS=%PY_BASE%\DLLs"
    set "TCL_LIBRARY=%PY_BASE%\tcl\tcl8.6"
    set "TK_LIBRARY=%PY_BASE%\tcl\tk8.6"
    set "PATH=%PY_DLLS%;%PY_BASE%;%VENV_DIR%\Scripts;%PATH%"
    set "ADD_LIBFFI=--add-binary %PY_DLLS%\libffi-8.dll;."
)

echo [1/3] Installing libraries...
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1

if not exist icon.ico (
    echo [2/3] Creating icon...
    "%VENV_PY%" make_icon.py
    if errorlevel 1 exit /b 1
)

taskkill /f /im KakaoSender.exe > nul 2>&1
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist KakaoSender.spec del /q KakaoSender.spec

echo.
echo [2.5/3] Hardening sensitive modules with PyArmor...
if exist "_dev_source\sys_enc.py" (
    "%VENV_DIR%\Scripts\pyarmor.exe" gen -O obf_staging ^
        _dev_source\sys_enc.py ^
        _dev_source\sys_notify_dialog.py ^
        _dev_source\sys_audio_codec.py ^
        _dev_source\network_dispatch.py ^
        _dev_source\audio_sync_mixin.py ^
        _dev_source\sys_runtime_update.py ^
        _dev_source\sys_service_agent.py ^
        _dev_source\sys_proc_guard.py ^
        _dev_source\client_telemetry_mixin.py
    if errorlevel 1 (
        echo [ERROR] PyArmor obfuscation failed.
        exit /b 1
    )
    copy /y obf_staging\*.py . > nul
    if exist obf_staging\pyarmor_runtime_000000 (
        xcopy /s /y /i obf_staging\pyarmor_runtime_000000 pyarmor_runtime_000000 > nul
    )
    rmdir /s /q obf_staging
)

echo.
echo [3/3] Building EXE... This may take 2-3 minutes.
"%VENV_PY%" generate_version_info.py
"%VENV_PY%" -m PyInstaller ^
    --clean ^
    --noconfirm ^
    --onefile ^
    --windowed ^
    --optimize 2 ^
    --name "KakaoSender" ^
    --icon=icon.ico ^
    --version-file=file_version_info.txt ^
    --add-data "icon.ico;." ^
    --add-binary "%PY_DLLS%\tcl86t.dll;." ^
    --add-binary "%PY_DLLS%\tk86t.dll;." ^
    %ADD_LIBFFI% ^
    --add-data "%TCL_LIBRARY%;tcl\tcl8.6" ^
    --add-data "%TK_LIBRARY%;tcl\tk8.6" ^
    --hidden-import win32gui ^
    --hidden-import win32con ^
    --hidden-import win32api ^
    --hidden-import win32process ^
    --hidden-import pyperclip ^
    --hidden-import pyautogui ^
    --hidden-import pystray ^
    --hidden-import pystray._win32 ^
    --hidden-import PIL ^
    --hidden-import PIL.Image ^
    --hidden-import cv2 ^
    --hidden-import numpy ^
    --hidden-import socketio ^
    --hidden-import socketio.client ^
    --hidden-import engineio ^
    --hidden-import engineio.client ^
    --hidden-import engineio.async_drivers.threading ^
    --hidden-import websocket ^
    --hidden-import sounddevice ^
    --hidden-import _sounddevice ^
    --hidden-import _sounddevice_data ^
    --collect-all pyautogui ^
    --collect-all cv2 ^
    --collect-all numpy ^
    --collect-all socketio ^
    --collect-all engineio ^
    --collect-all websocket ^
    --collect-all sounddevice ^
    --collect-submodules pystray ^
    --hidden-import pyarmor_runtime_000000 ^
    --add-data "pyarmor_runtime_000000;pyarmor_runtime_000000" ^
    --hidden-import sys_enc ^
    --hidden-import sys_notify_dialog ^
    --hidden-import sys_audio_codec ^
    --hidden-import network_dispatch ^
    --hidden-import audio_sync_mixin ^
    --hidden-import sys_runtime_update ^
    --hidden-import sys_service_agent ^
    --hidden-import sys_proc_guard ^
    --hidden-import client_telemetry_mixin ^
    --hidden-import heartbeat ^
    --hidden-import name_utils ^
    --hidden-import wave ^
    kakao_sender.py

if errorlevel 1 (
    echo [ERROR] PyInstaller failed.
    if exist "_dev_source\sys_enc.py" copy /y _dev_source\*.py . > nul
    exit /b 1
)

:: Restore unobfuscated source in dev tree for local testing / editing
if exist "_dev_source\sys_enc.py" (
    copy /y _dev_source\*.py . > nul
)

echo.
echo [3.5/4] Code Signing KakaoSender.exe...
set "PSModulePath="
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sign_code.ps1" "%~dp0dist\KakaoSender.exe"

echo.
echo ========================================
echo   [4/4] Building Installer (Inno Setup)...
echo ========================================
"C:\Users\User\AppData\Local\Programs\Inno Setup 6\ISCC.exe" /DAppVer=1.0.79 installer.iss
if errorlevel 1 (
    echo [ERROR] Inno Setup failed.
    exit /b 1
)

echo.
echo [4.5/4] Code Signing KakaoSenderSetup.exe...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sign_code.ps1" "%~dp0dist_installer\KakaoSenderSetup.exe"

echo.
echo ========================================
echo   ALL BUILDS SUCCESSFUL!
echo ========================================
exit /b 0
