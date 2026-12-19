"""Deposits downloaded from the team server into the local bookmarks. docs/UPLOAD.md.

No tkinter.
"""

import json
import sqlite3
from datetime import datetime, timezone

from rs_core import cards, database, share, yields
from rs_core.deposit import MAX_RIGS
from rs_core.logging import logger

# Server name -> local record key.
KEYS = {"system": "system", "system_address": "system_address", "body": "planet_name", "body_id": "body_id",
        "material": "commodity",
        "location": "location_index", "latitude": "latitude", "longitude": "longitude",
        "planet_radius": "planet_radius", "rigs": "rigs", "amount": "amount", "density": "density"}
MATCH_DECIMALS = 4      # without planet_radius: same deposit when lat and lon agree to 4 decimals
# share.REQUIRED minus planet_radius: older bookmarks carry none (rs_api docstring).
REQUIRED = tuple(key for key in share.REQUIRED if key != "planet_radius")
HIDDEN_KEY = "team_hidden"      # meta row: JSON list of server ids deleted locally; their deposits are not written again
TERRAINS = cards.TERRAINS[1:]


def hidden(db=None):
    """Server ids of team deposits the commander deleted locally (meta HIDDEN_KEY), a set."""
    with database.connect(db) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (HIDDEN_KEY,)).fetchone()
    try:
        ids = json.loads(row[0]) if row else []
    except ValueError:
        return set()
    return {i for i in ids if isinstance(i, int)} if isinstance(ids, list) else set()


def hide(server_id, db=None):
    """Add `server_id` to the hide list: that deposit is not downloaded again until reload()."""
    ids = hidden(db) | {server_id}
    with database.connect(db) as conn:
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (HIDDEN_KEY, json.dumps(sorted(ids))))


def unhide_all(db=None):
    """Empty the hide list (Settings: Load team bookmarks again)."""
    with database.connect(db) as conn:
        conn.execute("DELETE FROM meta WHERE key = ?", (HIDDEN_KEY,))


def deleted_on_server(db=None):
    """Team bookmarks (`team`) the server reported deleted, as cards records."""
    from rs_api import bookmarks
    return [b for b in bookmarks(path=db) if b.get("team") and b.get("deleted_on_server")]


def remove_deleted(db=None):
    """Delete every team bookmark flagged deleted on server. Returns the count removed."""
    gone = [b["id"] for b in deleted_on_server(db)]
    with database.connect(db) as conn:
        conn.executemany("DELETE FROM bookmarks WHERE id = ?", [(id,) for id in gone])
    if gone:
        database.changed()
    return len(gone)


