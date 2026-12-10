@echo off
setlocal
chcp 65001 > nul
cd /d "%~dp0"

echo ========================================
echo   Kakao Sender - EXE Build
echo ========================================
echo.

REM Use app-local build virtualenv.
REM Do not rely on PATH python/pyinstaller.
set "VENV_DIR=%~dp0.venv-build"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "VENV_PYI=%VENV_DIR%\Scripts\pyinstaller.exe"

if not exist "%VENV_PY%" (
    echo [ERROR] Virtualenv not found: %VENV_PY%
    echo Create it first:
    echo   cd /d D:\Claude-code\kakao_sender
    echo   python -m venv .venv-build
    echo   .venv-build\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
    pause
    exit /b 1
)

if not exist "%VENV_PYI%" (
    echo [ERROR] PyInstaller not found: %VENV_PYI%
    echo Installing dependencies first...
    "%VENV_PY%" -m pip install -r requirements.txt pyinstaller
    if errorlevel 1 (
        echo Dependency install failed.
        pause
        exit /b 1
    )
)

REM Use Tcl/Tk from the same base Python family as the build venv.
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

if not exist "%PY_DLLS%\tcl86t.dll" (
    echo [ERROR] tcl86t.dll not found: %PY_DLLS%\tcl86t.dll
    pause
    exit /b 1
)
if not exist "%PY_DLLS%\tk86t.dll" (
    echo [ERROR] tk86t.dll not found: %PY_DLLS%\tk86t.dll
    pause
    exit /b 1
)
if not exist "%TCL_LIBRARY%\init.tcl" (
    echo [ERROR] init.tcl not found: %TCL_LIBRARY%\init.tcl
    pause
    exit /b 1
)

echo [1/3] Installing libraries...
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo Dependency install failed.
    pause
    exit /b 1
)

if not exist icon.ico (
    echo [2/3] Creating icon...
    "%VENV_PY%" make_icon.py
    if errorlevel 1 (
        echo Icon creation failed.
        pause
        exit /b 1
    )
) else (
    echo [2/3] Using existing icon.ico
)

if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist KakaoSender.spec del /q KakaoSender.spec

echo.
echo [3/3] Building EXE... This may take 2-5 minutes.
"%VENV_PY%" -m PyInstaller ^
    --clean ^
    --noconfirm ^
    --onefile ^
    --windowed ^
    --name "KakaoSender" ^
    --icon=icon.ico ^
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
    --collect-all pyautogui ^
    --collect-submodules pystray ^
    kakao_sender.py

if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)

echo.
echo ========================================
echo   Build success
echo   Output: dist\KakaoSender.exe
echo ========================================
echo.
pause
explorer dist
exit /b 0
