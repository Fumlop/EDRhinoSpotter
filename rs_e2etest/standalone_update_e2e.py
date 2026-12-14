"""E2E harness for the standalone in-app update. Checks: standalone_update.md.

Run from the repo folder after `python installer/build.py`, screen clear, online:
    python rs_e2etest/standalone_update_e2e.py
Writes rs_e2etest/out/<timestamp>/report.txt. Exit code 1 on a failure.
"""

import ctypes
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import winreg
from ctypes import wintypes

ctypes.windll.shcore.SetProcessDpiAwareness(2)      # physical pixels for GetWindowRect and ImageGrab

from PIL import ImageGrab                                    # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from rs_core import palette, update                          # noqa: E402

SETUP = os.path.join(ROOT, "installer", "dist", f"RhinoSpotter-{update.VERSION}-Setup.exe")
OUT = os.path.join(HERE, "out", time.strftime("%Y%m%d-%H%M%S"))
APP = os.path.join(OUT, "app")
EXE = os.path.join(APP, "RhinoSpotter.exe")
MARKER = os.path.join(APP, "_internal", "e2e_marker")
DATA = os.path.join(OUT, "localappdata")
STORE = os.path.join(DATA, "RhinoSpotter")
JOURNALS = os.path.join(OUT, "journals")
LOG = os.path.join(STORE, "log", "rhinospotter.log")
LIVE = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter")
UNINSTALL_KEY = (r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
                 r"\{5B7C1E2A-9D4F-4E6B-8A3C-2F1D7E9B4C60}_is1")
STARTED = "standalone: started"
COLOUR_PIXELS = 10          # pixels of the text colour that make a button "Update" / "Retry update"

u = ctypes.windll.user32
u.WindowFromPoint.argtypes = [wintypes.POINT]
u.WindowFromPoint.restype = wintypes.HWND
ENUM = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
results = []
serve = {"exe": False}      # False: the download URL answers an HTML page


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def wait(predicate, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.5)
    return predicate()


def log_text():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def uninstall_key_exists():
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY))
        return True
    except FileNotFoundError:
        return False


def rhino_pids():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq RhinoSpotter.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, encoding="oem", errors="replace").stdout
    return {int(row.split('","')[1]) for row in out.splitlines() if row.startswith('"RhinoSpotter.exe"')}


def buttons_of(pid):
    """(hwnd, (left, top, right, bottom)) of every visible Tk Button of `pid`."""
    tops, found = [], []

    def top(hwnd, _):
        owner = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(hwnd):
            tops.append(hwnd)
        return True

    def child(hwnd, _):
        name = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(hwnd, name, 64)
        if name.value == "Button" and u.IsWindowVisible(hwnd):
            rect = wintypes.RECT()
            u.GetWindowRect(hwnd, ctypes.byref(rect))
            if rect.right > rect.left and rect.bottom > rect.top:
                found.append((hwnd, (rect.left, rect.top, rect.right, rect.bottom)))
        return True
    u.EnumWindows(ENUM(top), 0)
    for hwnd in tops:
        u.EnumChildWindows(hwnd, ENUM(child), 0)
    return found


def colour_count(box, colour):
    """Pixels in screen `box` within 40 per channel of `colour` ("#rrggbb")."""
    target = tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))
    image = ImageGrab.grab(bbox=box, all_screens=True).convert("RGB")
    return sum(1 for pixel in image.getdata()
               if all(abs(a - b) <= 40 for a, b in zip(pixel, target)))


def button_in(pid, colour, seconds):
    """The (hwnd, box) of `pid` drawn in `colour`, waited for up to `seconds`; or None."""
    hit = []

    def look():
        for hwnd, box in buttons_of(pid):
            if colour_count(box, colour) >= COLOUR_PIXELS:
                hit.append((hwnd, box))
                return True
        return False
    return hit[0] if wait(look, seconds) else None


def crop(box, name):
    ImageGrab.grab(bbox=box, all_screens=True).save(os.path.join(OUT, name))


def click(hwnd, box):
    """A real left click in the middle of `box`, if `hwnd` is what is on screen there."""
    x, y = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    at = u.WindowFromPoint(wintypes.POINT(x, y))
    if at != hwnd:
        return f"another window at {x},{y}"
    cursor = wintypes.POINT()
    u.GetCursorPos(ctypes.byref(cursor))
    u.SetCursorPos(x, y)
    time.sleep(0.1)
    u.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    u.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.1)
    u.SetCursorPos(cursor.x, cursor.y)
    return ""


