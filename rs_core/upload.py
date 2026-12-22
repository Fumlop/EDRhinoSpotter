"""Bookmark upload to a team server. docs/UPLOAD.md."""

import datetime
import hashlib
import json
import os
import pathlib
import threading
import urllib.parse

from rs_core import atomic, database, seen, team, teammaps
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
SEEN_FEATURE = 'seen_owner'     # in a 200's "features": seen sync with owners (team server 2.5.2)
MAPS_FEATURE = 'maps'           # in a 200's "features": team maps (team server 2.6.0)
MAP_BATCH_BYTES = 200_000       # JSON of map sets per POST; the team server takes 256 KB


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
        self._seen_rev = None              # int once a 200 carried "seen_rev" (team server 2.5.0)
        self._features = []                # the last 200's "features"
        self._uploaded_seen_checksums = {}  # "system\tbody\tlocation" -> seen_checksum()
        self._map_rev = None               # int once a 200 carried "map_rev" with MAPS_FEATURE
        self._uploaded_map_checksums = {}  # "system\tbody" -> _map_checksum()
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
        self._owner_id = self._upload_token = self._download_rev = self._seen_rev = None
        self._features, self._uploaded_seen_checksums = [], {}
        self._map_rev, self._uploaded_map_checksums = None, {}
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
        if isinstance(data.get('seen_rev'), int):
            self._seen_rev = data['seen_rev']
        if isinstance(data.get('features'), list):
            self._features = data['features']
        if isinstance(data.get('uploaded_seen_checksums'), dict):
            self._uploaded_seen_checksums = data['uploaded_seen_checksums']
        if isinstance(data.get('map_rev'), int):
            self._map_rev = data['map_rev']
        if isinstance(data.get('uploaded_map_checksums'), dict):
            self._uploaded_map_checksums = data['uploaded_map_checksums']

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
            'seen_rev': self._seen_rev,
            'features': self._features,
            'uploaded_seen_checksums': self._uploaded_seen_checksums,
            'map_rev': self._map_rev,
            'uploaded_map_checksums': self._uploaded_map_checksums,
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
                self._clear_team_maps()
            self._owner_id, self._upload_token, self._download_rev, self._probed = owner, None, None, False
            self._seen_rev, self._features = None, []
            self._map_rev, self._uploaded_map_checksums = None, {}

    @staticmethod
    def _clear_team_maps() -> None:
        """Team maps of the old server or key gone; a failed write is logged (their rows stay)."""
        try:
            teammaps.clear()
        except Exception as exc:
            logger.error(f'Upload: team maps of the old server not removed: {exc!r}')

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
        features = body.get('features') if isinstance(body.get('features'), list) else []
        self._features = [name for name in features if isinstance(name, str)]
        if 'seen_rev' in body and self._seen_rev is None and SEEN_FEATURE in self._features:
            self._seen_rev = 0
            logger.info('Upload: server has seen downloads')
        if 'map_rev' in body and self._map_rev is None and MAPS_FEATURE in self._features:
            self._map_rev = 0
            logger.info('Upload: server has team maps')

    def _send_to_server(self, data, after=None, seen_sets=None, seen_after=None, maps=None,
                        maps_after=None) -> dict:
        """One POST; `after`: ask for team deposits changed after that rev; `seen_sets`: seen sets
        to store; `seen_after`: ask for seen rows changed after that seen rev; `maps`, `maps_after`
        the same for map sets. Returns the 200 body ({} when not a JSON object). Raises UploadError
        or requests' ConnectionError / Timeout."""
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
        if seen_sets is not None:
            json_data['seen'] = seen_sets
        if seen_after is not None:
            json_data['seen_after'] = seen_after
        if maps is not None:
            json_data['maps'] = maps
        if maps_after is not None:
            json_data['maps_after'] = maps_after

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
            return self._send_to_server(data, after, seen_sets, seen_after, maps, maps_after)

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

    def _send_batch(self, batch, stop, after=None, seen_sets=None, seen_after=None, maps=None,
                    maps_after=None):
        """The 200 body once sent, None on failure. Retries connect errors and timeouts only."""
        for attempt in range(1, MAX_UPLOAD_ATTEMPTS + 1):
            try:
                body = self._send_to_server(batch, after, seen_sets, seen_after, maps, maps_after)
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
        """Team deposits changed since the stored rev, and seen rows since the stored seen rev,
        MAX_DOWNLOAD_PAGES POSTs with an empty batch at most. Only once a 200 carried "rev".
        The seen rows of all pages are written at the end (a location can span two pages); map
        sets page by page. Returns (new bookmarks, seen locations written (a set), team map sets
        written, failed); on a failure status_msg says what to do."""
        received, seen_rows, pulled, seen_more, maps = 0, [], None, False, 0
        if self._reload.is_set() and self._download_rev is not None:
            self._reload.clear()
            self._download_rev = 0
            self._seen_rev = 0 if self._seen_rev is not None else None
            self._map_rev = 0 if self._map_rev is not None else None
        for _ in range(MAX_DOWNLOAD_PAGES if self._download_rev is not None else 0):
            if stop.is_set():
                break
            seen_after = self._next_seen_after(pulled)
            maps_after = self._map_rev if MAPS_FEATURE in self._features else None
            answer = self._send_batch([], stop, after=self._download_rev, seen_after=seen_after,
                                      maps_after=maps_after)
            if answer is None:
                return received, set(), maps, True
            rev = answer.get('rev')
            if not isinstance(rev, int) or isinstance(rev, bool):
                logger.error('Download: answer without "rev", stopped')
                break
            try:
                ids, new, _ = team.apply(answer.get('deposits'))
            except Exception as exc:
                self.status_msg = 'Team bookmarks not saved - details in the EDMC log'
                logger.error(f'Download: saving team deposits failed: {exc!r}')
                return received, set(), maps, True
            self._mark_uploaded(ids)
            received += new
            self._download_rev = rev
            if ids:
                logger.info(f'Download: {len(ids)} bookmarks written, {new} new, rev {rev}')
            seen_more, pulled = self._take_seen(answer, seen_after, seen_rows, pulled)
            maps_more, written = self._take_maps(answer, maps_after)
            if written is None:
                return received, set(), maps, True

            maps += written
            if answer.get('more') is not True and not seen_more and not maps_more:
                break
        if seen_more:                       # cut short: the last location may go on next pull
            seen_rows, pulled = self._hold_tail(seen_rows, pulled)
        written = self._apply_seen(seen_rows, pulled)
        if written is None:
            return received, set(), maps, True
        self._save_upload_data()            # the next page's POST saves the ones before
        return received, written, maps, False

    def _take_maps(self, answer, maps_after):
        """The map part of one download page: its sets written (teammaps.apply), `map_rev` kept.
        Returns (another page wanted, teammates' sets written); written None when the write
        failed (status_msg says so)."""
        if maps_after is None:
            return self._map_rev is not None and MAPS_FEATURE in self._features, 0

        map_rev = answer.get('map_rev')
        if not isinstance(map_rev, int) or isinstance(map_rev, bool):
            return False, 0

        try:
            written = teammaps.apply(answer.get('maps'))
        except Exception as exc:
            self.status_msg = 'Team maps not saved - details in the EDMC log'
            logger.error(f'Download: saving team maps failed: {exc!r}')
            return False, None

        self._map_rev = map_rev
        if written:
            logger.info(f'Download: {written} team map sets written, map rev {map_rev}')

        return answer.get('maps_more') is True, written

    def _next_seen_after(self, pulled):
        """`seen_after` of the next download POST: the seen rev of the last page, else the stored
        one; None without SEEN_FEATURE or before a 200 carried "seen_rev"."""
        if SEEN_FEATURE not in self._features:
            return None

        return pulled if pulled is not None else self._seen_rev

    def _take_seen(self, answer, seen_after, rows, pulled):
        """The seen part of one download page: its rows appended to `rows`. Returns (another page
        wanted, seen rev pulled so far)."""
        if seen_after is None:
            return self._next_seen_after(None) is not None, pulled     # learned on this page

        seen_rev = answer.get('seen_rev')
        if not isinstance(seen_rev, int) or isinstance(seen_rev, bool):
            return False, pulled

        if isinstance(answer.get('seen'), list):
            rows.extend(answer['seen'])

        return answer.get('seen_more') is True, seen_rev

    def _hold_tail(self, rows, pulled):
        """`rows` without the trailing run of one location, and the seen rev before it (the
        stored one when nothing is left): the next pull asks from there and gets it whole."""
        if not rows or not isinstance(rows[-1], dict):
            return rows, pulled

        def where(entry):
            return (entry.get('system'), entry.get('body'), entry.get('location'))

        cut = len(rows)
        while cut and isinstance(rows[cut - 1], dict) and where(rows[cut - 1]) == where(rows[-1]):
            cut -= 1
        rev = rows[cut - 1].get('rev') if cut else None
        if not isinstance(rev, int) or isinstance(rev, bool):
            return [], None

        return rows[:cut], rev

    def _apply_seen(self, rows, pulled):
        """seen.apply the rows of one _pull and keep `pulled` as the seen rev. Returns the
        locations written (a set), None when the write failed (status_msg says so)."""
        if pulled is None:
            return set()

        try:
            written = seen.apply(rows)
        except Exception as exc:
            self.status_msg = 'Team bookmarks not saved - details in the EDMC log'
            logger.error(f'Download: saving team seen materials failed: {exc!r}')
            return None

        self._seen_rev = pulled
        if written:
            logger.info(f'Download: {len(written)} seen locations written, seen rev {pulled}')

        return written

    @staticmethod
    def _seen_key(entry) -> str:
        """Seen checksum key: system, body, location joined by tabs."""
        return f"{entry['system']}\t{entry['body']}\t{entry['location']}"

    @staticmethod
    def _seen_checksum(entry) -> str:
        """MD5 hex of a seen set's materials and saved_at."""
        text = json.dumps([entry['materials'], entry['saved_at']])
        return hashlib.md5(text.encode('utf-8')).hexdigest()

    def _get_new_seen(self) -> list:
        """Own seen sets new or changed since their last upload, and the `[]` sets of own locations
        unticked all (seen.removed). A checksum whose row is gone otherwise (a teammate's now, a
        new or restored db) is dropped unsent. Raises sqlite3.Error on a failed read (nothing is
        sent then)."""
        own = seen.own_sets()
        uploaded = self._uploaded_seen_checksums
        sets = [entry for entry in own
                if uploaded.get(self._seen_key(entry)) != self._seen_checksum(entry)]
        for key in uploaded.keys() - {self._seen_key(entry) for entry in own}:
            del uploaded[key]

        return sets + seen.removed()

    def _note_seen_sent(self, batch) -> None:
        """Checksums of a sent seen `batch`; its `[]` sets taken off seen.removed."""
        for entry in batch:
            if entry['materials']:
                self._uploaded_seen_checksums[self._seen_key(entry)] = self._seen_checksum(entry)
        seen.clear_removed([entry for entry in batch if not entry['materials']])
        self._save_upload_data()

    def _push_seen(self, stop):
        """Own seen sets to the server, UPLOAD_BATCH per POST, once a 200 listed SEEN_FEATURE.
        Returns (sets the server took, failed, skipped: its `seen_counts` skipped any)."""
        if SEEN_FEATURE not in self._features:
            return 0, False, False

        sets, taken, skipped = self._get_new_seen(), 0, 0
        for start in range(0, len(sets), UPLOAD_BATCH):
            batch = sets[start:start + UPLOAD_BATCH]
            answer = self._send_batch([], stop, seen_sets=batch)
            if answer is None:
                return taken, True, bool(skipped)

            self._note_seen_sent(batch)
            counts = answer.get('seen_counts')
            counts = counts if isinstance(counts, dict) else {}
            logger.info(f'Upload: {len(batch)} seen sets sent, server {counts}')
            refused = counts.get('skipped') if isinstance(counts.get('skipped'), int) else 0
            skipped += refused
            taken += len(batch) - refused

        return taken, False, bool(skipped)

    def _sync_seen(self, stop):
        """_push_seen; a skipped set (a teammate owns the location, team server 2.5.2) sets the
        seen rev to 0 and pulls again: the owner's full set replaces the local one.
        Returns (sets sent, seen locations written (a set), failed)."""
        sent, failed, skipped = self._push_seen(stop)
        if not skipped or self._seen_rev is None:
            return sent, set(), failed

        self._seen_rev = 0
        self._save_upload_data()
        _, written, _, pulled_failed = self._pull(stop)

        return sent, written, failed or pulled_failed

    def _download_and_seen(self, uploaded, stop) -> None:
        """_pull, then _sync_seen, then _push_maps; status_msg from the counts when none failed."""
        received, seen_written, maps_received, failed = self._pull(stop)
        if failed:
            return

        seen_sent, again, seen_failed = self._sync_seen(stop)
        if seen_failed:
            return

        maps_sent, maps_failed = self._push_maps(stop)
        if not maps_failed:
            self._report(uploaded, received, seen_sent, len(seen_written | again), maps_sent,
                         maps_received)

    @staticmethod
    def _map_key(entry) -> str:
        """Map checksum key: system and body joined by a tab."""
        return f"{entry['system']}\t{entry['body']}"

    @staticmethod
    def _map_checksum(entry) -> str:
        """MD5 hex of a map set's points and centres."""
        text = json.dumps([entry['points'], entry['centres']])
        return hashlib.md5(text.encode('utf-8')).hexdigest()

    def _get_new_maps(self) -> list:
        """Own map sets new or changed since their last upload, `saved_at` now. Never `[]`: a set
        on the server is deleted only by the admin. A set left with no points (a teammate's
        earlier set covers it) is not sent, the server keeps the last one. A checksum whose body
        has no map any more is dropped unsent (a new or restored db). Raises sqlite3.Error on a
        failed read."""
        own = teammaps.own_sets()
        uploaded = self._uploaded_map_checksums
        for key in uploaded.keys() - {self._map_key(entry) for entry in own}:
            del uploaded[key]

        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        changed = [entry for entry in own
                   if uploaded.get(self._map_key(entry)) != self._map_checksum(entry)]

        return [dict(entry, saved_at=now) for entry in changed if entry['points']]

    @staticmethod
    def _map_batches(sets) -> list:
        """`sets` cut into POSTs of at most UPLOAD_BATCH sets and MAP_BATCH_BYTES of JSON."""
        batches, size = [[]], 0
        for entry in sets:
            length = len(json.dumps(entry))
            full = len(batches[-1]) == UPLOAD_BATCH or size + length > MAP_BATCH_BYTES
            if batches[-1] and full:
                batches.append([])
                size = 0
            batches[-1].append(entry)
            size += length

        return [batch for batch in batches if batch]

    def _push_maps(self, stop):
        """Own map sets to the server once a 200 listed MAPS_FEATURE. Returns (sets sent,
        failed)."""
        if MAPS_FEATURE not in self._features:
            return 0, False

        sent = 0
        for batch in self._map_batches(self._get_new_maps()):
            answer = self._send_batch([], stop, maps=batch)
            if answer is None:
                return sent, True

            self._note_maps_sent(batch)
            counts = answer.get('map_counts')
            counts = counts if isinstance(counts, dict) else {}
            size = len(json.dumps(batch))
            logger.info(f'Upload: {len(batch)} map sets sent ({size} B), server {counts}')
            refused = counts.get('skipped') if isinstance(counts.get('skipped'), int) else 0
            if refused:
                logger.warning(f'Upload: server refused {refused} map sets, resent on a change')
            sent += len(batch) - refused

        return sent, False

    def _note_maps_sent(self, batch) -> None:
        """Checksums of a sent map `batch`."""
        for entry in batch:
            self._uploaded_map_checksums[self._map_key(entry)] = self._map_checksum(entry)
        self._save_upload_data()

    def _report(self, uploaded, received, seen_sent, seen_received, maps_sent,
                maps_received) -> None:
        """status_msg from one check's counts; left as it is when all are 0."""
        parts = [f'{uploaded} bookmarks uploaded' if uploaded else '',
                 f'{received} team bookmarks received' if received else '',
                 f'{seen_sent} seen locations uploaded' if seen_sent else '',
                 f'{seen_received} team seen locations received' if seen_received else '',
                 f'{maps_sent} maps uploaded' if maps_sent else '',
                 f'{maps_received} team maps received' if maps_received else '']
        if any(parts):
            self.status_msg = ', '.join(part for part in parts if part)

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
                    self._download_and_seen(len(bookmarks), stop)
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
            self._seen_rev = 0 if self._seen_rev is not None else None
            self._map_rev = 0 if self._map_rev is not None else None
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
