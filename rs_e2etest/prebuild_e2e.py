"""E2E harness: RhinoData built hidden on arrival (8.7.3). Checks and blind spots: prebuild.md.

Run from the plugin folder:  py -3.13 rs_e2etest/prebuild_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; systems, bodies and bookmarks are made up.
"""

import json
import os
import e2eout
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)
sys.stdout.reconfigure(encoding="utf-8")

import tkinter as tk                                                # noqa: E402
import tkinter.messagebox                                           # noqa: E402,F401

from rs_core import coverage, database, paths, spansh               # noqa: E402
from rs_ui import main, minimap, scan                               # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, ADDR = "E2E Prebuildia", 5151                               # made up
LATER, LATER_ADDR = "E2E Laterville", 5252                          # made up
RADIUS = 1_500_000.0
results = []
draws = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Config(dict):
    def get_bool(self, name, default=False):
        return self.get(name, default)

    get_str = get_int = get_bool

    def get_list(self, name, default=None):
        return self.get(name, default if default is not None else [])

    def set(self, name, value):
        self[name] = value

    def delete(self, name, suppress=False):
        self.pop(name, None)


def status_json(**fields):
    with open(os.path.join(OUT, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump(fields, handle)


def journal(system, entry):
    main.journal_entry("E2E", False, system, None, entry, {})


def arrive(system, address, event="FSDJump"):
    journal(system, {"event": event, "StarSystem": system, "SystemAddress": address})
    for number, kind in ((1, "Rocky body"), (2, "Metal rich body")):
        journal(system, {
            "event": "Scan", "ScanType": "Detailed", "StarSystem": system, "SystemAddress": address,
            "BodyName": f"{system} {number}", "BodyID": number, "PlanetClass": kind,
            "Landable": True, "DistanceFromArrivalLS": 100.0 * number, "SurfaceGravity": 1.0,
            "Radius": RADIUS, "Volcanism": ""})


def bookmark(system, body, material, location, latitude=1.0):
    record = {"system": system, "planet_name": body, "commodity": material,
              "location_index": location, "rigs": 3, "amount": "High", "latitude": latitude,
              "longitude": 2.0, "planet_radius": RADIUS, "marked_at": "2026-12-01T10:00:00+00:00"}
    with database.connect() as conn:
        database.write_bookmark(conn, record)
    database.changed()                  # as every write path of the plugin does (cards, team)


def texts(widget):
    found = []
    try:
        text = str(widget.cget("text"))
        if not text.startswith("PY_VAR"):       # Tk's variable names: numbered per run
            found.append(text)
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        found.extend(texts(child))
    return found


def window():
    return scan._window if scan._window is not None and scan._window.winfo_exists() else None


def hidden():
    return window() is not None and window().state() == "withdrawn" and not scan.is_open()


def topmost():
    return bool(window().attributes("-topmost"))


def opened(root):
    """main.open_scan() as the panel's Open button calls it: (window texts, draws it took)."""
    draws.clear()
    main.open_scan()
    root.update()
    return texts(window()), len(draws)


def cold(root):
    """Texts of a window built from nothing, as before 8.7.3; the hidden one is closed first."""
    window().destroy()
    root.update()
    shown, _ = opened(root)
    return shown


def close(root):
    window().destroy()
    root.update()


def run(root):
    main.build(root).pack()
    root.update()

    # 1. FSDJump: built withdrawn, not mapped, not topmost, not open.
    arrive(SYSTEM, ADDR)
    root.update()
    check("1a FSDJump: a hidden RhinoData exists", hidden(), window() and window().state())
    check("1b not mapped, not topmost (no focus taken from the game)",
          window() is not None and not window().winfo_ismapped() and not topmost(),
          window() and (window().winfo_ismapped(), topmost()))
    check("1c not open for the panel (scan.is_open)", not scan.is_open())

    # 2. Open: mapped with no draw; same texts as a cold open.
    shown, drawn = opened(root)
    check("2a Open after the jump: mapped, no draw", scan.is_open() and drawn == 0,
          f"draws {drawn}")
    fresh = cold(root)
    check("2b same texts as a window built from nothing", shown == fresh,
          [(a, b) for a, b in zip(shown, fresh) if a != b][:4] or f"{len(shown)}/{len(fresh)}")
    close(root)

    # 3. A bookmark written after the hidden draw: Open draws again and lists it.
    arrive(LATER, LATER_ADDR)
    root.update()
    arrive(SYSTEM, ADDR)
    root.update()
    bookmark(SYSTEM, f"{SYSTEM} 2", "Platinum", 7)
    shown, drawn = opened(root)
    check("3 bookmark after the hidden draw: drawn again, Platinum listed",
          drawn >= 1 and any("Platinum" in t for t in shown), f"draws {drawn}")
    close(root)

    # 4. Filter changed while hidden: not opened by it; Open shows the filter.
    arrive(LATER, LATER_ADDR)
    root.update()
    arrive(SYSTEM, ADDR)
    root.update()
    main._filter.set("Platinum")
    root.update()
    check("4a filter set while hidden: the window stays hidden", hidden())
    shown, drawn = opened(root)
    check("4b Open: drawn again under the filter", drawn >= 1 and scan._scan[2] == "Platinum"
          and "RhinoData" in window().title() and window().title().endswith("Platinum"),
          (drawn, window().title()))
    main._filter.set(main.ALL_MATERIALS)
    root.update()
    close(root)

    # 5. Ship on body 1 at Open, hidden draw made in space: body 1 picked.
    arrive(LATER, LATER_ADDR)
    root.update()
    arrive(SYSTEM, ADDR)
    root.update()
    status_json(Flags=0, BodyName=f"{SYSTEM} 1", Latitude=1.0, Longitude=2.0,
                PlanetRadius=RADIUS)
    shown, drawn = opened(root)
    check("5 on body 1 at Open: body 1 picked", scan._panes["body"]["name"] == f"{SYSTEM} 1",
          scan._panes["body"] and scan._panes["body"]["name"])
    status_json(Flags=0)
    close(root)

    # 6. Second jump while hidden: redrawn hidden for the new system.
    arrive(LATER, LATER_ADDR)
    root.update()
    first = window()
    arrive(SYSTEM, ADDR)
    root.update()
    check("6a second jump: the same hidden window, still hidden", window() is first and hidden())
    check("6b drawn for the new system", window().title().startswith(f"RhinoData - {SYSTEM}"),
          window().title())
    close(root)

    # 7. StartUp (EDMC started with the game running) builds it too.
    main._register.clear()
    journal(SYSTEM, {"event": "StartUp", "StarSystem": SYSTEM, "SystemAddress": ADDR})
    root.update()
    check("7 StartUp: a hidden RhinoData exists", hidden(), window() and window().state())

    # 8. Jump with the window open: one window, redrawn, not raised to topmost.
    opened(root)
    first = window()
    window().attributes("-topmost", False)
    arrive(LATER, LATER_ADDR)
    root.update()
    check("8 jump with the window open: same window, mapped, not topmost, new system",
          window() is first and scan.is_open() and not topmost()
          and window().title().startswith(f"RhinoData - {LATER}"), window().title())

    # 9. Close, then Open: a cold open works.
    close(root)
    shown, drawn = opened(root)
    check("9 Open after Close, no jump: a window, open, drawn", scan.is_open() and drawn >= 1,
          f"draws {drawn}")
    close(root)

    # 11. Judge, 2026-12-21: a body of the old system left in _state, a filter set, a jump: the
    #     open picked none ("Pick a body"). Body 2 holds the Platinum bookmark of check 3.
    arrive(LATER, LATER_ADDR)
    root.update()
    main._filter.set("Platinum")
    root.update()
    scan._state["body"] = f"{LATER} 1"
    arrive(SYSTEM, ADDR)
    root.update()
    opened(root)
    check("11 old system's body left, filter Platinum, jump: Open picks body 2",
          scan._panes.get("body") is not None and scan._panes["body"]["name"] == f"{SYSTEM} 2",
          scan._panes.get("body") and scan._panes["body"]["name"])
    main._filter.set(main.ALL_MATERIALS)
    root.update()
    close(root)

    # 12. Settings OK while hidden (dock, scale, materials are not in the stamp): dropped.
    arrive(LATER, LATER_ADDR)
    root.update()
    main.prefs_changed()
    root.update()
    check("12 settings changed while hidden: the hidden window is gone", window() is None)

    # 10. Standalone host: no hidden Toplevel.
    if window() is not None:
        close(root)
    host = tk.Toplevel(root)
    scan.host(host, None)
    try:
        arrive(SYSTEM, ADDR)
        root.update()
        tops = [w for w in root.winfo_children()
                if isinstance(w, tk.Toplevel) and w is not host and w.state() == "withdrawn"]
        check("10 standalone host: no hidden window built", not tops, tops)
    finally:
        scan.host(None, None)
        host.destroy()


inner_draw = scan._draw


def counted_draw():
    draws.append(1)
    return inner_draw()


scan._draw = counted_draw
tk.messagebox.showwarning = lambda title, text, **_: print(f"popup not shown: {title}")
minimap.config = main.config = Config({minimap.PANEL_KEY: True})
paths.journal_dir = lambda: OUT
coverage.clear_old_textures = lambda: None
spansh.fetch_async = lambda *args, **kwargs: None
status_json(Flags=0)
main.start(PLUGIN)
root = tk.Tk()
root.geometry("+20+20")
try:
    run(root)
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"{sum(ok for _n, ok, _d in results)}/{len(results)} passed")
print("\n".join(lines))
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
sys.exit(0 if results and all(ok for _n, ok, _d in results) else 1)
