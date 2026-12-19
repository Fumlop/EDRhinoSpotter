"""E2E harness: the driving trail on the minimap. Checks and blind spots: trail.md.

Run from the plugin folder:  python rs_e2etest/trail_e2e.py
Writes rs_e2etest/out/<harness>/report.txt and PNGs. Exit code 1 on a failure.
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

from rs_core import coverage, database, palette, trail   # noqa: E402
from rs_ui import hotkey, minimap, overlay               # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

u = ctypes.WinDLL("user32", use_last_error=True)
u.FindWindowW.restype = wintypes.HWND

BODY, OTHER = "E2E Ring 1 a", "E2E Ring 2 a"
RADIUS = 1_500_000.0
LAT, LON = 10.0, 20.0
SRV_FLAGS = coverage.IN_SRV | 0x200000
SHIP_FLAGS = 0x01000000 | 0x200000
SYSTEM = "E2E Ring"
PER_DEGREE = RADIUS * math.pi / 180.0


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


results = []
place = [0.0, 0.0]               # metres east and north of LAT, LON
origin = [LAT, LON]


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def pump(seconds=0.2):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.02)


def at(x, y):
    """(lat, lon) x metres east and y north, longitude within +-180 as the game writes it."""
    lon = origin[1] + x / (PER_DEGREE * math.cos(math.radians(origin[0])))
    return origin[0] + y / PER_DEGREE, (lon + 180.0) % 360.0 - 180.0


def tick(flags=SRV_FLAGS, body=BODY, **more):
    lat, lon = at(*place)
    minimap.update(root, {"Flags": flags, "BodyName": body, "Latitude": lat, "Longitude": lon,
                          "PlanetRadius": RADIUS, "Heading": 0, **more}, SYSTEM)
    root.update()


def drive(x, y, step=20.0):
    """Straight to (x, y), a reading every `step` metres."""
    x0, y0 = place
    n = max(1, round(math.dist((x0, y0), (x, y)) / step))
    for i in range(1, n + 1):
        place[:] = x0 + (x - x0) * i / n, y0 + (y - y0) * i / n
        tick()


def start(x=0.0, y=0.0):
    """A clean start at (x, y): no map, no trail, no bookmark."""
    minimap.stop()
    place[:] = x, y
    tick()


def bookmark():
    """The panel's call after Bookmark, here."""
    lat, lon = at(*place)
    minimap.bookmarked({"system": SYSTEM, "planet_name": BODY, "latitude": lat, "longitude": lon,
                        "commodity": "Monazite", "rigs": 2})


def shown(name=None):
    """The picture in the Tk window, as PIL."""
    from PIL import Image
    photo = minimap._photo
    image = Image.frombytes("RGB", (photo.width(), photo.height()),
                            bytes(v for y in range(photo.height()) for x in range(photo.width())
                                  for v in photo.get(x, y)))
    if name:
        image.save(os.path.join(OUT, name + ".png"))

    return image


def without():
    """The same moment with the trail taken out, for comparing."""
    kept, minimap._trail = minimap._trail, trail.Trail()
    minimap._trail.add = lambda *_: None
    minimap._drawn = None
    tick()
    image = shown()
    minimap._trail, minimap._drawn = kept, None
    tick()

    return image


def spot(image, x, y):
    """The pixel box of 5 x 5 round the ground (x, y), the Rhino in the middle."""
    scale = image.width / (2 * coverage.view_m(minimap.zoom()))
    cx = image.width / 2 + (x - place[0]) * scale
    cy = image.height / 2 - (y - place[1]) * scale
    return [(int(cx) + i, int(cy) + j) for i in range(-2, 3) for j in range(-2, 3)]


def line(image, bare, x, y):
    """(how far the picture is from the bare one there 0-441, "orange", "white" or "")."""
    best = max(spot(image, x, y), key=lambda p: math.dist(image.getpixel(p), bare.getpixel(p))
               if sum(image.getpixel(p)) > sum(bare.getpixel(p)) else 0)
    r, g, b = image.getpixel(best)
    off = math.dist((r, g, b), bare.getpixel(best))
    if off < 12 or r + g + b <= sum(bare.getpixel(best)):
        return 0, ""

    r, g, b = (a - b0 for a, b0 in zip((r, g, b), bare.getpixel(best)))
    return round(off), "orange" if r > 3 * max(b, 0) else "white"


