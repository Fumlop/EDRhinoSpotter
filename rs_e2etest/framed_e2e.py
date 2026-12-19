"""E2E harness: minimap, guide arrow and rig radar as normal windows (#69). Checks and blind spots: framed.md.

Run from the plugin folder:  py -3.13 rs_e2etest/headless.py framed
Writes rs_e2etest/out/<harness>/report.txt and the captured pictures. Exit code 1 on a failure.
"""

import ctypes
import math
import os
import sys
import time
import traceback
import types
from ctypes import wintypes

import e2eout

sys.stdout.reconfigure(encoding="utf-8")
PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = e2eout.fresh(__file__)
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)


class Config(dict):
    """EDMC's config in memory."""

    def get_str(self, key, default=""):
        return self.get(key, default)

    get_bool = get_int = get_list = get_str

    def set(self, key, value):
        if key.endswith("_window_xy"):
            moves.append((key, value))
        self[key] = value


moves = []            # window positions written, in order
CONFIG = Config()
sys.modules["config"] = types.SimpleNamespace(config=CONFIG)

import tkinter as tk                                                  # noqa: E402

notebook = types.ModuleType("myNotebook")
for name in ("Frame", "Label", "Button", "Checkbutton", "OptionMenu"):
    setattr(notebook, name, getattr(tk, name))
sys.modules["myNotebook"] = notebook

from PIL import Image                                                 # noqa: E402

from rs_core import coverage, database, spotmark, update              # noqa: E402
from rs_ui import framed, minimap, overlay, rigradar                  # noqa: E402

assert database.PATH.startswith(OUT), database.PATH
SYSTEM, BODY, RADIUS = "E2E Framed", "E2E Framed 1 a", 1_500_000.0    # m
LAT, LON = 10.0, 20.0
CAPTION, POPUP = 0x00C00000, 0x80000000
OVERLAY_STYLES = {"TOPMOST": 0x8, "TRANSPARENT": 0x20, "LAYERED": 0x80000, "NOACTIVATE": 0x8000000}
TOOLWINDOW = 0x80
u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
for function in (u.GetWindow, u.GetActiveWindow, u.GetDC, g.CreateCompatibleDC, g.CreateCompatibleBitmap, g.SelectObject):
    function.restype = ctypes.c_void_p
u.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
u.PrintWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
u.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
g.CreateCompatibleDC.argtypes = g.DeleteDC.argtypes = g.DeleteObject.argtypes = [ctypes.c_void_p]
g.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
g.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
g.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p,
                        ctypes.c_void_p, ctypes.c_uint]
results, errors, stopped = [], [], []
GAME = {"front": True, "rect": (0, 0, 1920, 1080)}
overlay.game_focused = lambda: GAME["front"]
overlay._game_rect = lambda: GAME["rect"]
overlay.POLL_MS = rigradar.POLL_MS = 50
STATUS = {}
spotmark.read_status = lambda: dict(STATUS)


def check(name, ok, detail=""):
    results.append(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail != "" else ""))
    print(results[-1], flush=True)


def drive(north, east=0.0, flags=coverage.IN_SRV):
    """The SRV at metres north / east of LAT, LON; one minimap reading."""
    STATUS.update(Flags=flags, Flags2=0, BodyName=BODY, PlanetRadius=RADIUS, Altitude=0, Heading=45,
                  Latitude=LAT + math.degrees(north / RADIUS),
                  Longitude=LON + math.degrees(east / (RADIUS * math.cos(math.radians(LAT)))))
    minimap.update(root, dict(STATUS), SYSTEM)
    pump()


def pump(seconds=0.15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.01)


def hwnd(window):
    return int(window.wm_frame(), 16)


def rect(window):
    box = wintypes.RECT()
    u.GetWindowRect(ctypes.c_void_p(hwnd(window)), ctypes.byref(box))
    return box.left, box.top, box.right, box.bottom


def client(window):
    box = wintypes.RECT()
    u.GetClientRect(ctypes.c_void_p(hwnd(window)), ctypes.byref(box))
    return box.right, box.bottom


def visible(window):
    return bool(window is not None and window.winfo_exists()
                and u.IsWindowVisible(ctypes.c_void_p(hwnd(window))))


def styles(window):
    handle = ctypes.c_void_p(hwnd(window))
    return u.GetWindowLongW(handle, -16) & 0xFFFFFFFF, u.GetWindowLongW(handle, -20) & 0xFFFFFFFF


