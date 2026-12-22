"""E2E harness: seen materials up and down through a real team server. Premise: seen_sync.md.

Run from the plugin folder:  py -3.13 rs_e2etest/seen_sync_e2e.py
Writes rs_e2etest/out/seen_sync_e2e/report.txt. Exit code 1 on a failure.
"""

import contextlib
import glob
import json
import logging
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

import e2eout

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
SERVER_DIR = os.environ.get("SERVER_DIR", r"D:\Apps\EDRhinoSpotterTeamServer")
VPY = os.path.join(SERVER_DIR, ".venv", "Scripts", "python.exe")
LIVE = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter")
A_NAME, B_NAME = "Grumlop", "E2E Bob"
ROUND_S = 900               # one worker loop; A's first downloads ~5,800 deposits
sys.stdout.reconfigure(encoding="utf-8")


class Config:
    """EDMC's config as far as rs_core.upload reads it."""

    def __init__(self, values):
        self.values = values

    def get_str(self, key, default=None):
        return self.values.get(key, default)

    def get_bool(self, key, default=False):
        return self.values.get(key, default)


def child(folder, url, key, log_name):
    """One loop of the real upload worker, LOCALAPPDATA = `folder`; prints a JSON status line."""
    os.environ["LOCALAPPDATA"] = folder
    sys.path.insert(0, PLUGIN)
    values = {"rhinospotter_upload_url": url, "rhinospotter_upload_access_key": key,
              "rhinospotter_upload_cmdr_name": True}
    sys.modules["config"] = types.SimpleNamespace(config=Config(values))
    handler = logging.FileHandler(os.path.join(OUT, log_name), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))     # check 9 reads ERROR
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    from rs_core import upload

    done = threading.Event()

    class OneLoop(threading.Event):
        def wait(self, timeout=None):
            done.set()
            return super().wait(timeout)

    core = upload.UploadCore()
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
from rs_core import seen                                  # noqa: E402

lines, failed = [], 0
rounds = []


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


def server_env(seen_per_day=100000):
    return {**os.environ, "DEPOSITS_DB": SERVER_DB, "DEPOSITS_ENV": os.path.join(OUT, "none.env"),
            "LOG_DIR": os.path.join(OUT, "server_logs"),
            "PID_FILE": os.path.join(OUT, "server.pid"),
            "TEAMSERVER_RELEASES": "http://127.0.0.1:9",
            "RATE_PER_MIN": "100000", "SEEN_PER_DAY": str(seen_per_day)}


def start_server(seen_per_day):
    """uvicorn from SERVER_DIR on SERVER_DB, SEEN_PER_DAY `seen_per_day`; sets URL and PROC."""
    global URL, PROC
    port = free_port()
    log = open(os.path.join(OUT, "server.log"), "ab")
    command = [VPY, "-m", "uvicorn", "deposits_server:app", "--host", "127.0.0.1",
               "--port", str(port)]
    PROC = subprocess.Popen(command, cwd=SERVER_DIR, env=server_env(seen_per_day), stdout=log,
                            stderr=log)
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


def server(sql, *args):
    with contextlib.closing(sqlite3.connect(SERVER_DB)) as conn:
        return conn.execute(sql, args).fetchall()


def server_seen(name):
    """{(system, body, location): sorted live materials} of commander `name` on the server."""
    statement = ("SELECT y.name, b.name, s.location, m.name FROM seen s"
                 " JOIN system y ON y.id = s.system_id JOIN body b ON b.id = s.body_id"
                 " JOIN material m ON m.id = s.material_id"
                 " JOIN commander c ON c.id = s.commander_id"
                 " WHERE c.name = ? AND s.deleted_time IS NULL")
    found = {}
    for system, body, location, material in server(statement, name):
        found.setdefault((system, body, location), []).append(material)

    return {key: sorted(value) for key, value in found.items()}


def local(db):
    """{(system, body, location): (materials, seen_by, note)} of a plugin db."""
    owner = "seen_by" if "seen_by" in schema(db)[1] else "NULL"     # schema 4: none yet
    statement = f"SELECT system, body, location, materials, {owner}, note FROM seen"
    with contextlib.closing(sqlite3.connect(db)) as conn:
        rows = conn.execute(statement).fetchall()

    return {(s, b, l): (sorted(json.loads(m)), by, note) for s, b, l, m, by, note in rows}


def plugin_round(who):
    """One worker loop of commander `who` ('A' or 'B') in a child process; its status line."""
    rounds.append(who)
    log_name = f"round{len(rounds):02d}_{who}.log"
    folder, key = (A_DIR, A_KEY) if who == "A" else (B_DIR, B_KEY)
    command = [sys.executable, __file__, "--child", folder, URL, key, log_name]
    run = subprocess.run(command, capture_output=True, text=True, timeout=ROUND_S + 60)
    if run.returncode != 0:
        raise RuntimeError(f"round {log_name}: {run.stderr[-800:]}")
    answer = json.loads(run.stdout.strip().splitlines()[-1])
    if not answer["done"]:
        raise RuntimeError(f"round {log_name}: no loop end in {ROUND_S} s")
    return answer["status"], open(os.path.join(OUT, log_name), encoding="utf-8").read()


