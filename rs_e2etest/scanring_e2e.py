"""E2E harness: scanner range ring round the Rhino (#42). Checks and blind spots: scanring.md.

Run from the plugin folder:  python rs_e2etest/scanring_e2e.py
Writes rs_e2etest/out/<harness>/report.txt and 4 PNGs. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db starts empty.
"""

import math
import os
import e2eout
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)
sys.stdout.reconfigure(encoding="utf-8")

import ctypes                                            # noqa: E402
import tkinter as tk                                     # noqa: E402
from ctypes import wintypes                              # noqa: E402

from rs_core import coverage, database, palette          # noqa: E402
from rs_ui import hotkey, minimap, overlay               # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

u = ctypes.WinDLL("user32", use_last_error=True)
u.FindWindowW.restype = wintypes.HWND

BODY = "E2E Ring 1 a"
RADIUS = 1_500_000.0
LAT, LON = 10.0, 20.0
SRV_FLAGS = coverage.IN_SRV | 0x200000
SHIP_FLAGS = 0x01000000 | 0x200000
MUTED = palette.rgb(palette.MUTED)
FG = palette.rgb(palette.FG)
ANGLES = (1, 91, 181, 271)       # deg, inside a dot: SCAN_DOT_DEG on 0-2 of every 5
ON_SHARE = (0.25, 0.65)          # share of ring samples on a dot: SCAN_DOT_DEG 2 of 5 = 0.4


class Config:
    """EDMC's config as far as minimap and overlay read and write it."""

    def __init__(self, **values):
        self.values = values

    def get_bool(self, key, default=False):
        return self.values.get(key, default)

    get_str = get_int = get_bool

    def get_list(self, key, default=None):
        return self.values.get(key, default if default is not None else [])

    def set(self, key, value):
        self.values[key] = value


class Notebook:
    Frame, Label, Button, Checkbutton = tk.Frame, tk.Label, tk.Button, tk.Checkbutton

    @staticmethod
    def OptionMenu(master, variable, default, *values):
        return tk.OptionMenu(master, variable, default, *values)


results = []
pictures = []                    # (args, kwargs, image) of every coverage.render call
_render = coverage.render


def spy(*args, **kwargs):
    image = _render(*args, **kwargs)
    pictures.append((args, kwargs, image))
    return image


coverage.render = spy


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def pump(seconds=0.2):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.02)


def north(metres):
    return LAT + math.degrees(metres / RADIUS)


def srv(lat, lon=LON):
    return {"Flags": SRV_FLAGS, "BodyName": BODY, "Latitude": lat, "Longitude": lon,
            "PlanetRadius": RADIUS, "Heading": 0}


def ship(lat, lon=LON, altitude=30.0):
    return {"Flags": SHIP_FLAGS, "Flags2": 0, "BodyName": BODY, "Latitude": lat,
            "Longitude": lon, "PlanetRadius": RADIUS, "Heading": 90, "Altitude": altitude}


def tick(status):
    minimap.update(root, status)
    root.update()


def last():
    """(image, side, view) of the newest picture."""
    args, kwargs, image = pictures[-1]
    side = args[4]
    view = args[7] if len(args) > 7 else kwargs.get("view", coverage.VIEW_M)
    return image, side, view


def radius_px(side, view):
    return coverage.SCAN_RADIUS_M * side / (2 * view)


def radial(get, side, r, deg, colour):
    """Pixels of `colour` on the line through angle `deg` (Pillow: clockwise from 3 o'clock), r +- 3 px."""
    c = side / 2
    a = math.radians(deg)
    hits = set()
    for tenth in range(-30, 31):
        d = r + tenth / 10
        p = (int(c + d * math.cos(a)), int(c + d * math.sin(a)))
        if get(p) == colour:
            hits.add(p)
    return hits


def counts(get, side, r, colour, angles=ANGLES):
    return [len(radial(get, side, r, deg, colour)) for deg in angles]


def photo_get(p):
    value = minimap._photo.get(*p)
    return tuple(value) if not isinstance(value, str) else tuple(int(v) for v in value.split())


def widget_texts(widget):
    out = []
    for child in widget.winfo_children():
        try:
            out.append(child.cget("text"))
        except tk.TclError:
            pass
        out.extend(widget_texts(child))
    return out


root = tk.Tk()
root.withdraw()
minimap.nb = Notebook
minimap.config = hotkey.config = overlay.config = Config(**{minimap.KEEP_KEY: True,
                                                            minimap.CORNER_KEY: "top right"})
stand_in = None
if not u.FindWindowW(None, overlay.GAME_TITLE):
    stand_in = tk.Toplevel(root)
    stand_in.title(overlay.GAME_TITLE)
    stand_in.geometry("1200x700+300+150")
    stand_in.configure(bg="#203040")
    pump(0.5)

