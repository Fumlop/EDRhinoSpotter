"""
Simple server for collecting Elite Dangerous surface mining deposits data,
storing it in a SQLite database. Run with one uvicorn worker (WRITE_LOCK is per process).
"""
import collections
import datetime
import logging
import threading
import time

import fastapi
import fastapi.middleware.gzip
import fastapi.responses
import sqlalchemy

import deposits_orm
import deposits_util


logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger('deposits_server')

if deposits_orm.missing_columns():
    raise SystemExit(f'{deposits_orm.DB_FILEPATH} is from an older example: run "python deposits_cli.py upgrade" first')
deposits_orm.Declarative_Base.metadata.create_all(deposits_orm.engine)      # new tables only (upload_token)

app = fastapi.FastAPI()
app.add_middleware(fastapi.middleware.gzip.GZipMiddleware, minimum_size=1000)

# Serialises writes: next_rev() reads max(rev), two requests must not both get the same one.
WRITE_LOCK = threading.Lock()

# Rudimentary flood limits; volume attacks are left to the https proxy in front.
MAX_BATCH = 50                  # entries per request; the plugin sends UPLOAD_BATCH = 50
MAX_BODY = 256 * 1024           # bytes per request; 50 bookmarks are about 20 KB
RATE_PER_MIN = 120              # requests per key per 60 s; the plugin sends 9 for 448 bookmarks every 30 min
_recent = collections.defaultdict(collections.deque)   # commander id -> monotonic times of the last 60 s
_recent_lock = threading.Lock()
PAGE = 200                      # deposits per download answer; 200 are about 60 KB JSON, 10 KB gzip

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
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _utc(moment):
    """Naive UTC: SQLite returns DateTime columns naive, so stored and posted values compare equal."""
    return moment.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def _time(value):
    """ISO 8601 str -> naive UTC datetime; None -> None. Raises ValueError."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('not a string')
    return _utc(datetime.datetime.fromisoformat(value))


def clean_entry(entry):
    """One posted bookmark -> (fields dict, '') or (None, reason). Unknown keys are ignored."""
    if not isinstance(entry, dict):
        return None, 'not an object'
    missing = [field for field in REQUIRED_FIELDS if field not in entry]
    if missing:
        return None, f'missing {", ".join(missing)}'
    for field in ('system', 'body', 'material'):
        if not isinstance(entry[field], str) or not entry[field].strip() or len(entry[field]) > 100:
            return None, f'{field} not a name'
    if not _number(entry['latitude']) or not -90 <= entry['latitude'] <= 90:
        return None, 'latitude not in -90..90'
    if not _number(entry['longitude']) or not -180 <= entry['longitude'] <= 180:
        return None, 'longitude not in -180..180'
    for field in ('location', 'rigs'):
        if entry[field] is not None and (not isinstance(entry[field], int) or isinstance(entry[field], bool)):
            return None, f'{field} not an integer'
    radius = entry.get('planet_radius')
    if radius is not None and (not _number(radius) or radius <= 0):
        radius = None
    if not isinstance(entry['depleted'], bool):
        return None, 'depleted not true/false'
    for field in ('amount', 'density'):
        if entry[field] is not None and not isinstance(entry[field], str):
            return None, f'{field} not a string'
    try:
        depleted_at, marked_at = _time(entry['depleted_at']), _time(entry['marked_at'])
    except ValueError as exc:
        return None, f'bad date: {exc}'
    return {'system': entry['system'].strip(), 'body': entry['body'].strip(),
            'material': entry['material'].strip(), 'location': entry['location'],
            'rigs': entry['rigs'], 'latitude': float(entry['latitude']),
            'longitude': float(entry['longitude']), 'planet_radius': radius,
            'amount': entry['amount'], 'density': entry['density'],
            'depleted': entry['depleted'], 'depleted_at': depleted_at,
            'marked_at': marked_at}, ''


def _state(deposit):
    """The stored values whose change raises rev."""
    return (deposit.system_id, deposit.location, deposit.latitude, deposit.longitude,
            deposit.planet_radius, deposit.rigs, deposit.density_id, deposit.amount_id,
            deposit.depleted, deposit.depleted_time, deposit.marked_time)


def _iso(moment):
    return None if moment is None else moment.isoformat() + 'Z'


def changes(session, after):
    """Deposits with rev > `after`, oldest change first, at most PAGE -> (rev to ask from next, list, more).
    `after` above the highest rev (db replaced): from 0."""
    top = session.scalar(sqlalchemy.select(sqlalchemy.func.max(deposits_orm.Deposit.rev))) or 0
    if after > top:
        after = 0
    rows = session.scalars(sqlalchemy.select(deposits_orm.Deposit).where(deposits_orm.Deposit.rev > after)
                           .order_by(deposits_orm.Deposit.rev).limit(PAGE)).all()
    out = [{'system': d.system.name if d.system else None, 'body': d.body.name if d.body else None,
            'material': d.material.name if d.material else None, 'location': d.location,
            'latitude': d.latitude, 'longitude': d.longitude, 'planet_radius': d.planet_radius,
            'rigs': d.rigs, 'density': d.density.name if d.density else None,
            'amount': d.amount.name if d.amount else None, 'depleted': bool(d.depleted),
            'depleted_at': _iso(d.depleted_time), 'marked_at': _iso(d.marked_time),
            'spotted_by': d.commander.name if d.commander else None, 'rev': d.rev} for d in rows]
    last = rows[-1].rev if rows else after
    return last, out, last < top


def store(session, commander, fields, now):
    """Insert or update the one row for this deposit. Returns 'new', 'changed' or 'same'.

    The spotter (first uploader) may change location, rigs, density, marked_at, planet_radius.
    Anyone: amount, a depleted mark, a missing planet_radius. depleted is set by an upload, never cleared.
    """
    body = deposits_util.get_or_add(session, deposits_orm.Body, fields['body'])
    material = deposits_util.get_or_add(session, deposits_orm.Material, fields['material'])
    deposit = deposits_util.find_deposit(session, body, material, fields['latitude'],
                                         fields['longitude'], fields['planet_radius'])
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
    deposit.amount = deposits_util.lookup(session, deposits_orm.Amount, fields['amount']) or deposit.amount
    if fields['depleted'] and not deposit.depleted:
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
    """413 for a POST over MAX_BODY bytes, 411 for one without Content-Length, before the body is read."""
    if request.method == 'POST':
        length = request.headers.get('content-length')
        if length is None or not (length.isascii() and length.isdigit()):    # also blocks chunked bodies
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
    """{"access_key", "deposits": [bookmark, ...]} -> {"status", "new", "changed", "same", "skipped"},
    plus "upload_token" and "expires" (ISO 8601 UTC) when the access key was sent or the upload token
    has under RENEW_DAYS left. "access_key" is the access key or an upload token.
    "rev": the highest rev, which tells the plugin the server has downloads. With "after": <rev>
    (int >= 0) "rev" is where the next page starts, plus "more" and "deposits": up to PAGE deposits
    changed after that rev, the batch just stored included.
    401: key missing, unknown, expired or disabled. 400: deposits not a list. 413: over MAX_BATCH entries or
    MAX_BODY bytes. 429: over RATE_PER_MIN for this key. A bad entry is skipped and logged;
    the rest of the batch is stored."""
    access_key = data.get('access_key')
    if not access_key or not isinstance(access_key, str):
        raise fastapi.HTTPException(status_code=401, detail="Missing required field: access_key")

    deposits = data.get('deposits')
    if not isinstance(deposits, list):
        raise fastapi.HTTPException(status_code=400, detail="Missing required field: deposits (a list)")
    after = data.get('after')
    if after is not None and (not isinstance(after, int) or isinstance(after, bool) or after < 0):
        raise fastapi.HTTPException(status_code=400, detail="after must be an integer >= 0")
    if len(deposits) > MAX_BATCH:
        raise fastapi.HTTPException(status_code=413, detail=f"Over {MAX_BATCH} deposits in one request")

    # Key check before WRITE_LOCK: a request with a wrong key never waits for or blocks a write.
    now = _utc(datetime.datetime.now(datetime.timezone.utc))
    with deposits_orm.SessionFactory() as session:
        commander, token = deposits_util.authenticate(session, access_key, now)
        renew = commander is not None and (
            token is None or token.expires - now < datetime.timedelta(days=deposits_util.RENEW_DAYS))
    if commander is None:
        logger.warning('submit: refused, key unknown, expired or disabled')
        raise fastapi.HTTPException(status_code=401, detail="Invalid access key")
    if _over_rate(commander.id):
        logger.warning(f'submit: CMDR {commander.name} over {RATE_PER_MIN} requests/min, refused')
        raise fastapi.HTTPException(status_code=429, detail="Too many requests")

    counts = {'new': 0, 'changed': 0, 'same': 0, 'skipped': 0}
    with WRITE_LOCK, deposits_orm.SessionFactory() as session:
        commander = session.get(deposits_orm.Commander, commander.id)
        if commander is None or not commander.active:          # removed or disabled since the key check
            raise fastapi.HTTPException(status_code=401, detail="Invalid access key")
        try:
            for index, entry in enumerate(deposits):
                fields, reason = clean_entry(entry)
                if fields is None:
                    counts['skipped'] += 1
                    logger.warning(f'submit: CMDR {commander.name}, entry {index} skipped: {reason}')
                    continue
                result = store(session, commander, fields, now)
                counts[result] += 1
                if result != 'same':
                    logger.info(f'submit: {result} {fields["body"]}, {fields["material"]}, CMDR {commander.name}')
            issued = deposits_util.issue_token(session, commander, now) if renew else None
            session.commit()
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
            answer['rev'] = session.scalar(sqlalchemy.select(sqlalchemy.func.max(deposits_orm.Deposit.rev))) or 0
        else:
            rev, page, more = changes(session, after)
            answer.update(rev=rev, more=more, deposits=page)
            if page:
                logger.info(f'submit: CMDR {commander.name} downloads {len(page)} after rev {after}')
    return answer
