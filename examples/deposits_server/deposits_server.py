"""
Simple server for collecting Elite Dangerous surface mining deposits data,
storing it in a SQLite database. Run with one uvicorn worker (WRITE_LOCK is per process).
"""
import datetime
import logging
import threading

import fastapi
import sqlalchemy

import deposits_orm
import deposits_util


logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger('deposits_server')

if deposits_orm.missing_columns():
    raise SystemExit(f'{deposits_orm.DB_FILEPATH} is from an older example: run "python deposits_cli.py upgrade" first')

app = fastapi.FastAPI()

# Serialises writes: next_rev() reads max(rev), two requests must not both get the same one.
WRITE_LOCK = threading.Lock()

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


@app.get("/health")
def health():
    """Liveness for the admin or a monitor: no key, no data."""
    return {"status": "ok"}


@app.post("/submit")
def submit(data: dict):
    """{"access_key", "deposits": [bookmark, ...]} -> {"status", "new", "changed", "same", "skipped"}.
    401: key missing, unknown or disabled. 400: deposits not a list. A bad entry is skipped and logged;
    the rest of the batch is stored."""
    access_key = data.get('access_key')
    if not access_key or not isinstance(access_key, str):
        raise fastapi.HTTPException(status_code=401, detail="Missing required field: access_key")

    deposits = data.get('deposits')
    if not isinstance(deposits, list):
        raise fastapi.HTTPException(status_code=400, detail="Missing required field: deposits (a list)")

    counts = {'new': 0, 'changed': 0, 'same': 0, 'skipped': 0}
    with WRITE_LOCK, deposits_orm.SessionFactory() as session:
        commander = session.scalars(sqlalchemy.select(deposits_orm.Commander)
                                    .where(deposits_orm.Commander.access_key == access_key)).one_or_none()
        if commander is None or not commander.active:
            logger.warning('submit: refused, key unknown or disabled')
            raise fastapi.HTTPException(status_code=401, detail="Invalid access key")

        now = _utc(datetime.datetime.now(datetime.timezone.utc))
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
            session.commit()
        except Exception:
            session.rollback()
            logger.exception(f'submit: CMDR {commander.name}, batch of {len(deposits)} rolled back')
            raise fastapi.HTTPException(status_code=500, detail="Server error, batch not stored")

    return {"status": "ok", **counts}
