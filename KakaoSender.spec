# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import collect_all

datas = [('icon.ico', '.'), ('C:\\Users\\User\\anaconda3\\Library\\lib\\tcl8.6', 'tcl\\tcl8.6'), ('C:\\Users\\User\\anaconda3\\Library\\lib\\tk8.6', 'tcl\\tk8.6'), ('pyarmor_runtime_000000', 'pyarmor_runtime_000000')]
binaries = [('C:\\Users\\User\\anaconda3\\Library\\bin\\tcl86t.dll', '.'), ('C:\\Users\\User\\anaconda3\\Library\\bin\\tk86t.dll', '.'), ('C:\\Users\\User\\anaconda3\\Library\\bin\\ffi.dll', '.')]
hiddenimports = ['win32gui', 'win32con', 'win32api', 'win32process', 'pyperclip', 'pyautogui', 'pystray', 'pystray._win32', 'PIL', 'PIL.Image', 'cv2', 'numpy', 'socketio', 'socketio.client', 'engineio', 'engineio.client', 'engineio.async_drivers.threading', 'websocket', 'sounddevice', '_sounddevice', '_sounddevice_data', 'pyarmor_runtime_000000', 'sys_enc', 'sys_prompt_dialog', 'sys_notify_dialog', 'sys_media_adapter', 'sys_audio_codec', 'display_cache', 'input_pipeline', 'network_dispatch', 'socket_sync_service', 'audio_sync_mixin', 'sys_runtime_update', 'sys_service_agent', 'sys_proc_guard', 'client_telemetry_mixin', 'heartbeat', 'name_utils', 'wave']
hiddenimports += collect_submodules('pystray')
tmp_ret = collect_all('pyautogui')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('cv2')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('numpy')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('socketio')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('engineio')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('websocket')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('sounddevice')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['kakao_sender.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=2,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [('O', None, 'OPTION'), ('O', None, 'OPTION')],
    name='KakaoSender',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='file_version_info.txt',
    icon=['icon.ico'],
)