try:
    # 1. default off
    check("1 nothing stored: scan_ring() False", minimap.scan_ring() is False)
    for m in (0, 100, 200):
        tick(srv(north(m)))
    image, side, view = last()
    r = radius_px(side, view)
    image.save(os.path.join(OUT, "srv_off.png"))
    got = counts(image.getpixel, side, r, MUTED)
    check("1 default: no MUTED on the 4 radial lines", got == [0, 0, 0, 0], f"{got}, side {side}, r {r:.1f}")

    # 2. Settings
    frame = minimap.prefs(tk.Frame(root))
    texts = [t for t in widget_texts(frame) if "Scanner range ring" in str(t)]
    check("2 Settings has the checkbox with the radius", texts == ["Scanner range ring, 2 km, round the Rhino"],
          f"{texts}")
    minimap._scan_ring.set(True)
    minimap.prefs_changed()
    check("2 Settings OK stores the switch",
          minimap.config.values.get(minimap.SCAN_RING_KEY) is True,
          repr(minimap.config.values.get(minimap.SCAN_RING_KEY)))

    # 3-6. on, same spot: redrawn without a move
    n = len(pictures)
    tick(srv(north(200)))
    check("3 switched on: redrawn at the same spot", len(pictures) > n, f"{n} -> {len(pictures)}")
    image, side, view = last()
    r = radius_px(side, view)
    image.save(os.path.join(OUT, "srv_on.png"))
    got = counts(image.getpixel, side, r, MUTED)
    check("3 on: MUTED on all 4 radial lines", all(got), f"{got}")
    check("4 1 px: exactly 1 MUTED pixel per radial line", got == [1, 1, 1, 1], f"{got}")
    # 1440 samples on the ring, +-0.7 px: a solid ring is ~1.0 on, the dots ~0.4 at any map size.
    hits = 0
    for n in range(1440):
        a = math.radians(n / 4)
        hits += any(image.getpixel((int(side / 2 + (r + d) * math.cos(a)), int(side / 2 + (r + d) * math.sin(a))))
                    == MUTED for d in (-0.7, 0.0, 0.7))
    check("4 dotted: share of the ring on a dot 0.25-0.65", ON_SHARE[0] <= hits / 1440 <= ON_SHARE[1],
          f"{hits / 1440:.2f} at r {r:.1f} px")
    at = [p for deg in ANGLES for p in radial(image.getpixel, side, r, deg, MUTED)]
    off = [abs(math.hypot(x + 0.5 - side / 2, y + 0.5 - side / 2) - r) for x, y in at]
    check("5 zoom step 0: radius 2000 m at map scale +- 1 px", off and max(off) <= 1.0,
          f"r {r:.1f} px, off {[round(o, 2) for o in off]}")
    tk_got = counts(photo_get, side, r, MUTED)
    check("6 Tk image _photo: MUTED on all 4 lines, 1 px", tk_got == [1, 1, 1, 1], f"{tk_got}")

    minimap.config.values[minimap.ZOOM_KEY] = 1
    minimap._drawn = None
    tick(srv(north(200)))
    image, side2, view2 = last()
    r2 = radius_px(side2, view2)
    image.save(os.path.join(OUT, "srv_on_zoom2.png"))
    at = [p for deg in ANGLES for p in radial(image.getpixel, side2, r2, deg, MUTED)]
    off = [abs(math.hypot(x + 0.5 - side2 / 2, y + 0.5 - side2 / 2) - r2) for x, y in at]
    check("5 zoom step 1: map larger, ring larger, radius +- 1 px",
          side2 > side and r2 > r and len(at) == 4 and max(off) <= 1.0,
          f"side {side} -> {side2} px, view {view} -> {view2} m, r {r:.1f} -> {r2:.1f} px, hits {len(at)}")
    minimap.config.values[minimap.ZOOM_KEY] = 0

    # 7. ship: ship ring, no dots
    for m in (200, 220):
        tick(ship(north(m)))
    image, side, view = last()
    r = radius_px(side, view)
    image.save(os.path.join(OUT, "ship_on.png"))
    args, kwargs, _ = pictures[-1]
    muted = counts(image.getpixel, side, r, MUTED)
    fg = counts(image.getpixel, side, r, FG)
    check("7 ship: no MUTED dots", muted == [0, 0, 0, 0], f"{muted}")
    check("7 ship: the 2 px FG ship ring still there", sum(1 for f in fg if f) >= 2, f"FG {fg}")

    # 8. off again
    minimap._scan_ring.set(False)
    minimap.prefs_changed()
    tick(srv(north(220)))
    image, side, view = last()
    got = counts(image.getpixel, side, radius_px(side, view), MUTED)
    check("8 switched off: MUTED gone", got == [0, 0, 0, 0], f"{got}")

    # 9. standalone
    saved, minimap.config = minimap.config, None
    from PIL import Image

    image = pictures[-1][2]
    cover = minimap._coverage
    key = Image.new("RGB", image.size, minimap.KEY).getpixel((0, 0))
    side, per_m = image.width, pictures[-1][0][4] / (2 * pictures[-1][0][7])
    x, y = pictures[-1][0][1:3]
    in_teal, outside = [], []
    for px in range(side):
        for py in range(side):
            at = ((x + (px - side / 2) / per_m) / coverage.MASK_M_PER_PX + coverage.MASK_PX / 2,
                  coverage.MASK_PX / 2 - (y - (py - side / 2) / per_m) / coverage.MASK_M_PER_PX)
            inside = [cover.mask.getpixel((int(at[0]) + dx, int(at[1]) + dy))
                      for dx in (-2, 0, 2) for dy in (-2, 0, 2)]
            if all(inside) or not any(inside):
                (in_teal if all(inside) else outside).append(image.getpixel((px, py)) == key)
    check("10 the game shows through 25-32 % of the ground outside, nowhere in the driven area",
          0.25 <= sum(outside) / len(outside) <= 0.32 and in_teal and not any(in_teal),
          f"{sum(outside)} of {len(outside)}, {sum(in_teal)} of {len(in_teal)}")

    check("9 config None: scan_ring() False", minimap.scan_ring() is False)
    minimap.config = saved
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    root.destroy()

lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
summary = f"{sum(ok for _, ok, _ in results)}/{len(results)} passed"
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(lines + [summary]) + "\n")
print("\n".join(lines + [summary, f"out: {os.path.relpath(OUT, PLUGIN)}"]))
sys.exit(0 if all(ok for _, ok, _ in results) else 1)
