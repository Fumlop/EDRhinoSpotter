"""
Simple server for collecting Elite Dangerous surface mining deposits data,
storing it in a SQLite database. Run with one uvicorn worker (WRITE_LOCK is per process).
"""
import collections
import datetime
import logging
import math
import os
import unicodedata
import threading
import time

import fastapi
import fastapi.middleware.gzip
import fastapi.responses
import sqlalchemy
import sqlalchemy.orm

import deposits_config
import deposits_orm
import deposits_util


logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger('deposits_server')

if deposits_orm.missing_columns():
    raise SystemExit(f'{deposits_orm.DB_FILEPATH} is from an older example: run "python deposits_cli.py upgrade" first')
deposits_orm.Declarative_Base.metadata.create_all(deposits_orm.engine)      # new tables only (upload_token)

BACKUP_HOURS = deposits_config.get('BACKUP_HOURS', 24)


def _backups():
    """deposits_util.backup() at start and every BACKUP_HOURS h; after a failure the next try is in 1 h."""
    while True:
        try:
            logger.info(f'backup: {os.path.basename(deposits_util.backup())}')
            time.sleep(BACKUP_HOURS * 3600)
        except Exception:
            logger.exception('backup failed')
            time.sleep(3600)


threading.Thread(target=_backups, name='backup', daemon=True).start()

app = fastapi.FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(fastapi.middleware.gzip.GZipMiddleware, minimum_size=1000)

# Serialises writes: next_rev() reads max(rev), two requests must not both get the same one.
WRITE_LOCK = threading.Lock()

# Rudimentary flood limits; volume attacks are left to the https proxy in front.
MAX_BATCH = deposits_config.get('MAX_BATCH', 50)                  # entries per request; the plugin sends UPLOAD_BATCH = 50
MAX_BODY = deposits_config.get('MAX_BODY', 256 * 1024)           # bytes per request; 50 bookmarks are about 20 KB
RATE_PER_MIN = deposits_config.get('RATE_PER_MIN', 120)              # requests per key per 60 s; the plugin sends 9 for 448 bookmarks every 30 min
_recent = collections.defaultdict(collections.deque)   # commander id -> monotonic times of the last 60 s
_recent_lock = threading.Lock()
PAGE = deposits_config.get('PAGE', 200)                      # deposits per download answer; 200 are about 60 KB JSON, 10 KB gzip
MAX_NAME = 64                   # characters of a system/body/material name; the plugin's share.MAX_TEXT
MAX_REV = 2 ** 62               # largest "after"; SQLite INTEGER is 64-bit signed
MAX_ADDRESS = 2 ** 62           # largest system_address kept, as rs_core/share.RANGES; else stored as None
NEW_PER_DAY = deposits_config.get('NEW_PER_DAY', 250)               # fresh new deposits per commander per 24 h; a batch with a fresh new one over it: 429
FRESH_HOURS = deposits_config.get('FRESH_HOURS', 48)                # fresh: marked_at missing or within 48 h; older bookmarks (first sync) are not limited
EARLIEST = datetime.datetime(2014, 12, 16)      # Elite Dangerous release; dates before it are refused
# Surface materials, as rs_core/spotmark.MATERIALS; others are refused (the plugin drops them on download).
MATERIALS = frozenset(m.lower() for m in (
    "Alexandrite", "Bastnasite", "Bromellite", "Copper", "Deuterium",
    "Diamond", "Gold", "Grandidierite", "Haematite", "Helium", "Helium-3",
    "Iridium", "Jadeite", "Lithium", "Low Temp Diamonds", "Magnesite",
    "Methanol Monohydrate Crystals", "Monazite", "Olivine", "Osmium",
    "Palladium", "Periclase Dunite", "Platinum", "Quartz Pyroxenite",
    "Rhodplumsite", "Ruby", "Samarium", "Sapphire", "Serendibite", "Silver",
    "Tantalum", "Thorium", "Thortveitite", "Titanium", "Tritium",
    "Uraninite", "Uranium", "Water"))

REQUIRED_FIELDS = (
    'system',
    'body',
    'location',
    'material',
    'rigs',
    'latitude',
    'longitude',
    'amount',
    'density',
    'depleted',
    'depleted_at',
    'marked_at',
)


