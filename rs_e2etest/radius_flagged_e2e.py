"""E2E harness: team download matched by the body's radius, and bookmarks deleted on the
server kept out of tons and the Bookmark press (8.2.1). Checks and blind spots: radius_flagged.md.

Run from the plugin folder:  python rs_e2etest/radius_flagged_e2e.py
Writes rs_e2etest/out/<timestamp>/report.txt. Exit code 1 on a failure.
"""

import math
import os
import subprocess
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SYSTEM, ADDR = "HIP 37645", 2_870_514_689_419
RADIUS = 1_200_000.0                    # m
LAT, LON = -10.48763, 21.49148
BODY, BODY2, BODY3, BODY4 = (f"{SYSTEM} {n}" for n in ("4 a", "5 b", "6 c", "7 d"))


def north(metres, lat=LAT, radius=RADIUS):
    return lat + math.degrees(metres / radius)


def child():
    sys.path.insert(0, PLUGIN)
    import tkinter as tk
    from rs_core import cards, coverage, database, team, yields
    from rs_ui import main
    assert database.PATH.startswith(os.environ["LOCALAPPDATA"]), database.PATH
    coverage.clear_old_textures = lambda: None
    from rs_core import update
    update.check_async = lambda callback: None          # no network
    main.start(PLUGIN)
    root = tk.Tk()
    root.withdraw()
    main.build(root)
    main._cancel_landed()
    fails = []

    def check(name, ok, detail=""):
        print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"  ({detail})" if detail else ""))
        if not ok:
            fails.append(f"{name} {detail}")

    def spot(material, body=BODY, lat=LAT, rigs=5, amount="High"):
        return {"system": SYSTEM, "planet_name": body, "planet_radius": RADIUS, "latitude": lat,
                "longitude": LON, "heading": 90, "commodity": material, "rigs": rigs, "amount": amount,
                "density": "Low", "location_index": 1, "commander": "E2E",
                "marked_at": datetime.now().isoformat()}

    def press(mark):
        main._card_token += 1
        main._render_card(mark, main._card_token)
        for _ in range(10):
            root.update()
        return main._status.cget("text") if main._status is not None else ""

    def deposit(server_id, lat, body=BODY, material="Monazite", radius=None, **extra):
        found = {"id": server_id, "system": SYSTEM, "system_address": ADDR, "body": body, "material": material,
                 "location": 1, "latitude": lat, "longitude": LON, "rigs": 3, "amount": "High",
                 "density": "Low", "depleted": False, "marked_at": "2026-12-01T10:00:00Z", "spotted_by": "Mate"}
        if radius:
            found["planet_radius"] = radius
        found.update(extra)
        return found

    def rows(body=None):
        return sorted((r for r in cards.for_system(SYSTEM) if body is None or r["planet_name"] == body),
                      key=lambda r: r["id"])

    def by_id(row_id):
        return next((r for r in rows() if r["id"] == row_id), None)

    def plant(body, lat, server_id, flagged=False):
        """A team bookmark written straight into the db (two within 100 m cannot be made otherwise)."""
        record = {"system": SYSTEM, "planet_name": body, "planet_radius": RADIUS, "latitude": lat,
                  "longitude": LON, "commodity": "Monazite", "rigs": 3, "amount": "High", "density": "Low",
                  "location_index": 1, "team": True, "server_id": server_id, "commander": "Mate",
                  "marked_at": "2026-12-01T10:00:00+00:00"}
        if flagged:
            record["deleted_on_server"] = True
        with database.connect() as conn:
            row_id = database.write_bookmark(conn, record)
        database.changed()
        return row_id

    def ton(body, lat):
        status = {"BodyName": body, "Latitude": lat, "Longitude": LON, "PlanetRadius": RADIUS, "Altitude": 0}
        got = yields.TALLY.refined(status, SYSTEM, "Monazite")
        yields.TALLY.flush()
        return got

    print("A. download without radius, matched through a bookmark of the body")
    press(spot("Monazite"))
    own = rows(BODY)[0]
    ids, new, _ = team.apply([deposit(501, north(40))])
    check("A1 40 m, no radius on the deposit: merged into the bookmark (radius of the body), no new one",
          new == 0 and ids == {own["id"]} and by_id(own["id"]).get("server_id") == 501, f"new {new} ids {ids}")
    _, new, _ = team.apply([deposit(502, north(150))])
    check("A2 150 m away: a new bookmark", new == 1, f"new {new}")
    _, new, _ = team.apply([deposit(503, north(40), material="Ruby")])
    check("A3 40 m, another material: a new bookmark", new == 1, f"new {new}")
    _, new, _ = team.apply([deposit(504, north(40), system_address=ADDR + 1)])
    check("A4 40 m, same body name in another system (address): a new bookmark", new == 1, f"new {new}")

    print("B. no radius anywhere on the body; radius filled by a download")
    _, new, _ = team.apply([deposit(601, 5.0, body=BODY2), deposit(602, north(40, 5.0), body=BODY2)])
    check("B1 two deposits 40 m apart, no radius on the body: two bookmarks", new == 2, f"new {new}")
    first = rows(BODY2)[0]
    team.apply([deposit(601, 5.0, body=BODY2, radius=900_000.0)])
    check("B2 the same deposit with planet_radius: filled on the bookmark",
          by_id(first["id"]).get("planet_radius") == 900_000.0, by_id(first["id"]).get("planet_radius"))
    team.apply([deposit(601, 5.0, body=BODY2, radius=950_000.0)])
    check("B3 another radius from the server: the bookmark's kept",
          by_id(first["id"]).get("planet_radius") == 900_000.0, by_id(first["id"]).get("planet_radius"))

    print("C. kept bookmark K and one deleted on the server F, 30 m apart")
    kept = plant(BODY3, LAT, 701)
    gone = plant(BODY3, north(30), 702)
    _, new, _ = team.apply([deposit(702, north(30), body=BODY3, radius=RADIUS, deleted=True)])
    check("C1 deleted deposit: F flagged, K not, no new bookmark",
          new == 0 and by_id(gone).get("deleted_on_server") and not by_id(kept).get("deleted_on_server"),
          f"new {new} F {by_id(gone).get('deleted_on_server')} K {by_id(kept).get('deleted_on_server')}")
    got = ton(BODY3, north(30))
    check("C2 a ton refined on F's spot: booked on K, not on F",
          got is not None and got["id"] == kept and yields.totals(by_id(kept)) == {"Monazite": 1}
          and not yields.totals(by_id(gone)), f"got {got and got['id']} K {yields.totals(by_id(kept))} "
          f"F {yields.totals(by_id(gone))}")
    before_f = by_id(gone)
    said = press(spot("Monazite", body=BODY3, lat=north(30), rigs=7, amount="Low"))
    check("C3 Bookmark press on F's spot: K updated (rigs 7, Low), F unchanged, no new bookmark",
          (by_id(kept).get("rigs"), by_id(kept).get("amount")) == (7, "Low") and by_id(gone) == before_f
          and len(rows(BODY3)) == 2, f"{said} | K {by_id(kept).get('rigs')} {by_id(kept).get('amount')}")
    _, new, _ = team.apply([deposit(702, north(30), body=BODY3, radius=RADIUS, deleted=True),
                            deposit(701, LAT, body=BODY3, radius=RADIUS)])
    check("C4 both deposits downloaded again: F still flagged, K not, no new bookmark",
          new == 0 and by_id(gone).get("deleted_on_server") and not by_id(kept).get("deleted_on_server"), f"new {new}")
    removed = team.remove_deleted()
    check("C5 Remove bookmarks deleted on server: F gone, K stays",
          removed == 1 and by_id(gone) is None and by_id(kept) is not None, f"removed {removed}")

    print("D. only a flagged bookmark G near")
    lone = plant(BODY4, LAT, 801, flagged=True)
    got = ton(BODY4, LAT)
    check("D1 a ton on G's spot: not booked (no bookmark to take it)",
          got is None and not yields.totals(by_id(lone)), f"got {got and got['id']}")
    before_g = by_id(lone)
    press(spot("Monazite", body=BODY4, rigs=8))
    check("D2 Bookmark press on G's spot: a new bookmark, G unchanged",
          len(rows(BODY4)) == 2 and by_id(lone) == before_g, f"{len(rows(BODY4))} rows")

    root.destroy()
    print(f"\nfails {len(fails)}")
    for line in fails:
        print("FAIL " + line)
    return 1 if fails else 0


def main():
    out = os.path.join(HERE, "out", datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out)
    env = dict(os.environ, LOCALAPPDATA=out, PYTHONIOENCODING="utf-8")
    run = subprocess.run([sys.executable, os.path.abspath(__file__), "--child"], cwd=PLUGIN,
                         env=env, capture_output=True, text=True, encoding="utf-8")
    report = run.stdout.splitlines()
    if run.stderr.strip():
        report.append(run.stderr.strip())
    report.append(f"\nresult: {'PASS' if run.returncode == 0 else 'FAIL'}")
    text = "\n".join(report)
    with open(os.path.join(out, "report.txt"), "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    print(text)
    print(out)
    return run.returncode


if __name__ == "__main__":
    if "--child" in sys.argv:
        raise SystemExit(child())
    raise SystemExit(main())