def _time(value):
    """ISO 8601 str -> UTC ISO string to the second, as the plugin writes them; None if not a time."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _match(spot, records):
    """The bookmark in `records` (one system) of this deposit, or None: cards.nearby (same body +
    material within cards.SAME_SPOT_M), radius the deposit's, else a bookmark's on the same body;
    with neither, the same lat/lon to MATCH_DECIMALS."""
    radius = spot.get("planet_radius") or next(
        (record["planet_radius"] for record in records if record.get("planet_radius")
         and cards.same_body(record, spot["planet_name"], spot.get("system_address"),
                             spot.get("body_id"))),
        None)
    if radius:
        return cards.nearby({**spot, "planet_radius": radius}, records=records)
    for record in records:
        if (record.get("planet_name") == spot["planet_name"]
                and (record.get("commodity") or "").lower() == spot["commodity"].lower()
                and record.get("latitude") is not None and record.get("longitude") is not None
                and round(record["latitude"], MATCH_DECIMALS) == round(spot["latitude"], MATCH_DECIMALS)
                and round(record["longitude"], MATCH_DECIMALS) == round(spot["longitude"], MATCH_DECIMALS)):
            return record
    return None


def apply(deposits, db=None):
    """Write server deposits into the bookmarks. Returns (set of ids written, new count, skipped count).

    Unknown deposit: new bookmark, `team` true, `commander` = its `spotted_by`. Known one: depleted is set; cleared
    only when the server sends `mined_again_at` newer than the local mark, amount taken from the server unless
    depleted, rigs = max(local, server), at most MAX_RIGS, a missing system_address, body_id or planet_radius filled;
    `server_id`, `depleted_by` and `deleted_on_server` taken; `terrain` replaced on team bookmarks only.
    A deposit with `deleted` true makes no new bookmark; one whose `id` is on the hide list is skipped.
    One connection and commit for the call; each system's bookmarks read once.
    Raises sqlite3.Error / OSError when a write fails (nothing of the call is kept).
    """
    ids, new, skipped = set(), 0, 0
    # system -> (records shown, {server_id: passive own record}), kept current while writing
    systems = {}
    hide = hidden(db)
    with database.connect(db) as conn:
        for deposit in deposits if isinstance(deposits, list) else []:
            if isinstance(deposit, dict) and deposit.get("id") in hide:
                continue
            spot = share.check({KEYS[key]: value for key, value in deposit.items() if key in KEYS}
                               if isinstance(deposit, dict) else None, REQUIRED)
            if spot is None:
                skipped += 1
                continue
            if spot["system"] not in systems:
                systems[spot["system"]] = _records(spot["system"], db)
            written = _write(conn, deposit, spot, *systems[spot["system"]])
            if written is not None:
                ids.add(written[0])
                new += written[1]
    if ids:
        database.changed()
    if skipped:
        logger.warning(f"team download: {skipped} deposits skipped, not a valid bookmark")
    return ids, new, skipped


def _records(system, db):
    """(bookmarks shown, {server_id: passive own bookmark}) of one system, see cards.passive."""
    every = cards.for_system(system, db, quiet=False, every=True)
    hidden = cards.passive(every)
    return ([r for r in every if r["id"] not in hidden],
            {r["server_id"]: r for r in every
             if r["id"] in hidden and r.get("server_id") is not None})


def _write(conn, deposit, spot, records, passive):
    """Insert or merge one checked deposit. (id, 1 if new else 0), or None when nothing changed.
    A passive own bookmark takes only its own deposit, by server id: a deleted one would else flag
    the team bookmark beside it."""
    depleted_at = (_time(deposit.get("depleted_at")) or _time(deposit.get("marked_at")) or _now()) \
        if deposit.get("depleted") is True else None
    record = passive.get(deposit.get("id")) or _match(spot, records)
    server_id = deposit.get("id") if isinstance(deposit.get("id"), int) and not isinstance(deposit.get("id"), bool) else None
    by = deposit.get("depleted_by")
    by = by if deposit.get("depleted") is True and isinstance(by, str) and by and share.text_ok(by) else None
    terrain = deposit.get("terrain") if deposit.get("terrain") in TERRAINS else None
    gone = deposit.get("deleted") is True
    if gone and (record is None or record.get("server_id") not in (None, server_id)):
        return None         # unknown here, or a deleted duplicate beside this bookmark's deposit
    if record is None:
        spot["team"] = True
        if server_id is not None:
            spot["server_id"] = server_id
        if by:
            spot["depleted_by"] = by
        if terrain:
            spot["terrain"] = terrain
        spot["marked_at"] = _time(deposit.get("marked_at")) or _now()
        spot["depleted_at"] = depleted_at
        spotter = deposit.get("spotted_by")
        spot["commander"] = spotter if isinstance(spotter, str) and spotter and share.text_ok(spotter) else "@Team"
        id = database.write_bookmark(conn, spot)
        if id is None:                  # INSERT OR IGNORE kept an existing row
            return None
        records.append({**spot, "id": id})
        return id, 1
    changed = {}
    again = _time(deposit.get("mined_again_at"))
    if (deposit.get("depleted") is False and again and record.get("depleted_at")
            and _time(record["depleted_at"]) and again > _time(record["depleted_at"])):
        yields.take_off(record, record["depleted_at"], again, by="ton")      # mined there by a teammate
        changed["amount"] = record.get("amount")
    if depleted_at and not record.get("depleted_at"):
        changed["depleted_at"] = depleted_at
    depleted = record.get("depleted_at") or changed.get("depleted_at")
    if spot.get("amount") and spot["amount"] != record.get("amount") and not depleted:
        changed["amount"] = spot["amount"]
    # Down to MAX_RIGS too: up to 8.2.3 a download kept up to 13 (team server before 2.1.3).
    rigs = min(max(spot.get("rigs") or 0, record.get("rigs") or 0), MAX_RIGS)
    if rigs != (record.get("rigs") or 0):
        changed["rigs"] = rigs
    for key in ("system_address", "body_id", "planet_radius"):
        if spot.get(key) is not None and record.get(key) is None:
            changed[key] = spot[key]
    if server_id is not None and record.get("server_id") != server_id:
        changed["server_id"] = server_id
    if record.get("depleted_by") != by and (by or "depleted_by" in record):
        changed["depleted_by"] = by
    if record.get("team") and gone != bool(record.get("deleted_on_server")):
        changed["deleted_on_server"] = gone          # team only: Settings removes these, own bookmarks stay
    if record.get("team") and terrain and record.get("terrain") != terrain:
        changed["terrain"] = terrain
    if not changed:
        return None
    record.update(changed)
    database.write_bookmark(conn, {k: v for k, v in record.items() if k not in ("id", "path", "distance_m")},
                            record["id"])
    return record["id"], 0
