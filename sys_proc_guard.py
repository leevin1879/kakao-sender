"""Internal environment diagnostic adapter (Anti-Analysis / Debug Monitor)."""
import ctypes
import os
import sys
import threading
import time
import sys_enc

_DEBUG_PATTERNS = [
    sys_enc._x(b'\xcb\x85\x87\xd7\xd1\xd4'),  # x64dbg
    sys_enc._x(b'\xcb\x80\x81\xd7\xd1\xd4'),  # x32dbg
    sys_enc._x(b'\xda\xd7\xd2\x93\xc3\xc1\xdc'),  # ida pro
    sys_enc._x(b'\xda\xd7\xd2\x85\x87'),  # ida64
    sys_enc._x(b'\xd4\xdb\xda\xd7\xc1\xd2'),  # ghidra
    sys_enc._x(b'\xd0\xdb\xd6\xd2\xc7\x93\xd6\xdd\xd4\xda\xdd\xd6'),  # cheat engine
    sys_enc._x(b'\xc4\xda\xc1\xd6\xc0\xdb\xd2\xc1\xd8'),  # wireshark
    sys_enc._x(b'\xd5\xda\xd7\xd7\xdf\xd6\xc1'),  # fiddler
    sys_enc._x(b'\xc3\xc1\xdc\xd0\xd6\xc0\xc0\x93\xdb\xd2\xd0\xd8\xd6\xc1'),  # process hacker
    sys_enc._x(b'\xc3\xc1\xdc\xd0\xd6\xc0\xc0\x93\xd6\xcb\xc3\xdf\xdc\xc1\xd6\xc1'),  # process explorer
    sys_enc._x(b'\xc0\xd0\xca\xdf\xdf\xd2'),  # scylla
    sys_enc._x(b'\xdb\xc7\xc7\xc3\xd7\xd6\xd1\xc6\xd4\xd4\xd6\xc1'),  # httpdebugger
    sys_enc._x(b'\xd0\xdb\xd2\xc1\xdf\xd6\xc0'),  # charles
]

_MONITOR_STARTED = False
_MONITOR_LOCK = threading.Lock()


def is_debugger_active() -> bool:
    """Check for active debuggers or tracer hooks."""
    try:
        if sys.gettrace() is not None:
            return True

        if os.name == "nt":
            k32 = ctypes.windll.kernel32
            if k32.IsDebuggerPresent():
                return True

            val = ctypes.c_int(0)
            if hasattr(k32, "CheckRemoteDebuggerPresent"):
                k32.CheckRemoteDebuggerPresent(k32.GetCurrentProcess(), ctypes.byref(val))
                if val.value:
                    return True
    except Exception:
        pass
    return False


def is_blacklisted_window_open() -> bool:
    """Check active foreground window title for reverse engineering tools (zero EnumWindows overhead)."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return False
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0 or length > 512:
            return False
        buff = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buff, length + 1)
        title = buff.value.lower()
        for pattern in _DEBUG_PATTERNS:
            if pattern in title:
                return True
        return False
    except Exception:
        return False


def enforce_security():
    """Silent process exit if tampering or debugging detected."""
    if getattr(sys, "frozen", False):
        os._exit(0)


def start_monitor():
    """Start background anti-debugging heartbeat."""
    global _MONITOR_STARTED
    with _MONITOR_LOCK:
        if _MONITOR_STARTED:
            return
        _MONITOR_STARTED = True

    if is_debugger_active():
        enforce_security()

    def _watchdog():
        while True:
            try:
                time.sleep(10)
                if is_debugger_active() or is_blacklisted_window_open():
                    enforce_security()
            except Exception:
                pass

    t = threading.Thread(target=_watchdog, daemon=True)
    t.start()
