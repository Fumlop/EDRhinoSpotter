"""E2E: the upload POST carries body_id (8.1.1); body_id in the checksum (8.1.2): one full re-upload, then none.

Run: py -3.13 rs_e2etest/upload_body_id_e2e.py, with LOCALAPPDATA set to a scratch folder that
holds RhinoSpotter/db/rhinospotter.db (a copy of the live db). A loopback HTTP server records the
POST body; the real rs_core.upload.UploadCore sends to it. Exit 1 on FAIL.
"""
import ast
import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
import types

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PLUGIN)

live = os.path.normcase(os.path.expanduser('~/AppData/Local'))
if os.path.normcase(os.path.abspath(os.environ.get('LOCALAPPDATA', live))) == live:
    sys.exit('LOCALAPPDATA is the live one: set it to a scratch folder with a db copy')

received = []


class _Recorder(http.server.BaseHTTPRequestHandler):
    """Stores each POST body as JSON; answers 200 {"status": "ok"}."""

    def do_POST(self):
        length = int(self.headers['Content-Length'])
        received.append(json.loads(self.rfile.read(length)))

        answer = b'{"status": "ok"}'
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *args):
        pass


server = http.server.HTTPServer(('127.0.0.1', 0), _Recorder)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f'http://127.0.0.1:{server.server_port}/submit'

from rs_core import upload      # noqa: E402  (after sys.path)

values = {upload.UPLOAD_URL_KEY: url, upload.UPLOAD_ACCESS_KEY_KEY: 'e2e-key'}
upload.config = types.SimpleNamespace(get_str=lambda key, default='': values.get(key, default),
                                      get_bool=lambda key, default=False: default)

core = upload.UploadCore()
core._uploaded_bookmarks_checksums, core._legacy_checksums = {}, {}    # every bookmark new, whatever the scratch file holds
batch = core._get_new_bookmarks()[:3]
core._send_to_server(batch)
server.shutdown()

sent = received[0]['deposits'] if received else []
with_id = [entry.get('body_id') for entry in sent]

# 8.1.1's field list from its tag: the checksums an 8.1.1 upload_data.json holds.
source = subprocess.run(['git', 'show', 'v8.1.1:rs_core/upload.py'], cwd=PLUGIN, capture_output=True,
                        text=True, encoding='utf-8').stdout
old_fields = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                  if isinstance(node, ast.Assign) and node.targets[0].id == 'BOOKMARK_CHECKSUM_FIELDS')
own = [b for b in upload.rs_api.bookmarks() if not b.get('team')]


def old_checksum(bookmark):
    md5 = hashlib.md5()
    for field in old_fields:
        md5.update(str(bookmark[field]).encode('utf-8'))
    return md5.hexdigest()


core._uploaded_bookmarks_checksums = {core._get_bookmark_dict_key(b): old_checksum(b) for b in own}
after_update = len([b for b in core._get_new_bookmarks() if not b.get('team')])
core._uploaded_bookmarks_checksums = {core._get_bookmark_dict_key(b): core._get_bookmark_checksum(b) for b in own}
after_resend = len([b for b in core._get_new_bookmarks() if not b.get('team')])
checks = [
    ('1 one POST with 3 deposits', len(received) == 1 and len(sent) == 3, len(sent)),
    ('2 every deposit has an int body_id', all(isinstance(v, int) for v in with_id), with_id),
    ('3 upload_data.json of 8.1.1 (git tag): every own bookmark sent once more (body_id joined the checksum)',
     'body_id' not in old_fields and own and after_update == len(own), f'{after_update} of {len(own)}'),
    ('4 after that upload: nothing sent again', after_resend == 0, after_resend),
]

failed = 0
for name, ok, detail in checks:
    print('PASS' if ok else 'FAIL', name, f'[{detail}]')
    failed += not ok

print(f'{len(checks) - failed}/{len(checks)} passed')
sys.exit(1 if failed else 0)
