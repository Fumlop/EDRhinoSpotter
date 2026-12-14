"""E2E: upload checksums keyed by bookmark id; version 2 coordinate keys migrated. Checks: upload_key.md.

Run from the plugin folder:  py -3.13 rs_e2etest/upload_key_e2e.py
Copies the live db (sqlite backup, read only) and upload_data.json into rs_e2etest/out/<timestamp>/,
points LOCALAPPDATA there before rs_core loads. Writes report.txt there. Exit 1 on FAIL.
"""

import collections
import http.server
import importlib.util
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = os.path.join(HERE, "out", time.strftime("%Y%m%d-%H%M%S"))
LIVE = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter")
STORE = os.path.join(OUT, "RhinoSpotter")
os.makedirs(os.path.join(STORE, "db"))
source = sqlite3.connect(f"file:{os.path.join(LIVE, 'db', 'rhinospotter.db')}?mode=ro", uri=True)
target = sqlite3.connect(os.path.join(STORE, "db", "rhinospotter.db"))
source.backup(target)
target.close()
source.close()
shutil.copy(os.path.join(LIVE, "upload_data.json"), os.path.join(STORE, "upload_data.json"))
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)

received = []


class Recorder(http.server.BaseHTTPRequestHandler):
    """Stores each POST's deposits; answers 200 {"status": "ok"}."""

    def do_POST(self):
        received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["deposits"])
        answer = b'{"status": "ok"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *args):
        pass


server = http.server.HTTPServer(("127.0.0.1", 0), Recorder)
threading.Thread(target=server.serve_forever, daemon=True).start()

from rs_core import upload                      # noqa: E402  (after LOCALAPPDATA)
from rs_core.logging import logger              # noqa: E402

lines = []
handler = logging.Handler()
handler.emit = lambda record: lines.append(record.getMessage())
logger.addHandler(handler)

values = {upload.UPLOAD_URL_KEY: f"http://127.0.0.1:{server.server_port}/submit",
          upload.UPLOAD_ACCESS_KEY_KEY: "e2e-key"}
stub = types.SimpleNamespace(get_str=lambda key, default="": values.get(key, default),
                             get_bool=lambda key, default=False: default)

# rs_core/upload.py before the fix (main at c0f7aaf, 8.1.2), loaded beside this branch's under another name
BEFORE = "c0f7aaf"
main_path = os.path.join(OUT, "upload_main.py")
with open(main_path, "w", encoding="utf-8") as handle:
    handle.write(subprocess.run(["git", "show", f"{BEFORE}:rs_core/upload.py"], cwd=PLUGIN, capture_output=True,
                                text=True, encoding="utf-8", check=True).stdout)
spec = importlib.util.spec_from_file_location("upload_main", main_path)
upload_main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upload_main)
for module in (upload, upload_main):
    module.config = stub

FILE = upload.UPLOAD_DATA_FILEPATH
with open(FILE, encoding="utf-8") as handle:
    original = handle.read()
v2 = json.loads(original)
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def rounds(core, count):
    """`count` rounds of _get_new_bookmarks + _send_batch; the ids found new in each."""
    stop = threading.Event()
    found = []
    for _ in range(count):
        new = core._get_new_bookmarks()
        found.append(sorted(b["id"] for b in new))
        if new:
            core._send_batch(new, stop)
    return found


marks = upload.rs_api.bookmarks()
shared = collections.Counter(upload.UploadCore._legacy_key(b) for b in marks)
collisions = {key: n for key, n in shared.items() if n > 1}
check("0 data: a legacy key shared by 2+ bookmarks", collisions, str(collisions))
check("0 upload_data.json is version 2", v2.get("version") == 2, str(v2.get("version")))

# 1. c0f7aaf on the copy: the bug
old = rounds(upload_main.UploadCore(), 3)
check("1 before the fix (c0f7aaf): one bookmark new in each of 3 rounds", all(len(found) == 1 for found in old), str(old))

