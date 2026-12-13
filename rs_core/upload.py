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
UPLOAD_DATA_VERSION = 1

NEW_BOOKMARKS_CHECK_INTERVAL        = 60 * 30   # s between checks
UPLOAD_RETRY_WAIT                   = 5         # s between attempts
STOP_JOIN_TIMEOUT                   = 1
UPLOAD_TIMEOUT                      = 20        # s per request
MAX_UPLOAD_ATTEMPTS                 = 3
UPLOAD_BATCH                        = 50        # bookmarks per POST
MAX_DOWNLOAD_PAGES                  = 50        # pages per check; the example server sends 200 deposits a page


UPLOAD_ENABLED_KEY              = 'rhinospotter_uploading_enabled'
UPLOAD_INCLUDE_CMDR_NAME_KEY    = 'rhinospotter_upload_cmdr_name'
UPLOAD_URL_KEY                  = 'rhinospotter_upload_url'
UPLOAD_ACCESS_KEY_KEY           = 'rhinospotter_upload_access_key'

# http allowed only to these.
LOOPBACK_HOSTS = ('localhost', '127.0.0.1', '::1')

BOOKMARK_CHECKSUM_FIELDS = [
    'system',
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
    'marked_at',
]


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
        # {'token', 'expires' (ISO 8601), 'for' (_token_owner)} from the server's last 200, or None.
        self._upload_token = None
        # {'rev' (int), 'for' (_token_owner)}: set once a 200 carries "rev" (server has downloads).
        self._download = None
        self._answer = None                # body of the last 200
        self._probed = None                # owner asked once this run with an empty batch
        self._upload_thread = None
        self._stop = threading.Event()
        self._wake = threading.Event()     # set by update(): check now

        self._load_upload_data()

    def _load_upload_data(self) -> None:
        """Checksums and upload token from UPLOAD_DATA_FILEPATH; {} and None on any read error."""
        self._uploaded_bookmarks_checksums = {}
        self._upload_token = None
        self._download = None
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
        self._uploaded_bookmarks_checksums = checksums
        token = data.get('upload_token')
        if isinstance(token, dict) and all(isinstance(token.get(k), str) for k in ('token', 'expires', 'for')):
            self._upload_token = token
        download = data.get('download')
        if isinstance(download, dict) and isinstance(download.get('for'), str) \
                and isinstance(download.get('rev'), int) and not isinstance(download.get('rev'), bool):
            self._download = download

    def _save_upload_data(self) -> None:
        """Checksums to UPLOAD_DATA_FILEPATH."""
        data = {
            'version': UPLOAD_DATA_VERSION,
            'uploaded_bookmark_checksums': self._uploaded_bookmarks_checksums,
            'upload_token': self._upload_token,
            'download': self._download,
        }
        os.makedirs(UPLOAD_DATA_FILEPATH.parent, exist_ok=True)
        atomic.write_text(str(UPLOAD_DATA_FILEPATH), json.dumps(data, indent=4))

    def _get_bookmark_checksum(self, bookmark) -> str:
        """MD5 hex of the BOOKMARK_CHECKSUM_FIELDS values, in that order."""
        md5 = hashlib.md5()
        for field_name in BOOKMARK_CHECKSUM_FIELDS:
            md5.update(str(bookmark[field_name]).encode('utf-8'))
        return md5.hexdigest()

    def _get_bookmark_dict_key(self, bookmark) -> str:
        """Checksum key: system, body, lat, lon."""
        system, body = bookmark['system'] or '', bookmark['body'] or ''
        body_name = body[len(system)+1:] if system and body.startswith(system) else body
        return f"{system}, {body_name} ({bookmark['latitude']}, {bookmark['longitude']})"

    def _get_new_bookmarks(self) -> list:
        """rs_api.bookmarks() not uploaded yet, or changed since their last upload."""
        bookmarks = []
        for bookmark in rs_api.bookmarks():
            key = self._get_bookmark_dict_key(bookmark)
            if self._uploaded_bookmarks_checksums.get(key) != self._get_bookmark_checksum(bookmark):
                bookmarks.append(bookmark)
        return bookmarks

    @staticmethod
    def _token_owner(url, access_key) -> str:
        """Which server URL and access key a stored upload token belongs to; a change of either drops it."""
        return hashlib.sha256(f'{url}\n{access_key}'.encode('utf-8')).hexdigest()[:16]

    def _valid_token(self, owner):
        """The stored upload token for `owner`, unexpired, or None."""
        token = self._upload_token
        if not token or token['for'] != owner:
            return None
        try:
            expires = datetime.datetime.fromisoformat(token['expires'].replace('Z', '+00:00'))
        except ValueError:
            return None
        if expires.tzinfo is None:              # no offset given: read as UTC
            expires = expires.replace(tzinfo=datetime.timezone.utc)
        return token['token'] if expires > datetime.datetime.now(datetime.timezone.utc) else None

    def _take_token(self, response, owner) -> None:
        """Keep "upload_token" / "expires" from a 200 body. Servers before 7.4.0 send none: nothing changes."""
        try:
            body = response.json()
        except ValueError:
            return
        if isinstance(body, dict) and isinstance(body.get('upload_token'), str) and isinstance(body.get('expires'), str):
            self._upload_token = {'token': body['upload_token'], 'expires': body['expires'], 'for': owner}
            logger.info(f'Upload: new upload token, valid until {body["expires"]}')

    @staticmethod
    def _owner() -> str:
        """_token_owner of the Server URL and Access Key in Settings."""
        return UploadCore._token_owner((config.get_str(UPLOAD_URL_KEY, default='') or '').strip(),
                                       config.get_str(UPLOAD_ACCESS_KEY_KEY, default=''))

    def _send_to_server(self, data, after=None) -> None:
        """One POST; `after`: ask for team deposits changed after that rev. The 200 body goes to
        self._answer. Raises UploadError or requests' ConnectionError / Timeout."""
        self._answer = None

        upload_url = (config.get_str(UPLOAD_URL_KEY, default='') or '').strip()
        access_key = config.get_str(UPLOAD_ACCESS_KEY_KEY, default='')

        if not upload_url:
            logger.error('Upload: no URL set')
            raise UploadError('Set the upload server URL in Settings')

        owner = self._token_owner(upload_url, access_key)
        token = self._valid_token(owner)
        json_data = {
            'access_key':   token or access_key,
            'deposits':     data,
        }
        if after is not None:
            json_data['after'] = after

        host = urllib.parse.urlsplit(upload_url).hostname
        if not upload_url.lower().startswith('https://') and host not in LOOPBACK_HOSTS:
            logger.error('Upload: URL is not https, not sent')
            raise UploadError('Upload server URL must start with https:// - fix it in Settings')

        logger.info(f'Upload: POST to {host}')
        response = requests.post(upload_url, json=json_data, timeout=UPLOAD_TIMEOUT)
        logger.info(f'Upload: Response = {response.status_code} {response}')

        if response.status_code == 200:
            for bookmark in data:
                key = self._get_bookmark_dict_key(bookmark)
                self._uploaded_bookmarks_checksums[key] = self._get_bookmark_checksum(bookmark)
            logger.info(f'Bookmarks successfully uploaded: {len(data)}')
            self._take_token(response, owner)
            try:
                self._answer = response.json()
            except ValueError:
                self._answer = None
            if isinstance(self._answer, dict) and 'rev' in self._answer \
                    and not (self._download and self._download['for'] == owner):
                self._download = {'rev': 0, 'for': owner}
                logger.info('Upload: server has team downloads')
            return

        if response.status_code == 401 and token:
            logger.info('Upload: upload token refused, sending the access key instead')
            self._upload_token = None
            return self._send_to_server(data, after)

        logger.error(f'Upload: HTTP {response.status_code} {response.text[:200]!r}')
        if response.status_code == 401:
            raise UploadError('Upload refused - check Access Key in Settings')
        if response.status_code == 502:
            raise UploadError('Upload server offline - Contact owner')
        if response.status_code in (429, 503):
            raise UploadError(f'Upload server busy - tries again in {int(NEW_BOOKMARKS_CHECK_INTERVAL // 60)} min')
        raise UploadError('Upload server error - Contact owner')

    def _upload(self, bookmarks, stop):
        """UPLOAD_BATCH bookmarks per POST; `progress` is (sent, total) meanwhile, else None.
        Returns the count sent, None when a batch failed (status_msg says why)."""
        if not config.get_bool(UPLOAD_INCLUDE_CMDR_NAME_KEY, default=True):
            for bookmark in bookmarks:
                bookmark['commander'] = 'anonymous'

        total = len(bookmarks)
        for sent in range(0, total, UPLOAD_BATCH):
            self.progress = (sent, total)
            self.status_msg = f'Uploading {sent} of {total} bookmarks'
            if not self._send_batch(bookmarks[sent:sent + UPLOAD_BATCH], stop):
                self.progress = None
                return None
        self.progress = None
        return total

    def _send_batch(self, batch, stop, after=None) -> bool:
        """True once sent. Retries connect errors and timeouts only."""
        for attempt in range(1, MAX_UPLOAD_ATTEMPTS + 1):
            try:
                self._send_to_server(batch, after)
                self._save_upload_data()
                return True
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
                msg = 'Upload server unreachable - check the URL in Settings'
                logger.error(f'Upload attempt {attempt}/{MAX_UPLOAD_ATTEMPTS}: {type(exc).__name__}')
            except UploadError as exc:
                self.status_msg = str(exc)
                logger.error(f'Upload: {exc}; next try in {NEW_BOOKMARKS_CHECK_INTERVAL} s')
                return False
            except Exception as exc:
                msg = 'Upload failed - details in the EDMC log'
                logger.error(f'Upload attempt {attempt}/{MAX_UPLOAD_ATTEMPTS}: {exc!r}')
            self.status_msg = msg
            if attempt < MAX_UPLOAD_ATTEMPTS and stop.wait(UPLOAD_RETRY_WAIT):
                return False

        logger.error(f'Upload failed {MAX_UPLOAD_ATTEMPTS} times, next try in {NEW_BOOKMARKS_CHECK_INTERVAL} s')
        return False

    def _mark_uploaded(self, ids) -> None:
        """Bookmarks `ids` as uploaded in their current state: downloads are not sent back."""
        ids = set(ids)
        for bookmark in rs_api.bookmarks() if ids else []:
            if bookmark['id'] in ids:
                key = self._get_bookmark_dict_key(bookmark)
                self._uploaded_bookmarks_checksums[key] = self._get_bookmark_checksum(bookmark)

    def _pull(self, stop):
        """Team deposits changed since the stored rev, MAX_DOWNLOAD_PAGES POSTs with an empty batch
        at most. Only once a 200 carried "rev". Returns (new bookmarks, failed); on a failure
        status_msg says what to do."""
        owner = self._owner()
        received = 0
        for _ in range(MAX_DOWNLOAD_PAGES):
            if stop.is_set() or not (self._download and self._download['for'] == owner):
                break
            if not self._send_batch([], stop, after=self._download['rev']):
                return received, True
            answer = self._answer if isinstance(self._answer, dict) else {}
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
            self._download = {'rev': rev, 'for': owner}
            self._save_upload_data()
            if ids:
                logger.info(f'Download: {len(ids)} bookmarks written, {new} new, rev {rev}')
            if answer.get('more') is not True:
                break
        return received, False

    def _upload_worker(self, stop) -> None:
        """Every NEW_BOOKMARKS_CHECK_INTERVAL s until `stop`: upload new or changed bookmarks."""
        logger.info('Starting _upload_worker...')
        while True:
            try:
                bookmarks = self._get_new_bookmarks()
                sent = 0
                if bookmarks:
                    logger.info(f'Uploading {len(bookmarks)} bookmarks...')
                    sent = self._upload(bookmarks, stop)
                owner = self._owner()
                if not bookmarks and not self._download and self._probed != owner:
                    # Nothing to upload: one empty POST per run and server, so a commander without
                    # bookmarks learns whether the server has downloads ("rev").
                    self._probed = owner
                    sent = 0 if self._send_batch([], stop) else None
                if sent is not None:
                    received, failed = self._pull(stop)
                    parts = [f'{sent} bookmarks uploaded'] * bool(sent) + [f'{received} team bookmarks received'] * bool(received)
                    if parts and not failed:
                        self.status_msg = ', '.join(parts)
            except Exception as exc:
                logger.error(f'Upload check failed: {exc!r}')
            self._wake.wait(NEW_BOOKMARKS_CHECK_INTERVAL)
            self._wake.clear()
            if stop.is_set():
                return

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
