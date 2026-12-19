"""E2E harness: Location filled in when the game or EDMC starts with you already on the ground.
Checks and blind spots: sitting.md.

Run from the plugin folder:  py -3.13 rs_e2etest/headless.py sitting
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db starts empty.
"""

import json
import math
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

from rs_core import database, paths                      # noqa: E402
from rs_ui import main                                   # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, BODY, OTHER = "E2E Sitting", "E2E Sitting 1 a", "E2E Sitting 2 b"
RADIUS = 600_000.0
LAT, LON = 10.0, 20.0
IN_SRV, LANDED = 0x4000000 | 0x200000, 0x1000000 | 0x200000 | 0x2
POLL_MS = 100
WAIT_S = 1.0             # ten polls

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def north(metres):
    return LAT + math.degrees(metres / RADIUS)


def write(data):
    path = os.path.join(JOURNALS, "Status.json")
    with open(path + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(path + ".tmp", path)


def stand(metres=0, altitude=0, body=BODY, flags=IN_SRV):
    """Status.json: `metres` north of the place the bookmarks are measured from."""
    write({"Flags": flags, "BodyName": body, "Latitude": north(metres), "Longitude": LON,
           "Altitude": altitude, "PlanetRadius": RADIUS, "Heading": 0})


def menu():
    """Game at its menu or in space: no body. Loc emptied, as after a start."""
    write({"Flags": 0})
    pump()
    main._loc.set("")


def pump(seconds=WAIT_S):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.02)


def journal(event, **entry):
    main.journal_entry("E2E", False, SYSTEM, None, {"event": event, **entry}, {})


def started(metres=0, body=BODY, in_srv=True):
    """The Location event as the game writes it at a start on the ground."""
    journal("Location", Docked=False, InSRV=in_srv, Latitude=north(metres), Longitude=LON,
            StarSystem=SYSTEM, SystemAddress=1234567, Body=body, BodyID=7, BodyType="Planet")


def bookmark(metres, index, body):
    return {"system": SYSTEM, "planet_name": body, "commodity": "Monazite", "rigs": 3,
            "location_index": index, "latitude": north(metres), "longitude": LON,
            "planet_radius": RADIUS, "marked_at": "3311-05-14T18:40:00"}


def run():
    # 3: the body is in Status.json seconds before EDMC names the system
    stand()
    pump()
    before = main._loc.get()
    started()
    pump()
    check("3 Status.json first, then the Location event: 29",
          (before, main._loc.get()) == ("", "29"), (before, main._loc.get()))

    menu()
    stand()
    started()
    pump()
    check("1 game started in the SRV, loc 29 is 2.1 km away: 29", main._loc.get() == "29",
          main._loc.get())

    menu()
    stand(flags=LANDED)
    started(in_srv=False)
    pump()
    check("1 game started in the ship, landed: 29", main._loc.get() == "29", main._loc.get())

    menu()
    stand(2600)                         # loc 26 is 100 m away, loc 29 500 m
    started(2600)
    pump()
    check("1 two locations near: the nearer one, 26", main._loc.get() == "26", main._loc.get())

    main._loc.set("")
    pump()
    check("5 number deleted by hand: stays empty", main._loc.get() == "", main._loc.get())

    menu()
    stand()
    journal("StartUp")
    pump()
    check("2 EDMC started after the game (StartUp): 29", main._loc.get() == "29", main._loc.get())

    main._loc.set("7")
    journal("StartUp")
    pump()
    check("4 a typed number stays", main._loc.get() == "7", main._loc.get())

    menu()
    stand(-1000)                        # 3.1 km from loc 29
    started(-1000)
    pump()
    far = main._loc.get()
    menu()
    stand(-800)                         # 2.9 km
    started(-800)
    pump()
    check("6 nearest bookmark 3.1 km away: empty; 2.9 km: 29", (far, main._loc.get()) == ("", "29"),
          (far, main._loc.get()))

    menu()
    write({"Flags": IN_SRV, "BodyName": BODY})      # loading: the body, no place yet
    started()
    pump()
    early = main._loc.get()
    stand()
    pump()
    check("3 Status.json without a place at first: filled when it has one",
          (early, main._loc.get()) == ("", "29"), (early, main._loc.get()))

    menu()
    stand(body=OTHER)
    started(body=OTHER)
    pump()
    check("9 the bookmark near has loc 0: empty", main._loc.get() == "", main._loc.get())

    menu()
    stand(altitude=900)
    started()
    pump()
    flying = main._loc.get()
    stand()
    pump()
    down = main._loc.get()
    journal("Touchdown", Body=BODY, Latitude=LAT, Longitude=LON)
    check("7 empty in flight and until Touchdown, then 29",
          (flying, down, main._loc.get()) == ("", "", "29"), (flying, down, main._loc.get()))

    journal("Liftoff", PlayerControlled=True)
    stand(altitude=20)
    pump()
    check("8 after Liftoff, still low: empty", main._loc.get() == "", main._loc.get())


root = tk.Tk()
root.withdraw()
errors = []
root.report_callback_exception = lambda *exc: errors.append(
    "".join(traceback.format_exception(*exc)))
paths.journal_dir = lambda: JOURNALS
main.LANDED_POLL_MS = POLL_MS
try:
    write({"Flags": 0})
    with database.connect() as conn:
        for row in (bookmark(2100, 29, BODY), bookmark(2500, 26, BODY), bookmark(100, 0, OTHER)):
            database.write_bookmark(conn, row)
    main.start(PLUGIN)
    main.build(root).pack()
    run()
except Exception:
    check("ran to the end", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

check("no Tk callback error", not errors, errors[:1])
failed = [r for r in results if not r[1]]
lines = [f"{'PASS' if ok else 'FAIL'}  {name}  [{detail}]" for name, ok, detail in results]
lines.append(f"{len(results) - len(failed)}/{len(results)} passed")
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
print("\n".join(lines))
sys.exit(1 if failed else 0)