def look(name, *points):
    """[line(...)] at the points, of what the window shows."""
    minimap._drawn = None
    tick()
    image = shown(name)
    bare = without()
    return [line(image, bare, *point) for point in points]


root = tk.Tk()
root.withdraw()
minimap.config = hotkey.config = overlay.config = Config(**{minimap.KEEP_KEY: True,
                                                            minimap.CORNER_KEY: "top right",
                                                            minimap.ZOOM_KEY: 1})
stand_in = None
if not u.FindWindowW(None, overlay.GAME_TITLE):
    stand_in = tk.Toplevel(root)
    stand_in.title(overlay.GAME_TITLE)
    stand_in.geometry("1200x1000+20+20")
    pump(0.5)

try:
    # 1, 2, 3: 7 km north, then the picture
    start()
    drive(0, 7000)
    got = look("1_line", (0, 6700), (0, 6000), (0, 4500), (0, 2500), (0, 1800))
    check("1 orange behind the Rhino", got[0][1] == got[1][1] == "orange", got)
    check("2 still there 4.5 km back, gone 5.2 km back", got[3][1] and not got[4][1], got)
    kept = minimap._trail._points
    check("2 4.9 to 5 km are kept", 4900 <= kept[-1][2] - kept[0][2] <= 5000,
          round(kept[-1][2] - kept[0][2]))
    force = [f for f, _ in got[:4]]
    check("3 fades: each place further back is weaker",
          force[1] > force[2] > force[3] > 0 and force[0] >= force[1], force)

    # 2: 5 km as driven, not as the crow flies
    start()
    drive(0, 2000), drive(300, 2000), drive(300, 0), drive(600, 0), drive(600, 2000)
    got = look("2_bends", (300, 1000), (0, 1500), (0, 500))
    check("2 bends: 3.3 km driven back is there, 5.1 km is gone though 800 m away",
          got[0][1] and not got[1][1] and not got[2][1], got)

    # 4, 8: a bookmark, then on
    start()
    drive(0, 2000)
    before = look("4_before", (0, 1500))
    minimap._drawn, old = None, shown()
    tick()
    bookmark()
    tick()                          # one reading, standing still
    image = shown("4_bookmark")
    now = [line(image, without(), 0, 1500)]
    check("4 the bookmark redraws the map without a move", image.tobytes() != old.tobytes())
    drive(2000, 2000)
    after = look("4_after", (0, 1500), (1000, 2000))
    check("4 orange before any bookmark", before[0][1] == "orange", before)
    check("4 white at once after the bookmark", now[0][1] == "white", now)
    check("4 the way driven since is orange, before it white",
          [c for _, c in after] == ["white", "orange"], after)
    image = shown()
    dot = [image.getpixel(p) for p in spot(image, 0, 2000)]
    check("8 the bookmark dot covers the line", palette.rgb(palette.FG_SOFT) == dot[12], dot[12])
    middle = [image.getpixel(p) for p in spot(image, *place)]
    check("8 the Rhino marker covers the line", middle[12] == without().getpixel(
        (image.width // 2, image.height // 2)), middle[12])
    drive(2000, 3000)
    bookmark()
    drive(3000, 3000)
    got = look("4_second", (1000, 2000), (2000, 2500), (2600, 3000))
    check("4 second bookmark: the leg before it white too, the new one orange",
          [c for _, c in got] == ["white", "white", "orange"], got)

    # 7: centre, zoom
    minimap.center_here()
    got = look("7_center", (1000, 2000), (2600, 3000))
    check("7 after Set center: same ground, same colours",
          [c for _, c in got] == ["white", "orange"],
          got)
    minimap.config.values[minimap.ZOOM_KEY] = 2
    got = look("7_zoom", (2000, 2500), (2600, 3000), (2300, 2700))
    check("7 closest zoom: on the same ground, nothing beside it",
          [c for _, c in got] == ["white", "orange", ""], got)
    minimap.config.values[minimap.ZOOM_KEY] = 1

    # 12: what is saved
    saved = minimap._coverage.to_dict()
    check("12 the saved map has no trail", not any("trail" in k or "way" in k for k in saved),
          sorted(saved))

    # 7: over the edge of the mask, onto the next map
    start()
    drive(0, 9000), bookmark(), drive(0, 11500)
    first = minimap._coverage.origin
    got = look("7_next_map", (0, 11000), (0, 8500))
    check("7 next map 10 km on: the trail goes on, colours kept",
          abs(first[0] - LAT) > 0.1 and [c for _, c in got] == ["orange", "white"],
          (first, got))

    # 6, 5: in the ship, then launched 3 km on
    start()
    drive(0, 2000)
    minimap.config.values[minimap.SHIP_KEY] = True
    count = len(minimap._trail._points)
    for y in (1900, 1800, 2000):
        place[:] = 0, y
        tick(SHIP_FLAGS, Altitude=30.0, Flags2=0)
    check("6 flying adds nothing to the trail", len(minimap._trail._points) == count, count)
    ship, up = shown("6_ship"), minimap._shown
    minimap._trail, kept = trail.Trail(), minimap._trail
    minimap._drawn = None
    tick(SHIP_FLAGS, Altitude=30.0, Flags2=0)
    check("6 in the ship: the map is up, without a trail",
          up and ship.tobytes() == shown().tobytes(), up)
    minimap._trail = kept
    place[:] = 3000, 2000
    tick()
    drive(3000, 3000)
    got = look("5_launch", (3000, 2600), (1500, 2000), (0, 1500))
    check("5 launched 3 km on: only the new way, no line across",
          [c for _, c in got] == ["orange", "", ""], got)
    tick(body=OTHER)
    check("5 another body: no old way", len(minimap._trail._points) == 1,
          len(minimap._trail._points))

    # 9: across the 180th meridian
    origin[:] = LAT, 179.98
    start(-1500, 0)
    drive(1500, 0)
    got = look("9_meridian", (1000, 0), (-1000, 0))
    check("9 across the 180th meridian: one line", [c for _, c in got] == ["orange", "orange"], got)
    drive(1500, 600), drive(-1500, 600)
    got = look("9_back", (1000, 600), (-1000, 600), (0, 300))
    check("9 and back west: one line, nothing across the map",
          [c for _, c in got] == ["orange", "orange", ""], got)
    origin[:] = LAT, LON

    # 5: how far apart two readings may be
    start()
    drive(0, 1920, step=240)
    got = look("5_fast", (0, 1000))
    check("5 a reading every 240 m: one line", got[0][1] == "orange", got)
    start()
    drive(0, 2080, step=260)
    check("5 every 260 m: not driven, no line", len(minimap._trail._points) == 1,
          len(minimap._trail._points))

    # 11: standing still
    start()
    drive(0, 1000)
    minimap._drawn = None
    tick()
    count, photo = len(minimap._trail._points), minimap._photo
    for i in range(60):
        place[:] = (i % 2) * 0.5, 1000 + (i % 3) * 0.5
        tick()
    check("11 60 readings standing still: no new point, no redraw",
          len(minimap._trail._points) == count and minimap._photo is photo, count)

    # 10: time
    start()
    drive(1700, 0), drive(1700, 1700), drive(0, 1700), drive(0, 100)      # a wide box to draw
    x, y = minimap._coverage.xy(*at(*place))
    way = minimap._trail.on(minimap._coverage, x, y)
    cost = []
    coverage.render(minimap._coverage, x, y, 0, 476, view=coverage.view_m(4.0), base=238)
    for rows in ((), way):
        begun = time.perf_counter()
        for _ in range(20):
            coverage.render(minimap._coverage, x, y, 0, 476, view=coverage.view_m(4.0), base=238,
                            way=rows)
        cost.append((time.perf_counter() - begun) * 50)
    check("10 a full trail adds under 15 ms to a draw at the closest zoom", cost[1] - cost[0] < 15,
          f"{cost[0]:.1f} -> {cost[1]:.1f} ms, {len(way)} points")
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    minimap.stop()
    root.destroy()

lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
summary = f"{sum(ok for _, ok, _ in results)}/{len(results)} passed"
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(lines + [summary]) + "\n")
print("\n".join(lines + [summary, f"out: {os.path.relpath(OUT, PLUGIN)}"]))
sys.exit(0 if all(ok for _, ok, _ in results) else 1)
