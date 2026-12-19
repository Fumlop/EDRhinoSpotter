"""E2E: which team bookmarks are uploaded. Checks and blind spots: team_upload.md.

Run from the plugin folder:  py -3.13 rs_e2etest/team_upload_e2e.py
LOCALAPPDATA points at rs_e2etest/out/<harness>/ before rs_core loads; the db starts empty.
Writes report.txt there. Exit 1 on FAIL.
"""

import datetime
import http.server
import json
import os
import e2eout
import sys
import threading
import types

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = e2eout.fresh(__file__)
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, os.path.dirname(HERE))

from rs_core import cards, database, team, upload, yields     # noqa: E402

assert database.PATH.startswith(OUT), database.PATH
SYSTEM, RADIUS = "E2E Team", 1_500_000.0
received, results = [], []


class Recorder(http.server.BaseHTTPRequestHandler):
    """Stores each POST's deposits; answers 200 {"status": "ok"}."""

    def do_POST(self):
        received.extend(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["deposits"])
        answer = b'{"status": "ok"}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *args):
        pass


server = http.server.HTTPServer(("127.0.0.1", 0), Recorder)
threading.Thread(target=server.serve_forever, daemon=True).start()
values = {upload.UPLOAD_URL_KEY: f"http://127.0.0.1:{server.server_port}/submit",
          upload.UPLOAD_ACCESS_KEY_KEY: "e2e-key"}
upload.config = types.SimpleNamespace(get_str=lambda key, default="": values.get(key, default),
                                      get_bool=lambda key, default=False: default)


def check(name, ok, detail=""):
    results.append(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail else ""))
    print(results[-1], flush=True)


def ago(days):
    moment = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    return moment.isoformat(timespec="seconds")


def deposit(n, days=None, by="E2E Mate"):
    """Team deposit `n` as the server sends it, depleted `days` d ago."""
    return {"id": n, "system": SYSTEM, "body": f"{SYSTEM} {n}", "material": "Monazite", "location": 1,
            "latitude": float(n), "longitude": 5.0, "planet_radius": RADIUS, "rigs": 5, "density": "High",
            "amount": "High", "depleted": days is not None, "depleted_at": ago(days) if days else None,
            "depleted_by": by if days else None, "marked_at": ago(60), "spotted_by": "E2E Mate", "rev": n}


def download(core, *deposits):
    """What UploadCore._pull does with a page."""
    ids, _, skipped = team.apply(list(deposits))
    assert not skipped
    core._mark_uploaded(ids)


def record(n):
    return next(r for r in cards.for_system(SYSTEM) if r["planet_name"] == f"{SYSTEM} {n}")


def change(n, **fields):
    row = record(n)
    data = {k: v for k, v in {**row, **fields}.items() if k not in ("id", "path", "distance_m")}
    with database.connect() as conn:
        database.write_bookmark(conn, data, row["id"])
    database.changed()


def sent(core):
    """One upload check: the body numbers sent."""
    received.clear()
    new = core._get_new_bookmarks()
    if new:
        core._send_batch(new, threading.Event())
    return sorted(int(d["body"].split()[-1]) for d in received)


core = upload.UploadCore()
with database.connect() as conn:
    database.write_bookmark(conn, {"system": SYSTEM, "planet_name": f"{SYSTEM} 9", "commodity": "Iridium", "rigs": 4,
                                   "latitude": 9.0, "longitude": 5.0, "planet_radius": RADIUS, "amount": "High",
                                   "marked_at": ago(60), "depleted_at": ago(41), "commander": "E2E Me"})
database.changed()
check("0 own bookmark sent (premise)", sent(core) == [9])
download(core, deposit(1, 41), deposit(2, 5), deposit(3), deposit(4, 15), deposit(5))
check("0 a download is not sent back (premise)", sent(core) == [])

lifted = yields.regrow()
first = sent(core)
check("1 marks of 41 d taken off (own 9, teammate's 1): only the own one sent", lifted == 2 and first == [9],
      f"{lifted} taken off, sent {first}")

loops = []
for _ in range(3):
    download(core, deposit(1, 41))                  # Load team bookmarks again: the server's old mark again
    again = bool(record(1).get("depleted_at"))
    loops.append((again, yields.regrow(), sent(core)))
check("2 mark downloaded again and taken off again, 3 times: never sent", loops == [(True, 1, [])] * 3, f"{loops}")

cards.set_depleted(record(3), True)
now, then = sent(core), sent(core)
check("3 Depleted set on a teammate's bookmark: sent once", (now, then) == ([3], []), f"{now}, {then}")

spot = {"Flags": 0x04000000 | 0x200000, "BodyName": f"{SYSTEM} 4", "Latitude": 4.0, "Longitude": 5.0,
        "PlanetRadius": RADIUS, "Altitude": 0}
counted = yields.TALLY.refined(spot, SYSTEM, "Monazite")
yields.TALLY.flush()
now = sent(core)
mined = received[0]["mined_again_at"] if received else None
then = sent(core)
check("4 a ton mined where a teammate's mark is 15 d old: sent once, with mined_again_at",
      bool(counted) and (now, then) == ([4], []) and bool(mined), f"counted {bool(counted)}, {now}, {then}, {mined}")

change(5, amount="Low")
now = sent(core)
check("5 Amount edited on a teammate's bookmark: not sent", now == [], f"{now}")
change(9, rigs=6)
now = sent(core)
check("5 own bookmark edited: sent", now == [9], f"{now}")

if os.path.exists(upload.UPLOAD_DATA_FILEPATH):
    os.remove(upload.UPLOAD_DATA_FILEPATH)
core = upload.UploadCore()
now = sent(core)
check("6 upload_data.json lost: own 9, marked 3 and mined 4 sent; not 1, 2 (depleted by a teammate), 5",
      now == [3, 4, 9], f"{now}")

values[upload.UPLOAD_ACCESS_KEY_KEY] = "e2e-other-key"          # another team: new owner
core._use_owner(core._settings()[2])
now = sent(core)
check("7 other Access Key (another team): no teammate's bookmark sent", core._owner_id is not None and now == [], f"{now}")
server.shutdown()

failed = sum(line.startswith("FAIL") for line in results)
results.append(f"\n{len(results) - failed}/{len(results)} passed")
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as report:
    report.write("\n".join(results) + "\n")
print(results[-1])
sys.exit(1 if failed else 0)
