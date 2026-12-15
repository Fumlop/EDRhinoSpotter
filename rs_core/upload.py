"""Bookmark upload to a team server. docs/UPLOAD.md."""

import datetime
import hashlib
import json
import os
import pathlib
import threading
import urllib.parse

from rs_core import atomic, database, team
from rs_core.logging import logger
import rs_api

try:
    import requests         # ships inside EDMC, with its own certificates
except ImportError:         # a bare interpreter without it
    requests = None

try:
    from config import config
except ImportError:         # running outside EDMC
    config = None


UPLOAD_DATA_FILEPATH = pathlib.Path(database.ROOT, 'upload_data.json')
# 2 (8.1.0): download_rev from 1 read as 0, once: every deposit again with id, terrain, depleted_by
# 3 (8.2.0): checksums keyed by bookmark id; version 1-2 coordinate keys moved where the checksum matches
UPLOAD_DATA_VERSION = 3

NEW_BOOKMARKS_CHECK_INTERVAL        = 60 * 30   # s between checks
UPLOAD_RETRY_WAIT                   = 5         # s between attempts
STOP_JOIN_TIMEOUT                   = 1
UPLOAD_TIMEOUT                      = 20        # s per request
MAX_UPLOAD_ATTEMPTS                 = 3
UPLOAD_BATCH                        = 50        # bookmarks per POST
MAX_DOWNLOAD_PAGES                  = 50        # pages per check; the example server sends 200 deposits a page
MAX_ANSWER                          = 2 * 1024 * 1024   # bytes of a decoded answer; a page of 200 is about 60 KB
MAX_TOKEN_DAYS                      = 60        # an upload token's "expires" is cut to this, d


UPLOAD_ENABLED_KEY              = 'rhinospotter_uploading_enabled'
UPLOAD_INCLUDE_CMDR_NAME_KEY    = 'rhinospotter_upload_cmdr_name'
UPLOAD_URL_KEY                  = 'rhinospotter_upload_url'
UPLOAD_ACCESS_KEY_KEY           = 'rhinospotter_upload_access_key'

# http allowed only to these.
LOOPBACK_HOSTS = ('localhost', '127.0.0.1', '::1')

BOOKMARK_CHECKSUM_FIELDS = [
    'system',
    'system_address',           # 8.0.0: added; every bookmark is uploaded once more after the update
    'body',
    'material',
    'location',
    'latitude',
    'longitude',
    'rigs',
    'density',
    'amount',
    'depleted',
    'depleted_at',
    'mined_again_at',           # 8.0.0: added with system_address
    'marked_at',
    'terrain',                  # 8.1.0: added; every bookmark is uploaded once more after the update
    'body_id',                  # 8.1.2: added, as terrain; team server 1.5.0 keys bodies by it
]
# Team bookmarks (downloaded): only these count; the server ignores a teammate's position, rigs, density, terrain.
TEAM_CHECKSUM_FIELDS = ['amount', 'depleted', 'depleted_at', 'mined_again_at']
FEATURES = ['deleted']          # download: deleted deposits come with "deleted": true (team server 1.2.0)


def missing_settings() -> str:
    """'' when URL and access key are set, else the line naming what to set."""
    url = (config.get_str(UPLOAD_URL_KEY, default='') or '').strip()
    key = (config.get_str(UPLOAD_ACCESS_KEY_KEY, default='') or '').strip()
    if not url and not key:
        return 'Set the upload server URL and access key in Settings'
    if not url:
        return 'Set the upload server URL in Settings'
    if not key:
        return 'Set the upload access key in Settings'
    return ''


class UploadError(IOError):
    """str() is the panel line."""


