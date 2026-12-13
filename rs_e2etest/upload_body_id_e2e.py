"""E2E: the upload POST carries body_id (8.1.1) and body_id is not in the checksum.

Run: py -3.13 rs_e2etest/upload_body_id_e2e.py, with LOCALAPPDATA set to a scratch folder that
holds RhinoSpotter/db/rhinospotter.db (a copy of the live db). A loopback HTTP server records the
POST body; the real rs_core.upload.UploadCore sends to it. Exit 1 on FAIL.
"""
import http.server
import json
import os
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
batch = core._get_new_bookmarks()[:3]
core._send_to_server(batch)
server.shutdown()

sent = received[0]['deposits'] if received else []
with_id = [entry.get('body_id') for entry in sent]
checks = [
    ('1 one POST with 3 deposits', len(received) == 1 and len(sent) == 3, len(sent)),
    ('2 every deposit has an int body_id', all(isinstance(v, int) for v in with_id), with_id),
    ('3 body_id not in BOOKMARK_CHECKSUM_FIELDS (no re-upload)',
     'body_id' not in upload.BOOKMARK_CHECKSUM_FIELDS, upload.BOOKMARK_CHECKSUM_FIELDS),
]

failed = 0
for name, ok, detail in checks:
    print('PASS' if ok else 'FAIL', name, f'[{detail}]')
    failed += not ok

print(f'{len(checks) - failed}/{len(checks)} passed')
sys.exit(1 if failed else 0)
