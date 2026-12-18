"""E2E harness: own bookmark passive under its team bookmark, same spot 120 m (8.2.5). Checks and
blind spots: passive.md.

Run from the plugin folder:  py -3.13 rs_e2etest/passive_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure, 2 without a live db.
"""

import json
import math
import os
import sqlite3
import sys
import traceback
import types

import e2eout

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
LIVE_DB = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter", "db", "rhinospotter.db")
if not os.path.exists(LIVE_DB):
    sys.exit(2)
OUT = e2eout.fresh(__file__)
COPY = os.path.join(OUT, "live_copy.db")
src, dst = sqlite3.connect(f"file:{LIVE_DB}?mode=ro", uri=True), sqlite3.connect(COPY)
src.backup(dst)
src.close()
dst.close()
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)

import tkinter as tk                                                        # noqa: E402

from rs_core import cards, coverage, database, team, update, upload, yields  # noqa: E402
from rs_ui import main, minimap, scan                                       # noqa: E402

assert database.PATH.startswith(OUT), database.PATH
SYSTEM, ADDR, RADIUS = "E2E Passive", 2_870_514_689_419, 1_200_000.0        # m
LAT, LON = 10.0, 20.0
results = []


def check(name, ok, detail=""):
    results.append(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail != "" else ""))
    print(results[-1], flush=True)


def north(metres):
    return LAT + math.degrees(metres / RADIUS)


def plant(n, metres, mate=None, **more):
    """A row on body n, `metres` north; `mate`: a team bookmark with that server id. Its row id."""
    record = {"system": SYSTEM, "system_address": ADDR, "planet_name": f"{SYSTEM} {n}", "body_id": n,
              "planet_radius": RADIUS, "latitude": north(metres), "longitude": LON, "commodity": "Monazite",
              "rigs": 3, "amount": "High", "density": "Low", "location_index": 1, "commander": "E2E Me",
              "marked_at": "2026-12-01T10:00:00+00:00"}
    if mate:
        record.update(team=True, server_id=mate, commander="E2E Mate")
    record.update(more)
    with database.connect() as conn:
        row = database.write_bookmark(conn, record)
    database.changed()
    return row


def deposit(n, metres, server_id, **more):
    return {"id": server_id, "system": SYSTEM, "system_address": ADDR, "body": f"{SYSTEM} {n}", "body_id": n,
            "material": "Monazite", "location": 1, "latitude": north(metres), "longitude": LON,
            "planet_radius": RADIUS, "rigs": 3, "density": "Low", "amount": "High", "depleted": False,
            "marked_at": "2026-12-01T10:00:00Z", "spotted_by": "E2E Mate", **more}


def shown(n):
    """Row ids of body n as the RhinoData list gets them."""
    return sorted(r["id"] for r in cards.by_body(SYSTEM).get(f"{SYSTEM} {n}", []))


def raw(row):
    with sqlite3.connect(database.PATH) as conn:
        found = conn.execute("SELECT * FROM bookmarks WHERE id = ?", (row,)).fetchone()
    return found


def count():
    with sqlite3.connect(database.PATH) as conn:
        return conn.execute("SELECT count(*) FROM bookmarks").fetchone()[0]


def labels(widget):
    found = []
    for child in widget.winfo_children():
        if isinstance(child, tk.Label):
            found.append(str(child.cget("text")))
        found.extend(labels(child))
    return found


