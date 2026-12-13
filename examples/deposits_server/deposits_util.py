"""
Lookups, deposit matching and the rev counter for deposits_server. Every function takes the
caller's session; nothing is cached between sessions.
"""

# Python std lib
import contextlib
import datetime
import math
import os
import secrets
import sqlite3
import sys

import sqlalchemy as sa

import deposits_config
import deposits_orm

# Same body + material within this distance is the same deposit. m; the plugin's bookmark radius.
MATCH_DISTANCE_M = 100.0
# Without a planet radius on either side: same deposit only at the same lat/lon to this many decimals
# (the plugin sends 6).
MATCH_DECIMALS = 4


BACKUPS_KEPT = deposits_config.get('BACKUPS_KEPT', 14)      # newest copies kept in backups/ beside the db; 14 d at one a day


### FUNCTIONS ###

def backup(keep=BACKUPS_KEPT):
    """Copy the db into backups/ beside it with the sqlite3 backup API (consistent while the server
    writes); the newest `keep` copies stay. Returns the copy's path."""
    source = deposits_orm.DB_FILEPATH
    folder = os.path.join(os.path.dirname(os.path.abspath(source)), 'backups')
    stem = os.path.splitext(os.path.basename(source))[0]
    os.makedirs(folder, mode=0o700, exist_ok=True)       # copies hold every access key; mode ignored on Windows
    target = os.path.join(folder, f'{stem}-{datetime.datetime.now(datetime.timezone.utc):%Y%m%d-%H%M%S-%f}.db')   # UTC: sorts by time across DST
    with contextlib.closing(sqlite3.connect(source)) as src, contextlib.closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    os.chmod(target, 0o600)
    copies = sorted(n for n in os.listdir(folder) if n.startswith(stem + '-') and n.endswith('.db'))
    for name in copies[:-keep]:
        try:
            os.remove(os.path.join(folder, name))
        except OSError as exc:                  # locked on Windows: the new copy is made, the old one stays
            print(f'backup: {name} not removed: {exc}', file=sys.stderr)
    return target


def get_or_add(session, model, name):
    """The `model` row named `name`, added to the session when missing."""
    obj = lookup(session, model, name)
    if obj is None:
        obj = model(name=name)
        session.add(obj)
        session.flush()
        session.info['lookup'][(model, name)] = obj
    return obj


def lookup(session, model, name):
    """The `model` row named `name`, or None (also for name None). Cached in session.info for the
    session's life: a 50-entry batch asks the same few names 300 times."""
    if name is None:
        return None
    cache = session.info.setdefault('lookup', {})
    if (model, name) not in cache:
        cache[(model, name)] = session.scalars(sa.select(model).where(model.name == name)).one_or_none()
    return cache[(model, name)]


def add_commander(session, name):
    """New active commander with a fresh 64-hex (256-bit) access key. Raises ValueError when the name exists."""
    if lookup(session, deposits_orm.Commander, name) is not None:
        raise ValueError(f'commander "{name}" exists')
    commander = deposits_orm.Commander(name=name, access_key=secrets.token_hex(32), active=True)
    session.add(commander)
    return commander


TOKEN_DAYS = deposits_config.get('TOKEN_DAYS', 42)        # upload token lifetime, d; then the plugin sends the access key once for a new one


def authenticate(session, key, now):
    """(commander, token row or None) for an active commander's upload token or access key; (None, None)
    otherwise. The access key keeps working: plugins before 8.0.0 send nothing else."""
    token = session.scalars(sa.select(deposits_orm.UploadToken)
                            .where(deposits_orm.UploadToken.token == key)).one_or_none()
    if token is not None and token.expires > now and token.commander.active:
        return token.commander, token
    commander = session.scalars(sa.select(deposits_orm.Commander)
                                .where(deposits_orm.Commander.access_key == key)).one_or_none()
    if commander is not None and commander.active:
        return commander, None
    return None, None


def issue_token(session, commander, now):
    """New upload token for `commander`, valid TOKEN_DAYS; the commander's other tokens are deleted
    (1 row per commander, also for plugins before 8.0.0 that send the access key every time)."""
    session.execute(sa.delete(deposits_orm.UploadToken)
                    .where(deposits_orm.UploadToken.commander_id == commander.id))
    token = deposits_orm.UploadToken(commander_id=commander.id, token=secrets.token_hex(32),
                                     expires=now + datetime.timedelta(days=TOKEN_DAYS))
    session.add(token)
    return token


def surface_distance(radius, lat1, lon1, lat2, lon2):
    """Great-circle distance in m over a sphere of `radius` m; lat/lon in degrees."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def same_spot(radius, lat1, lon1, lat2, lon2):
    """Within MATCH_DISTANCE_M; without a radius, the same lat/lon to MATCH_DECIMALS."""
    if radius:
        return surface_distance(radius, lat1, lon1, lat2, lon2) <= MATCH_DISTANCE_M
    return (round(lat1, MATCH_DECIMALS), round(lon1, MATCH_DECIMALS)) == \
           (round(lat2, MATCH_DECIMALS), round(lon2, MATCH_DECIMALS))


def find_deposit(session, body, material, latitude, longitude, planet_radius, system_address=None):
    """The stored deposit on `body` with `material` nearest to lat/lon within MATCH_DISTANCE_M, or None.
    Radius: the upload's, else the stored row's. A row with another known system_address is skipped."""
    if body.id is None or material.id is None:
        return None
    rows = session.scalars(sa.select(deposits_orm.Deposit)
                           .where(deposits_orm.Deposit.body_id == body.id,
                                  deposits_orm.Deposit.material_id == material.id)).all()
    best, best_m = None, None
    for row in rows:
        if row.latitude is None or row.longitude is None:
            continue
        if None not in (system_address, row.system_address) and system_address != row.system_address:
            continue
        radius = planet_radius or row.planet_radius
        if radius:
            metres = surface_distance(radius, latitude, longitude, row.latitude, row.longitude)
            if metres > MATCH_DISTANCE_M:
                continue
        elif same_spot(None, latitude, longitude, row.latitude, row.longitude):
            metres = 0.0
        else:
            continue
        if best is None or metres < best_m:
            best, best_m = row, metres
    return best


def top_rev(session):
    """max(deposit.rev), 0 for none."""
    return session.scalar(sa.select(sa.func.max(deposits_orm.Deposit.rev))) or 0


def next_rev(session):
    """top_rev + 1. Callers hold deposits_server.WRITE_LOCK so two requests cannot share one."""
    return top_rev(session) + 1
