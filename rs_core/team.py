"""Deposits downloaded from the team server into the local bookmarks. docs/UPLOAD.md.

No tkinter.
"""

import sqlite3
from datetime import datetime, timezone

from rs_core import cards, database, share, yields
from rs_core.logging import logger

# Server name -> local record key.
KEYS = {"system": "system", "system_address": "system_address", "body": "planet_name", "material": "commodity",
        "location": "location_index", "latitude": "latitude", "longitude": "longitude",
        "planet_radius": "planet_radius", "rigs": "rigs", "amount": "amount", "density": "density"}
MATCH_DECIMALS = 4      # without planet_radius: same deposit when lat and lon agree to 4 decimals
# share.REQUIRED minus planet_radius: older bookmarks carry none (rs_api docstring).
REQUIRED = tuple(key for key in share.REQUIRED if key != "planet_radius")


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
    material within cards.SAME_SPOT_M), or without a radius the same lat/lon to MATCH_DECIMALS."""
    if spot.get("planet_radius"):
        return cards.nearby(spot, records=records)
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

    Unknown deposit: new bookmark, `commander` = its `spotted_by`. Known one: depleted is set; cleared
    only when the server sends `mined_again_at` newer than the local mark, amount taken from the server unless depleted, rigs = max(local, server), a missing system_address filled;
    nothing else changes.
    One connection and commit for the call; each system's bookmarks read once.
    Raises sqlite3.Error / OSError when a write fails (nothing of the call is kept).
    """
    ids, new, skipped = set(), 0, 0
    systems = {}                    # system -> cards.for_system() records, kept current while writing
    with database.connect(db) as conn:
        for deposit in deposits if isinstance(deposits, list) else []:
            spot = share.check({KEYS[key]: value for key, value in deposit.items() if key in KEYS}
                               if isinstance(deposit, dict) else None, REQUIRED)
            if spot is None:
                skipped += 1
                continue
            records = systems.get(spot["system"])
            if records is None:
                records = systems[spot["system"]] = cards.for_system(spot["system"], db, quiet=False)
            written = _write(conn, deposit, spot, records)
            if written is not None:
                ids.add(written[0])
                new += written[1]
    if ids:
        database.changed()
    if skipped:
        logger.warning(f"team download: {skipped} deposits skipped, not a valid bookmark")
    return ids, new, skipped


def _write(conn, deposit, spot, records):
    """Insert or merge one checked deposit. (id, 1 if new else 0), or None when nothing changed."""
    depleted_at = (_time(deposit.get("depleted_at")) or _time(deposit.get("marked_at")) or _now()) \
        if deposit.get("depleted") is True else None
    record = _match(spot, records)
    if record is None:
        spot["marked_at"] = _time(deposit.get("marked_at")) or _now()
        spot["depleted_at"] = depleted_at
        by = deposit.get("spotted_by")
        spot["commander"] = by if isinstance(by, str) and by and share.text_ok(by) else "@Team"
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
    if spot.get("rigs") is not None and spot["rigs"] > (record.get("rigs") or 0):
        changed["rigs"] = spot["rigs"]
    if spot.get("system_address") is not None and record.get("system_address") is None:
        changed["system_address"] = spot["system_address"]
    if not changed:
        return None
    record.update(changed)
    database.write_bookmark(conn, {k: v for k, v in record.items() if k not in ("id", "path", "distance_m")},
                            record["id"])
    return record["id"], 0
