"""E2E harness: a teammate's map on a body without bookmark, seen or scan (issue 85). Checks and
blind spots: teamonly.md.

Run from the plugin folder:  python rs_e2etest/teamonly_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; a fresh db, made-up system.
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

from rs_core import coverage, database, spansh, store, teammaps   # noqa: E402
from rs_ui import main, scan                             # noqa: E402

assert database.PATH.startswith(DATA), database.PATH

SYSTEM, ADDRESS = "Oxu Teamonly AB-C d1-2", 9_876_543_210
SCANNED = f"{SYSTEM} 1 a"     # journal Scan first, then Spansh: Spansh's radius fills in
SPANSHED = f"{SYSTEM} 2 b"    # known from Spansh only
NOTHING = f"{SYSTEM} 3 c"     # neither: listed, not drawn
OWN = f"{SYSTEM} 4 d"         # only an own ("mine") set: not listed
RADIUS_KM = {SCANNED: 2000.0, SPANSHED: 1500.5}

results = []
dumps = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def entry(event, **fields):
    main.journal_entry("CMDR Test", False, SYSTEM, None, dict(event=event, **fields), {})
    root.update()


def scan_line(body, body_id):
    entry("Scan", ScanType="Detailed", BodyName=body, BodyID=body_id, StarSystem=SYSTEM,
          SystemAddress=ADDRESS, Landable=True, PlanetClass="Rocky body", Volcanism="",
          SurfaceGravity=1.2, DistanceFromArrivalLS=120.0, Radius=1_999_000.0)


def team_only(body):
    """The 'team map N' maps teammaps draws on `body`."""
    return [(name, data) for name, data in teammaps.maps(body, system_address=ADDRESS)
            if data.get("team_only")]


def listed():
    """{body name: rail ground} over every rail ground, folded ones too."""
    return {e["name"]: ground for ground, section in scan._grounds.items() for e in section.entries}


def radius_of(body):
    return next((b.get("radius") for b in main._register.bodies() if b["name"] == body), None)


coverage.clear_old_textures = lambda: None               # plugin folder, not under test
scan.spotmark.read_status = lambda: {}                   # no live Status.json
main.start(PLUGIN)
root = tk.Tk()
root.withdraw()
var = tk.StringVar()

try:
    entry("FSDJump", StarSystem=SYSTEM, SystemAddress=ADDRESS)
    scan_line(SCANNED, 11)
    sets = [{"system": SYSTEM, "body": body, "commander": "CMDR Mate", "system_address": ADDRESS,
             "first_rev": 1, "rev": 1, "points": [[12.5, 40.0], [12.51, 40.02]], "centres": []}
            for body in (SCANNED, SPANSHED, NOTHING)]
    sets.append(dict(sets[0], body=OWN, commander="CMDR Test", mine=True))
    written = teammaps.apply(sets)
    check("0 three teammates' sets written (the own one not counted)", written == 3, written)

    # 1: before Spansh's answer no radius anywhere: nothing drawn (as in 9.0.0)
    check("1 no Spansh answer: no team map on any of the three",
          not any(team_only(b) for b in (SCANNED, SPANSHED, NOTHING)),
          {b: len(team_only(b)) for b in (SCANNED, SPANSHED, NOTHING)})

    # 2: rail lists the two bodies the register lacks, ground None (fails on 9.0.0)
    scan.show(root, main._register, main._sheet, None, variable=var,
              materials=(main.ALL_MATERIALS, "Platinum"))
    root.update()
    rail = listed()
    dumps.append(f"--- 2 rail: {rail}")
    check("2 rail lists the team-map-only bodies, ground None; not the own-set-only one",
          rail.get(SPANSHED, "x") is None and rail.get(NOTHING, "x") is None and SCANNED in rail
          and OWN not in rail, repr(rail))

    # 3: under a material filter they stay out (a map carries no material)
    scan._window.destroy()
    root.update()
    scan.show(root, main._register, main._sheet, "Platinum", variable=var,
              materials=(main.ALL_MATERIALS, "Platinum"))
    root.update()
    rail = listed()
    check("3 material filter: team-map-only bodies not listed",
          SPANSHED not in rail and NOTHING not in rail, repr(rail))
    scan._window.destroy()
    root.update()

    # 4: Spansh's dump radius (km) -> m on the body (to_bodies)
    dump = {"system": {"name": SYSTEM, "bodies": [
        {"name": name, "type": "Planet", "subType": "Rocky body", "isLandable": True,
         "bodyId": body_id, "gravity": 0.12, "distanceToArrival": 120.0 + body_id,
         "radius": RADIUS_KM[name]}
        for name, body_id in ((SCANNED, 11), (SPANSHED, 12))]}}
    found = spansh.to_bodies(dump, ADDRESS)
    got = {b["name"]: b.get("radius") for b in found}
    check("4 to_bodies: radius km * 1000 = m",
          got == {name: km * 1000.0 for name, km in RADIUS_KM.items()}, repr(got))

    # 5: the honk's answer handed over as main does it
    main._add_spansh(SYSTEM, ADDRESS, (found, 2))        # flushes store.Debounced itself
    root.update()
    check("5 Spansh-only body carries Spansh's radius",
          radius_of(SPANSHED) == 1_500_500.0, radius_of(SPANSHED))
    check("5 scanned body: Spansh's radius filled in, the journal's fields kept",
          radius_of(SCANNED) == 2_000_000.0
          and next(b for b in main._register.bodies() if b["name"] == SCANNED)["gravity"] == 1.2,
          radius_of(SCANNED))

    # 6: drawn with that radius (fails on 9.0.0)
    for body in (SCANNED, SPANSHED):
        maps = team_only(body)
        check(f"6 {body[len(SYSTEM) + 1:]}: one team map at Spansh's radius",
              len(maps) == 1 and maps[0][1]["radius"] == radius_of(body),
              [(name, data.get("radius")) for name, data in maps])
    check("6 no radius at all: still none drawn", team_only(NOTHING) == [], len(team_only(NOTHING)))

    # 7: a journal Scan after the answer keeps Spansh's radius, on disk too
    scan_line(SCANNED, 11)
    main._writes.flush()
    cached = {b["name"]: b.get("radius") for b in store.load(SYSTEM)}
    check("7 rescan keeps the radius, register and db",
          radius_of(SCANNED) == 2_000_000.0 and cached.get(SCANNED) == 2_000_000.0
          and cached.get(SPANSHED) == 1_500_500.0, repr(cached))
    check("7 still drawn after the rescan", len(team_only(SCANNED)) == 1, len(team_only(SCANNED)))
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    root.destroy()

failed = [r for r in results if not r[1]]
lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"\n{len(results) - len(failed)}/{len(results)} passed\n")
report = "\n".join(lines + dumps)
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write(report + "\n")
print(report)
print(os.path.join(OUT, "report.txt"))
sys.exit(1 if failed else 0)
