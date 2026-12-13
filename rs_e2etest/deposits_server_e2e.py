"""E2E harness: team server (github.com/Fumlop/EDRhinoSpotterTeamServer) driven by the plugin. Checks and blind spots: deposits_server.md.

Run from the plugin folder:  python rs_e2etest/deposits_server_e2e.py
Needs the server checked out in rs_e2etest/teamserver (TEAMSERVER_DIR: elsewhere) with .venv and requirements.txt, and the live db (copied, never written).
Writes rs_e2etest/out/<timestamp>/report.txt, server.log, upload.log. Exit code 1 on a failure.
"""

import collections
import datetime
import json
import logging
import math
import os
import pathlib
import random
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

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
EXAMPLE = os.environ.get("TEAMSERVER_DIR") or os.path.join(PLUGIN, "rs_e2etest", "teamserver")
VPY = os.environ.get("DEPOSITS_VPY") or os.path.join(EXAMPLE, ".venv", "Scripts", "python.exe")   # DEPOSITS_VPY: another server Python
OUT = os.path.join(HERE, "out", time.strftime("%Y%m%d-%H%M%S"))
LIVE_ROOT = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter")
LIVE_DB = os.path.join(LIVE_ROOT, "db", "rhinospotter.db")
LIVE_UPLOAD = os.path.join(LIVE_ROOT, "upload_data.json")
OLD_REV = "13fa24c"                     # the example as merged from #46
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
shutil.copy(LIVE_DB, os.path.join(OUT, "RhinoSpotter", "db", "rhinospotter.db"))
live_before = {p: os.stat(p) for p in (LIVE_DB, LIVE_UPLOAD) if os.path.exists(p)}
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)
sys.stdout.reconfigure(encoding="utf-8")

import requests                                          # noqa: E402


class Config:
    """EDMC's config as far as rs_core.upload reads it."""

    def __init__(self):
        self.values = {}

    def get_str(self, key, default=None):
        return self.values.get(key, default)

    def get_bool(self, key, default=False):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value


sys.modules["config"] = types.SimpleNamespace(config=Config())

import rs_api                                            # noqa: E402
from rs_core import database                             # noqa: E402
from rs_core import spotcard                             # noqa: E402
from rs_core import spotmark                             # noqa: E402
from rs_core import upload                               # noqa: E402

assert database.PATH.startswith(OUT), database.PATH
logging.getLogger().handlers.clear()
logging.getLogger().addHandler(logging.FileHandler(os.path.join(OUT, "upload.log"), encoding="utf-8"))
logging.getLogger().setLevel(logging.INFO)
config = upload.config
upload.NEW_BOOKMARKS_CHECK_INTERVAL = 0.5    # s
lines, failed = [], 0
servers = []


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