def _number(value):
    """int or finite float, not bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _name(value):
    """A name the plugin accepts too: 1..MAX_NAME characters, no control/format characters, not . or .."""
    return (isinstance(value, str) and value.strip() not in ('', '.', '..') and len(value) <= MAX_NAME
            and not any(unicodedata.category(c) in ('Cc', 'Cf') for c in value))


def _utc(moment):
    """Naive UTC: SQLite returns DateTime columns naive, so stored and posted values compare equal."""
    return moment.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def _time(value):
    """ISO 8601 str -> naive UTC datetime; without an offset read as UTC; None -> None. Raises ValueError."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('not a string')
    moment = datetime.datetime.fromisoformat(value)
    return moment.replace(tzinfo=None) if moment.tzinfo is None else _utc(moment)


def clean_entry(entry):
    """One posted bookmark -> (fields dict, '') or (None, reason). Unknown keys are ignored."""
    if not isinstance(entry, dict):
        return None, 'not an object'
    missing = [field for field in REQUIRED_FIELDS if field not in entry]
    if missing:
        return None, f'missing {", ".join(missing)}'
    for field in ('system', 'body', 'material'):
        if not _name(entry[field]):
            return None, f'{field} not a name'
    if entry['material'].strip().lower() not in MATERIALS:
        return None, 'material not a surface material'
    if not _number(entry['latitude']) or not -90 <= entry['latitude'] <= 90:
        return None, 'latitude not in -90..90'
    if not _number(entry['longitude']) or not -180 <= entry['longitude'] <= 180:
        return None, 'longitude not in -180..180'
    for field, top in (('location', 999), ('rigs', 99)):
        value = entry[field]
        if value is not None and (not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= top):
            return None, f'{field} not an integer in 0..{top}'
    radius = entry.get('planet_radius')
    if radius is not None and (not _number(radius) or not 1 <= radius <= 1e8):
        radius = None
    address = entry.get('system_address')
    if not isinstance(address, int) or isinstance(address, bool) or not 0 <= address <= MAX_ADDRESS:
        address = None
    if not isinstance(entry['depleted'], bool):
        return None, 'depleted not true/false'
    for field in ('amount', 'density'):
        if entry[field] is not None and not isinstance(entry[field], str):
            return None, f'{field} not a string'
    try:
        depleted_at, marked_at = _time(entry['depleted_at']), _time(entry['marked_at'])
        mined_again_at = _time(entry.get('mined_again_at'))
    except (ValueError, OverflowError) as exc:
        return None, f'bad date: {exc}'
    latest = _utc(datetime.datetime.now(datetime.timezone.utc)) + datetime.timedelta(days=1)
    for moment in (depleted_at, marked_at, mined_again_at):
        if moment is not None and not EARLIEST <= moment <= latest:
            return None, 'date before 2014-12-16 or over 24 h ahead (UTC)'
    return {'system': entry['system'].strip(), 'body': entry['body'].strip(),
            'material': entry['material'].strip(), 'location': entry['location'],
            'rigs': entry['rigs'], 'latitude': float(entry['latitude']),
            'longitude': float(entry['longitude']), 'planet_radius': radius, 'system_address': address,
            'amount': entry['amount'], 'density': entry['density'],
            'depleted': entry['depleted'], 'depleted_at': depleted_at, 'mined_again_at': mined_again_at,
            'marked_at': marked_at}, ''


def _state(deposit):
    """The stored values whose change raises rev."""
    return (deposit.system_id, deposit.location, deposit.latitude, deposit.longitude,
            deposit.planet_radius, deposit.system_address, deposit.rigs, deposit.density_id, deposit.amount_id,
            deposit.depleted, deposit.depleted_time, deposit.mined_again_time, deposit.marked_time)


def _iso(moment):
    return None if moment is None else moment.isoformat() + 'Z'


def changes(session, after):
    """Deposits with rev > `after`, oldest change first, at most PAGE -> (rev to ask from next, list, more).
    `after` above the highest rev (db replaced): from 0."""
    top = deposits_util.top_rev(session)
    if after > top:
        after = 0
    Deposit = deposits_orm.Deposit
    load = [sqlalchemy.orm.selectinload(relation) for relation in
            (Deposit.system, Deposit.body, Deposit.material, Deposit.density, Deposit.amount, Deposit.commander)]
    rows = session.scalars(sqlalchemy.select(Deposit).where(Deposit.rev > after).options(*load)
                           .order_by(Deposit.rev).limit(PAGE)).all()
    out = [{'system': d.system.name if d.system else None, 'body': d.body.name if d.body else None,
            'material': d.material.name if d.material else None, 'location': d.location,
            'latitude': d.latitude, 'longitude': d.longitude, 'planet_radius': d.planet_radius,
            'system_address': d.system_address,
            'rigs': d.rigs, 'density': d.density.name if d.density else None,
            'amount': d.amount.name if d.amount else None, 'depleted': bool(d.depleted),
            'depleted_at': _iso(d.depleted_time), 'mined_again_at': _iso(d.mined_again_time),
            'marked_at': _iso(d.marked_time),
            'spotted_by': d.commander.name if d.commander else None, 'rev': d.rev} for d in rows]
    last = rows[-1].rev if rows else after
    return last, out, last < top


