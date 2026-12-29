"""E2E harness: rig radar placement, window-mode game rect, minimap key rows. Checks: radarkeys.md.

Run from the plugin folder:  python rs_e2etest/radarkeys_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; RHINOSPOTTER_DEBUG is cleared.
"""

import json
import math
import os
import e2eout
import sys
import time
import tkinter as tk
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
JOURNALS = os.path.join(OUT, "journals")
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.makedirs(JOURNALS)
os.environ["LOCALAPPDATA"] = OUT
os.environ.pop("RHINOSPOTTER_DEBUG", None)
sys.path.insert(0, PLUGIN)
sys.stdout.reconfigure(encoding="utf-8")

from rs_core import coverage, database, paths                       # noqa: E402
from rs_ui import hotkey, minimap, overlay, rigradar                # noqa: E402

REAL_RECT = overlay._game_rect       # before it is replaced below

assert database.PATH.startswith(OUT), database.PATH

R = 783087.25                        # PlanetRadius, m: the body of the 2026-09-29 lap
LAT0, LON0 = -75.645821, -66.829628
BODY = "Test 1 a"
STATUS = os.path.join(JOURNALS, "Status.json")
paths.journal_dir = lambda: JOURNALS
overlay.game_focused = lambda: True          # draw although Elite is not in front
minimap.in_rhino = lambda: True

results = []


def check(tag, name, ok, detail=""):
    results.append((f"{tag} {name}", bool(ok), detail))


def ll(x, y):
    """Local m east/north -> (lat, lon)."""
    return LAT0 + math.degrees(y / R), LON0 + math.degrees(x / (R * math.cos(math.radians(LAT0))))


def write(lat, lon, heading=0.0, body=BODY):
    with open(STATUS, "w", encoding="utf-8") as handle:
        json.dump({"BodyName": body, "Latitude": lat, "Longitude": lon, "Heading": heading,
                   "Altitude": 0, "PlanetRadius": R, "Flags": coverage.IN_SRV}, handle)


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.01)


def place_of(window):
    x, y = window.winfo_rootx(), window.winfo_rooty()
    return x, y, x + window.winfo_width(), y + window.winfo_height()