def wait_for(cond, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


def start_server(cwd, env, log_name):
    """uvicorn deposits_server:app from `cwd` on a free port; the base URL once /health or / answers."""
    port = free_port()
    log = open(os.path.join(OUT, log_name), "a", encoding="utf-8")
    proc = subprocess.Popen([VPY, "-m", "uvicorn", "deposits_server:app", "--host", "127.0.0.1",
                             "--port", str(port)], cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)
    servers.append(proc)
    base = f"http://127.0.0.1:{port}"

    def up():
        try:
            requests.get(base + "/docs", timeout=0.5)
            return True
        except requests.RequestException:
            return False
    if not wait_for(up, 20):
        raise RuntimeError(f"server in {cwd} did not start, see {log_name}")
    return proc, base


def stop_server(proc):
    proc.terminate()
    proc.wait(10)


def cli(*args, env):
    """deposits_cli.py with the venv; (exit code, stdout + stderr)."""
    done = subprocess.run([VPY, "deposits_cli.py", *args], cwd=EXAMPLE, env=env,
                          capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def rows(db):
    """Server deposits: dicts with body, material, lat, lon, radius, rigs, depleted, spotter, density, amount, rev."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cols = {c[1] for c in conn.execute("PRAGMA table_info(deposit)")}
    extra = ", d.planet_radius, d.rev" if "rev" in cols else ", NULL, NULL"
    found = [dict(zip(("id", "body", "material", "lat", "lon", "rigs", "depleted", "spotter", "density",
                       "amount", "radius", "rev"), r))
             for r in conn.execute(
                 "SELECT d.id, b.name, m.name, d.latitude, d.longitude, d.rigs, d.depleted, c.name, dn.name, a.name"
                 + extra + " FROM deposit d JOIN body b ON b.id = d.body_id JOIN material m ON m.id = d.material_id"
                 " LEFT JOIN commander c ON c.id = d.commander_id LEFT JOIN density dn ON dn.id = d.density_id"
                 " LEFT JOIN amount a ON a.id = d.amount_id ORDER BY d.id")]
    conn.close()
    return found


def metres(radius, a_lat, a_lon, b_lat, b_lon):
    """Haversine, written here independently of deposits_util."""
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b_lon - a_lon) / 2) ** 2)
    return 2 * radius * math.asin(math.sqrt(h))


def near(radius, a_lat, a_lon, b_lat, b_lon):
    if radius:
        return metres(radius, a_lat, a_lon, b_lat, b_lon) <= 100.0
    return (round(a_lat, 4), round(a_lon, 4)) == (round(b_lat, 4), round(b_lon, 4))


def row_of(bookmark, table):
    """The server rows a bookmark maps to: same body + material within 100 m."""
    return [r for r in table if r["body"] == bookmark["body"] and r["material"] == bookmark["material"]
            and near(bookmark["planet_radius"] or r["radius"], bookmark["latitude"], bookmark["longitude"],
                     r["lat"], r["lon"])]


def plugin_upload(url, key, fresh=True, timeout=60):
    """One plugin upload round as `key`; fresh: upload_data.json deleted first. The panel status line."""
    if fresh and upload.UPLOAD_DATA_FILEPATH.exists():
        upload.UPLOAD_DATA_FILEPATH.unlink()
    config.set(upload.UPLOAD_URL_KEY, url)
    config.set(upload.UPLOAD_ACCESS_KEY_KEY, key)
    core = upload.UploadCore()
    core.update(True)
    wait_for(lambda: core.status_msg.endswith(("uploaded", "received")) or "Settings" in core.status_msg
             or "Contact" in core.status_msg or "log" in core.status_msg, timeout)
    time.sleep(0.8)                             # one more check interval: a second round would show here
    status = core.status_msg                    # update(False) clears it
    core.update(False)
    return status


def set_bookmark(bookmark_id, **fields):
    """Edit one bookmark in the run's db copy: JSON data and the mirrored columns."""
    conn = sqlite3.connect(database.PATH)
    data = json.loads(conn.execute("SELECT data FROM bookmarks WHERE id = ?", (bookmark_id,)).fetchone()[0])
    data.update(fields)
    conn.execute("UPDATE bookmarks SET data = ?, rigs = ?, depleted_at = ? WHERE id = ?",
                 (json.dumps(data), data.get("rigs"), data.get("depleted_at"), bookmark_id))
    conn.commit()
    conn.close()


def server_log():
    with open(os.path.join(OUT, "server.log"), encoding="utf-8") as f:
        return f.read()


def entry(body, lat, lon, **over):
    base = {"system": "E2E System", "body": body, "location": 1, "material": "Monazite", "rigs": 3,
            "latitude": lat, "longitude": lon, "planet_radius": 2_000_000.0, "amount": "High",
            "density": "Medium", "depleted": False, "depleted_at": None,
            "marked_at": "2026-12-01T10:00:00Z", "commander": "x"}
    base.update(over)
    return base


def main():
    env = dict(os.environ)
    env["TEAMSERVER_RELEASES"] = "http://127.0.0.1:9"       # release check: no call to GitHub from a test run
    if not os.path.exists(VPY):
        check("0 team server checkout with .venv present (premise): rs_e2etest/teamserver or TEAMSERVER_DIR", False, VPY)
        return

    # 1. The pre-8.0.0 example, run as shipped, collects duplicates.
    old = os.path.join(OUT, "old_example")
    os.makedirs(old)
    for name in ("deposits_orm.py", "deposits_util.py", "deposits_server.py", "create_tables.py",
                 "add_new_commander.py"):
        src = subprocess.run(["git", "show", f"{OLD_REV}:examples/deposits_server/{name}"], cwd=PLUGIN,
                             capture_output=True, text=True, encoding="utf-8").stdout
        with open(os.path.join(old, name), "w", encoding="utf-8") as f:
            f.write(src)
    old_env = {k: v for k, v in env.items() if k != "DEPOSITS_DB"}
    subprocess.run([VPY, "create_tables.py"], cwd=old, env=old_env, capture_output=True)
    added = subprocess.run([VPY, "add_new_commander.py"], cwd=old, env=old_env, capture_output=True, text=True).stdout
    old_key = added.split("key:")[1].split(">")[0] if "key:" in added else ""
    proc, base = start_server(old, old_env, "server_old.log")
    one = entry("E2E Old 1", 10.0, 20.0)
    other = entry("E2E Old 2", -5.0, 7.0)
    for batch in ([one], [one], [one, other]):
        requests.post(base + "/submit", json={"access_key": old_key, "deposits": batch}, timeout=10)
    stop_server(proc)
    old_db = os.path.join(old, "ed_deposits.db")
    check("1 old example: one bookmark posted 3 times + one other -> 4 rows", len(rows(old_db)) == 4,
          f"{len(rows(old_db))} rows")

    # 2. upgrade in place.
    db = os.path.join(OUT, "server", "ed_deposits.db")
    os.makedirs(os.path.dirname(db))
    shutil.copy(old_db, db)
    env["DEPOSITS_DB"] = db
    early = subprocess.run([VPY, "-c", "import deposits_server"], cwd=EXAMPLE, env=env, capture_output=True, text=True)
    check("2 new server on the old db refuses to start and says upgrade",
          early.returncode != 0 and "deposits_cli.py upgrade" in early.stdout + early.stderr,
          (early.stdout + early.stderr).strip()[-160:])
    code, said = cli("upgrade", env=env)
    upgraded = rows(db)
    backup_dir = os.path.join(os.path.dirname(db), "backups")
    backups = sorted(os.listdir(backup_dir)) if os.path.isdir(backup_dir) else []
    check("2 upgrade: exit 0", code == 0, said.strip().replace("\n", " | "))
    check("2 upgrade: a backup in backups/ holding the 4 old rows",
          len(backups) == 1 and len(rows(os.path.join(backup_dir, backups[0]))) == 4, str(backups))
    check("2 upgrade: 2 rows left, one per deposit", len(upgraded) == 2, f"{len(upgraded)} rows")
    revs = [r["rev"] for r in upgraded]
    check("2 upgrade: every row a distinct rev", None not in revs and len(set(revs)) == len(revs), str(revs))
    cli("upgrade", env=env)
    check("2 second upgrade: revs unchanged", [r["rev"] for r in rows(db)] == revs, str([r["rev"] for r in rows(db)]))

    # 3. init refuses an existing db.
    code, said = cli("init", env=env)
    check("3 init on an existing db refuses, rows kept", code != 0 and len(rows(db)) == 2, said.strip()[:120])
    fresh_env = dict(env, DEPOSITS_DB=os.path.join(OUT, "server", "fresh.db"))
    code, said = cli("init", env=fresh_env)
    conn = sqlite3.connect(fresh_env["DEPOSITS_DB"])
    amounts = [r[0] for r in conn.execute("SELECT name FROM amount ORDER BY id")]
    conn.close()
    check("3 init on a new path: tables and lookups", code == 0 and amounts == ["Depleted", "Low", "Medium", "High"],
          str(amounts))

    # 4. CLI commanders.
    keys = {}
    for name in ("Alice", "Bob", "Carol", "Dave", "Erin", "Frank", "Gina"):   # Gina: raw requests of 12-15
        code, said = cli("add", name, env=env)
        keys[name] = said.strip().rsplit(": ", 1)[-1]
        check(f"4 add {name}: 64-hex key", code == 0 and len(keys[name]) == 64
              and all(c in "0123456789abcdef" for c in keys[name]), said.strip())
    code, said = cli("add", "Alice", env=env)
    check("4 add an existing name refuses", code != 0, said.strip())
    cli("disable", "Carol", env=env)
    code, said = cli("list", env=env)
    check("4 list shows Carol disabled", "disabled  Carol" in said, said.strip().replace("\n", " | "))

    proc, base = start_server(EXAMPLE, env, "server.log")
    url = base + "/submit"
    r = requests.post(url, json={"access_key": old_key, "deposits": [one]}, timeout=10)
    check("2 old key accepted by the new server; resend fills planet_radius, no new row",
          r.status_code == 200 and r.json().get("changed") == 1 and len(rows(db)) == 2, r.text[:200])
    r = requests.post(url, json={"access_key": old_key, "deposits": [one]}, timeout=10)
    check("2 second resend: same", r.status_code == 200 and r.json().get("same") == 1, r.text[:200])

    # 5. /health.
    r = requests.get(base + "/health", timeout=5)
    check("5 /health 200 without a key", r.status_code == 200 and r.json() == {"status": "ok"}, r.text[:100])

    # 6. Alice uploads the live bookmark copy through the plugin.
    marks = rs_api.bookmarks()
    before = len(rows(db))
    status = plugin_upload(url, keys["Alice"])
    table = [r for r in rows(db) if r["spotter"] != "Jack Sparrow"]
    check("6 Alice: plugin status", status.startswith(f"{len(marks)} bookmarks uploaded"), status)
    unmatched = [m["id"] for m in marks if not row_of(m, table)]
    check("6 every bookmark has a row on its body + material within 100 m", not unmatched,
          f"{len(marks)} bookmarks, {len(table)} rows, unmatched ids {unmatched[:10]}")
    close = [(a["id"], b["id"]) for i, a in enumerate(table) for b in table[i + 1:]
             if a["body"] == b["body"] and a["material"] == b["material"]
             and near(a["radius"] or b["radius"], a["lat"], a["lon"], b["lat"], b["lon"])]
    check("6 no two rows of one body + material within 100 m", not close, str(close[:10]))
    check("6 every new row spotted by Alice", all(r["spotter"] == "Alice" for r in table),
          str({r["spotter"] for r in table}))
    all_revs = [r["rev"] for r in rows(db)]
    check("6 revs distinct", len(set(all_revs)) == len(all_revs), f"{len(all_revs)} rows")
    check("6 rows = bookmarks less merged ones", len(table) <= len(marks) and len(rows(db)) == before + len(table),
          f"{len(table)} rows for {len(marks)} bookmarks")

    data = json.loads(upload.UPLOAD_DATA_FILEPATH.read_text(encoding="utf-8"))
    tok = data.get("upload_token") or {}
    check("6 upload_data.json keeps the upload token from the answer (64 hex, owner, expiry)",
          len(tok.get("token", "")) == 64 and len(data.get("owner") or "") == 16
          and datetime.datetime.fromisoformat(tok.get("expires", "2000-01-01T00:00:00+00:00")) > datetime.datetime.now(datetime.timezone.utc),
          str({k: (v if k != "token" else f"{len(v)} chars") for k, v in tok.items()}))
    check("6 server log: Alice via access key, new upload token",
          "CMDR Alice via access key, new upload token" in server_log())

    # 7. Alice resends everything.
    n_rows, max_rev = len(rows(db)), max(r["rev"] for r in rows(db))
    status = plugin_upload(url, keys["Alice"])
    check("7 Alice resend: same rows, max rev unchanged",
          len(rows(db)) == n_rows and max(r["rev"] for r in rows(db)) == max_rev,
          f"{status}; rows {len(rows(db))}/{n_rows}, max rev {max(r['rev'] for r in rows(db))}/{max_rev}")

    # 8. Bob uploads the same bookmarks.
    status = plugin_upload(url, keys["Bob"])
    table = [r for r in rows(db) if r["spotter"] != "Jack Sparrow"]
    check("8 Bob: same rows, spotter still Alice",
          len(rows(db)) == n_rows and all(r["spotter"] == "Alice" for r in table), status)

    # 9. Bob marks X depleted; changes Y's rigs, density and moves it 50 m. X, Y, Z: bookmarks alone on
    # their row, not depleted, with a planet radius (50 m must stay inside the 100 m match).
    single = [m for m in marks if len(row_of(m, table)) == 1 and not m["depleted"] and m["planet_radius"]
              and sum(1 for o in marks if row_of(o, table) == row_of(m, table)) == 1]
    if len(single) < 3:
        check("9 three bookmarks alone on their row (premise)", False, f"{len(single)}")
        return
    x, y, z = single[0], single[1], single[2]
    x_row, y_row, z_row = (row_of(m, table)[0] for m in (x, y, z))
    new_rigs = 6 if (y["rigs"] or 0) != 6 else 2
    new_density = "Low" if y["density"] != "Low" else "High"
    moved_lat = y["latitude"] + math.degrees(50.0 / y["planet_radius"])
    set_bookmark(x["id"], depleted_at="2026-12-13T10:00:00Z")
    set_bookmark(y["id"], rigs=new_rigs, density=new_density, latitude=moved_lat)
    status = plugin_upload(url, keys["Bob"], fresh=False)
    now = {r["id"]: r for r in rows(db)}
    check("9 Bob's upload: 2 changed bookmarks sent", status == "2 bookmarks uploaded", status)
    check("9 Bob's depleted mark stored, new rev", now[x_row["id"]]["depleted"] == 1
          and now[x_row["id"]]["rev"] > max_rev, str(now[x_row["id"]]))
    y_now = now[y_row["id"]]
    check("9 Bob's rigs, density and 50 m move on Alice's row ignored, rev unchanged",
          (y_now["rigs"], y_now["density"], y_now["lat"], y_now["lon"], y_now["rev"])
          == (y_row["rigs"], y_row["density"], y_row["lat"], y_row["lon"], y_row["rev"]),
          f"{y_now} vs {y_row}")
    check("9 the moved bookmark made no new row", len(rows(db)) == n_rows, f"{len(rows(db))} vs {n_rows}")

    # 10. Alice (spotter): Y's rigs and density stored, position kept; Z's amount stored;
    # X uploaded not depleted stays depleted.
    set_bookmark(x["id"], depleted_at=None)
    new_amount = "Low" if z["amount"] != "Low" else "Medium"
    set_bookmark(z["id"], amount=new_amount)
    rev_before = max(r["rev"] for r in rows(db))
    status = plugin_upload(url, keys["Alice"])
    now = {r["id"]: r for r in rows(db)}
    y_now = now[y_row["id"]]
    check("10 Alice's rigs and density stored with a new rev, position kept",
          (y_now["rigs"], y_now["density"], y_now["lat"], y_now["lon"]) == (new_rigs, new_density, y_row["lat"],
                                                                            y_row["lon"])
          and y_now["rev"] > rev_before, f"{status}; {y_now}")
    check("10 Alice's amount-only change stored with a new rev",
          now[z_row["id"]]["amount"] == new_amount and now[z_row["id"]]["rev"] > rev_before, str(now[z_row["id"]]))
    check("10 Alice's 'not depleted' does not clear the mark", now[x_row["id"]]["depleted"] == 1,
          str(now[x_row["id"]]))
    check("10 only Y and Z changed: max rev + 2", max(r["rev"] for r in rows(db)) == rev_before + 2,
          f"{max(r['rev'] for r in rows(db))} vs {rev_before}")

    # 9b. Bob's second upload (upload_data.json kept) used his upload token.
    check("9 Bob's upload with upload_data.json kept went in with his upload token",
          "CMDR Bob via upload token" in server_log())

    # 11. Carol is disabled.
    status = plugin_upload(url, keys["Carol"])
    check("11 Carol (disabled): plugin says check Access Key", status == "Upload refused - check Access Key in Settings",
          status)

    # 12. Bad entries skipped, the good one stored.
    n = len(rows(db))
    good = entry("E2E Bad batch", 1.0, 1.0, heading=90.0, terrain="flat", system_address=123)
    batch = [entry("E2E Bad batch", 2.0, 2.0, marked_at="13.12.2026"),
             {k: v for k, v in entry("E2E Bad batch", 3.0, 3.0).items() if k != "latitude"},
             entry("E2E Bad batch", 4.0, 4.0, depleted="yes"), good]
    r = requests.post(url, json={"access_key": keys["Gina"], "deposits": batch}, timeout=10)
    body = r.json() if r.status_code == 200 else {}
    check("12 batch with 3 bad entries: 200, skipped 3, new 1, unknown keys ignored",
          r.status_code == 200 and body.get("skipped") == 3 and body.get("new") == 1 and len(rows(db)) == n + 1,
          r.text[:200])
    r = requests.post(url, json={"access_key": "0" * 32, "deposits": []}, timeout=10)
    check("12 unknown key: 401", r.status_code == 401, str(r.status_code))
    r = requests.post(url, json={"access_key": keys["Gina"], "deposits": []}, timeout=10)
    check("12 empty list: 200", r.status_code == 200, r.text[:100])
    r = requests.post(url, json={"access_key": keys["Gina"]}, timeout=10)
    check("12 no deposits list: 400", r.status_code == 400, str(r.status_code))

    # 17. Upload token: renewal, expiry, an old plugin's request, a disabled commander.
    def server_token():
        return json.loads(upload.UPLOAD_DATA_FILEPATH.read_text(encoding="utf-8"))["upload_token"]["token"]

    def toggle_z():
        now_amount = next(m["amount"] for m in rs_api.bookmarks() if m["id"] == z["id"])
        set_bookmark(z["id"], amount="Medium" if now_amount == "Low" else "Low")

    plugin_upload(url, keys["Alice"])
    first = server_token()
    mark = len(server_log())
    toggle_z()
    status = plugin_upload(url, keys["Alice"], fresh=False)
    check("17 next upload sends the upload token, no new one",
          status == "1 bookmarks uploaded" and "CMDR Alice via upload token\n" in server_log()[mark:]
          and server_token() == first, status)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE upload_token SET expires = datetime('now', '+3 days') WHERE token = ?", (first,))
    conn.commit()
    mark = len(server_log())
    toggle_z()
    status = plugin_upload(url, keys["Alice"], fresh=False)
    second = server_token()
    check("17 token with 3 days left: accepted, not renewed (a token never renews itself)",
          "CMDR Alice via upload token\n" in server_log()[mark:] and "new upload token" not in server_log()[mark:]
          and second == first, status)
    conn.execute("UPDATE upload_token SET expires = datetime('now', '-1 day') WHERE token = ?", (second,))
    conn.commit()
    mark = len(server_log())
    toggle_z()
    status = plugin_upload(url, keys["Alice"], fresh=False)
    log_part = server_log()[mark:]
    check("17 expired token: 401, plugin resends with the access key, stored, new token",
          status == "1 bookmarks uploaded" and "key unknown, expired or disabled" in log_part
          and "CMDR Alice via access key, new upload token" in log_part and server_token() not in (first, second),
          status)
    r = requests.post(url, json={"access_key": keys["Bob"], "deposits": []}, timeout=10)
    body = r.json() if r.status_code == 200 else {}
    check("17 old plugin's request (access key only): 200, answer carries upload_token and expires",
          r.status_code == 200 and len(body.get("upload_token", "")) == 64 and body.get("expires", "").endswith("Z"),
          r.text[:120])
    count = conn.execute("SELECT COUNT(*) FROM upload_token t JOIN commander c ON c.id = t.commander_id"
                         " WHERE c.name = 'Bob'").fetchone()[0]
    check("17 a new token deletes the commander's older ones: 1 row for Bob", count == 1, str(count))
    plugin_upload(url, keys["Bob"])
    bob_token = server_token()
    cli("disable", "Bob", env=env)
    mark = len(server_log())
    toggle_z()
    status = plugin_upload(url, keys["Bob"], fresh=False)
    log_part = server_log()[mark:]
    check("17 disabled commander: plugin's upload token refused, then the access key; panel says check the key",
          status == "Upload refused - check Access Key in Settings"
          and log_part.count("key unknown, expired or disabled") >= 2      # token + key; one more key per 0.5 s check
          and "CMDR Bob via" not in log_part, status)
    r = requests.post(url, json={"access_key": bob_token, "deposits": []}, timeout=10)
    check("17 disabled commander's token: 401", r.status_code == 401, str(r.status_code))
    conn.close()

    # 13. Concurrent posts.
    n = len(rows(db))
    codes = []

    def poster(t):
        for i in range(20):
            res = requests.post(url, json={"access_key": keys["Gina"],
                                           "deposits": [entry(f"E2E Concurrent {t}", float(i), float(t))]},
                                timeout=20)
            codes.append(res.status_code)
    threads = [threading.Thread(target=poster, args=(t,)) for t in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    after = rows(db)
    new_revs = [r["rev"] for r in after if r["body"].startswith("E2E Concurrent")]
    check("13 2 threads x 20 posts: all 200, 40 rows, 40 distinct revs",
          codes.count(200) == 40 and len(after) == n + 40 and len(set(new_revs)) == 40,
          f"codes {set(codes)}, rows {len(after) - n}, revs {len(set(new_revs))}")
    all_revs = [r["rev"] for r in after]
    check("13 all revs distinct over the table", len(set(all_revs)) == len(all_revs))

    # 15. A db error mid-batch: whole batch rolled back, the next request works (no stale ORM objects).
    n = len(rows(db))
    conn = sqlite3.connect(db)
    conn.execute("CREATE TRIGGER e2e_boom BEFORE INSERT ON deposit WHEN NEW.body_id ="
                 " (SELECT id FROM body WHERE name = 'E2E Boom') BEGIN SELECT RAISE(ABORT, 'e2e boom'); END")
    conn.commit()
    r = requests.post(url, json={"access_key": keys["Gina"],
                                 "deposits": [entry("E2E Rollback", 30.0, 30.0), entry("E2E Boom", 31.0, 31.0)]},
                      timeout=10)
    bodies = [b for (b,) in conn.execute("SELECT name FROM body WHERE name IN ('E2E Rollback', 'E2E Boom')")]
    check("15 db error mid-batch: 500, no row and no body of the batch stored",
          r.status_code == 500 and len(rows(db)) == n and not bodies, f"{r.status_code}, bodies {bodies}")
    conn.execute("DROP TRIGGER e2e_boom")
    conn.commit()
    conn.close()
    r = requests.post(url, json={"access_key": keys["Gina"], "deposits": [entry("E2E Rollback", 30.0, 30.0)]},
                      timeout=10)
    check("15 next request with the rolled-back body: 200, new 1",
          r.status_code == 200 and r.json().get("new") == 1 and len(rows(db)) == n + 1, r.text[:200])

    # 16. Flood limits.
    r = requests.post(url, json={"access_key": keys["Dave"],
                                 "deposits": [entry("E2E Flood", float(i), 0.0) for i in range(51)]}, timeout=10)
    check("16 51 entries in one request: 413, nothing stored", r.status_code == 413
          and not [x for x in rows(db) if x["body"] == "E2E Flood"], str(r.status_code))
    big = json.dumps({"access_key": keys["Dave"], "deposits": [], "pad": "x" * 300_000})
    r = requests.post(url, data=big, headers={"Content-Type": "application/json"}, timeout=10)
    check("16 300 KB body: 413", r.status_code == 413, str(r.status_code))
    codes = [requests.post(url, json={"access_key": keys["Dave"], "deposits": []}, timeout=10).status_code
             for _ in range(121)]
    check("16 Dave: 121 requests in a minute -> 120 x 200, the 121st 429, Alice unaffected",
          codes.count(200) == 120 and codes[-1] == 429
          and requests.post(url, json={"access_key": keys["Alice"], "deposits": []}, timeout=10).status_code == 200,
          f"200 x {codes.count(200)}, 429 x {codes.count(429)}")
    r = requests.post(url, json={"access_key": "f" * 32, "deposits": []}, timeout=10)
    check("16 unknown key still 401 while Dave is limited", r.status_code == 401, str(r.status_code))

    # 18. Download: Erin's PC (own db, own upload_data.json) gets the team's deposits; her depleted
    # mark reaches Alice's PC; nothing downloaded is sent back.
    alice_db, alice_data = database.PATH, upload.UPLOAD_DATA_FILEPATH
    erin_dir = os.path.join(OUT, "erin")
    os.makedirs(erin_dir)
    database.PATH = os.path.join(erin_dir, "rhinospotter.db")
    upload.UPLOAD_DATA_FILEPATH = pathlib.Path(erin_dir, "upload_data.json")
    spotcard.save({"system": "E2E Erin", "planet_name": "E2E Erin 1", "commodity": "Monazite",
                   "latitude": 3.0, "longitude": 4.0, "planet_radius": 2_000_000.0, "rigs": 2,
                   "amount": "High", "density": "High", "location_index": 1,
                   "marked_at": "2026-12-13T10:00:00+00:00", "commander": "Erin"})
    mark = len(server_log())
    status = plugin_upload(url, keys["Erin"])
    all_rows = rows(db)
    # Rows in materials the plugin refuses (share.check); none since the server checks materials too.
    server_rows = [r for r in all_rows if r["material"] in spotmark.MATERIALS]
    erin = rs_api.bookmarks()
    pages = server_log()[mark:].count("CMDR Erin downloads")
    erin_log = open(os.path.join(OUT, "upload.log"), encoding="utf-8").read()
    refused = sum(int(n) for n in re.findall(r"team download: (\d+) deposits skipped", erin_log))
    check("18 Erin's first round: her 1 bookmark up, every surface deposit down, in pages of 200",
          len(erin) == len(server_rows) and pages == -(-len(all_rows) // 200)
          and status == f"1 bookmarks uploaded, {len(server_rows) - 1} team bookmarks received",
          f"{len(erin)} local, {len(server_rows)} of {len(all_rows)} on the server, {pages} pages, {status}")
    check("18 server holds only surface materials, the plugin refused none",
          len(server_rows) == len(all_rows) and refused == 0, f"{refused} refused, {len(all_rows) - len(server_rows)} non-surface on the server")
    by_spotter = collections.Counter(b["commander"] for b in erin)
    spotters = collections.Counter(r["spotter"] for r in server_rows)
    check("18 each imported bookmark carries its spotter as commander", by_spotter == spotters,
          f"{dict(by_spotter)} vs {dict(spotters)}")
    no_radius = sum(1 for r in server_rows if r["radius"] is None)
    check("18 deposits without planet radius imported too", no_radius > 0
          and sum(1 for b in erin if b["planet_radius"] is None) == no_radius, str(no_radius))
    mark = len(server_log())
    status = plugin_upload(url, keys["Erin"], fresh=False, timeout=3)
    part = server_log()[mark:]
    def stored_rev():
        return json.loads(upload.UPLOAD_DATA_FILEPATH.read_text(encoding="utf-8"))["download_rev"]

    top = max(r["rev"] for r in rows(db))
    check("18 second round: nothing sent back, one empty download, stored rev = server's top",
          "CMDR Erin downloads" not in part and "submit: new " not in part and "submit: changed " not in part
          and len(rows(db)) == len(all_rows) and stored_rev() == top, f"{status!r}, rev {stored_rev()} vs {top}")
    data = json.loads(upload.UPLOAD_DATA_FILEPATH.read_text(encoding="utf-8"))
    data["download_rev"] = 10 ** 9
    upload.UPLOAD_DATA_FILEPATH.write_text(json.dumps(data), encoding="utf-8")
    mark = len(server_log())
    plugin_upload(url, keys["Erin"], fresh=False, timeout=5)
    check("18 stored rev above the server's (server db replaced): plugin downloads from 0, no duplicates",
          f"CMDR Erin downloads 200 after rev {10 ** 9}" in server_log()[mark:]
          and len(rs_api.bookmarks()) == len(erin) and stored_rev() <= top,
          f"{len(rs_api.bookmarks())} local, rev {stored_rev()}")
    target = next(b for b in erin if b["commander"] == "Alice" and not b["depleted"] and b["planet_radius"])
    set_bookmark(target["id"], amount="Depleted", depleted_at="2026-12-13T11:00:00+00:00")
    status = plugin_upload(url, keys["Erin"], fresh=False)
    stored = next(r for r in rows(db) if r["body"] == target["body"] and r["lat"] == target["latitude"]
                  and r["lon"] == target["longitude"])
    check("18 Erin marks one of Alice's deposits depleted: server row depleted, spotter still Alice",
          status.startswith("1 bookmarks uploaded") and stored["depleted"] and stored["spotter"] == "Alice", status)
    database.PATH, upload.UPLOAD_DATA_FILEPATH = alice_db, alice_data
    alice_before = rs_api.bookmarks()
    status = plugin_upload(url, keys["Alice"], fresh=False, timeout=3)
    alice_after = rs_api.bookmarks()
    known = {b["id"] for b in alice_before}

    def within_100m(a, b):
        radius = a["planet_radius"] or b["planet_radius"]
        if a["body"] != b["body"] or a["material"] != b["material"] or not radius:
            return False
        p1, p2 = math.radians(a["latitude"]), math.radians(b["latitude"])
        h = (math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2)
             * math.sin(math.radians(b["longitude"] - a["longitude"]) / 2) ** 2)
        return 2 * radius * math.asin(math.sqrt(h)) <= 100

    dupes = [b for b in alice_after if b["id"] not in known and any(within_100m(b, o) for o in alice_before)]
    check("18 Alice's pull: Erin's bookmark in once, no new bookmark within 100 m of one she had",
          not dupes and sum(1 for b in alice_after if b["commander"] == "Erin" and b["body"] == "E2E Erin 1") == 1,
          f"{len(alice_before)} -> {len(alice_after)}, {len(dupes)} dupes")
    mine = [b for b in rs_api.bookmarks() if b["body"] == target["body"] and b["material"] == target["material"]
            and b["latitude"] == target["latitude"] and b["longitude"] == target["longitude"]]
    check("18 Alice's next round: her own bookmark depleted, no second one",
          len(mine) == 1 and mine[0]["depleted"], f"{len(mine)} found, {status!r}")
    r = requests.post(url, json={"access_key": keys["Erin"], "deposits": [], "after": 10 ** 9}, timeout=10)
    body = r.json() if r.status_code == 200 else {}
    check("18 after above the highest rev (server db replaced): starts from 0",
          r.status_code == 200 and len(body.get("deposits", [])) == 200 and body.get("more") is True, r.text[:80])
    r = requests.post(url, json={"access_key": keys["Erin"], "deposits": [], "after": "5"}, timeout=10)
    check("18 after not an integer: 400", r.status_code == 400, str(r.status_code))
    r = requests.post(url, json={"access_key": keys["Erin"], "deposits": [], "after": 0},
                      headers={"Accept-Encoding": "gzip"}, timeout=10, stream=True)
    frank_dir = os.path.join(OUT, "frank")
    os.makedirs(frank_dir)
    database.PATH = os.path.join(frank_dir, "rhinospotter.db")
    upload.UPLOAD_DATA_FILEPATH = pathlib.Path(frank_dir, "upload_data.json")
    status = plugin_upload(url, keys["Frank"], timeout=5)
    frank = rs_api.bookmarks()
    surface = sum(1 for r in rows(db) if r["material"] in spotmark.MATERIALS)
    check("18 Frank without bookmarks: one empty POST asks, then every surface deposit down",
          len(frank) == surface and status == f"{surface} team bookmarks received", f"{len(frank)} of {surface}, {status!r}")
    database.PATH, upload.UPLOAD_DATA_FILEPATH = alice_db, alice_data
    check("18 download answer gzip-compressed", r.headers.get("Content-Encoding") == "gzip",
          str(r.headers.get("Content-Encoding")))

    log_before_19 = server_log()            # check 12 counts the skipped lines of checks 1-18 only
    # 19. Hostile input.
    raw = ('{"access_key": "%s", "deposits": [%s]}' % (keys["Erin"], json.dumps(entry("E2E Inf", 7.0, 7.0))
           .replace('"planet_radius": 2000000.0', '"planet_radius": 1e999')))
    r = requests.post(url, data=raw, headers={"Content-Type": "application/json"}, timeout=10)
    stored = [x for x in rows(db) if x["body"] == "E2E Inf"]
    r2 = requests.post(url, json={"access_key": keys["Erin"], "deposits": [], "after": 0}, timeout=10)
    check("19 planet_radius 1e999 (inf): stored without radius, downloads still 200",
          r.status_code == 200 and len(stored) == 1 and stored[0]["radius"] is None and r2.status_code == 200,
          f"{r.status_code}, {stored}, {r2.status_code}")
    bad = [entry("..", 8.0, 8.0), entry("E2E Bad\nname", 8.0, 9.0), entry("E2E Rigs", 8.0, 10.0, rigs=100),
           entry("E2E Loc", 8.0, 11.0, location=10 ** 20), entry("E2E Date", 8.0, 12.0, marked_at="0001-01-01T00:00:00+05:00")]
    r = requests.post(url, json={"access_key": keys["Erin"], "deposits": bad}, timeout=10)
    check("19 '..', newline name, rigs 100, location 10^20, year-1 date: each skipped, batch 200",
          r.status_code == 200 and r.json().get("skipped") == 5, r.text[:120])
    r = requests.post(url, json={"access_key": keys["Erin"], "deposits": [], "after": 2 ** 63}, timeout=10)
    check("19 after 2^63: 400", r.status_code == 400, str(r.status_code))
    host, port = base.split("//")[1].split(":")
    with socket.create_connection((host, int(port)), timeout=5) as sock:
        sock.sendall(b"POST /submit HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
                     b"Content-Length: 2\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n")
        reply = sock.recv(200)
    check("19 Content-Length plus Transfer-Encoding: chunked refused before the body is read",
          b" 411 " in reply.split(b"\r\n")[0] or b" 400 " in reply.split(b"\r\n")[0], reply[:40])
    check("19 /docs and /openapi.json off", requests.get(base + "/docs", timeout=5).status_code == 404
          and requests.get(base + "/openapi.json", timeout=5).status_code == 404)
    code, said = cli("list", env=env)
    check("19 list shows no full access key", keys["Alice"] not in said and keys["Alice"][:4] in said,
          said.strip().splitlines()[0] if said.strip() else "")

    # 21. Plausibility, backups, daily limit.
    server_src = open(os.path.join(EXAMPLE, "deposits_server.py"), encoding="utf-8").read()
    listed = set(re.findall(r'"([A-Z][A-Za-z0-9 -]+)"', server_src.split("MATERIALS = frozenset", 1)[1].split("))", 1)[0]))
    check("21 server material list equals rs_core/spotmark.MATERIALS", listed == set(spotmark.MATERIALS),
          str(listed ^ set(spotmark.MATERIALS)))
    mark = len(server_log())
    r = requests.post(url, json={"access_key": keys["Erin"], "deposits": [
        entry("E2E Painite", 9.0, 1.0, material="Painite"), entry("E2E Old date", 9.0, 2.0, marked_at="2010-01-01T00:00:00Z"),
        entry("E2E Future", 9.0, 3.0, depleted=True, depleted_at="2030-01-01T00:00:00Z")]}, timeout=10)
    part = server_log()[mark:]
    check("21 Painite, a 2010 date, a 2030 date: skipped with the reason",
          r.status_code == 200 and r.json().get("skipped") == 3 and "material not a surface material" in part
          and part.count("before 2014-12-16 or over 24 h ahead (UTC)") >= 2, r.text[:100])
    soon = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M:%S")
    late = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%S")
    r = requests.post(url, json={"access_key": keys["Erin"], "deposits": [
        entry("E2E Naive soon", 9.0, 4.0, marked_at=soon), entry("E2E Naive late", 9.0, 5.0, marked_at=late),
        entry("E2E Offset", 9.0, 6.0, marked_at=late[:19] + "+14:00")]}, timeout=10)
    check("21 no offset = UTC: +20 h kept, +30 h skipped; +30 h written as +14:00 (= +16 h UTC) kept",
          r.status_code == 200 and r.json().get("new") == 2 and r.json().get("skipped") == 1, r.text[:120])
    made = sorted(os.listdir(backup_dir))
    check("21 server start made a backup in backups/", len(made) >= 2 and "backup: " in server_log(), str(made[-1:]))
    for _ in range(15):
        cli("backup", env=env)
    kept = os.listdir(backup_dir)
    check("21 cli backup x15: the newest 14 kept, each a readable db with rows",
          len(kept) == 14 and len(rows(os.path.join(backup_dir, sorted(kept)[-1]))) == len(rows(db)), str(len(kept)))
    requests.post(url, json={"access_key": keys["Frank"], "deposits": [entry("E2E Frank Known", 9.0, 8.0)]}, timeout=10)
    conn = sqlite3.connect(db)
    frank_id = conn.execute("SELECT id FROM commander WHERE name = 'Frank'").fetchone()[0]
    conn.executemany("INSERT INTO deposit (commander_id, uploaded_time, marked_time, latitude, longitude)"
                     " VALUES (?, datetime('now'), datetime('now'), ?, 0)", [(frank_id, i / 1000) for i in range(250)])
    conn.commit()
    mark = len(server_log())
    fresh = datetime.datetime.now(datetime.timezone.utc).isoformat()
    r = requests.post(url, json={"access_key": keys["Frank"], "deposits": [entry("E2E Limit", 9.0, 9.0, marked_at=fresh)]},
                      timeout=10)
    backlog = requests.post(url, json={"access_key": keys["Frank"], "deposits": [entry("E2E Backlog", 9.0, 7.0)]}, timeout=10)
    again = requests.post(url, json={"access_key": keys["Frank"], "deposits": [entry("E2E Frank Known", 9.0, 8.0)]}, timeout=10)
    conn.execute("DELETE FROM deposit WHERE commander_id = ? AND body_id IS NULL", (frank_id,))
    conn.commit()
    conn.close()
    check("21 250 fresh new deposits in 24 h: the next fresh one 429, nothing stored",
          r.status_code == 429 and not [x for x in rows(db) if x["body"] == "E2E Limit"]
          and "CMDR 'Frank' over 250 new deposits in 24 h" in server_log()[mark:], str(r.status_code))
    check("21 at the limit a new bookmark marked 12 days ago (backlog) still 200, new 1",
          backlog.status_code == 200 and backlog.json().get("new") == 1, backlog.text[:120])
    check("21 at the limit a batch of a known deposit still 200, nothing new",
          again.status_code == 200 and again.json().get("new") == 0, again.text[:120])

    # 22. system_address: stored, separates same-named systems, filled later, sent in the download.
    def gina(*entries, **extra):
        return requests.post(url, json={"access_key": keys["Gina"], "deposits": list(entries), **extra}, timeout=10)

    a = gina(entry("E2E Addr", 5.0, 5.0, system_address=111))
    b = gina(entry("E2E Addr", 5.0, 5.0, system_address=222))
    c = gina(entry("E2E Addr", 5.0, 5.0))
    addr_rows = [x for x in rows(db) if x["body"] == "E2E Addr"]
    check("22 same body/spot, address 111 then 222: two deposits; without an address: no third",
          [r.json().get("new") for r in (a, b, c)] == [1, 1, 0] and len(addr_rows) == 2,
          f"{[r.text[:60] for r in (a, b, c)]}, {len(addr_rows)} rows")
    gina(entry("E2E Addr Late", 5.0, 6.0))
    top = gina().json()["rev"]
    filled = gina(entry("E2E Addr Late", 5.0, 6.0, system_address=333))
    page = gina(after=top).json().get("deposits", [])
    check("22 address sent later fills the stored row, raises rev, comes down in the download",
          filled.json().get("changed") == 1 and [d.get("system_address") for d in page if d["body"] == "E2E Addr Late"] == [333],
          f"{filled.text[:80]} | {[(d['body'], d.get('system_address')) for d in page]}")
    huge = gina(entry("E2E Addr Huge", 5.0, 7.0, system_address=2 ** 63))
    conn = sqlite3.connect(db)
    huge_addr = conn.execute("SELECT d.system_address FROM deposit d JOIN body b ON b.id = d.body_id "
                             "WHERE b.name = 'E2E Addr Huge'").fetchall()
    cols = {c[1] for c in conn.execute("PRAGMA table_info(deposit)")}
    conn.close()
    check("22 address 2^63: entry stored, address dropped", huge.json().get("new") == 1 and huge_addr == [(None,)],
          f"{huge.text[:80]} {huge_addr}")
    check("22 upgraded pre-8.0.0 db has the system_address column", "system_address" in cols, str(sorted(cols)))

    # 23. Mined again: mined_again_at newer than the Depleted mark clears it, from any commander.
    def frank(*entries, **extra):
        return requests.post(url, json={"access_key": keys["Frank"], "deposits": list(entries), **extra}, timeout=10)

    def again_state():
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        got = conn.execute("SELECT d.depleted, d.depleted_time, d.mined_again_time FROM deposit d "
                           "JOIN body b ON b.id = d.body_id WHERE b.name = 'E2E Again'").fetchall()
        conn.close()
        return got

    spot = dict(depleted=True, depleted_at="2026-12-01T10:00:00Z")
    gina(entry("E2E Again", 5.0, 9.0, **spot))
    top = gina().json()["rev"]
    r1 = frank(entry("E2E Again", 5.0, 9.0, depleted=False, mined_again_at="2026-12-05T10:00:00Z"))
    s1 = again_state()
    page = [d for d in gina(after=top).json().get("deposits", []) if d["body"] == "E2E Again"]
    check("23 another commander's mined_again_at after the mark: active again, sent in the download",
          r1.json().get("changed") == 1 and s1 and not s1[0][0] and s1[0][2]
          and page and page[0]["depleted"] is False and page[0]["mined_again_at"] == "2026-12-05T10:00:00Z",
          f"{r1.text[:60]} {s1} {page[:1]}")
    gina(entry("E2E Again", 5.0, 9.0, **spot))
    check("23 the old Depleted mark sent again (12-01, before 12-05): stays active", not again_state()[0][0], str(again_state()))
    gina(entry("E2E Again", 5.0, 9.0, depleted=True, depleted_at="2026-12-10T10:00:00Z"))
    frank(entry("E2E Again", 5.0, 9.0, depleted=False))
    frank(entry("E2E Again", 5.0, 9.0, depleted=False, mined_again_at="2026-12-08T10:00:00Z"))
    check("23 new mark 12-10; depleted false without mined_again_at, or with 12-08: stays depleted",
          bool(again_state()[0][0]), str(again_state()))

    # 24. .env: values from the file, the environment wins, a bad value stops the start with its key.
    env_file = os.path.join(OUT, "test.env")
    with open(env_file, "w", encoding="utf-8") as f:
        f.write("# comment\nMAX_BATCH=2\nPAGE = 7\nTOKEN_DAYS=\"3\"\nBACKUPS_KEPT=\n")
    probe = "import deposits_server as s, deposits_util as u; print(s.MAX_BATCH, s.PAGE, u.TOKEN_DAYS, u.BACKUPS_KEPT, s.RATE_PER_MIN)"
    read = subprocess.run([VPY, "-c", probe], cwd=EXAMPLE, capture_output=True, text=True,
                          env={**env, "DEPOSITS_ENV": env_file, "PAGE": "9"})
    check("24 .env read (2, 3), environment wins (PAGE 9), empty and missing keep defaults (14, 120)",
          read.stdout.split() == ["2", "9", "3", "14", "120"], (read.stdout + read.stderr).strip()[-200:])
    with open(env_file, "a", encoding="utf-8") as f:
        f.write("RATE_PER_MIN=lots\n")
    bad = subprocess.run([VPY, "-c", probe], cwd=EXAMPLE, capture_output=True, text=True,
                         env={**env, "DEPOSITS_ENV": env_file})
    check("24 RATE_PER_MIN=lots: no start, the message names the key",
          bad.returncode != 0 and "RATE_PER_MIN='lots'" in bad.stderr, bad.stderr.strip()[-160:])

    # 25. Update: release check logs a newer release; update.bat stops, copies, installs, starts again.
    import http.server, io, zipfile                    # noqa: E401
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as z:
        tracked = subprocess.run(["git", "ls-files"], cwd=EXAMPLE, capture_output=True, text=True).stdout.split()
        for name in tracked:
            data = open(os.path.join(EXAMPLE, name), "rb").read()
            if name == "deposits_update.py":
                data = data.replace(b"VERSION = '1.0.0'", b"VERSION = '9.9.9'")
            z.writestr(f"EDRhinoSpotterTeamServer-9.9.9/{name}", data)
        z.writestr("EDRhinoSpotterTeamServer-9.9.9/NEW.txt", "new in 9.9.9")
        z.writestr("EDRhinoSpotterTeamServer-9.9.9/.env", "PORT=1\n")
        z.writestr("EDRhinoSpotterTeamServer-9.9.9/../escaped.txt", "x")

    class Releases(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/releases/latest":
                self.send_response(302)
                self.send_header("Location", "/releases/tag/v9.9.9")
                self.end_headers()
                return
            body = zip_buf.getvalue() if self.path == "/archive/refs/tags/v9.9.9.zip" else b"ok"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    releases = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Releases)
    threading.Thread(target=releases.serve_forever, daemon=True).start()
    upd = os.path.join(OUT, "upd")
    shutil.copytree(EXAMPLE, upd, ignore=shutil.ignore_patterns(".git", "__pycache__", "server.pid", "server.log", ".env", "backups"))
    port = free_port()
    upd_db = os.path.join(OUT, "upd.db")
    with open(os.path.join(upd, ".env"), "w", encoding="utf-8") as f:
        f.write(f"PORT={port}\nDEPOSITS_DB={upd_db}\n")
    env_before = open(os.path.join(upd, ".env"), encoding="utf-8").read()
    upy = os.path.join(upd, ".venv", "Scripts", "python.exe")
    upd_env = {**{k: v for k, v in env.items() if k != "DEPOSITS_DB"},
               "TEAMSERVER_RELEASES": f"http://127.0.0.1:{releases.server_port}"}
    subprocess.run([upy, "deposits_cli.py", "init"], cwd=upd, env=upd_env, capture_output=True)
    subprocess.run([upy, "deposits_cli.py", "add", "Upd"], cwd=upd, env=upd_env, capture_output=True)
    upd_log = open(os.path.join(OUT, "upd_server.log"), "ab")
    subprocess.Popen(["cmd", "/c", os.path.join(upd, "run_server.bat")], cwd=upd, env=upd_env, stdout=upd_log, stderr=upd_log)

    def upd_up():
        try:
            return requests.get(f"http://127.0.0.1:{port}/health", timeout=0.5).status_code == 200
        except requests.RequestException:
            return False
    started = wait_for(upd_up, 30)
    wait_for(lambda: "update available" in open(os.path.join(OUT, "upd_server.log"), encoding="utf-8", errors="replace").read(), 10)
    pid_file = os.path.join(upd, "server.pid")
    pid_before = open(pid_file).read().strip() if os.path.exists(pid_file) else None
    said = open(os.path.join(OUT, "upd_server.log"), encoding="utf-8", errors="replace").read()
    check("25 server start: server.pid written, release check logs 'update available: v9.9.9'",
          started and pid_before and "update available: v9.9.9 (running 1.0.0)" in said, said.strip()[-200:])
    checked = subprocess.run([upy, "deposits_update.py", "check"], cwd=upd, env=upd_env, capture_output=True, text=True)
    check("25 deposits_update.py check: exit 0, names v9.9.9", checked.returncode == 0 and "v9.9.9" in checked.stdout,
          checked.stdout.strip())
    applied = subprocess.run(["cmd", "/c", os.path.join(upd, "update.bat")], cwd=upd, env=upd_env,
                             capture_output=True, text=True, timeout=300)
    back = wait_for(upd_up, 30)
    pid_after = open(pid_file).read().strip() if os.path.exists(pid_file) else None
    version = re.search(r"VERSION = '([^']+)'", open(os.path.join(upd, "deposits_update.py"), encoding="utf-8").read())
    commanders = sqlite3.connect(upd_db).execute("SELECT name FROM commander").fetchall()
    check("25 update.bat: stopped, 9.9.9 files in, .env and db kept, '..' entry not written, server up again with a new pid",
          applied.returncode == 0 and back and pid_after and pid_after != pid_before
          and version and version.group(1) == "9.9.9" and os.path.exists(os.path.join(upd, "NEW.txt"))
          and open(os.path.join(upd, ".env"), encoding="utf-8").read() == env_before
          and commanders == [("Upd",)] and not os.path.exists(os.path.join(OUT, "escaped.txt")),
          f"rc {applied.returncode}, up {back}, pid {pid_before}->{pid_after}, {version and version.group(1)}, "
          f"{commanders} | {applied.stdout.strip()[-200:]} {applied.stderr.strip()[-200:]}")
    if pid_after:
        subprocess.run(["taskkill", "/F", "/T", "/PID", pid_after], capture_output=True)
    releases.shutdown()

    # 20. Fuzz: 110 requests with mutated entries (Frank's key), 100 junk bodies before the key check.
    rng = random.Random(20261213)
    junk_values = [None, True, -1, 0, 2 ** 70, -1e308, 1e308, "", " ", "..", "x" * 5000, "\u202e\x00\n",
                   "Z", [], {}, [1, 2], {"a": 1}, "2026-13-45", "0001-01-01T00:00:00+14:00", "NaN"]
    codes = collections.Counter()
    for _ in range(110):
        batch = []
        for _ in range(rng.randint(0, 5)):
            e = entry(f"E2E Fuzz {rng.randint(0, 9)}", rng.uniform(-90, 90), rng.uniform(-180, 180))
            for key in rng.sample(sorted(e), rng.randint(1, 4)):
                if rng.random() < 0.2:
                    del e[key]
                else:
                    e[key] = rng.choice(junk_values)
            batch.append(e if rng.random() < 0.9 else rng.choice(junk_values))
        body = {"access_key": keys["Frank"], "deposits": batch}
        if rng.random() < 0.2:
            body["after"] = rng.choice(junk_values)
        codes[requests.post(url, json=body, timeout=10).status_code] += 1
    for _ in range(100):
        raw = rng.choice([b"", b"{", b"[]", b"null", b'{"access_key": 5}', b'{"deposits": "x"}',
                          bytes(rng.getrandbits(8) for _ in range(rng.randint(1, 300)))])
        codes[requests.post(url, data=raw, headers={"Content-Type": "application/json"}, timeout=10).status_code] += 1
    check("20 fuzz: 210 mutated or junk requests, no 500, server still answers /health",
          500 not in codes and requests.get(base + "/health", timeout=5).status_code == 200, str(dict(codes)))

    with open(os.path.join(OUT, "server.log"), encoding="utf-8") as f:
        log = f.read()
    reasons = ("entry 0 skipped: bad date", "entry 1 skipped: missing latitude",
               "entry 2 skipped: depleted not true/false")
    check("12 server log names each skipped entry and why", log_before_19.count("skipped:") == 3
          and all(reason in log_before_19 for reason in reasons), f"{log_before_19.count('skipped:')} skipped lines")
    check("15 server log: one error, the injected one, batch rolled back",
          log.count(" ERROR ") == 1 and "batch of 2 rolled back" in log and "e2e boom" in log,
          f"{log.count(' ERROR ')} ERROR lines")


try:
    main()
except Exception:
    check("harness ran to the end", False, traceback.format_exc()[-400:])
finally:
    for proc in servers:
        if proc.poll() is None:
            stop_server(proc)

for path, st in live_before.items():
    now = os.stat(path)
    check(f"14 live {os.path.basename(path)} untouched", (st.st_size, st.st_mtime_ns) == (now.st_size, now.st_mtime_ns))
check("14 harness db is the run copy", database.PATH.startswith(OUT), database.PATH)

with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as report:
    report.write(f"deposits server E2E  {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    report.write(f"{len(lines) - failed}/{len(lines)} passed\n\n" + "\n".join(lines) + "\n")
print(f"{len(lines) - failed}/{len(lines)} passed  ->  {OUT}")
sys.exit(1 if failed else 0)