class Release(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if serve["exe"]:
            with open(SETUP, "rb") as handle:
                body, kind = handle.read(), "application/octet-stream"
        else:
            body, kind = b"<html><body>captive portal</body></html>", "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


tag = update.fetch_latest()
TEMP_SETUP = os.path.join(tempfile.gettempdir(),
                          update.SETUP_ASSET.format(version=(tag or "").lstrip("v")))
live_before = (os.path.exists(os.path.join(LIVE, "standalone.json")),
               os.path.exists(os.path.join(LIVE, "db", "instance.lock")))
os.makedirs(JOURNALS)
os.makedirs(STORE)
with open(os.path.join(STORE, "standalone.json"), "w", encoding="utf-8") as handle:
    json.dump({"journaldir": JOURNALS,
               # not the Ctrl+Alt defaults a running EDMC plugin holds
               "rhinospotter_hotkey_center": "Ctrl+Alt+Shift+F9",
               "rhinospotter_hotkey_border": "Ctrl+Alt+Shift+F10",
               "rhinospotter_hotkey_zoom": "Ctrl+Alt+Shift+F11",
               "rhinospotter_hotkey_data": "Ctrl+Alt+Shift+F12"}, handle)
with open(os.path.join(JOURNALS, "Journal.2026-12-14T200000.01.log"), "w", encoding="utf-8") as handle:
    handle.write(json.dumps({"timestamp": "2026-12-14T20:00:00Z", "event": "Fileheader",
                             "part": 1, "gameversion": "4.2", "build": "e2e"}) + "\n")

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Release)
threading.Thread(target=server.serve_forever, daemon=True).start()
env = dict(os.environ, LOCALAPPDATA=DATA, RHINOSPOTTER_VERSION="8.0.0",
           RHINOSPOTTER_SETUP_URL=f"http://127.0.0.1:{server.server_port}/setup.exe")

app, restarted = None, set()
try:
    check("0 Setup.exe built", os.path.isfile(SETUP), SETUP)
    check("0 GitHub releases/latest answers a tag", tag, str(tag))
    check("0 no RhinoSpotter.exe running before", not rhino_pids(), str(rhino_pids()))
    done = subprocess.run([SETUP, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOICONS",
                           f"/DIR={APP}", f"/LOG={os.path.join(OUT, 'install.log')}"], timeout=300)
    check("1 Setup exits 0, exe installed", done.returncode == 0 and os.path.isfile(EXE),
          str(done.returncode))
    open(MARKER, "w").close()

    app = subprocess.Popen([EXE], env=env)
    check("2 started", wait(lambda: STARTED in log_text(), 30))
    found = button_in(app.pid, palette.WARN, 40)
    check("2 Bookmark turned into Update (WARN text)", found, str(buttons_of(app.pid)))
    if not found:
        raise SystemExit
    hwnd, box = found
    crop(box, "update.png")

    # 3. download answers HTML: Retry update, app stays
    blocked = click(hwnd, box)
    check("3 click on Update", not blocked, blocked)
    retry = button_in(app.pid, palette.ALERT, 30)
    check("3 HTML download: button turns Retry update (ALERT text)", retry)
    if retry:
        crop(retry[1], "retry.png")
    check("3 log: not an exe", "is not an exe" in log_text())
    check("3 app still running", app.poll() is None, str(app.poll()))

    # 4-7. download answers the Setup.exe
    serve["exe"] = True
    blocked = click(*(retry or found))
    check("4 click on Retry update", not blocked, blocked)
    check("4 old process exits by itself, code 0", wait(lambda: app.poll() is not None, 60)
          and app.poll() == 0, str(app.poll()))
    check("5 log: Setup started", f"update: Setup for {tag} started" in log_text())
    check("5 Setup copy in %TEMP%", os.path.isfile(TEMP_SETUP))
    check("6 Setup replaced _internal (marker gone)", wait(lambda: not os.path.exists(MARKER), 90))
    check("7 restarted: second 'standalone: started'",
          wait(lambda: log_text().count(STARTED) >= 2, 90), str(log_text().count(STARTED)))
    restarted = rhino_pids() - {app.pid}
    check("7 a new RhinoSpotter.exe process", len(restarted) == 1, str(restarted))
    again = button_in(next(iter(restarted)), palette.WARN, 40) if len(restarted) == 1 else None
    check("8 restarted exe shows Update again", again)
    if again:
        crop(again[1], "update_again.png")
    check("9 no Traceback in the log", "Traceback" not in log_text())
except SystemExit:
    pass
finally:
    for pid in restarted | ({app.pid} if app is not None and app.poll() is None else set()):
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    wait(lambda: not rhino_pids(), 15)
    server.shutdown()
    with open(os.path.join(OUT, "rhinospotter.log"), "w", encoding="utf-8") as handle:
        handle.write(log_text())

uninstaller = os.path.join(APP, "unins000.exe")
if os.path.isfile(uninstaller):
    done = subprocess.run([uninstaller, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=120)
    check("10 uninstall exits 0", done.returncode == 0, str(done.returncode))
check("10 exe removed", wait(lambda: not os.path.isfile(EXE), 20))
check("10 uninstall key removed", wait(lambda: not uninstall_key_exists(), 20))
if os.path.isfile(TEMP_SETUP):
    os.remove(TEMP_SETUP)
check("10 %TEMP% Setup copy removed", not os.path.isfile(TEMP_SETUP))
live_after = (os.path.exists(os.path.join(LIVE, "standalone.json")),
              os.path.exists(os.path.join(LIVE, "db", "instance.lock")))
check("10 no standalone.json or instance.lock made in the live folder",
      live_after == live_before, f"{live_before} -> {live_after}")

failed = [r for r in results if not r[1]]
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as report:
    report.write(f"standalone update E2E  {time.strftime('%Y-%m-%d %H:%M:%S')}  "
                 f"{os.path.basename(SETUP)}  latest {tag}\n")
    report.write(f"{len(results) - len(failed)}/{len(results)} passed\n\n")
    for name, ok, detail in results:
        report.write(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else "") + "\n")
print(f"{len(results) - len(failed)}/{len(results)} passed  ->  {OUT}")
sys.exit(1 if failed else 0)
