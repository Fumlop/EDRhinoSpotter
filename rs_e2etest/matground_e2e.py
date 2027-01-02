"""E2E harness: Bookmark Material menu filtered to the ground under the ship. Checks: matground.md.

Run from the plugin folder:  python rs_e2etest/matground_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db starts empty.
"""

import json
import os
import e2eout
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
JOURNALS = os.path.join(OUT, "journals")
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.makedirs(JOURNALS)
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)
sys.stdout.reconfigure(encoding="utf-8")

import tkinter as tk                                     # noqa: E402
import tkinter.messagebox                                # noqa: E402

from rs_core import coverage, database, paths            # noqa: E402
from rs_ui import hotkey, main, minimap, overlay, scan   # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, ADDR = "E2E Matground", 7_700_001
ICY, METAL, UNSCANNED = f"{SYSTEM} 1 a", f"{SYSTEM} 2 b", f"{SYSTEM} 3 c"
RADIUS = 1_500_000.0
ON_GROUND = 0x200000 | 0x10
# The user's pick from the 2027-01-02 screenshot, cut to 10.
PICKED = ["Alexandrite", "Deuterium", "Diamond", "Gold", "Helium-3", "Iridium",
          "Low Temp Diamonds", "Osmium", "Platinum", "Tritium"]
# From mining_sheet.json by hand: PICKED with a pct above 0 on each ground.
ON_ICY = ["Deuterium", "Helium-3", "Low Temp Diamonds", "Tritium"]
ON_METAL = ["Diamond", "Gold", "Iridium", "Osmium", "Platinum"]

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Config:
    def __init__(self, **values):
        self.values = values

    def get_bool(self, key, default=False):
        return self.values.get(key, default)

    get_str = get_int = get_bool

    def get_list(self, key, default=None):
        return self.values.get(key, default if default is not None else [])

    def set(self, key, value):
        self.values[key] = value

    def delete(self, key, suppress=False):
        self.values.pop(key, None)


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.05)


