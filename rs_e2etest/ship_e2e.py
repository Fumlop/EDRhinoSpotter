"""E2E harness: the minimap in the ship over a saved map (#16). Checks and blind spots: ship.md.

Run from the plugin folder:  python rs_e2etest/ship_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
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

from rs_core import coverage, coverstore, database       # noqa: E402
from rs_ui import hotkey, minimap, overlay               # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

u = ctypes.WinDLL("user32", use_last_error=True)
u.IsWindowVisible.argtypes = [wintypes.HWND]
u.FindWindowW.restype = wintypes.HWND

BODY, OTHER, TEAM = "E2E Ship 1 a", "E2E Ship 2 b", "E2E Ship 3 c"
SYSTEM = "E2E Ship"
RADIUS = 1_500_000.0
LAT, LON = 10.0, 20.0
SRV_FLAGS = coverage.IN_SRV | 0x200000
SHIP_FLAGS = 0x01000000 | 0x200000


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


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def pump(seconds=0.2):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.02)


def north(metres):
    return LAT + math.degrees(metres / RADIUS)


def srv(lat, lon=LON, body=BODY):
    return {"Flags": SRV_FLAGS, "BodyName": body, "Latitude": lat, "Longitude": lon,
            "PlanetRadius": RADIUS, "Heading": 0}


def ship(lat, lon=LON, altitude=30.0, body=BODY, flags2=0):
    return {"Flags": SHIP_FLAGS, "Flags2": flags2, "BodyName": body, "Latitude": lat,
            "Longitude": lon, "PlanetRadius": RADIUS, "Heading": 90, "Altitude": altitude}


def tick(status, system=None):
    minimap.update(root, status, system)
    root.update()


def bookmark(metres, material, depleted=False, east=0.0):
    """A team bookmark on TEAM, `metres` north of LAT. Its db id."""
    lon = LON + math.degrees(east / (RADIUS * math.cos(math.radians(LAT))))
    with database.connect() as conn:
        id = database.write_bookmark(conn, {
            "system": SYSTEM, "planet_name": TEAM, "commodity": material, "rigs": 5, "team": True,
            "latitude": north(metres), "longitude": lon, "planet_radius": RADIUS,
            "commander": "E2E Mate", "marked_at": "2026-12-10T18:58:52+00:00",
            "depleted_at": "2026-12-11T10:00:00+00:00" if depleted else None})
    database.changed()
    return id


def texts():
    c = minimap._canvas
    return [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]


def grab(name):
    """The map as drawn (the photo, not the screen), to look at."""
    minimap._photo.write(os.path.join(OUT, name + ".png"), format="png")


def shown():
    return bool(minimap._handle) and bool(u.IsWindowVisible(minimap._handle)) and minimap._shown


def painted():
    c = minimap._coverage
    return (c.version, c.drop, c.mask.tobytes()) if c is not None else None


def saved_maps(body=BODY):
    minimap._writes.flush()
    return [name for name, _ in coverstore.maps(body)]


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
    # The SRV paints a map: 3 fixes 100 m apart.
    for m in (0, 100, 200):
        tick(srv(north(m)))
    check("setup: the SRV painted and showed the map", shown() and minimap._coverage.version > 0,
          f"shown {shown()}, version {minimap._coverage.version}")

    # 1. switch off: the ship over the map shows nothing. Default is on.
    check("1 default on: nothing stored reads True", minimap.ship_view() is True)
    minimap.config.values[minimap.SHIP_KEY] = False
    tick(ship(north(200), altitude=500))
    check("1 switch off: not shown in the ship", not shown())

    # 2. switch on through Settings OK
    frame = minimap.prefs(tk.Frame(root))
    minimap._ship.set(True)
    minimap.prefs_changed()
    check("2 Settings OK stores the switch", minimap.config.values.get(minimap.SHIP_KEY) is True,
          repr(minimap.config.values.get(minimap.SHIP_KEY)))

    # 3. SRV back, docks: the ship on the same spot shows the same map, unpainted
    tick(srv(north(200)))
    cover = minimap._coverage
    before, maps_before = painted(), saved_maps()
    for m in (200, 220, 240, 260, 280):
        tick(ship(north(m)))
    check("3 docked: shown in the ship, same map", shown() and minimap._coverage is cover,
          f"shown {shown()}, same {minimap._coverage is cover}")
    check("3 not painted: version, drop, mask unchanged after 5 ship fixes", painted() == before)
    ax, ay = minimap._coverage.anchor()
    check("12 docked, no centre: grid on the drop (~200 m north)",
          not minimap._coverage.centered and abs(ax) < 5 and abs(ay - 200) < 5, f"{(ax, ay)}")

    # 4. the marker moves with the ship
    drawn = minimap._drawn
    tick(ship(north(1200)))
    check("4 1 km on: drawn state moved, still not painted",
          minimap._drawn != drawn and painted() == before and shown())

    # 5. altitude
    tick(ship(north(1200), altitude=2100))
    check("5 2100 m: down", not shown())
    tick(ship(north(1200), altitude=1900))
    check("5 1900 m: up again", shown())
    tick(dict(ship(north(1200)), Altitude=None))
    check("5 no Altitude: down", not shown())
    tick(dict(ship(north(1200), altitude=500), Flags=SHIP_FLAGS | minimap.ALT_FROM_AVERAGE))
    check("5 Altitude from the average radius: down", not shown())

    # 6. off the map
    tick(ship(north(12000)))
    check("6 12 km off the map: down", not shown())

    # 7. fresh state: the saved map is found
    check("setup: no map written by the ship", saved_maps() == maps_before, f"{saved_maps()}")
    minimap._coverage = None
    tick(ship(north(300)))
    ax, ay = minimap._coverage.anchor() if minimap._coverage is not None else (None, None)
    check("7 nothing in memory, saved map with a drop: shown, grid on the saved drop (~200 m north)",
          shown() and not minimap._coverage.centered and abs(ax) < 5 and abs(ay - 200) < 5,
          f"shown {shown()}, anchor {(ax, ay)}")
    data = dict(coverstore.maps(BODY)[0][1])
    data.pop("drop")
    minimap._coverage = coverage.Coverage.from_dict(BODY, data, "map 1")
    tick(ship(north(300)))
    check("7 an older file without \"drop\" and no centre: not shown", not shown())
    tick(srv(north(300)))
    minimap.center_here()
    tick(ship(north(300)))
    check("12 docked with a centre: grid on the centre", minimap._coverage.anchor() == (0.0, 0.0),
          f"{minimap._coverage.anchor()}")
    maps_before = saved_maps()
    minimap._coverage = None
    tick(ship(north(300)))
    check("7 nothing in memory, saved map with a centre: shown, grid on the centre",
          shown() and minimap._coverage is not None and minimap._coverage.name in maps_before
          and minimap._coverage.anchor() == (0.0, 0.0),
          f"shown {shown()}, map {getattr(minimap._coverage, 'name', None)}")
    check("7 and no new map written", saved_maps() == maps_before, f"{saved_maps()}")

    # 8. a body with no saved map
    tick(ship(LAT, body=OTHER))
    check("8 body with no saved map: not shown", not shown())
    check("8 and no map created for it", saved_maps(OTHER) == [], f"{saved_maps(OTHER)}")

    # 14-20. bookmarks on a body with no saved map (8.2.2)
    real_notice, minimap._notice = minimap._notice, None
    bookmark(9000, "Monazite")
    tick(ship(north(-2000), body=TEAM), SYSTEM)
    check("14 nearest bookmark 11 km off: not shown", not shown())
    tick(ship(north(0), body=TEAM), SYSTEM)
    first = minimap._coverage
    code = minimap._code("Monazite")
    check("14 bookmark 9 km off, no saved map: shown, the way to it, says no map yet",
          shown() and f"Nearest {code}  9.0 km N" in texts() and any("No map yet" in t for t in texts())
          and not any("km²" in t for t in texts()), texts())
    tick(ship(north(1000), body=TEAM), SYSTEM)
    check("15 1 km on: distance follows, the same map kept", f"Nearest {code}  8.0 km N" in texts()
          and minimap._coverage is first, texts())
    tick(ship(north(1000), body=TEAM, altitude=2100), SYSTEM)
    check("15 2100 m: down", not shown())

    bookmark(2500, "Iridium", depleted=True)
    bookmark(0, "Periclase Dunite", east=2000)
    tick(ship(north(1000), body=TEAM), SYSTEM)
    pd = minimap._code("Periclase Dunite")
    check("16 depleted one nearer (1.5 km), active one at 2.2 km: the way to the active one",
          f"Nearest {pd}  2.2 km SE" in texts(), texts())
    marks = [m for m in minimap._drawn if isinstance(m, tuple) and m and isinstance(m[0], tuple) and len(m[0]) == 6]
    check("16 all 3 bookmarks on the map, one depleted",
          len(marks) == 1 and len(marks[0]) == 3 and sum(bool(m[3]) for m in marks[0]) == 1, f"{marks}")
    grab("16-empty-map")
    minimap.center_here()
    check("17 centre key in the ship, 6 fixes: nothing painted, no map written",
          minimap._coverage.version == 0 and not minimap._coverage.centered and saved_maps(TEAM) == [],
          f"{minimap._coverage.version}, {saved_maps(TEAM)}")

    # Out of reach of every bookmark and back: still the empty map, not a driven one
    tick(ship(north(-12000), body=TEAM), SYSTEM)
    away = shown(), minimap._coverage
    tick(ship(north(1000), body=TEAM), SYSTEM)
    check("17 12 km off: down, the empty map dropped; back: the empty map again",
          away == (False, None) and shown() and minimap._is_unmapped()
          and any("No map yet" in t for t in texts()), f"{away}, {texts()}")
    tick(ship(north(-12000), body=TEAM), SYSTEM)

    shell = minimap._coverage
    tick(srv(north(1000), body=TEAM), SYSTEM)
    cover = minimap._coverage
    check("18 SRV out: a new map of its own with its origin at the drop, painted, usual texts",
          cover is not shell and cover.origin == (north(1000), LON) and cover.version > 0 and minimap._unmapped is None
          and any(t.startswith("Droppoint") for t in texts()) and any("km²" in t for t in texts()), texts())
    check("18 and saved as map 1", saved_maps(TEAM) == ["map 1"], f"{saved_maps(TEAM)}")
    tick(ship(north(1000), body=TEAM), SYSTEM)
    check("18 docked: the driven map stays, not the empty one",
          shown() and minimap._coverage is cover and minimap._unmapped is None)

    tick(ship(north(14000), body=TEAM), SYSTEM)
    check("19 14 km off: the empty map again (bookmark 5 km S)", shown() and f"Nearest {code}  5.0 km S" in texts(), texts())
    tick(ship(north(10500), body=TEAM), SYSTEM)
    check("19 back within 10 km of the driven map: that one, from the file",
          shown() and minimap._unmapped is None and minimap._coverage.name == "map 1" and minimap._coverage.version > 0,
          texts())

    minimap.config.values[minimap.SHIP_KEY] = False
    tick(ship(north(14000), body=TEAM), SYSTEM)
    check("20 ship switch off: no empty map either", not shown())
    minimap.config.values[minimap.SHIP_KEY] = True
    tick(ship(north(14000), body=TEAM, flags2=minimap.ON_FOOT), SYSTEM)
    check("20 on foot: not shown", not shown())
    check("20 still one map file", saved_maps(TEAM) == ["map 1"], f"{saved_maps(TEAM)}")
    minimap._notice = real_notice
    tick(srv(north(300)))

    # 9. on foot
    tick(ship(north(300), flags2=minimap.ON_FOOT))
    check("9 on foot: not shown", not shown())

    # 10. the SRV still paints after the ship
    tick(srv(north(300)))
    v = minimap._coverage.version
    tick(srv(north(700)))
    check("10 SRV after the ship: paints", minimap._coverage.version > v, f"{v} -> {minimap._coverage.version}")

    # 13. a relaunch onto painted ground (no new stamp) still writes the new drop
    tick(ship(north(700)))
    tick(srv(north(100)))
    saved = dict(coverstore.maps(BODY)[0][1]) if saved_maps() else {}
    want = [round(north(100), 6), round(LON, 6)]
    check("13 relaunch on painted ground: the new drop is in the file", saved.get("drop") == want,
          f"{saved.get('drop')} vs {want}")

    # 11. control: without ship_fix the docked case is not shown
    real = minimap.ship_fix
    minimap.ship_fix = lambda status: None
    tick(ship(north(700)))
    check("11 control: ship_fix None -> not shown", not shown())
    minimap.ship_fix = real
    tick(ship(north(700)))
    check("11 and with it restored: shown", shown())
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    minimap._writes.flush()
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
