"""E2E harness: the mouse wheel over a RhinoData list shorter than its pane. Checks and blind
spots: wheel.md.

Run from the plugin folder:  python rs_e2etest/wheel_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; a fresh db, made-up systems.
"""

import os
import e2eout
import sys
import traceback

sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
DATA = os.path.join(OUT, "localappdata")
os.makedirs(os.path.join(DATA, "RhinoSpotter", "db"))
os.environ["LOCALAPPDATA"] = DATA
sys.path.insert(0, PLUGIN)

import tkinter as tk                                     # noqa: E402

from rs_core import coverage, database                   # noqa: E402
from rs_ui import main, scan                             # noqa: E402

assert database.PATH.startswith(DATA), database.PATH

SHORT, LONG = "Oxu Wheel AB-C d1-2", "Oxu Wheel AB-C d1-3"
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def arrive(system, count):
    main.journal_entry("CMDR Test", False, system, None,
                       {"event": "FSDJump", "StarSystem": system, "SystemAddress": count}, {})
    for n in range(count):
        main.journal_entry("CMDR Test", False, system, None, {
            "event": "Scan", "ScanType": "Detailed", "BodyName": f"{system} {n + 1} a",
            "BodyID": n + 1, "StarSystem": system, "SystemAddress": count, "Landable": True,
            "PlanetClass": "Rocky body", "Volcanism": "", "SurfaceGravity": 1.0,
            "DistanceFromArrivalLS": 100.0 + n}, {})
    root.update()


def rail():
    """The rail list's canvas, after the window has its size."""
    root.update()
    return scan._canvases["rail"]


def wheel(canvas, delta, times):
    """`times` wheel notches over `canvas`, as Tk delivers them: <Enter>, then the bind_all."""
    canvas.event_generate("<Enter>")
    for _ in range(times):
        root.event_generate("<MouseWheel>", delta=delta, x=10, y=10, when="now")
        root.update()
    return canvas.canvasy(0)


coverage.clear_old_textures = lambda: None               # plugin folder, not under test
scan.spotmark.read_status = lambda: {}                   # no live Status.json
main.start(PLUGIN)
root = tk.Tk()
root.withdraw()
var = tk.StringVar()

try:
    # 1: a short rail (2 bodies) stays at its top on wheel-up and wheel-down
    arrive(SHORT, 2)
    scan.show(root, main._register, main._sheet, None, variable=var,
              materials=(main.ALL_MATERIALS,))
    canvas = rail()
    first, last = canvas.yview()
    check("1 short rail fits its pane", (first, last) == (0.0, 1.0),
          f"yview {first:.2f}-{last:.2f}, pane {canvas.winfo_height()} px")
    up = wheel(canvas, 120, 5)
    down = wheel(canvas, -120, 5)
    check("1 5 notches up, 5 down: the rows stay at 0 px", up == 0 and down == 0,
          f"up {up:.0f} px, down {down:.0f} px")

    # 2: control, the unguarded call slides it (what 9.0.0 did)
    canvas.yview_scroll(-5, "units")
    root.update()
    slid = canvas.canvasy(0)
    check("2 control: yview_scroll on the short rail slides it", slid < 0, f"{slid:.0f} px")
    canvas.yview_moveto(0.0)
    scan._window.destroy()
    root.update()

    # 3: a long rail (60 bodies, Open all) still scrolls
    arrive(LONG, 60)
    scan.show(root, main._register, main._sheet, None, variable=var,
              materials=(main.ALL_MATERIALS,))
    root.update()
    if scan._panes["rail_fold"].cget("text") == "Open all":   # one ground: already open
        scan._panes["rail_fold"].invoke()
    canvas = rail()
    first, last = canvas.yview()
    down = wheel(canvas, -120, 3)
    check("3 long rail: 3 notches down scroll it", last < 1.0 and down > 0,
          f"yview {first:.2f}-{last:.2f}, {down:.0f} px, {len(main._register)} bodies, "
          f"region {canvas.cget('scrollregion')}, pane {canvas.winfo_height()} px, "
          f"open {scan._state['grounds']}")
    back = wheel(canvas, 120, 10)
    check("3 and 10 up bring it back to 0 px", back == 0, f"{back:.0f} px")
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    root.destroy()

failed = [r for r in results if not r[1]]
lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"\n{len(results) - len(failed)}/{len(results)} passed\n")
report = "\n".join(lines)
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write(report + "\n")
print(report)
print(os.path.join(OUT, "report.txt"))
sys.exit(1 if failed else 0)