def part1(root):
    own, mate = plant(1, 0), plant(1, 119, mate=101)
    before = raw(own)
    check("1 own + team 119 m apart: only the team one listed", shown(1) == [mate], f"{shown(1)}")
    dots = minimap._bookmarks(SYSTEM, f"{SYSTEM} 1")
    check("1 minimap: one dot, the team one", [round(d[0], 6) for d in dots] == [round(north(119), 6)], len(dots))
    check("1 totals line and systems list count 1", scan._totals()[1] == 1
          and scan._bookmarked_systems() == [(SYSTEM, 1)] == scan._bookmarked_systems("monazite"),
          f"{scan._totals()} {scan._bookmarked_systems()} {scan._bookmarked_systems('monazite')}")
    check("1 reading (list, minimap, counts) leaves the own row as it was", raw(own) == before)

    both = {2: ("121 m", plant(2, 0), plant(2, 121, mate=102)),
            3: ("another material", plant(3, 0), plant(3, 10, mate=103, commodity="Ruby")),
            4: ("same-named body, other system address", plant(4, 0),
                plant(4, 10, mate=104, system_address=ADDR + 1)),
            5: ("two own ones", plant(5, 0), plant(5, 10)),
            6: ("two team ones", plant(6, 0, mate=105), plant(6, 10, mate=106)),
            7: ("team one flagged deleted on server", plant(7, 0),
                plant(7, 10, mate=107, deleted_on_server=True)),
            8: ("no radius on either", plant(8, 0, planet_radius=None),
                plant(8, 10, mate=108, planet_radius=None))}
    for n, (name, first, second) in both.items():
        check(f"2 {name}: both listed", shown(n) == [first, second], f"{shown(n)}")
    dots = minimap._bookmarks(SYSTEM, f"{SYSTEM} 2")
    planted = count()
    check("2 121 m: two dots on the minimap; counts leave out only the passive one of check 1",
          len(dots) == 2 and scan._totals()[1] == planted - 1
          and scan._bookmarked_systems() == [(SYSTEM, planted - 1)],
          f"{len(dots)} dots, {planted} rows, {scan._totals()[1]} counted")
    other = plant(9, 0), plant(10, 0, mate=109)
    check("2 another body: both listed", (shown(9), shown(10)) == ([other[0]], [other[1]]))
    _, second = plant(11, 0, planet_radius=None), plant(11, 50, mate=110)
    check("2 no radius on the own one: the team one's used", shown(11) == [second], f"{shown(11)}")

    status = {"BodyName": f"{SYSTEM} 1", "Latitude": LAT, "Longitude": LON, "PlanetRadius": RADIUS, "Altitude": 0}
    rows = count()
    got = yields.TALLY.refined(status, SYSTEM, "Monazite")
    yields.TALLY.flush()
    check("3 a ton on the own spot goes to the team one, no new row", count() == rows and got and got["id"] == mate and raw(own) == before
          and yields.totals(json.loads(raw(mate)[9])) == {"Monazite": 1}, got and got["id"])

    rows = count()
    main._card_token += 1
    main._render_card({**json.loads(before[9]), "rigs": 5, "amount": "Low"}, main._card_token)
    for _ in range(10):
        root.update()
    now = json.loads(raw(mate)[9])
    check("4 Bookmark press on the own spot: team one updated, own row the same, no new row",
          (now["rigs"], now["amount"]) == (5, "Low") and raw(own) == before and count() == rows,
          f"{now['rigs']} {now['amount']} rows {rows} -> {count()}")

    _, new, _ = team.apply([deposit(1, 119, 101, depleted=True, depleted_at="2026-12-17T10:00:00Z")])
    check("5 team deposit downloaded again, depleted: no new row, own row the same, own one still passive",
          new == 0 and raw(own) == before and shown(1) == [mate] and json.loads(raw(mate)[9]).get("depleted_at"),
          f"new {new} {shown(1)}")

    core = upload.UploadCore()
    sent = {b["id"] for b in core._get_new_bookmarks()}
    check("6 upload still sends the passive one", own in sent and len(sent) >= 8, f"{len(sent)} sent")

    team.apply([deposit(1, 119, 101, deleted=True)])
    check("7 team one flagged deleted by a download: own one listed again", own in shown(1), f"{shown(1)}")
    team.apply([deposit(1, 119, 101)])
    check("7 sent as live again: passive again", shown(1) == [mate], f"{shown(1)}")
    cards.delete(next(r for r in cards.for_system(SYSTEM) if r["id"] == mate))
    check("7 team one deleted here: own one back, row the same", shown(1) == [own] and raw(own) == before,
          f"{shown(1)}")

    own12, mate12 = plant(12, 0, server_id=201), plant(12, 50, mate=202)
    _, new, _ = team.apply([deposit(12, 0, 201, deleted=True)])
    now = json.loads(raw(mate12)[9])
    check("7b server reports the passive one's deposit deleted: team one not flagged, keeps its id, still shown",
          new == 0 and not now.get("deleted_on_server") and now["server_id"] == 202 and shown(12) == [mate12],
          f"new {new} flagged {now.get('deleted_on_server')} id {now['server_id']} {shown(12)}")
    flagged = both[7][2]
    team.remove_deleted()
    check("7b Remove bookmarks deleted on server: the flagged one of check 2 goes, this team one stays",
          raw(flagged) is None and raw(mate12) is not None)
    _, mate13 = plant(13, 0), plant(13, 50, mate=204)
    team.apply([deposit(13, 0, 205, deleted=True)])
    now = json.loads(raw(mate13)[9])
    check("7b the same, the passive one without a server id yet: team one not flagged, keeps its id",
          not now.get("deleted_on_server") and now["server_id"] == 204 and shown(13) == [mate13],
          f"flagged {now.get('deleted_on_server')} id {now['server_id']}")
    team.apply([deposit(12, 0, 201, depleted=True, depleted_at="2026-12-17T10:00:00Z")])
    check("7b its deposit sent live and depleted: the mark lands on it, not on the team one",
          json.loads(raw(own12)[9]).get("depleted_at") and not json.loads(raw(mate12)[9]).get("depleted_at")
          and shown(12) == [mate12])
    _, new, _ = team.apply([deposit(12, -100, 203)])
    check("7b new deposit 100 m from the passive one, 150 m from the team one: its own bookmark",
          new == 1 and len(shown(12)) == 2 and mate12 in shown(12), f"new {new} {shown(12)}")

    _, new, _ = team.apply([deposit(1, 110, 111)])
    check("8 new team deposit 110 m from the own one: merged, no second bookmark", new == 0 and shown(1) == [own],
          f"new {new}")
    rows = count()
    main._render_card({**json.loads(before[9]), "latitude": north(110), "rigs": 6}, main._card_token)
    root.update()
    check("8 Bookmark press 110 m away: this bookmark updated, no second one",
          count() == rows and json.loads(raw(own)[9])["rigs"] == 6, f"{rows} -> {count()}")