def store(session, commander, fields, now):
    """Insert or update the one row for this deposit. Returns 'new', 'changed' or 'same'.

    The spotter (first uploader) may change location, rigs, density, marked_at, planet_radius.
    Anyone: amount, a depleted mark, a missing planet_radius or system_address. depleted is cleared only by
    `mined_again_at` newer than the mark; a depleted mark not newer than `mined_again_time` is ignored.
    """
    body = deposits_util.get_or_add(session, deposits_orm.Body, fields['body'])
    material = deposits_util.get_or_add(session, deposits_orm.Material, fields['material'])
    deposit = deposits_util.find_deposit(session, body, material, fields['latitude'],
                                         fields['longitude'], fields['planet_radius'], fields['system_address'])
    created = deposit is None
    if created:
        deposit = deposits_orm.Deposit(body=body, material=material, commander=commander,
                                       uploaded_time=now)
        session.add(deposit)
    before = None if created else _state(deposit)

    if created:
        deposit.latitude = fields['latitude']
        deposit.longitude = fields['longitude']
    if created or deposit.commander_id == commander.id:
        # Position stays the first upload's: two own bookmarks within 100 m would move it back and forth.
        deposit.system = deposits_util.get_or_add(session, deposits_orm.System, fields['system'])
        deposit.location = fields['location']
        deposit.rigs = fields['rigs']
        deposit.density = deposits_util.lookup(session, deposits_orm.Density, fields['density']) or deposit.density
        deposit.marked_time = fields['marked_at']
    if fields['planet_radius'] and (created or deposit.commander_id == commander.id or not deposit.planet_radius):
        deposit.planet_radius = fields['planet_radius']
    if fields['system_address'] is not None and deposit.system_address is None:
        deposit.system_address = fields['system_address']
    deposit.amount = deposits_util.lookup(session, deposits_orm.Amount, fields['amount']) or deposit.amount
    again = fields['mined_again_at']
    if (not fields['depleted'] and again and deposit.depleted
            and (deposit.depleted_time is None or again > deposit.depleted_time)):
        # Mined after the Depleted mark (plugin: a ton REGEN_DAYS+ after it): active again, from anyone.
        deposit.depleted, deposit.depleted_time, deposit.mined_again_time = False, None, again
        if deposit.amount is not None and deposit.amount.name == 'Depleted':
            deposit.amount = None
    elif (fields['depleted'] and not deposit.depleted
            and (deposit.mined_again_time is None or (fields['depleted_at'] or now) > deposit.mined_again_time)):
        deposit.depleted = True
        deposit.depleted_time = fields['depleted_at'] or now
    elif created:
        deposit.depleted = False
    session.flush()

    if not created and _state(deposit) == before:
        return 'same'
    deposit.rev = deposits_util.next_rev(session)
    deposit.import_state = deposits_util.lookup(session, deposits_orm.ImportState, 'pending')
    session.flush()
    return 'new' if created else 'changed'


@app.middleware("http")
async def limit_body(request, call_next):
    """413 for a POST over MAX_BODY bytes, 411 for one without Content-Length or with Transfer-Encoding
    (chunked framing wins over Content-Length, RFC 9112 6.3), before the body is read."""
    if request.method == 'POST':
        length = request.headers.get('content-length')
        if length is None or not (length.isascii() and length.isdigit()) or 'transfer-encoding' in request.headers:
            return fastapi.responses.JSONResponse({'detail': 'Content-Length required'}, status_code=411)
        if int(length) > MAX_BODY:
            return fastapi.responses.JSONResponse({'detail': f'Body over {MAX_BODY} bytes'}, status_code=413)
    return await call_next(request)


def _over_rate(commander_id):
    """True when this key sent RATE_PER_MIN requests in the last 60 s; counts this one otherwise."""
    now = time.monotonic()
    with _recent_lock:
        times = _recent[commander_id]
        while times and now - times[0] > 60:
            times.popleft()
        if len(times) >= RATE_PER_MIN:
            return True
        times.append(now)
        return False


@app.get("/health")
def health():
    """Liveness for the admin or a monitor: no key, no data."""
    return {"status": "ok"}