def windows():
    return {"minimap": minimap._window, "arrow": overlay._window, "rig radar": rigradar._window}


def capture(window, name):
    """The client area through PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT), as capture tools see it."""
    width, height = client(window)
    screen = u.GetDC(None)
    dc, bitmap = g.CreateCompatibleDC(screen), g.CreateCompatibleBitmap(screen, width, height)
    old = g.SelectObject(dc, bitmap)
    u.PrintWindow(hwnd(window), dc, 3)
    g.SelectObject(dc, old)
    head = (ctypes.c_uint32 * 10)(40, width, 0x100000000 - height, 1 | 32 << 16)
    data = ctypes.create_string_buffer(width * height * 4)
    g.GetDIBits(dc, bitmap, 0, height, data, head, 0)
    g.DeleteObject(bitmap)
    g.DeleteDC(dc)
    u.ReleaseDC(None, screen)
    image = Image.frombuffer("RGB", (width, height), data, "raw", "BGRX", 0, 1)
    image.save(os.path.join(OUT, name + ".png"))
    return image


def open_all():
    drive(0)
    overlay.start(root, {"planet_name": BODY, "location_index": 3, "commodity": "Monazite", "marked_at": "x",
                         "latitude": LAT + math.degrees(500 / RADIUS), "longitude": LON},
                  on_stop=lambda: stopped.append(True))
    rigradar.placed(root, BODY, LAT, LON, RADIUS, "left")
    pump()


def switch(on):
    """The checkbox on the real settings page, then OK."""
    page = tk.Toplevel(root)
    minimap.prefs(page).pack()
    minimap._windowed.set(on)
    minimap.prefs_changed()
    page.destroy()
    pump()


def is_overlay(window):
    style, ex = styles(window)
    return bool(style & POPUP) and style & CAPTION != CAPTION and all(
        ex & bit for name, bit in OVERLAY_STYLES.items())


def is_normal(window):
    style, ex = styles(window)
    return (style & CAPTION == CAPTION and not ex & TOOLWINDOW
            and not any(ex & bit for bit in OVERLAY_STYLES.values())
            and not u.GetWindow(hwnd(window), 4) and bool(window.title()))