# 2-3. this branch, from the same version 2 file
with open(FILE, "w", encoding="utf-8") as handle:
    handle.write(original)
received.clear()
lines.clear()
core = upload.UploadCore()
rev_loaded = core._download_rev        # before a send: the stub URL is another owner, _use_owner drops it
new = rounds(core, 3)
check("2 round 1: the same set as c0f7aaf round 1, no full re-upload", new[0] == old[0],
      f"{new[0]} vs {old[0]}")
check("3 rounds 2 and 3: nothing new", new[1] == [] and new[2] == [], str(new[1:]))
check("3 one POST with one deposit in all", [len(batch) for batch in received] == [len(old[0])],
      str([len(batch) for batch in received]))

# 4-6. the saved file
with open(FILE, encoding="utf-8") as handle:
    saved = json.load(handle)
ids = {str(b["id"]) for b in marks}
check("4 saved version 3", saved.get("version") == 3, str(saved.get("version")))
check("4 keys are exactly the bookmark ids", set(saved["uploaded_bookmark_checksums"]) == ids,
      f"{len(saved['uploaded_bookmark_checksums'])} keys, {len(ids)} bookmarks")
check("5 fresh UploadCore from the saved file: nothing new", upload.UploadCore()._get_new_bookmarks() == [])
check("6 download_rev of the version 2 file loaded", rev_loaded == v2.get("download_rev"),
      f"{v2.get('download_rev')} -> {rev_loaded}")
migrated = [line for line in lines if "checksums moved to bookmark ids" in line]
check("7 migration logged", migrated, migrated[0] if migrated else "")

# 8. Settings "Reload team bookmarks" with uploads off saves before any migration
with open(FILE, "w", encoding="utf-8") as handle:
    handle.write(original)
upload.UploadCore().reload_team()                   # worker not running: rev 0 saved now
with open(FILE, encoding="utf-8") as handle:
    kept = json.load(handle)
check("8 reload_team, worker stopped: file stays version 2 with its coordinate keys",
      kept.get("version") == 2 and kept["uploaded_bookmark_checksums"] == v2["uploaded_bookmark_checksums"]
      and kept.get("download_rev") == 0, f"version {kept.get('version')}, rev {kept.get('download_rev')}")
after_reload = rounds(upload.UploadCore(), 1)[0]
check("8 migration after that: the same set as round 1", after_reload == old[0], str(after_reload))

# 9. a deleted bookmark's checksum leaves the file
gone = str(marks[0]["id"])
db = sqlite3.connect(os.path.join(STORE, "db", "rhinospotter.db"))
with db:
    db.execute("DELETE FROM bookmarks WHERE id = ?", (marks[0]["id"],))
db.close()                                          # the copy is removed at the end
pruned = upload.UploadCore()
had = gone in pruned._uploaded_bookmarks_checksums
nothing = pruned._get_new_bookmarks()
pruned._save_upload_data()
with open(FILE, encoding="utf-8") as handle:
    left = json.load(handle)["uploaded_bookmark_checksums"]
check("9 deleted bookmark: its id dropped from upload_data.json, nothing new",
      had and gone not in left and nothing == [] and len(left) == len(marks) - 1,
      f"id {gone}: before {had}, after {gone in left}, {len(left)} keys")
server.shutdown()

failed = [r for r in results if not r[1]]
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as report:
    report.write(f"upload key E2E  {time.strftime('%Y-%m-%d %H:%M:%S')}  {len(marks)} bookmarks\n")
    report.write(f"{len(results) - len(failed)}/{len(results)} passed\n\n")
    for name, ok, detail in results:
        report.write(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else "") + "\n")
os.remove(os.path.join(STORE, "db", "rhinospotter.db"))     # a copy of the live db; report stays
print(f"{len(results) - len(failed)}/{len(results)} passed  ->  {OUT}")
sys.exit(1 if failed else 0)
