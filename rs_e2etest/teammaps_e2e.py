"""E2E harness: team maps up and down through a real team server. Premise: teammaps.md.

Run from the plugin folder:  py -3.13 rs_e2etest/teammaps_e2e.py
Writes rs_e2etest/out/teammaps_e2e/report.txt. Exit code 1 on a failure.
"""

import contextlib
import gzip
import io
import json
import logging
import math
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import types
import urllib.request
import zipfile

import e2eout

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
SERVER_DIR = os.environ.get("SERVER_DIR", r"D:\Apps\EDRhinoSpotterTeamServer")
VPY = os.path.join(SERVER_DIR, ".venv", "Scripts", "python.exe")
LIVE = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter")
A_NAME, B_NAME = "E2E Ada", "E2E Bob"
ROUND_S = 600
SYSTEM, ADDRESS, RADIUS = "E2E Mapvale", 9000000001, 1_500_000.0
BODY_IDS = {"E2E Mapvale 2 a": 11, "E2E Mapvale 2 b": 12, "E2E Mapvale 2 c": 13}
sys.stdout.reconfigure(encoding="utf-8")


class Config:
    """EDMC's config as far as rs_core.upload reads it."""

    def __init__(self, values):
        self.values = values

    def get_str(self, key, default=None):
        return self.values.get(key, default)

    def get_bool(self, key, default=False):
        return self.values.get(key, default)