def run():
    open_all()
    for name, window in windows().items():
        check(f"1 setting off, {name}: the overlay as before", visible(window) and is_overlay(window),
              "%08x %08x" % styles(window))
    check("1 setting off: hidden with Elite not in front", not framed.on())
    GAME["front"] = False
    drive(5)
    check("1 setting off, Elite not in front: all three hidden", not any(visible(w) for w in windows().values()))
    GAME["front"] = True
    drive(0)
    overlay.stop()
    rigradar.close()
    stopped.clear()
    painted = minimap._coverage

    other = tk.Toplevel(root)                       # stands for the game: has the focus, covers the others
    other.geometry("1500x900+0+0")
    other.focus_force()
    pump()
    active = u.GetActiveWindow()
    switch(True)
    check("8 switched on: painting kept", minimap._coverage is painted and painted is not None)
    open_all()
    for name, window in windows().items():
        check(f"2 {name}: normal window, titled, no owner, no overlay style", visible(window) and is_normal(window),
              f"{window.title()} %08x %08x" % styles(window))
    check("2 no window took the focus", active and u.GetActiveWindow() == active)

    GAME.update(front=False, rect=(0, 0, 300, 120))
    size = client(minimap._window)
    before = {name: capture(window, f"{name}-1") for name, window in windows().items()}
    drive(60, 40)
    pump(0.3)
    check("3 Elite not in front and its window small: all three up", all(visible(w) for w in windows().values()))
    check("3 map size does not follow the game window", client(minimap._window) == size, f"{size}")
    other.lift()
    pump()
    for name, window in windows().items():
        after = capture(window, f"{name}-2")
        colours = len(after.getcolors(1 << 24))
        check(f"4 {name}: captured while covered, and the picture moved on",
              colours > 10 and after.tobytes() != before[name].tobytes(), f"{colours} colours")

    minimap.bigger()
    drive(61, 40)
    bigger = client(minimap._window)
    check("5 zoom: the window follows the map", bigger[0] > size[0] and bigger ==
          (int(minimap._canvas.cget("width")), int(minimap._canvas.cget("height"))), f"{size} -> {bigger}")
    u.ShowWindow(ctypes.c_void_p(hwnd(minimap._window)), 6)
    drive(62, 40)
    check("5 minimised by the user: stays minimised", bool(u.IsIconic(ctypes.c_void_p(hwnd(minimap._window)))))
    u.ShowWindow(ctypes.c_void_p(hwnd(minimap._window)), 4)
    pump()

    places = {"minimap": (310, 120), "arrow": (640, 130), "rig radar": (900, 140)}
    for name, window in windows().items():
        u.SetWindowPos(ctypes.c_void_p(hwnd(window)), None, *places[name], 0, 0, 0x15)
    drive(63, 40)
    drive(64, 40)
    got = {name: rect(window)[:2] for name, window in windows().items()}
    check("6 moved by the title bar: the next ticks leave them there", got == places, got)

    for window in (minimap._window, overlay._window, rigradar._window):
        u.PostMessageW(ctypes.c_void_p(hwnd(window)), 0x0010, 0, 0)      # WM_CLOSE, the X
    pump()
    check("7 X on the arrow: guide ended, its button told", not overlay.guiding() and stopped == [True], stopped)
    check("7 X on the rig radar: closed", rigradar._window is None)
    version = painted.version
    drive(900, 900)
    check("7 X on the map: stays closed, painting carries on",
          not visible(minimap._window) and painted.version != version, f"{version} -> {painted.version}")
    drive(900, 900, flags=0)
    drive(900, 900)
    kept, docked = minimap._coverage, hwnd(minimap._window)
    active = u.GetActiveWindow()
    drive(900, 900, flags=0)
    check("11 docked: the map window is gone, not only hidden", not u.IsWindow(ctypes.c_void_p(docked)))
    drive(900, 900)
    back = minimap._window
    check("11 launched again: a normal window at its place, no focus taken, painting kept",
          visible(back) and is_normal(back) and rect(back)[:2] == places["minimap"]
          and active and u.GetActiveWindow() == active and minimap._coverage is kept, rect(back) if back else "")
    drive(900, 900, flags=0)
    moves.clear()
    open_all()
    check("7 the map is back at the next SRV launch", visible(minimap._window))
    got = {name: rect(window)[:2] for name, window in windows().items()}
    check("6 all three open where they were closed", got == places, got)
    check("6 opening writes no position, not even on the first tick", not moves, moves)

    rigradar.placed(root, BODY, LAT + math.degrees(90 / RADIUS), LON, RADIUS, "left")
    rigs, target, kept = list(rigradar._rigs), overlay._target, minimap._coverage
    stopped.clear()
    GAME.update(front=True, rect=(0, 0, 1920, 1080))
    switch(False)
    drive(64, 40)
    check("8 switched off while open: all three overlays again",
          all(visible(w) and is_overlay(w) for w in windows().values()))
    check("8 target, rigs and painting kept", overlay._target is target and rigradar._rigs == rigs
          and len(rigs) == 2 and minimap._coverage is kept and not stopped)
    switch(True)
    drive(65, 40)
    check("8 and on again: normal windows", all(visible(w) and is_normal(w) for w in windows().values()))
    overlay.stop()
    CONFIG[overlay.WINDOW_KEY] = "-30000,25000"
    open_all()
    x, y = rect(overlay._window)[:2]
    check("6 stored on a monitor that is gone: on the screen",
          -100 < x < root.winfo_screenwidth() and -100 < y < root.winfo_screenheight(), f"{x},{y}")
    other.destroy()
    overlay.stop()
    rigradar.close()
    minimap.stop()

    running = update.VERSION
    final = running.split("-")[0]
    check("9 the pre-release is offered its final version, not an older one",
          update.is_newer(f"v{final}", running) and not update.is_newer("v8.2.6", running), f"{running} -> {final}")
    check("9 the check asks for releases/latest, which leaves pre-releases out",
          update.RELEASES_PAGE.endswith("/releases/latest"))


root = tk.Tk()
root.withdraw()
root.report_callback_exception = lambda *exc: errors.append("".join(traceback.format_exception(*exc)))


def driver():
    try:
        run()
    except Exception:
        check("ran to its end", False, traceback.format_exc())
    root.quit()


# Inside the event loop, as every plugin call is.
root.after(0, driver)
root.mainloop()
check("10 no Tk callback raised", not errors, "\n".join(errors))
root.destroy()

failed = sum(line.startswith("FAIL") for line in results)
results.append(f"\n{len(results) - failed}/{len(results)} passed")
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as report:
    report.write("\n".join(results) + "\n")
print(results[-1])
sys.exit(1 if failed else 0)
