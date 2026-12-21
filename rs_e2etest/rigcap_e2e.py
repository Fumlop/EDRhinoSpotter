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
    """Bookmark on body n, as 8.2.3 wrote it."""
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
    """Team deposit n as the server sends it."""
    return {"id": n, "system": SYSTEM, "body": f"{SYSTEM} {n}", "material": "Monazite", "location": 1,
            "latitude": float(n), "longitude": 5.0, "planet_radius": RADIUS, "rigs": rigs,
            "density": "High", "amount": "High", "depleted": False, "marked_at": "2026-12-01T10:00:00Z",
            "spotted_by": "E2E Mate", "rev": n}


# An 8.2.3 db: schema 2; team bookmarks 9 and 12 (downloaded, server_id 1 and 2), own 5.
with sqlite3.connect(database.PATH) as conn:
    conn.executescript(database.SCHEMA)
    for n, rigs, more in ((1, 9, {"team": True, "server_id": 1, "commander": "E2E Mate"}),
                          (2, 12, {"team": True, "server_id": 2, "commander": "E2E Mate"}),
                          (3, 5, {})):
        record = bookmark(n, rigs, **more)
        columns = [record.get(c) for c in database.BOOKMARK_COLUMNS] + [json.dumps(record)]
        conn.execute(f"INSERT INTO bookmarks ({', '.join(database.BOOKMARK_COLUMNS)}, data) "
                     f"VALUES ({', '.join('?' * (len(database.BOOKMARK_COLUMNS) + 1))})", columns)
    conn.execute("PRAGMA user_version = 2")
before = raw()

core = upload.UploadCore()
for mark in upload.rs_api.bookmarks():  # everything uploaded / noted before 8.2.4
    core._uploaded_bookmarks_checksums[str(mark["id"])] = core._get_bookmark_checksum(mark)

with database.connect() as first:
    try:
        first.execute("BEGIN")          # as migrate.run does on the first connection
        begun = "ok"
    except sqlite3.OperationalError as err:
        begun = str(err)
# Schema 2 -> SCHEMA_VERSION (8.7.0: table seen) adds a table and touches no bookmark row.
check("1 opening the 8.2.3 db: schema upgraded, rows unchanged, the caller's BEGIN works",
      version() == database.SCHEMA_VERSION and raw() == before and begun == "ok",
      f"{version()} {raw()} {begun}")

ids, _, _ = team.apply([deposit(1, 6), deposit(2, 6)])
check("2 the capped deposits downloaded again (6, team server 2.1.3): local 9 and 12 now 6",
      raw()[1] == raw()[2] == (6, 6) and ids, f"{raw()} {ids}")

ids, new, _ = team.apply([deposit(5, 9)])
check("3 new team deposit with 9 (server before 2.1.3): bookmark with 6", new == 1
      and raw().get(5) == (6, 6), f"new {new}, {raw().get(5)}")

again = [team.apply([deposit(5, 9)])[0] for _ in range(2)]
check("4 the same 9 downloaded twice more: no change written", again == [set(), set()], f"{again}")

team.apply([deposit(1, 5)])
check("5 server 5 under local 6: local stays 6 (rigs = max kept)", raw()[1] == (6, 6), f"{raw()[1]}")

with database.connect() as conn:
    database.write_bookmark(conn, bookmark(6, 13))
check("6 a bookmark saved with 13 (share code, import, any writer): stored as 6",
      raw().get(6) == (6, 6), f"{raw().get(6)}")

sent = sorted(b["body"] for b in core._get_new_bookmarks())
check("7 upload: only the new own body 6; team bookmarks 1, 2, 5 lowered or new, own 3 unchanged: not",
      sent == [f"{SYSTEM} 6"], f"{sent}")
on_cards = sorted(r.get("rigs") or 0 for r in cards.for_system(SYSTEM))
check("7 the panel's records (cards.for_system) read 6 at most", max(on_cards) == 6, f"{on_cards}")

failed = sum(line.startswith("FAIL") for line in results)
results.append(f"\n{len(results) - failed}/{len(results)} passed")
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as report:
    report.write("\n".join(results) + "\n")
print(results[-1])
sys.exit(1 if failed else 0)
