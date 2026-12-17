"""E2E: bookmark rigs at most 6 (8.2.4). Checks and blind spots: rigcap.md.

Run from the plugin folder:  py -3.13 rs_e2etest/rigcap_e2e.py
LOCALAPPDATA points at rs_e2etest/out/<harness>/ before rs_core loads; the db there is built as an
8.2.3 db (schema 2). Writes report.txt there. Exit 1 on FAIL.
"""

import json
import os
import sqlite3
import sys
import types

import e2eout

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = e2eout.fresh(__file__)
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, os.path.dirname(HERE))

from rs_core import cards, database, team, upload     # noqa: E402

assert database.PATH.startswith(OUT), database.PATH
SYSTEM, RADIUS = "E2E Rigcap", 1_500_000.0
results = []
upload.config = types.SimpleNamespace(get_str=lambda key, default="": default,
                                      get_bool=lambda key, default=False: default)


def check(name, ok, detail=""):
    results.append(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail else ""))
    print(results[-1], flush=True)


def bookmark(n, rigs, **more):
    """Own bookmark on body n, as 8.2.3 wrote it."""
    return {"system": SYSTEM, "planet_name": f"{SYSTEM} {n}", "commodity": "Monazite", "rigs": rigs,
            "location_index": 1, "latitude": float(n), "longitude": 5.0, "planet_radius": RADIUS,
            "amount": "High", "density": "High", "marked_at": "2026-12-01T10:00:00+00:00",
            "commander": "E2E Me", **more}


def raw():
    """{body number: (rigs column, rigs in data)} straight from the file."""
    with sqlite3.connect(database.PATH) as conn:
        rows = conn.execute("SELECT planet_name, rigs, data FROM bookmarks").fetchall()
    return {int(name.split()[-1]): (rigs, json.loads(data).get("rigs")) for name, rigs, data in rows}


def version():
    with sqlite3.connect(database.PATH) as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def deposit(n, rigs):
    """Team deposit n as a team server before 2.1.3 sends it."""
    return {"id": n, "system": SYSTEM, "body": f"{SYSTEM} {n}", "material": "Monazite", "location": 1,
            "latitude": float(n), "longitude": 5.0, "planet_radius": RADIUS, "rigs": rigs,
            "density": "High", "amount": "High", "depleted": False, "marked_at": "2026-12-01T10:00:00Z",
            "spotted_by": "E2E Mate", "rev": n}


# An 8.2.3 db: schema 2, rigs 9, 12, 5 and none, column and data alike.
with sqlite3.connect(database.PATH) as conn:
    conn.executescript(database.SCHEMA)
    for n, rigs in ((1, 9), (2, 12), (3, 5), (4, None)):
        record = bookmark(n, rigs)
        columns = [record.get(c) for c in database.BOOKMARK_COLUMNS] + [json.dumps(record)]
        conn.execute(f"INSERT INTO bookmarks ({', '.join(database.BOOKMARK_COLUMNS)}, data) "
                     f"VALUES ({', '.join('?' * (len(database.BOOKMARK_COLUMNS) + 1))})", columns)
    conn.execute("PRAGMA user_version = 2")
before = raw()

with database.connect():                # first open (rs_api reads read-only, without it)
    pass
after = raw()
core = upload.UploadCore()
for mark in upload.rs_api.bookmarks():  # all uploaded before; body 1 with the 9 it had then
    old = {**mark, "rigs": 9} if mark["body"] == f"{SYSTEM} 1" else mark
    core._uploaded_bookmarks_checksums[str(mark["id"])] = core._get_bookmark_checksum(old)

check("1 first open: 9 and 12 stored as 6 in the column and in data; 5 and none unchanged",
      before == {1: (9, 9), 2: (12, 12), 3: (5, 5), 4: (None, None)}
      and after == {1: (6, 6), 2: (6, 6), 3: (5, 5), 4: (None, None)}, f"{before} -> {after}")

with database.connect():
    pass
check("2 schema 3 after the first open; a second open changes nothing",
      version() == database.SCHEMA_VERSION == 3 and raw() == after, f"{version()} {raw()}")

ids, new, _ = team.apply([deposit(5, 9)])
stored = raw().get(5)
check("3 team deposit with 9 (server before 2.1.3): new bookmark with 6", new == 1 and stored == (6, 6),
      f"new {new}, {stored}")

again = [team.apply([deposit(5, 9)])[0] for _ in range(2)]
check("4 the same 9 downloaded twice more: no change written", again == [set(), set()], f"{again}")

team.apply([deposit(1, 5)])             # also sets server_id: the row is written once
check("5 server 5 under local 6: local stays 6 (rigs = max kept)", raw()[1] == (6, 6), f"{raw()[1]}")

with database.connect() as conn:
    database.write_bookmark(conn, bookmark(6, 13))
check("6 a bookmark saved with 13 (share code, import, any writer): stored as 6", raw().get(6) == (6, 6),
      f"{raw().get(6)}")

sent = [b["body"] for b in core._get_new_bookmarks()]
check("7 upload: body 1 (capped 9 -> 6 after its upload) and the new body 6 sent; 2-4 (uploaded, "
      "unchanged since) and 5 (teammate's) not", sorted(sent) == [f"{SYSTEM} 1", f"{SYSTEM} 6"],
      f"{sent}")
on_cards = sorted(r.get("rigs") or 0 for r in cards.for_system(SYSTEM))
check("7 the panel's records (cards.for_system) read 6 at most", max(on_cards) == 6, f"{on_cards}")

failed = sum(line.startswith("FAIL") for line in results)
results.append(f"\n{len(results) - failed}/{len(results)} passed")
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as report:
    report.write("\n".join(results) + "\n")
print(results[-1])
sys.exit(1 if failed else 0)
