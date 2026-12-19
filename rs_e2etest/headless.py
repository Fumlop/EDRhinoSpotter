"""Run E2E harnesses without a window on the user's screen: each on its own hidden Windows desktop
(CreateDesktopW), one after the other.

From the plugin folder:  py -3.13 rs_e2etest/headless.py totals systems
`pytest` runs the unit suite. Output of each: rs_e2etest/out/headless/<name>.log. Exit code 1 on a failure.
Refused: harnesses that send input, grab the screen or use the clipboard (shared with the user's desktop).
"""

import ctypes
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
LOGS = os.path.join(HERE, "out", "headless")
TIMEOUT_S = 300
NEEDS_SCREEN = re.compile(r"SendInput|mouse_event|keybd_event|ImageGrab|SetCursorPos|clipboard_(get|append|clear)"
                          r"|SetForegroundWindow")
GENERIC_ALL = 0x10000000
CREATE_NO_WINDOW = 0x08000000


class STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateDesktopW.restype = wintypes.HANDLE
user32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                  wintypes.DWORD, ctypes.c_void_p]
user32.CloseDesktop.argtypes = [wintypes.HANDLE]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def run(command, desktop, log):
    """`command` (list) on the desktop of that name, output to `log`. Exit code; None after TIMEOUT_S."""
    start = STARTUPINFO(lpDesktop=f"WinSta0\\{desktop}")
    start.cb = ctypes.sizeof(start)
    made = PROCESS_INFORMATION()
    line = ctypes.create_unicode_buffer(f'cmd /d /s /c "{subprocess.list2cmdline(command)} > "{log}" 2>&1"')
    if not kernel32.CreateProcessW(None, line, None, None, False, CREATE_NO_WINDOW, None, PLUGIN,
                                   ctypes.byref(start), ctypes.byref(made)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if kernel32.WaitForSingleObject(made.hProcess, TIMEOUT_S * 1000):
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(made.dwProcessId)], capture_output=True)
            return None
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(made.hProcess, ctypes.byref(code))
        return code.value
    finally:
        kernel32.CloseHandle(made.hThread)
        kernel32.CloseHandle(made.hProcess)


def main(names):
    os.makedirs(LOGS, exist_ok=True)
    os.environ["RS_HEADLESS"] = "1"             # e2eout: no popup
    name = f"rs_e2e_{os.getpid()}"
    desktop = user32.CreateDesktopW(name, None, None, 0, GENERIC_ALL, None)
    if not desktop:
        raise ctypes.WinError(ctypes.get_last_error())
    failed = 0
    try:
        for harness in names:
            command = [sys.executable, "-m", "pytest", "-q"]
            if harness != "pytest":
                path = os.path.join(HERE, f"{harness}_e2e.py")
                with open(path, encoding="utf-8") as source:
                    if NEEDS_SCREEN.search(source.read()):
                        print(f"{harness}: NOT RUN, needs the screen, input or clipboard", flush=True)
                        failed += 1
                        continue
                command = [sys.executable, path]
            log, began = os.path.join(LOGS, f"{harness}.log"), time.monotonic()
            code = run(command, name, log)
            failed += code != 0
            print(f"{harness}: {'timeout' if code is None else f'exit {code}'}, "
                  f"{time.monotonic() - began:.0f} s", flush=True)
    finally:
        user32.CloseDesktop(desktop)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
