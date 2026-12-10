$ErrorActionPreference = "Stop"
cd "D:\Claude-code\kakao_sender"

$VENV_DIR = "D:\Claude-code\kakao_sender\.venv-build"
$VENV_PY = "$VENV_DIR\Scripts\python.exe"
$VENV_PYI = "$VENV_DIR\Scripts\pyinstaller.exe"
$PY_BASE = "C:\Users\User\AppData\Local\Programs\Python\Python313"
$PY_DLLS = "$PY_BASE\DLLs"
$TCL_LIBRARY = "$PY_BASE\tcl\tcl8.6"
$TK_LIBRARY = "$PY_BASE\tcl\tk8.6"
$env:PATH = "$PY_DLLS;$PY_BASE;$VENV_DIR\Scripts;$env:PATH"

cmd /c "if exist build rmdir /s /q build & if exist dist rmdir /s /q dist & if exist KakaoSender.spec del /q KakaoSender.spec"

Write-Host "[1/2] Building EXE with PyInstaller..."
& $VENV_PYI --clean --noconfirm --onefile --windowed `
    --name "KakaoSender" `
    --icon="icon.ico" `
    --add-data "icon.ico;." `
    --add-binary "$PY_DLLS\tcl86t.dll;." `
    --add-binary "$PY_DLLS\tk86t.dll;." `
    --add-binary "$PY_DLLS\libffi-8.dll;." `
    --add-data "$TCL_LIBRARY;tcl\tcl8.6" `
    --add-data "$TK_LIBRARY;tcl\tk8.6" `
    --hidden-import win32gui `
    --hidden-import win32con `
    --hidden-import win32api `
    --hidden-import win32process `
    --hidden-import pyperclip `
    --hidden-import pyautogui `
    --hidden-import pystray `
    --hidden-import pystray._win32 `
    --hidden-import PIL `
    --hidden-import PIL.Image `
    --collect-all pyautogui `
    --collect-submodules pystray `
    kakao_sender.py

if (-not (Test-Path "dist\KakaoSender.exe")) {
    throw "KakaoSender.exe build failed!"
}
Write-Host "EXE build success: dist\KakaoSender.exe"

Write-Host "[2/2] Building Setup with Inno Setup..."
$ISCC = "C:\Users\User\AppData\Local\Programs\Inno Setup 6\ISCC.exe"
& $ISCC /DAppVer=1.0.62 installer.iss

if (-not (Test-Path "dist_installer\KakaoSenderSetup.exe")) {
    throw "KakaoSenderSetup.exe build failed!"
}
Write-Host "Setup build success: dist_installer\KakaoSenderSetup.exe"