def status(body=None):
    """Status.json: landed on `body`, or in space (no Latitude) for None."""
    data = {"Flags": ON_GROUND if body else 0, "Altitude": 0, "PlanetRadius": RADIUS}
    if body:
        data.update({"BodyName": body, "Latitude": 10.0, "Longitude": 20.0, "Heading": 0})
    with open(os.path.join(JOURNALS, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    pump(1.5)                    # LANDED_POLL_MS at least once


def journal(entry):
    main.journal_entry("E2E", False, SYSTEM, None,
                       {"StarSystem": SYSTEM, "SystemAddress": ADDR, **entry}, {})
    pump(0.2)


def scan_body(body, planet_class):
    journal({"event": "Scan", "ScanType": "Detailed", "BodyName": body, "BodyID": len(body),
             "PlanetClass": planet_class, "Landable": True, "DistanceFromArrivalLS": 100.0,
             "SurfaceGravity": 1.0, "Radius": RADIUS, "Volcanism": ""})


def entries(option_menu):
    """The labels of an OptionMenu's drop-down, without NO_MATERIAL."""
    inner = option_menu["menu"]
    last = inner.index("end")
    labels = [inner.entrycget(i, "label") for i in range(last + 1)] if last is not None else []
    return [label for label in labels if label != main.NO_MATERIAL]


def rhinodata_picker():
    """The entries of RhinoData's MATERIAL FILTER menu: the OptionMenu starting with All."""
    stack = [scan._window]
    while stack:
        widget = stack.pop(0)
        stack.extend(widget.winfo_children())
        if not isinstance(widget, tk.OptionMenu):
            continue
        inner = widget["menu"]
        labels = [inner.entrycget(i, "label") for i in range(inner.index("end") + 1)]
        if labels[:1] == [main.ALL_MATERIALS]:
            return labels
    return None


def popup_menu():
    boxes = [w for w in root.winfo_children()
             if isinstance(w, tk.Toplevel) and w.title() == "Bookmark" and w.winfo_exists()]
    stack = list(boxes)
    while stack:
        widget = stack.pop(0)
        if isinstance(widget, tk.OptionMenu):
            return boxes[0], widget
        stack.extend(widget.winfo_children())
    return None, None


def run():
    main.build(root)
    panel = main._menu

    status(None)
    check("1 in space: panel menu = all 10 picked", entries(panel) == PICKED, entries(panel))

    status(ICY)
    check("2 on the icy body: panel menu = the 4 found on icy", entries(panel) == ON_ICY,
          entries(panel))
    main.open_scan()
    scan._window.geometry("+-4000+-4000")
    pump(0.5)
    got = rhinodata_picker()
    check("3 RhinoData material picker on the icy body: All + the 10 picked",
          got == [main.ALL_MATERIALS] + PICKED, got)
    docked = main._docked.get("menu")
    got = entries(docked) if docked else None
    check("3b RhinoData's bookmark fields on the icy body: menu = the 4 found on icy",
          got == ON_ICY, got)

    hotkey._callbacks[hotkey.MARK]()
    pump(0.5)
    box, menu = popup_menu()
    got = entries(menu) if menu else None
    check("4 Bookmark window on the icy body: menu = the 4 found on icy", got == ON_ICY, got)
    if box:
        box.event_generate("<Escape>")
        pump(0.3)

    status(METAL)
    check("5 on the metal-rich body: panel menu = the 5 found there", entries(panel) == ON_METAL,
          entries(panel))

    main._material.set("Osmium")
    pump(0.2)
    status(ICY)
    want = ["Deuterium", "Helium-3", "Low Temp Diamonds", "Osmium", "Tritium"]
    check("6 Osmium picked, then to the icy body: kept in the menu and the box",
          entries(panel) == want and main._material.get() == "Osmium",
          f"{entries(panel)} box {main._material.get()!r}")

    main._material.set(main.NO_MATERIAL)
    status(UNSCANNED)
    check("7 on a body with no Scan: panel menu = all 10 picked", entries(panel) == PICKED,
          entries(panel))

    status(None)
    check("8 back in space: panel menu = all 10 picked", entries(panel) == PICKED, entries(panel))

    # Neither Alexandrite nor Tritium has a metal-rich row above 0 in mining_sheet.json.
    config.set(minimap.MATERIALS_KEY, ["Alexandrite", "Tritium"])
    main._fill_menu()
    status(METAL)
    check("9 no picked material on the ground: the whole pick",
          entries(panel) == ["Alexandrite", "Tritium"], entries(panel))

    main._material.set("Gold")
    main._fill_menu()
    check("10 unpicked Gold in the box, found on the ground: the whole pick + Gold",
          entries(panel) == ["Alexandrite", "Gold", "Tritium"], entries(panel))


tkinter.messagebox.showwarning = lambda title, text, **_: print(f"popup not shown: {title}")
paths.journal_dir = lambda: JOURNALS
coverage.clear_old_textures = lambda: None
overlay._game_rect = lambda: (0, 0, 1920, 1080)
main._focus_game = lambda: None
config = Config(**{minimap.MATERIALS_KEY: list(PICKED), minimap.PANEL_KEY: True})
minimap.config = main.config = config
main.start(PLUGIN)
root = tk.Tk()
root.withdraw()
journal({"event": "FSDJump"})
scan_body(ICY, "Icy body")
scan_body(METAL, "Metal rich body")

try:
    run()
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
passed = sum(ok for _name, ok, _detail in results)
lines.append(f"{passed}/{len(results)} passed")
report = "\n".join(lines)
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as handle:
    handle.write(f"matground E2E  {time.strftime('%Y-%m-%d %H:%M:%S')}\n{report}\n")
print(report)
sys.exit(0 if passed == len(results) else 1)