class UploadCore():
    """Upload worker; uploads while `enabled`."""

    def __init__(self, enabled=False):
        self.enabled = enabled
        self.status_msg = ''
        self.progress = None

        self._uploaded_bookmarks_checksums = {}
        # Token and rev belong to one server URL + Access Key (_owner); a change of either drops both.
        self._owner_id = None
        self._upload_token = None          # {'token', 'expires' (ISO 8601)} from a 200, or None
        self._download_rev = None          # int once a 200 carried "rev" (server has downloads)
        self._probed = False               # empty POST sent this run for _owner_id
        self._upload_thread = None
        self._stop = threading.Event()
        self._wake = threading.Event()     # set by update(): check now
        self._reload = threading.Event()   # set by reload_team(): the worker's next _pull starts at rev 0

        self._load_upload_data()

    def _load_upload_data(self) -> None:
        """Checksums and upload token from UPLOAD_DATA_FILEPATH; {} and None on any read error."""
        self._uploaded_bookmarks_checksums = {}
        self._legacy_checksums = {}         # version 1-2 file: coordinate keys, until _get_new_bookmarks
        self._owner_id = self._upload_token = self._download_rev = None
        if not UPLOAD_DATA_FILEPATH.exists():
            return
        try:
            with open(UPLOAD_DATA_FILEPATH, 'r', encoding='utf-8') as in_file:
                data = json.load(in_file)
            checksums = data.get('uploaded_bookmark_checksums', {})
            if not isinstance(checksums, dict):
                raise ValueError('uploaded_bookmark_checksums is not an object')
        except (OSError, ValueError, AttributeError) as exc:
            logger.error(f'Upload: upload_data.json unreadable, starting empty: {exc!r}')
            return
        version = data.get('version') if isinstance(data.get('version'), int) else 1
        if version >= 3:
            self._uploaded_bookmarks_checksums = checksums
        else:
            self._legacy_checksums = checksums
        self._owner_id = data.get('owner')
        token = data.get('upload_token')
        if isinstance(token, dict) and all(isinstance(token.get(k), str) for k in ('token', 'expires')):
            self._upload_token = token
        if isinstance(data.get('download_rev'), int):
            self._download_rev = data['download_rev'] if version >= 2 else 0

    def _save_upload_data(self) -> None:
        """Checksums to UPLOAD_DATA_FILEPATH; version 2 with the coordinate keys while not migrated."""
        legacy = bool(self._legacy_checksums)     # reload_team, worker stopped: saves before a migration
        data = {
            'version': 2 if legacy else UPLOAD_DATA_VERSION,
            'uploaded_bookmark_checksums': (self._legacy_checksums if legacy
                                            else self._uploaded_bookmarks_checksums),
            'owner': self._owner_id,
            'upload_token': self._upload_token,
            'download_rev': self._download_rev,
        }
        os.makedirs(UPLOAD_DATA_FILEPATH.parent, exist_ok=True)
        atomic.write_text(str(UPLOAD_DATA_FILEPATH), json.dumps(data, indent=4))

    def _get_bookmark_checksum(self, bookmark) -> str:
        """MD5 hex of the BOOKMARK_CHECKSUM_FIELDS values, in that order; TEAM_CHECKSUM_FIELDS for a team bookmark."""
        md5 = hashlib.md5()
        for field_name in TEAM_CHECKSUM_FIELDS if bookmark.get('team') else BOOKMARK_CHECKSUM_FIELDS:
            md5.update(str(bookmark[field_name]).encode('utf-8'))
        return md5.hexdigest()

    def _get_bookmark_dict_key(self, bookmark) -> str:
        """Checksum key: the bookmarks.id row id, as a string (JSON object key)."""
        return str(bookmark['id'])

    @staticmethod
    def _legacy_key(bookmark) -> str:
        """Version 1-2 checksum key: system, body, lat, lon. Two materials at one spot share it."""
        system, body = bookmark['system'] or '', bookmark['body'] or ''
        body_name = body[len(system)+1:] if system and body.startswith(system) else body
        return f"{system}, {body_name} ({bookmark['latitude']}, {bookmark['longitude']})"

    @staticmethod
    def _is_teammates(bookmark) -> bool:
        """A team bookmark with no mark of this commander: no ton mined there after a Depleted mark
        (`mined_again_at`), no Depleted mark without a teammate's name (`depleted_by`). Taken off
        Depleted by time (yields.regrow) counts as none: the server does that itself."""
        mine = bookmark['mined_again_at'] or (bookmark['depleted'] and not bookmark['depleted_by'])
        return bool(bookmark.get('team')) and not mine

    def _get_new_bookmarks(self) -> list:
        """rs_api.bookmarks() not uploaded yet, or changed since their last upload; a teammate's
        (_is_teammates) is never sent, its checksum only noted.

        After a version 1-2 file: a legacy checksum equal to the bookmark's moves to its id;
        of two bookmarks on one legacy key, the one that does not match is sent once.
        """
        bookmarks, adopted = [], 0
        marks = rs_api.bookmarks()
        for bookmark in marks:
            key = self._get_bookmark_dict_key(bookmark)
            checksum = self._get_bookmark_checksum(bookmark)
            if (key not in self._uploaded_bookmarks_checksums
                    and self._legacy_checksums.get(self._legacy_key(bookmark)) == checksum):
                self._uploaded_bookmarks_checksums[key] = checksum
                adopted += 1
            if self._uploaded_bookmarks_checksums.get(key) == checksum:
                continue
            if self._is_teammates(bookmark):
                self._uploaded_bookmarks_checksums[key] = checksum
            else:
                bookmarks.append(bookmark)
        if marks:                                 # [] on a db read error: keep everything for the next check
            for key in self._uploaded_bookmarks_checksums.keys() - {self._get_bookmark_dict_key(b) for b in marks}:
                del self._uploaded_bookmarks_checksums[key]     # deleted bookmark; saved with the next POST
        if self._legacy_checksums and marks:
            logger.info(f'Upload: {adopted} checksums moved to bookmark ids, '
                        f'{len(self._legacy_checksums)} coordinate keys dropped')
            self._legacy_checksums = {}
            self._save_upload_data()
        return bookmarks

    @staticmethod
    def _settings():
        """(Server URL, Access Key, owner id): sha256 of both, 16 hex."""
        url = (config.get_str(UPLOAD_URL_KEY, default='') or '').strip()
        key = config.get_str(UPLOAD_ACCESS_KEY_KEY, default='')
        return url, key, hashlib.sha256(f'{url}\n{key}'.encode('utf-8')).hexdigest()[:16]

    def _use_owner(self, owner) -> None:
        """Drop token, rev and probe when Server URL or Access Key changed; the hide list too (server ids
        are per server)."""
        if owner != self._owner_id:
            if self._owner_id is not None:
                team.unhide_all()
            self._owner_id, self._upload_token, self._download_rev, self._probed = owner, None, None, False

    def _valid_token(self):
        """The stored upload token, unexpired, or None."""
        token = self._upload_token
        if not token:
            return None
        try:
            expires = datetime.datetime.fromisoformat(token['expires'].replace('Z', '+00:00'))
        except ValueError:
            return None
        if expires.tzinfo is None:              # no offset given: read as UTC
            expires = expires.replace(tzinfo=datetime.timezone.utc)
        return token['token'] if expires > datetime.datetime.now(datetime.timezone.utc) else None

    def _take_answer(self, body) -> None:
        """Keep "upload_token" / "expires" and note "rev" from a 200 body. Servers before 8.0.0 send none."""
        if isinstance(body.get('upload_token'), str) and isinstance(body.get('expires'), str):
            try:
                expires = datetime.datetime.fromisoformat(body['expires'].replace('Z', '+00:00'))
            except ValueError:
                expires = None
            if expires is not None:
                if expires.tzinfo is None:
                    expires = expires.replace(tzinfo=datetime.timezone.utc)
                latest = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=MAX_TOKEN_DAYS)
                expires = min(expires, latest).isoformat()
                self._upload_token = {'token': body['upload_token'], 'expires': expires}
                logger.info(f'Upload: new upload token, valid until {expires}')
        if 'rev' in body and self._download_rev is None:
            self._download_rev = 0
            logger.info('Upload: server has team downloads')

    def _send_to_server(self, data, after=None) -> dict:
        """One POST; `after`: ask for team deposits changed after that rev. Returns the 200 body
        ({} when not a JSON object). Raises UploadError or requests' ConnectionError / Timeout."""
        upload_url, access_key, owner = self._settings()

        if not upload_url:
            logger.error('Upload: no URL set')
            raise UploadError('Set the upload server URL in Settings')

        self._use_owner(owner)
        token = self._valid_token()
        json_data = {
            'access_key':   token or access_key,
            'deposits':     data,
        }
        if after is not None:
            json_data['after'] = after
            json_data['features'] = FEATURES

        host = urllib.parse.urlsplit(upload_url).hostname
        if not upload_url.lower().startswith('https://') and host not in LOOPBACK_HOSTS:
            logger.error('Upload: URL is not https, not sent')
            raise UploadError('Upload server URL must start with https:// - fix it in Settings')

        logger.info(f'Upload: POST to {host}')
        # No redirects: a 3xx would re-send the key to its Location, unchecked for https.
        response = requests.post(upload_url, json=json_data, timeout=UPLOAD_TIMEOUT,
                                 allow_redirects=False, stream=True)
        logger.info(f'Upload: Response = {response.status_code} {response}')
        content = bytearray()
        for chunk in response.iter_content(65536):          # gzip decoded: a small bomb counts in full
            content += chunk
            if len(content) > MAX_ANSWER:
                response.close()
                logger.error(f'Upload: answer over {MAX_ANSWER} bytes, dropped')
                raise UploadError('Upload server error - Contact owner')

        if response.status_code == 200:
            for bookmark in data:
                key = self._get_bookmark_dict_key(bookmark)
                self._uploaded_bookmarks_checksums[key] = self._get_bookmark_checksum(bookmark)
            logger.info(f'Bookmarks successfully uploaded: {len(data)}')
            try:
                body = json.loads(content)
            except ValueError:
                body = None
            body = body if isinstance(body, dict) else {}
            self._take_answer(body)
            return body

        if response.status_code == 401 and token:
            logger.info('Upload: upload token refused, sending the access key instead')
            self._upload_token = None
            return self._send_to_server(data, after)

        logger.error(f'Upload: HTTP {response.status_code} {bytes(content[:200])!r}')
        if response.status_code == 401:
            raise UploadError('Upload refused - check Access Key in Settings')
        if response.status_code == 502:
            raise UploadError('Upload server offline - Contact owner')
        if response.status_code in (429, 503):
            raise UploadError(f'Upload server busy - tries again in {int(NEW_BOOKMARKS_CHECK_INTERVAL // 60)} min')
        raise UploadError('Upload server error - Contact owner')

    def _upload(self, bookmarks, stop) -> bool:
        """UPLOAD_BATCH bookmarks per POST; `progress` is (sent, total) meanwhile, else None.
        False when a batch failed (status_msg says why)."""
        if not config.get_bool(UPLOAD_INCLUDE_CMDR_NAME_KEY, default=True):
            for bookmark in bookmarks:
                bookmark['commander'] = 'anonymous'

        total = len(bookmarks)
        for sent in range(0, total, UPLOAD_BATCH):
            self.progress = (sent, total)
            self.status_msg = f'Uploading {sent} of {total} bookmarks'
            if self._send_batch(bookmarks[sent:sent + UPLOAD_BATCH], stop) is None:
                self.progress = None
                return False
        self.progress = None
        return True

    def _send_batch(self, batch, stop, after=None):
        """The 200 body once sent, None on failure. Retries connect errors and timeouts only."""
        for attempt in range(1, MAX_UPLOAD_ATTEMPTS + 1):
            try:
                body = self._send_to_server(batch, after)
                self._save_upload_data()
                return body
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
                msg = 'Upload server unreachable - check the URL in Settings'
                logger.error(f'Upload attempt {attempt}/{MAX_UPLOAD_ATTEMPTS}: {type(exc).__name__}')
            except UploadError as exc:
                self.status_msg = str(exc)
                logger.error(f'Upload: {exc}; next try in {NEW_BOOKMARKS_CHECK_INTERVAL} s')
                return None
            except Exception as exc:
                msg = 'Upload failed - details in the EDMC log'
                logger.error(f'Upload attempt {attempt}/{MAX_UPLOAD_ATTEMPTS}: {exc!r}')
            self.status_msg = msg
            if attempt < MAX_UPLOAD_ATTEMPTS and stop.wait(UPLOAD_RETRY_WAIT):
                return None

        logger.error(f'Upload failed {MAX_UPLOAD_ATTEMPTS} times, next try in {NEW_BOOKMARKS_CHECK_INTERVAL} s')
        return None

    def _mark_uploaded(self, ids) -> None:
        """Bookmarks `ids` (a set) as uploaded in their current state: downloads are not sent back."""
        if not ids:
            return
        for bookmark in rs_api.bookmarks():
            if bookmark['id'] in ids:
                key = self._get_bookmark_dict_key(bookmark)
                self._uploaded_bookmarks_checksums[key] = self._get_bookmark_checksum(bookmark)

    def _pull(self, stop):
        """Team deposits changed since the stored rev, MAX_DOWNLOAD_PAGES POSTs with an empty batch
        at most. Only once a 200 carried "rev". Returns (new bookmarks, failed); on a failure
        status_msg says what to do."""
        received = 0
        if self._reload.is_set() and self._download_rev is not None:
            self._reload.clear()
            self._download_rev = 0
        for _ in range(MAX_DOWNLOAD_PAGES if self._download_rev is not None else 0):
            if stop.is_set():
                break
            answer = self._send_batch([], stop, after=self._download_rev)
            if answer is None:
                return received, True
            rev = answer.get('rev')
            if not isinstance(rev, int) or isinstance(rev, bool):
                logger.error('Download: answer without "rev", stopped')
                break
            try:
                ids, new, _ = team.apply(answer.get('deposits'))
            except Exception as exc:
                self.status_msg = 'Team bookmarks not saved - details in the EDMC log'
                logger.error(f'Download: saving team deposits failed: {exc!r}')
                return received, True
            self._mark_uploaded(ids)
            received += new
            self._download_rev = rev
            if ids:
                logger.info(f'Download: {len(ids)} bookmarks written, {new} new, rev {rev}')
            if answer.get('more') is not True:
                break
        self._save_upload_data()            # the next page's POST saves the ones before
        return received, False

    def _upload_worker(self, stop) -> None:
        """Every NEW_BOOKMARKS_CHECK_INTERVAL s until `stop`: upload new or changed bookmarks."""
        logger.info('Starting _upload_worker...')
        while True:
            try:
                self._use_owner(self._settings()[2])
                bookmarks = self._get_new_bookmarks()
                if bookmarks:
                    logger.info(f'Uploading {len(bookmarks)} bookmarks...')
                    ok = self._upload(bookmarks, stop)
                elif self._download_rev is None and not self._probed:
                    # One empty POST per run and server: a commander without bookmarks learns "rev".
                    self._probed = True
                    ok = self._send_batch([], stop) is not None
                else:
                    ok = True
                if ok:
                    received, failed = self._pull(stop)
                    parts = []
                    if bookmarks:
                        parts.append(f'{len(bookmarks)} bookmarks uploaded')
                    if received:
                        parts.append(f'{received} team bookmarks received')
                    if parts and not failed:
                        self.status_msg = ', '.join(parts)
            except Exception as exc:
                logger.error(f'Upload check failed: {exc!r}')
            self._wake.wait(NEW_BOOKMARKS_CHECK_INTERVAL)
            self._wake.clear()
            if stop.is_set():
                return

    def reload_team(self) -> None:
        """Settings button: hide list emptied, next check downloads every team deposit (rev 0).
        Tk thread: a running worker takes the reset in _pull; a stopped one gets rev 0 saved now."""
        team.unhide_all()
        if self.running():
            self._reload.set()
            self._wake.set()
        elif self._download_rev is not None:
            self._download_rev = 0
            self._save_upload_data()

    def running(self) -> bool:
        return bool(self._upload_thread and self._upload_thread.is_alive())

    def update(self, enabled) -> None:
        """Worker runs only while `enabled` and missing() is ''. Called at start and on Settings OK."""
        self.enabled = enabled
        missing = missing_settings() if enabled else ''
        if enabled and not missing:
            if self.running():
                self._wake.set()
            else:
                self.start()
        else:
            self.stop()
            self.status_msg = missing

    def start(self) -> None:
        """Start the daemon worker thread with a fresh stop event."""
        logger.info('Starting upload thread...')
        self._stop = threading.Event()
        self._wake.clear()
        self._upload_thread = threading.Thread(target=self._upload_worker, args=(self._stop,),
                                               name='RhinoSpotter upload thread')
        self._upload_thread.daemon = True
        self._upload_thread.start()

    def stop(self) -> None:
        """Signal the worker, join up to STOP_JOIN_TIMEOUT s."""
        self._stop.set()
        self._wake.set()
        if self._upload_thread:
            logger.info('Stopping upload thread')
            self._upload_thread.join(STOP_JOIN_TIMEOUT)
            self._upload_thread = None