def child(folder, url, key, log_name, mode):
    """One loop of the real upload worker, LOCALAPPDATA = `folder`; prints a JSON status line.
    mode "reload": reload_team() first; "race:<key>:<json>": that set POSTed with <key> between
    the download and the map upload, as a teammate uploading meanwhile."""
    os.environ["LOCALAPPDATA"] = folder
    sys.path.insert(0, PLUGIN)
    values = {"rhinospotter_upload_url": url, "rhinospotter_upload_access_key": key,
              "rhinospotter_upload_cmdr_name": True}
    sys.modules["config"] = types.SimpleNamespace(config=Config(values))
    handler = logging.FileHandler(os.path.join(OUT, log_name), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    from rs_core import upload

    if mode.startswith("race:"):
        _, other, payload = mode.split(":", 2)
        push = upload.UploadCore._push_maps

        def raced(self, stop):
            body = {"access_key": other, "deposits": [], "maps": [json.loads(payload)]}
            upload.requests.post(url, json=body, timeout=10)
            return push(self, stop)

        upload.UploadCore._push_maps = raced

    done = threading.Event()

    class OneLoop(threading.Event):
        def wait(self, timeout=None):
            done.set()
            return super().wait(timeout)

    core = upload.UploadCore()
    if mode == "reload":
        core.reload_team()
    core._wake = OneLoop()
    core.update(True)
    done.wait(ROUND_S)
    status = core.status_msg
    core.update(False)
    print(json.dumps({"status": status, "done": done.is_set()}))


if "--child" in sys.argv:
    child(*sys.argv[sys.argv.index("--child") + 1:])
    sys.exit(0)

sys.path.insert(0, PLUGIN)
os.environ["LOCALAPPDATA"] = OUT
from rs_core import coverage, coverstore, database, teammaps     # noqa: E402

lines, failed, rounds = [], 0, []
URL = PROC = None


def check(name, ok, detail=""):
    global failed
    failed += not ok
    line = f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
    lines.append(line)
    print(line, flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def copy_db(source, target):
    """sqlite backup of `source` (read only, EDMC may hold it) to `target`."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    src.backup(dst)
    dst.close()
    src.close()


def server_env(db):
    return {**os.environ, "DEPOSITS_DB": db, "DEPOSITS_ENV": os.path.join(OUT, "none.env"),
            "LOG_DIR": os.path.join(OUT, "server_logs"),
            "PID_FILE": os.path.join(OUT, "server.pid"),
            "TEAMSERVER_RELEASES": "http://127.0.0.1:9", "RATE_PER_MIN": "100000"}


def cli(code, db, *args):
    command = [VPY, "deposits_cli.py", *args]
    return subprocess.run(command, cwd=code, env=server_env(db), capture_output=True, text=True,
                          check=True).stdout


def start_server(code, db):
    """uvicorn from `code` on `db`; sets URL and PROC."""
    global URL, PROC
    port = free_port()
    log = open(os.path.join(OUT, "server.log"), "ab")
    command = [VPY, "-m", "uvicorn", "deposits_server:app", "--host", "127.0.0.1",
               "--port", str(port)]
    PROC = subprocess.Popen(command, cwd=code, env=server_env(db), stdout=log, stderr=log)
    for _ in range(150):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1)
            URL = f"http://127.0.0.1:{port}/submit"
            return
        except OSError:
            time.sleep(0.2)
    PROC.kill()
    raise RuntimeError("server does not answer, see server.log")


def stop_server():
    PROC.terminate()
    PROC.wait(10)


def team_server(db, code=SERVER_DIR):
    """A fresh server db at `db` with both commanders; {name: key}."""
    cli(code, db, "init")
    keys = {}
    for name in (A_NAME, B_NAME):
        keys[name] = re.search(r"[0-9a-f]{64}", cli(code, db, "add", name))[0]

    return keys


def query(db, sql, *args):
    with contextlib.closing(sqlite3.connect(db)) as conn:
        return conn.execute(sql, args).fetchall()


def server_sets(name):
    """{body: (points, centres, deleted)} of commander `name` on the server."""
    statement = ("SELECT b.name, m.points, m.centres, m.deleted_time IS NOT NULL FROM map_set m"
                 " JOIN body b ON b.id = m.body_id JOIN commander c ON c.id = m.commander_id"
                 " WHERE c.name = ?")
    return {body: (json.loads(points), json.loads(centres), bool(gone))
            for body, points, centres, gone in query(SERVER_DB, statement, name)}


def plugin_round(who, mode="", url=None):
    """One worker loop of `who` ('A' or 'B') in a child process: (status line, log text)."""
    rounds.append(who)
    log_name = f"round{len(rounds):02d}_{who}.log"
    folder, key = (A_DIR, KEYS[A_NAME]) if who == "A" else (B_DIR, KEYS[B_NAME])
    command = [sys.executable, __file__, "--child", folder, url or URL, key, log_name, mode]
    run = subprocess.run(command, capture_output=True, text=True, timeout=ROUND_S + 60)
    if run.returncode != 0:
        raise RuntimeError(f"round {log_name}: {run.stderr[-800:]}")
    answer = json.loads(run.stdout.strip().splitlines()[-1])
    if not answer["done"]:
        raise RuntimeError(f"round {log_name}: no loop end in {ROUND_S} s")
    return answer["status"], open(os.path.join(OUT, log_name), encoding="utf-8").read()


def east(point, metres):
    lat, lon = point
    return lat, lon + math.degrees(metres / (RADIUS * math.cos(math.radians(lat))))


def north(point, metres):
    return point[0] + math.degrees(metres / RADIUS), point[1]


def make_map(db, body, name, centre, border_m, stamps):
    """A centred map with a border, driven along `stamps`, saved as the minimap saves it."""
    cover = coverage.Coverage(body, *centre, RADIUS, ADDRESS)
    cover.body_id = BODY_IDS[body]
    cover.recenter(*centre)
    cover.set_border(*east(centre, border_m))
    for point in stamps:
        cover.add(*point)
    coverstore.save(body, name, cover.to_dict(), db)
    return cover


def drive_more(db, body, name, stamps):
    """Load map `name` of `body` (own data only), drive `stamps`, save it."""
    data = dict(coverstore.maps(body, db, ADDRESS))[name]
    cover = coverage.Coverage.from_dict(body, data, name)
    cover.launched(*stamps[0])
    for point in stamps:
        cover.add(*point)
    coverstore.save(body, name, cover.to_dict(), db)


def bookmark(db, body, location, point, commander):
    record = {"system": SYSTEM, "planet_name": body, "system_address": ADDRESS,
              "body_id": BODY_IDS[body], "commodity": "Platinum", "location_index": location,
              "rigs": 2, "latitude": point[0], "longitude": point[1], "heading": 90,
              "altitude": 0, "planet_radius": RADIUS, "commander": commander,
              "marked_at": "2026-12-22 10:00:00.000000+00:00"}
    with database.connect(db) as conn:
        database.write_bookmark(conn, record)


def stamps_of(db, body):
    """[[lat, lon], ...] of every own map on `body`, rounded to 6 decimals."""
    return [[round(lat, 6), round(lon, 6)] for _, data in coverstore.maps(body, db)
            for lat, lon in data["stamps"]]


def painted(db, body):
    """{map name: painted pixels} of `body` as RhinoData reads it (teammaps.maps)."""
    found = {}
    for name, data in teammaps.maps(body, db, ADDRESS):
        cover = coverage.Coverage.from_dict(body, data, name)
        found[name] = (cover.mask.histogram()[255], data)

    return found


def map_lines(log):
    """Batch sizes of 'Upload: N map sets sent' in a round log."""
    return [int(n) for n in re.findall(r"Upload: (\d+) map sets sent", log)]


def team_rows(db, mine=0):
    statement = "SELECT commander, body FROM team_maps WHERE mine = ?"
    return sorted(query(db, statement, mine))


def located(db, body):
    """Locations of `body` in its bookmarks and its maps' stored "location"."""
    statement = "SELECT DISTINCT location_index FROM bookmarks WHERE planet_name = ?"
    places = {row[0] for row in query(db, statement, body)}

    return places | {data.get("location") for _, data in coverstore.maps(body, db)}


def a_expected(db):
    """{body: system} of A's map bodies whose system name a bodies or bookmarks row gives."""
    found = {}
    for body, address in query(db, "SELECT DISTINCT body, system_address FROM maps"):
        rows = (query(db, "SELECT system FROM bodies WHERE name = ? AND system_address IS ?",
                      body, address)
                or query(db, "SELECT system FROM bookmarks WHERE planet_name = ?"
                             " AND system_address IS ?", body, address))
        if rows:
            found[body] = rows[0][0]

    return found


def old_server_round():
    """Check 2: B against server 2.5.2 (tag v2.5.2) on its own fresh db."""
    global URL, PROC
    code = os.path.join(OUT, "server-2.5.2")
    archive = subprocess.run(["git", "-C", SERVER_DIR, "archive", "--format=zip", "v2.5.2"],
                             check=True, capture_output=True).stdout
    zipfile.ZipFile(io.BytesIO(archive)).extractall(code)
    db = os.path.join(OUT, "server-2.5.2", "old.db")
    keys = team_server(db, code)
    KEYS[B_NAME], saved = keys[B_NAME], KEYS[B_NAME]
    start_server(code, db)
    try:
        status, log = plugin_round("B")
    finally:
        stop_server()
        KEYS[B_NAME] = saved
    data = json.load(open(os.path.join(B_DIR, "RhinoSpotter", "upload_data.json")))
    check("2 server 2.5.2: no maps sent or asked, round ok, status as before (bookmarks only)",
          "map sets sent" not in log and "team maps" not in log and data.get("map_rev") is None
          and status == "1 bookmarks uploaded" and "ERROR" not in log, f"{status!r}")


def setup():
    """Server db, A (live db copy + made-up maps) and B (made-up maps)."""
    global SERVER_DB, A_DIR, B_DIR, A_DB, B_DB, KEYS
    SERVER_DB = os.path.join(OUT, "server", "ed_deposits.db")
    os.makedirs(os.path.dirname(SERVER_DB), exist_ok=True)
    KEYS = team_server(SERVER_DB)
    A_DIR, B_DIR = os.path.join(OUT, "A"), os.path.join(OUT, "B")
    A_DB = os.path.join(A_DIR, "RhinoSpotter", "db", "rhinospotter.db")
    B_DB = os.path.join(B_DIR, "RhinoSpotter", "db", "rhinospotter.db")
    copy_db(os.path.join(LIVE, "db", "rhinospotter.db"), A_DB)
    shutil.copy(os.path.join(LIVE, "upload_data.json"), os.path.join(A_DIR, "RhinoSpotter"))


def made_up():
    """A: 2 a loc 3 (line east), 2 b loc 4; B: 2 a loc 3 (A's first 5 points + 5 north)."""
    global A_LINE, B_NORTH, CENTRE_A, CENTRE_B
    CENTRE_A, CENTRE_B = (10.0, 20.0), (-5.0, 40.0)
    A_LINE = [east(CENTRE_A, 500 * i) for i in range(12)]
    make_map(A_DB, "E2E Mapvale 2 a", "map 1", CENTRE_A, 5000, A_LINE)
    make_map(A_DB, "E2E Mapvale 2 b", "map 1", CENTRE_B, 2500,
             [north(CENTRE_B, 400 * i) for i in range(6)])
    bookmark(A_DB, "E2E Mapvale 2 a", 3, north(CENTRE_A, 50), A_NAME)
    bookmark(A_DB, "E2E Mapvale 2 b", 4, north(CENTRE_B, 50), A_NAME)
    B_NORTH = [north(A_LINE[0], 550 * i) for i in range(1, 6)]
    make_map(B_DB, "E2E Mapvale 2 a", "map 1", north(CENTRE_A, 100), 4000,
             A_LINE[:5] + B_NORTH)
    bookmark(B_DB, "E2E Mapvale 2 a", 3, north(CENTRE_A, 80), B_NAME)


def steps():
    maps_before = query(A_DB, "SELECT count(*) FROM maps")[0][0]
    seen_before = query(A_DB, "SELECT * FROM seen ORDER BY system, body, location")
    made_up()
    version = query(A_DB, "PRAGMA user_version")[0][0]
    tables = {row[0] for row in query(A_DB, "SELECT name FROM sqlite_master WHERE type='table'")}
    check("1 schema 5 copy -> 6 with team_maps; maps kept (+2 made up), seen rows unchanged",
          version == 6 and "team_maps" in tables
          and query(A_DB, "SELECT count(*) FROM maps")[0][0] == maps_before + 2
          and query(A_DB, "SELECT * FROM seen ORDER BY system, body, location") == seen_before,
          f"schema {version}, maps {maps_before} -> {query(A_DB, 'SELECT count(*) FROM maps')}")

    old_server_round()
    start_server(SERVER_DIR, SERVER_DB)
    try:
        rounds_on_server()
    finally:
        stop_server()


def rounds_on_server():
    # 3: A's first upload
    expected = a_expected(A_DB)
    status, log = plugin_round("A")
    sets = server_sets(A_NAME)
    systems = dict(query(SERVER_DB, "SELECT b.name, y.name FROM map_set m JOIN body b ON"
                                    " b.id = m.body_id JOIN system y ON y.id = m.system_id"))
    batches = map_lines(log)
    own_ok = all(set(map(tuple, sets[body][0])) <= set(map(tuple, stamps_of(A_DB, body)))
                 for body in sets)
    made = sets.get("E2E Mapvale 2 a", ([], [], True))
    check("3 A's first round: one set per map body with a known system, right system names",
          set(sets) == set(expected) and all(systems[b] == expected[b] for b in sets),
          f"{len(sets)} sets, expected {len(expected)}")
    check("3 A's points are own stamps only; 2 a: exactly its stamps (8+), loc 3, border 5000",
          own_ok and made[0] == stamps_of(A_DB, "E2E Mapvale 2 a") and len(made[0]) >= 8
          and [(c["location"], c["border_m"]) for c in made[1]] == [(3, 5000)],
          f"2 a {len(made[0])} points {made[1]}")
    sizes = [int(n) for n in re.findall(r"map sets sent \((\d+) B\)", log)]
    check("3 at most 50 sets and 200,000 B of JSON a POST, 2+ POSTs; status says maps uploaded",
          len(batches) >= 2 and max(batches) <= 50 and sum(batches) == len(sets)
          and len(sizes) == len(batches) and max(sizes) <= 200_000
          and f"{len(sets)} maps uploaded" in status, f"batches {batches} {sizes}, {status!r}")
    loose = [(body, centre["location"]) for body, (_, centres, _) in sets.items()
             for centre in centres if centre["location"] not in located(A_DB, body)]
    check("3 every centre sent is at a location the body's bookmarks or map name",
          not loose and sum(len(c) for _, c, _ in sets.values()) > 0, f"{loose[:5]}")

    status, log = plugin_round("A")
    check("4 A's second round, nothing changed: no map set sent",
          not map_lines(log) and "maps uploaded" not in status, f"{status!r}")

    # 5 + 6: B's first round on the 2.6.0 server
    b_stamps = stamps_of(B_DB, "E2E Mapvale 2 a")
    status, log = plugin_round("B")
    rows = team_rows(B_DB)
    check("5 B stores A's sets as team rows, none as B's own",
          len(rows) == len(sets) and {c for c, _ in rows} == {A_NAME}
          and team_rows(B_DB, 1) == [], f"{len(rows)} rows, mine {team_rows(B_DB, 1)}")
    shown = painted(B_DB, "E2E Mapvale 2 a")
    alone = coverage.Coverage.from_dict("E2E Mapvale 2 a", dict(shown["map 1"][1], team=[]))
    alone = alone.mask.histogram()[255]
    check("5 B's 2 a map paints A's ground too, in A's frame (owner of loc 3: centre, 5000)",
          shown["map 1"][0] > alone and shown["map 1"][1]["center"] == list(CENTRE_A)
          and shown["map 1"][1]["border_m"] == 5000,
          f"own in A's frame {alone} px, with team {shown['map 1'][0]} px")
    b_only = painted(B_DB, "E2E Mapvale 2 b")
    team_map = b_only.get("team map 1", (0, {}))
    check("5 2 b (no map of B): 'team map 1' from A's points, A's centre, border 2500, radius",
          list(b_only) == ["team map 1"] and team_map[0] > 0
          and team_map[1].get("center") == list(CENTRE_B) and team_map[1].get("border_m") == 2500
          and team_map[1].get("radius") == RADIUS, f"{list(b_only)} {team_map[0]} px")
    check("5 status says team maps received",
          f"{len(sets)} team maps received" in status, f"{status!r}")
    b_set = server_sets(B_NAME).get("E2E Mapvale 2 a", ([], [], True))
    north_kept = [[round(a, 6), round(b, 6)] for a, b in B_NORTH]
    check("6 B's upload leaves out the 5 points A's earlier set covers, keeps the 5 north ones",
          b_set[0] == north_kept, f"{len(b_set[0])} points")
    check("6 B's local stamps unchanged (10); B's centre at A's loc 3 not claimed",
          stamps_of(B_DB, "E2E Mapvale 2 a") == b_stamps and len(b_stamps) == 10
          and b_set[1] == [], f"{len(stamps_of(B_DB, 'E2E Mapvale 2 a'))} stamps {b_set[1]}")

    drive_on_team_ground()
    race()
    more()
    follow_team_ground()
    server_change()
    reload_team()


def drive_on_team_ground():
    """14: B drives on over A's ground on 2 a, map read as the minimap reads it, then saved."""
    body = "E2E Mapvale 2 a"
    data = dict(teammaps.maps(body, B_DB, ADDRESS))["map 1"]
    cover = coverage.Coverage.from_dict(body, data, "map 1")
    before = len(cover.stamps)
    cover.launched(*A_LINE[6])
    for point in A_LINE[6:9]:
        cover.add(*point)
    coverstore.save(body, "map 1", cover.to_dict(), B_DB)
    saved = dict(coverstore.maps(body, B_DB, ADDRESS))["map 1"]
    check("14 B drives over A's ground: 3 own points kept (were not: team ground painted first)",
          len(saved["stamps"]) == before + 3, f"{before} -> {len(saved['stamps'])}")
    check("14 B's own centre and border 4000 saved, not A's shown ones",
          saved["center"] == [round(c, 6) for c in north(CENTRE_A, 100)]
          and saved["border_m"] == 4000, f"{saved.get('center')} {saved.get('border_m')}")
    status, log = plugin_round("B")
    check("14 B's next upload: the 3 points A covers left out, nothing sent",
          not map_lines(log), f"{map_lines(log)}")

    data = dict(teammaps.maps(body, B_DB, ADDRESS))["map 1"]
    cover = coverage.Coverage.from_dict(body, data, "map 1")
    shown = cover.border_m
    cover.recenter(*north(CENTRE_A, 100))
    kept = cover.to_dict()
    check("15 Ctrl+Alt+Z on A's shown frame (border 5000): B's own border 4000 back, saved so",
          shown == 5000 and cover.border_m == 4000 and kept["border_m"] == 4000
          and "own_frame" not in kept, f"shown {shown}, after {cover.border_m}")


def race():
    """7: A's claim at 2 c loc 5 reaches the server between B's download and B's upload."""
    body, centre = "E2E Mapvale 2 c", (20.0, -30.0)
    a_line = [east(centre, 500 * i) for i in range(4)]
    make_map(A_DB, body, "map 1", centre, 2000, a_line)
    bookmark(A_DB, body, 5, north(centre, 30), A_NAME)
    make_map(B_DB, body, "map 1", north(centre, 200), 2600, [north(centre, 700 * i)
                                                            for i in range(1, 4)])
    bookmark(B_DB, body, 5, north(centre, 40), B_NAME)
    entry = {"system": SYSTEM, "system_address": ADDRESS, "body": body, "body_id": BODY_IDS[body],
             "points": [[round(a, 6), round(b, 6)] for a, b in a_line],
             "centres": [{"location": 5, "center": list(centre), "border_m": 2000}],
             "saved_at": "2026-12-22T12:00:00Z"}
    status, log = plugin_round("B", f"race:{KEYS[A_NAME]}:{json.dumps(entry)}")
    skipped = re.findall(r"'centres_skipped': (\d+)", log)
    check("7 race: B's claim at loc 5 skipped by the server (A's came first)",
          server_sets(B_NAME)[body][1] == [] and server_sets(A_NAME)[body][1] != []
          and "1" in skipped, f"skipped {skipped}")
    status, log = plugin_round("B")
    shown = painted(B_DB, body)
    check("7 next round: B takes A's centre and border, sends its set without the claim",
          shown["map 1"][1]["center"] == list(centre) and shown["map 1"][1]["border_m"] == 2000
          and server_sets(B_NAME)[body][1] == []
          and not re.findall(r"'centres_skipped': [1-9]", log),
          f"{shown['map 1'][1].get('center')} {map_lines(log)}")
    status, log = plugin_round("B")
    check("7 third round: B sends nothing again", not map_lines(log), f"{map_lines(log)}")
    status, log = plugin_round("A")
    check("7 A's own round: its 2 c set (as raced) sent once, server: same",
          map_lines(log) == [1] and "'same': 1" in log, f"{map_lines(log)}")


def more():
    """8 + 9: A drives on; A's restored db lacks a map; a set covered whole goes as []."""
    body = "E2E Mapvale 2 a"
    before = painted(B_DB, body)["map 1"][0]
    drive_more(A_DB, body, "map 1", B_NORTH)
    status, log = plugin_round("A")
    check("8 A drove B's north points too: only that set sent again",
          map_lines(log) == [1] and "1 maps uploaded" in status, f"{map_lines(log)} {status!r}")
    status, log = plugin_round("B")
    after = painted(B_DB, body)["map 1"][0]
    b_set = server_sets(B_NAME)[body]
    check("8 B gets it (1 team map received); B's set, now covered whole, not sent (server keeps it)",
          "1 team maps received" in status and not map_lines(log) and not b_set[2]
          and len(b_set[0]) == 5
          and len(stamps_of(B_DB, body)) == 13, f"{status!r} {b_set[2]} px {before} -> {after}")

    with contextlib.closing(sqlite3.connect(A_DB)) as conn, conn:
        conn.execute("DELETE FROM maps WHERE body = 'E2E Mapvale 2 b'")
    status, log = plugin_round("A")
    check("9 A's db without its 2 b map (restored): no [] sent, the server keeps the set",
          not server_sets(A_NAME)["E2E Mapvale 2 b"][2] and not map_lines(log),
          f"{map_lines(log)}")

    a_set = {"system": SYSTEM, "system_address": ADDRESS, "body": body,
             "body_id": BODY_IDS[body], "points": [], "centres": [],
             "saved_at": "2026-12-22T13:00:00Z"}
    body_json = json.dumps({"access_key": KEYS[A_NAME], "deposits": [], "maps": [a_set]})
    request = urllib.request.Request(URL, body_json.encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(request, timeout=10).read()
    status, log = plugin_round("B")
    b_set = server_sets(B_NAME)[body]
    check("9 A's 2 a set deleted on the server: B drops A's row, B's set goes up whole: 12 of"
          " 13 stamps (A_LINE[8], 4 km east, lies past B's own border 4000)",
          (A_NAME, body) not in team_rows(B_DB) and not b_set[2] and len(b_set[0]) == 12
          and b_set[1] != [], f"{len(b_set[0])} points, centres {b_set[1]}")


def follow_team_ground():
    """10: B drives onto 2 b, team ground only."""
    body = "E2E Mapvale 2 b"
    fix = (body, CENTRE_B[0], CENTRE_B[1], RADIUS, 0)
    cover = coverage.follow(None, fix, False, system_address=ADDRESS,
                            saved=lambda name: teammaps.maps(name, B_DB, ADDRESS))
    team_px = cover.mask.histogram()[255]
    cover.add(*east(CENTRE_B, 300))
    name = cover.name or coverstore.next_name(body, B_DB, os.path.join(B_DIR, "coverage"))
    coverstore.save(body, name, cover.to_dict(), B_DB)
    stored = dict(coverstore.maps(body, B_DB, ADDRESS))
    check("10 follow picks the team map (A's centre, painted); saved as 'map 1', own stamps only,"
          " A's centre and border not saved as B's",
          cover.centered and cover.origin == CENTRE_B and team_px > 0 and name == "map 1"
          and len(stored["map 1"]["stamps"]) == 1
          and "center" not in stored["map 1"] and "border_m" not in stored["map 1"],
          f"{team_px} px, name {name}, "
          f"{len(stored.get('map 1', {}).get('stamps', []))} stamps")
    check("10 then 2 b shows B's map 1, no team map beside it",
          list(painted(B_DB, body)) == ["map 1"], f"{list(painted(B_DB, body))}")


def server_change():
    """11: another server URL (same server, localhost): old team rows gone, all again."""
    with contextlib.closing(sqlite3.connect(B_DB)) as conn, conn:
        conn.execute("INSERT INTO team_maps VALUES ('Old', 'Old 1', 'E2E Gone', NULL, NULL, 0,"
                     " 1, 1, NULL, '[[1.0, 1.0]]', '[]')")
    live = query(SERVER_DB, "SELECT count(*) FROM map_set m JOIN commander c ON c.id ="
                            " m.commander_id WHERE c.name = ? AND m.deleted_time IS NULL",
                 A_NAME)[0][0]
    status, log = plugin_round("B", url=URL.replace("127.0.0.1", "localhost"))
    check("11 URL changed: old team rows gone, A's live sets again, B's 3 sets sent again",
          ("E2E Gone", "Old 1") not in team_rows(B_DB) and len(team_rows(B_DB)) == live
          and f"{live} team maps received" in status and map_lines(log) == [3],
          f"{status!r} {map_lines(log)}")


def reload_team():
    """12: Reload team bookmarks: every map set downloaded again."""
    live = len(team_rows(B_DB))
    status, log = plugin_round("B", "reload", url=URL.replace("127.0.0.1", "localhost"))
    check("12 reload: every team map set downloaded again", f"{live} team maps received" in status,
          f"{status!r}")


def logs_clean():
    bad = []
    logs = [os.path.join(OUT, name) for name in sorted(os.listdir(OUT)) if name.endswith(".log")]
    server_logs = os.path.join(OUT, "server_logs")
    if os.path.isdir(server_logs):
        logs += [os.path.join(server_logs, name) for name in sorted(os.listdir(server_logs))]
    for name in logs:
        text = open(name, encoding="utf-8", errors="replace").read()
        if re.search(r"Traceback|^ERROR| ERROR |entry \d+ skipped", text, re.M):
            bad.append(name)
    check("13 no Traceback, ERROR or skipped bookmark in the round and server logs", not bad,
          ", ".join(os.path.basename(name) for name in bad))


def main():
    setup()
    try:
        steps()
    except Exception:
        check("harness", False, traceback.format_exc()[-1500:])
    logs_clean()
    total = len([line for line in lines if line[:4] in ("PASS", "FAIL")])
    lines.append(f"{total - failed}/{total} passed")
    print(lines[-1])
    with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