def put(db, key, materials, note=""):
    seen.put(*key, materials, note, db=db)


def schema(db):
    with contextlib.closing(sqlite3.connect(db)) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        columns = [row[1] for row in conn.execute("PRAGMA table_info(seen)")]

    return version, columns


def main():
    global SERVER_DB, A_DIR, B_DIR, A_KEY, B_KEY
    seeds = sorted(glob.glob(os.path.join(PLUGIN, "lab", "seen-sync", "lightsail-*.db")))
    source = os.environ.get("SEEN_SYNC_SERVER_DB") or (seeds[-1] if seeds else "")
    if not os.path.isfile(source):
        raise RuntimeError("no Lightsail db copy: SEEN_SYNC_SERVER_DB or lab/seen-sync/, "
                           "see seen_sync.md")
    SERVER_DB = os.path.join(OUT, "server", "ed_deposits.db")
    copy_db(source, SERVER_DB)
    lines.append(f"server db: copy of {os.path.basename(source)}")

    # A copy from before the server checkout's release (2.5.x for 2.6.0) is upgraded first.
    command = [VPY, "deposits_cli.py", "upgrade"]
    subprocess.run(command, cwd=SERVER_DIR, env=server_env(), capture_output=True, check=True)
    command = [VPY, "deposits_cli.py", "add", B_NAME]
    added = subprocess.run(command, cwd=SERVER_DIR, env=server_env(), capture_output=True,
                           text=True, check=True).stdout
    B_KEY = re.search(r"[0-9a-f]{64}", added)[0]
    statement = "SELECT access_key FROM commander WHERE name = ?"
    A_KEY = server(statement, A_NAME)[0][0]

    A_DIR, B_DIR = os.path.join(OUT, "A"), os.path.join(OUT, "B")
    a_db = os.path.join(A_DIR, "RhinoSpotter", "db", "rhinospotter.db")
    b_db = os.path.join(B_DIR, "RhinoSpotter", "db", "rhinospotter.db")
    copy_db(os.path.join(LIVE, "db", "rhinospotter.db"), a_db)
    shutil.copy(os.path.join(LIVE, "upload_data.json"), os.path.join(A_DIR, "RhinoSpotter"))
    # As before the first seen sync (8.7.2): the live file has synced seen sets and maps since.
    data_path = os.path.join(A_DIR, "RhinoSpotter", "upload_data.json")
    data = json.load(open(data_path, encoding="utf-8"))
    for key in ("seen_rev", "uploaded_seen_checksums", "map_rev", "uploaded_map_checksums"):
        data.pop(key, None)
    with open(data_path, "w", encoding="utf-8") as out:
        json.dump(data, out)
    backups = glob.glob(os.path.join(LIVE, "db", "backups", "*.db"))
    oldest = min(backups, key=lambda path: (schema(path)[0], os.path.getmtime(path)))
    copy_db(oldest, b_db)
    lines.append(f"A: live db copy schema {schema(a_db)[0]}, "
                 f"B: backup {os.path.basename(oldest)} schema {schema(b_db)[0]}")

    before = local(a_db)
    rows = sum(len(materials) for materials, _, _ in before.values())
    start_server(rows + 100)        # SEEN_PER_DAY: A's first upload fits, B's burst in 10 does not
    try:
        steps(a_db, b_db, before)
    finally:
        stop_server()