def minimap_texts(height):
    """{text: bbox} and the key captions of the minimap at a `height` px game window."""
    overlay._game_rect = lambda: (0, 0, height * 16 // 9, height)
    write(LAT0, LON0)
    minimap._drawn = None
    minimap.update(root, {"Flags": coverage.IN_SRV | 0x200000, "BodyName": BODY,
                          "Latitude": LAT0, "Longitude": LON0, "PlanetRadius": R, "Heading": 0})
    pump(0.3)
    canvas = minimap._canvas
    if canvas is None:
        return {}, []

    texts = {canvas.itemcget(i, "text"): canvas.bbox(i) for i in canvas.find_all()
             if canvas.type(i) == "text"}
    keys = [canvas.itemcget(i, "text") for i in canvas.find_withtag("key")]
    return texts, keys


def check_radar():
    """R1-R4, F8: the scope above its text, beside the guide arrow, over the compass without one."""
    overlay._game_rect = lambda: (0, 0, 1920, 1080)
    write(*ll(0, 0))
    target = {"planet_name": BODY, "latitude": ll(0, 500)[0], "longitude": ll(0, 500)[1],
              "marked_at": "r3"}
    overlay.start(root, target)
    rigradar.placed(root, BODY, *ll(0, -60), R, "left")  # its 80 m end 140 m south, 125 m shown
    pump(0.5)
    words = ([overlay._canvas.itemcget(i, "text") for i in overlay._canvas.find_all()
              if overlay._canvas.type(i) == "text"] if overlay._canvas else [])
    check("F8", "guide arrow on a bookmark 500 m north shows '500 m'", "500 m" in words, words)

    c = rigradar._canvas
    top = 2 * rigradar.BORDER + rigradar._side()
    scope = c.bbox("scope") if c is not None else None
    check("R1", "the scope ends above the text under it", scope and scope[3] <= top, (scope, top))

    texts = [c.bbox(i) for tag in ("line", "hint") for i in c.find_withtag(tag)] if c else []
    whole = [b[1] >= top and b[0] >= 0 and b[2] <= c.winfo_width() and b[3] <= c.winfo_height()
             for b in texts]
    check("R2", "status line and hide line both whole, inside the window",
          len(texts) == 2 and all(whole), texts)

    arrow, radar = place_of(overlay._window), place_of(rigradar._window)
    gap = radar[0] - arrow[2]
    check("R3", f"guide arrow up: the radar 0-{2 * rigradar.GAP} px right of it, tops within 40 px",
          0 <= gap <= 2 * rigradar.GAP and abs(radar[1] - arrow[1]) <= 40, (arrow, radar, gap))
    rigradar.close()
    overlay.stop()

    for height in (1440, 1080, 900):
        kept, overlay._game_rect = overlay._game_rect, lambda h=height: (0, 0, h * 16 // 9, h)
        rigradar.placed(root, BODY, *ll(0, 0), R)
        pump(0.5)
        got, overlay._game_rect = place_of(rigradar._window), kept
        check("R4", f"no arrow, {height} px game: top middle, all of it over the compass at 24 %",
              abs((got[0] + got[2]) / 2 - height * 8 / 9) <= 1 and got[1] >= 0
              and got[3] <= 0.24 * height, got)
        rigradar.close()


def window_rect(widget):
    """GetWindowRect of a Tk toplevel's frame window, as (left, top, right, bottom)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    rect = wintypes.RECT()
    user32.GetWindowRect(user32.GetParent(widget.winfo_id()), ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def check_window_mode():
    """W1-W2: a windowed game's rect is its client area; minimised it is still found.
    FindWindowW finds a running Elite instead of the stand-in: then both fail with the reason."""
    if REAL_RECT() is not None:
        for tag in ("W1", "W2"):
            check(tag, "window mode with the stand-in", False, "Elite is running: close it, rerun")
        return

    game = tk.Toplevel(root)
    game.title(overlay.GAME_TITLE)
    game.geometry("960x600+60+80")
    pump(0.5)
    inside = (game.winfo_rootx(), game.winfo_rooty(),
              game.winfo_rootx() + 960, game.winfo_rooty() + 600)
    check("W1", "window mode: the game's place is without its title bar",
          REAL_RECT() == inside and game.winfo_rooty() > game.winfo_y(), (REAL_RECT(), inside))
    game.iconify()
    pump(0.5)
    check("W2", "game minimised: found as the stand-in's own window rect",
          REAL_RECT() is not None and REAL_RECT() == window_rect(game),
          (REAL_RECT(), window_rect(game)))
    game.destroy()


def check_key_rows():
    """M1-M4: the minimap names the keys in pairs, Add location beside Zoom; no pair overlaps."""
    pairs = (("Bookmark", "RhinoData"), ("Set center", "Set border"), ("Zoom", "Add location"))
    for height in (1080, 720):
        texts, keys = minimap_texts(height)
        zoom, add = texts.get("Zoom"), texts.get("Add location")
        check("M1" if height == 1080 else "M2",
              f"{height} px window: the keys X D Z B M L, Add location beside Zoom, no Plan rigs",
              "Hold Ctrl + Alt, then press" in texts and keys == list("XDZBML")
              and zoom and add and abs(zoom[1] - add[1]) <= 2 and "Plan rigs" not in texts,
              (keys, zoom, add))

        apart = [a in texts and b in texts and texts[a][2] < texts[b][0] for a, b in pairs]
        check("M3" if height == 1080 else "M4",
              f"{height} px window: two shortcuts a row, 1 px apart or more",
              all(apart), {k: texts.get(k) for pair in pairs for k in pair})


class Keys:
    """EDMC config as hotkey._combo reads it: the bookmark key remapped."""

    @staticmethod
    def get_str(key, default=None):
        return "Ctrl+Alt+Shift+F10" if key == "rhinospotter_hotkey_bookmark" else default


def check_long_combo():
    """M5: a remapped long combo on the small map: every key whole, nothing overlaps."""
    saved_config, hotkey.config = hotkey.config, Keys
    minimap_texts(720)
    canvas = minimap._canvas
    parts = [i for tag in ("key", "word") for i in canvas.find_withtag(tag)]
    texts = [canvas.itemcget(i, "text") for i in parts]
    boxes = [canvas.bbox(i) for i in parts]
    crossed = [(texts[i], texts[j]) for i, a in enumerate(boxes) for j, b in enumerate(boxes[:i])
               if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] - 2 and b[1] < a[3] - 2]
    check("M5", "720 px window, bookmark remapped to Ctrl+Alt+Shift+F10: all 6 whole, "
          "none overlapping or cut",
          "Shift+F10" in texts and "M" in texts and len(parts) == 12
          and canvas.itemcget("keys_head", "text") == "Hold Ctrl + Alt, then press"
          and not crossed and min(b[0] for b in boxes) >= 0
          and max(b[2] for b in boxes) <= canvas.winfo_width()
          and max(b[3] for b in boxes) <= canvas.winfo_height(), (texts, crossed))
    hotkey.config = saved_config


def check_planner_gone():
    """K1-K2: no rig planner key in Settings or chat."""
    names = [name for _, name, _, _ in hotkey.ACTIONS]
    combos = [combo for _, _, combo, _ in hotkey.ACTIONS]
    check("K1", "Settings lists no Plan rigs / Next rig, Ctrl+Alt+R / P free",
          "Next rig" not in names and not any("Plan rigs" in n for n in names)
          and "Ctrl+Alt+R" not in combos and "Ctrl+Alt+P" not in combos, names)
    check("K2", "no !rs trace / !rs placed chat command",
          not {"trace", "placed"} & set(hotkey.CHAT.values()), hotkey.CHAT)


root = tk.Tk()
root.withdraw()

try:
    check_planner_gone()
    check_radar()
    check_window_mode()
    check_key_rows()
    check_long_combo()
except Exception:
    check("X", "harness ran without an exception", False, traceback.format_exc())
finally:
    overlay.stop()
    rigradar.close()
    root.destroy()

failed = [r for r in results if not r[1]]
lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"\n{len(results) - len(failed)}/{len(results)} passed")
report = "\n".join(lines)
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write(report + "\n")
print(report)
print(OUT)
sys.exit(1 if failed else 0)