@app.post("/submit")
def submit(data: dict):
    """Store a batch, answer counts, a new upload token when the access key was sent, and "rev" or
    with "after" a download page. Contract: docs/UPLOAD.md, DEPOSITS_SERVER.md."""
    access_key = data.get('access_key')
    if not access_key or not isinstance(access_key, str):
        raise fastapi.HTTPException(status_code=401, detail="Missing required field: access_key")

    deposits = data.get('deposits')
    if not isinstance(deposits, list):
        raise fastapi.HTTPException(status_code=400, detail="Missing required field: deposits (a list)")
    after = data.get('after')
    if after is not None and (not isinstance(after, int) or isinstance(after, bool) or not 0 <= after <= MAX_REV):
        raise fastapi.HTTPException(status_code=400, detail=f"after must be an integer 0..{MAX_REV}")
    if len(deposits) > MAX_BATCH:
        raise fastapi.HTTPException(status_code=413, detail=f"Over {MAX_BATCH} deposits in one request")

    # Key check before WRITE_LOCK: a request with a wrong key never waits for or blocks a write.
    now = _utc(datetime.datetime.now(datetime.timezone.utc))
    with deposits_orm.SessionFactory() as session:
        commander, token = deposits_util.authenticate(session, access_key, now)
    if commander is None:
        logger.warning('submit: refused, key unknown, expired or disabled')
        raise fastapi.HTTPException(status_code=401, detail="Invalid access key")
    if _over_rate(commander.id):
        logger.warning(f'submit: CMDR {commander.name} over {RATE_PER_MIN} requests/min, refused')
        raise fastapi.HTTPException(status_code=429, detail="Too many requests")

    counts = {'new': 0, 'changed': 0, 'same': 0, 'skipped': 0}
    issued = None
    if deposits or token is None:       # an empty poll with a token writes nothing: no WRITE_LOCK
        with WRITE_LOCK, deposits_orm.SessionFactory() as session:
            commander = session.get(deposits_orm.Commander, commander.id)
            if commander is None or not commander.active:          # removed or disabled since the key check
                raise fastapi.HTTPException(status_code=401, detail="Invalid access key")
            since = now - datetime.timedelta(days=1)
            fresh_since = now - datetime.timedelta(hours=FRESH_HOURS)
            new_today = session.scalar(sqlalchemy.select(sqlalchemy.func.count(deposits_orm.Deposit.id)).where(
                deposits_orm.Deposit.commander_id == commander.id, deposits_orm.Deposit.uploaded_time > since,
                sqlalchemy.or_(deposits_orm.Deposit.marked_time.is_(None), deposits_orm.Deposit.marked_time > fresh_since)))
            fresh = 0
            try:
                for index, entry in enumerate(deposits):
                    fields, reason = clean_entry(entry)
                    if fields is None:
                        counts['skipped'] += 1
                        logger.warning(f'submit: CMDR {commander.name!r}, entry {index} skipped: {reason}')
                        continue
                    result = store(session, commander, fields, now)
                    counts[result] += 1
                    if result == 'new' and (fields['marked_at'] is None or fields['marked_at'] > fresh_since):
                        fresh += 1
                    if result != 'same':
                        logger.info(f'submit: {result} {fields["body"]!r}, {fields["material"]!r}, CMDR {commander.name!r}')
                if fresh and new_today + fresh > NEW_PER_DAY:
                    session.rollback()
                    logger.warning(f'submit: CMDR {commander.name!r} over {NEW_PER_DAY} new deposits in 24 h, batch refused')
                    raise fastapi.HTTPException(status_code=429, detail="Daily limit of new deposits")
                issued = deposits_util.issue_token(session, commander, now) if token is None else None
                session.commit()
            except fastapi.HTTPException:
                raise
            except Exception:
                session.rollback()
                logger.exception(f'submit: CMDR {commander.name}, batch of {len(deposits)} rolled back')
                raise fastapi.HTTPException(status_code=500, detail="Server error, batch not stored")

    logger.info(f'submit: CMDR {commander.name} via {"access key" if token is None else "upload token"}'
                f'{", new upload token" if issued else ""}')
    answer = {"status": "ok", **counts}
    if issued:
        answer.update(upload_token=issued.token, expires=issued.expires.isoformat() + 'Z')
    with deposits_orm.SessionFactory() as session:
        if after is None:
            answer['rev'] = deposits_util.top_rev(session)
        else:
            rev, page, more = changes(session, after)
            answer.update(rev=rev, more=more, deposits=page)
            if page:
                logger.info(f'submit: CMDR {commander.name} downloads {len(page)} after rev {after}')
    return answer