def steps(a_db, b_db, before):
    keys = sorted(before)
    first, second, third, noted = keys[:4]
    a_schema = schema(a_db)[0]
    put(a_db, noted, before[noted][0], "e2e north rim")         # the 4 -> 5 upgrade runs here
    before = local(a_db)
    want = {key: value[0] for key, value in before.items()}

    status, log = plugin_round("A")
    version, columns = schema(a_db)
    check(f"1a live db (schema {a_schema}) -> 6 with seen_by, {len(before)} rows kept, all own",
          version == 6 and "seen_by" in columns and local(a_db) == before
          and all(by is None for _, by, _ in before.values()), f"{version} {len(local(a_db))}")
    on_server = server_seen(A_NAME)
    check("2 A's first round: every set on the server as A's, materials as in the db; "
          "no bookmark sent again; status names them",
          on_server == want and f"{len(want)} seen locations uploaded" in status
          and "bookmarks uploaded" not in status,
          f"{len(on_server)} of {len(want)} sets, status {status!r}")

    put(b_db, second, ["Gold", "Silver"])
    version, columns = schema(b_db)
    check("1b backup (schema 2) -> 6 with table seen and seen_by",
          version == 6 and "seen_by" in columns, f"{version} {columns}")
    status, log = plugin_round("B")
    b_rows = local(b_db)
    check(f"3 B's first round: A's {len(want)} sets downloaded, same materials, seen_by Grumlop, "
          "B's own set at one of them replaced and never stored; status",
          {k: v[0] for k, v in b_rows.items()} == want
          and all(by == A_NAME for _, by, _ in b_rows.values())
          and second not in server_seen(B_NAME)
          and f"{len(want)} team seen locations received" in status,
          f"{len(b_rows)} rows, status {status!r}")
    check("3b the note stays on A's PC: A keeps it, B's row has none",
          local(a_db)[noted][2] == "e2e north rim" and b_rows[noted][2] is None,
          f"A {local(a_db)[noted][2]!r}, B {b_rows[noted][2]!r}")

    status, log = plugin_round("A")
    check("4 A's second round: no seen sent again, own rows untouched by the 'mine' download",
          "seen sets sent" not in log and local(a_db) == before, f"status {status!r}")

    put(b_db, first, ["Gold", "Silver"])
    status, log = plugin_round("B")
    check("5 B edits A's location: skipped by the server, B's row back to A's set (server wins)",
          first not in server_seen(B_NAME) and server_seen(A_NAME)[first] == want[first]
          and local(b_db)[first][:2] == (want[first], A_NAME) and "'skipped': 1" in log,
          f"B now {local(b_db)[first][:2]}")

    changed = sorted(set(want[first][1:]) | {"Platinum"})
    put(a_db, first, changed)
    plugin_round("A")
    plugin_round("B")
    check("6 A drops one material and adds one: B gets A's whole set",
          server_seen(A_NAME)[first] == changed and local(b_db)[first][:2] == (changed, A_NAME),
          f"server {server_seen(A_NAME)[first]}, B {local(b_db)[first][:2]}")

    fresh = (first[0], first[1], 49)
    put(b_db, fresh, ["Gold", "Silver"])
    plugin_round("B")
    plugin_round("A")
    check("7 B notes a new location: on the server as B's, A gets it with seen_by E2E Bob",
          server_seen(B_NAME).get(fresh) == ["Gold", "Silver"]
          and local(a_db).get(fresh, (None, None))[:2] == (["Gold", "Silver"], B_NAME),
          f"server {server_seen(B_NAME).get(fresh)}, A {local(a_db).get(fresh)}")

    put(a_db, third, [])
    plugin_round("A")
    plugin_round("B")
    check("8 A unticks all at a location: [] sent, gone on the server and at B",
          third not in server_seen(A_NAME) and third not in local(b_db)
          and third not in local(a_db), f"B has it: {third in local(b_db)}")

    put(b_db, third, ["Gold"])
    plugin_round("B")
    check("8b the freed location: B's set there stored, B owns it",
          server_seen(B_NAME).get(third) == ["Gold"], f"server {server_seen(B_NAME).get(third)}")

    # Over SEEN_PER_DAY (A's rows + 100) in one go: 25 materials a location.
    rows = sum(len(materials) for materials, _, _ in before.values())
    count = max(30, (rows + 100) // 25 + 1)
    many = [(first[0], "E2E Seen Body 1", n) for n in range(1, count + 1)]
    for key in many:
        put(b_db, key, list(seen.spotmark.MATERIALS[:25]))
    status, log = plugin_round("B")
    refused = status
    stop_server()
    start_server(100000)
    status, log = plugin_round("B")
    plugin_round("A")
    stored = server_seen(B_NAME)
    check(f"10 {count * 25} new rows over SEEN_PER_DAY ({rows + 100}): 429, nothing marked sent;"
          f" after the limit is raised the next round sends all {count}, A gets them",
          "busy" in refused and all(len(stored.get(key, [])) == 25 for key in many)
          and f"{count} seen locations uploaded" in status
          and all(local(a_db).get(key, (0, None))[1] == B_NAME for key in many),
          f"first {refused!r}, then {status!r}, {sum(key in stored for key in many)} on server")

    kept = server_seen(A_NAME)
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(a_db + suffix):
            os.remove(a_db + suffix)
    status, log = plugin_round("A")
    check("11 A's db lost (new empty db, old upload_data.json kept): nothing deleted on the server",
          server_seen(A_NAME) == kept and "seen sets sent" not in log,
          f"{len(server_seen(A_NAME))} of {len(kept)} sets, status {status!r}")

    logs = [open(path, encoding="utf-8", errors="replace").read()
            for path in glob.glob(os.path.join(OUT, "*.log"))
            + glob.glob(os.path.join(OUT, "server_logs", "*"))]
    bad = [line for text in logs for line in text.splitlines()
           if "Traceback" in line or "Upload check failed" in line or "failed:" in line
           or "ERROR" in line and "429" not in line and "busy" not in line]
    check("9 no exception or failed save in the plugin and server logs", not bad,
          "; ".join(bad[:3]))


def report():
    try:
        main()
    except Exception:
        check("harness ran without an exception", False, traceback.format_exc())
    passed = sum(line.startswith("PASS") for line in lines)
    total = sum(line.startswith(("PASS", "FAIL")) for line in lines)
    lines.append(f"{passed}/{total} passed")
    with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")
    print(lines[-1])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    report()