def expected_passive(records):
    """Own rows with a live team row on the same body name + material within 120 m, counted here by
    the spherical law of cosines, apart from the plugin's own distance."""
    gone = set()
    for own in records:
        for mate in records:
            if (own.get("team") or not mate.get("team") or mate.get("deleted_on_server")
                    or own["planet_name"] != mate["planet_name"] or own["commodity"] != mate["commodity"]):
                continue
            a, b = math.radians(own["latitude"]), math.radians(mate["latitude"])
            cosine = (math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b)
                      * math.cos(math.radians(mate["longitude"] - own["longitude"])))
            if math.acos(min(1.0, cosine)) * (own.get("planet_radius") or mate["planet_radius"]) <= 120:
                gone.add(own["id"])
    return gone


def part2(root):
    database.PATH = COPY
    database.changed()
    with sqlite3.connect(COPY) as conn:
        rows = conn.execute("SELECT id, data FROM bookmarks").fetchall()
    records = [{**json.loads(data), "id": id} for id, data in rows]
    by_body = {}
    for record in records:
        by_body.setdefault(record["planet_name"], []).append(record)
    gone = set().union(*(expected_passive(group) for group in by_body.values()))
    check("9 live copy: it has passive ones to test with", len(gone) > 0, f"{len(gone)} of {len(rows)} rows")
    listed = {r["id"] for s in {r["system"] for r in records} for r in cards.for_system(s)}
    check("9 live copy: exactly those are not listed", {r["id"] for r in records} - listed == gone,
          f"{len(records) - len(listed)} hidden")
    systems = scan._bookmarked_systems()
    check("9 systems list: every system still in, counts add up to the rest",
          {s for s, _ in systems} == {r["system"] for r in records}
          and sum(n for _, n in systems) == len(rows) - len(gone), f"{len(systems)} systems")

    body = next(r for r in records if r["id"] in gone)["planet_name"]
    system = next(r["system"] for r in by_body[body])
    main.journal_entry("E2E", False, system, None, {"event": "FSDJump", "StarSystem": system}, {})
    scan._state["body"], scan._state["view"] = body, "bookmarks"
    var = tk.StringVar()
    scan.show(root, main._register, main._sheet, None, variable=var, materials=(main.ALL_MATERIALS,))
    root.update()
    texts = labels(scan._window)
    drawn = sum(int(t.split(" deposit")[0]) for t in texts if " deposit" in t and t.split(" deposit")[0].isdigit())
    left = sum(r["id"] not in gone for r in by_body[body])
    check("10 window, body with passive ones: deposits in the location lines = the rest", drawn == left,
          f"{body}: {drawn} drawn, {left} expected, {len(by_body[body])} rows")
    want = f"{len(rows) - len(gone)} bookmarks"
    lines = [t.lstrip("▶▼ ").split("  ·  ")[0] for t in texts if "bookmark" in t]
    check("10 window: totals line counts the rest", want in lines, lines[:3])


coverage.clear_old_textures = lambda: None              # plugin folder, not under test
update.check_async = lambda callback: None              # no network
scan.spotmark.read_status = lambda: {}
upload.config = types.SimpleNamespace(get_str=lambda key, default="": default,
                                      get_bool=lambda key, default=False: default)
main.start(PLUGIN)
window = tk.Tk()
window.withdraw()
main.build(window)
main._cancel_landed()
for part in (part1, part2):
    try:
        part(window)
    except Exception:
        check(f"{part.__name__} ran to its end", False, traceback.format_exc())
window.destroy()

failed = sum(line.startswith("FAIL") for line in results)
results.append(f"\n{len(results) - failed}/{len(results)} passed")
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as report:
    report.write("\n".join(results) + "\n")
print(results[-1])
sys.exit(1 if failed else 0)
