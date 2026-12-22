"""Materials seen at a mining location, without a bookmark: table `seen`.

One row per (system, body, location): `materials` a JSON list in spotmark.MATERIALS
spelling, `note` free text (never uploaded), `seen_by` the team owner's name (NULL: own).
No coordinates, so no guide or map. Team sync: own rows go up (upload.py), the owner's rows
come down (apply); docs/UPLOAD.md, Seen materials.
"""

import json
from datetime import datetime, timezone

from rs_core import database, share, spotmark
from rs_core.logging import logger

_SPELLING = {name.lower(): name for name in spotmark.MATERIALS}
# meta row: JSON {"system\tbody\tlocation": saved_at} of own locations unticked all, until their
# [] is uploaded. Only these go up as []: a row missing for another reason (a new or restored db)
# deletes nothing on the server.
REMOVED_KEY = "seen_removed"


def put(system, body, location, materials, note="", db=None):
    """Replace the seen materials of `location` on `body` with `materials`; [] deletes the row
    (an own one goes on REMOVED_KEY for the upload; a set again comes off it).

    Names not in spotmark.MATERIALS are dropped. Raises ValueError for an empty system or body,
    or a location outside 1..spotmark.MAX_LOCATION; sqlite3.Error / OSError on a failed write.
    Returns the stored list, in MATERIALS order.
    """
    if not system or not body:
        raise ValueError("no system or body")
    if not isinstance(location, int) or not 1 <= location <= spotmark.MAX_LOCATION:
        raise ValueError(f"location {location!r} not 1 to {spotmark.MAX_LOCATION}")
    kept = [name for name in spotmark.MATERIALS if name in set(materials)]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with database.connect(db) as conn:
        conn.execute("BEGIN IMMEDIATE")     # the upload thread writes seen and meta too
        statement = "SELECT seen_by FROM seen WHERE system = ? AND body = ? AND location = ?"
        row = conn.execute(statement, (system, body, location)).fetchone()
        if kept:
            conn.execute("INSERT OR REPLACE INTO seen (system, body, location, materials, note, saved_at)"
                         " VALUES (?, ?, ?, ?, ?, ?)",
                         (system, body, location, json.dumps(kept), (note or "").strip() or None,
                          now))
        else:
            conn.execute("DELETE FROM seen WHERE system = ? AND body = ? AND location = ?",
                         (system, body, location))
        own_gone = not kept and row is not None and row[0] is None
        _mark_removed(conn, f"{system}\t{body}\t{location}", now if own_gone else None)
    database.changed()
    return kept


def _removed_map(conn):
    """REMOVED_KEY as a dict."""
    statement = "SELECT value FROM meta WHERE key = ?"
    row = conn.execute(statement, (REMOVED_KEY,)).fetchone()

    return json.loads(row[0]) if row else {}


def _write_removed(conn, removed):
    statement = "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)"
    conn.execute(statement, (REMOVED_KEY, json.dumps(removed)))


def _mark_removed(conn, key, saved_at):
    """Put `key` on the REMOVED_KEY list with `saved_at`, or take it off for None."""
    removed = _removed_map(conn)
    if saved_at is None and key not in removed:
        return

    if saved_at is None:
        del removed[key]
    else:
        removed[key] = saved_at
    _write_removed(conn, removed)


def removed(db=None):
    """REMOVED_KEY as upload sets with `materials: []`."""
    with database.connect(db) as conn:
        entries = _removed_map(conn)

    sets = []
    for key, saved_at in entries.items():
        system, body, location = key.split("\t")
        sets.append({"system": system, "body": body, "location": int(location),
                     "materials": [], "saved_at": saved_at})

    return sets


def clear_removed(sets, db=None):
    """Take the uploaded `[]` sets off REMOVED_KEY; one unticked again meanwhile (another
    saved_at) stays."""
    if not sets:
        return

    sent = {(f"{e['system']}\t{e['body']}\t{e['location']}", e["saved_at"]) for e in sets}
    with database.connect(db) as conn:
        conn.execute("BEGIN IMMEDIATE")     # put() on the Tk thread writes the same row
        removed = _removed_map(conn)
        _write_removed(conn, {key: at for key, at in removed.items() if (key, at) not in sent})


def for_system(system, db=None):
    """{body: {location: {"materials": [...], "note": str or None}}} of `system`."""
    found = {}
    if not system:
        return found
    with database.connect(db) as conn:
        rows = conn.execute("SELECT body, location, materials, note FROM seen WHERE system = ?",
                            (system,)).fetchall()
    for body, location, materials, note in rows:
        found.setdefault(body, {})[location] = {"materials": json.loads(materials), "note": note}
    return found


def shown(entry, bookmarks, focus=None):
    """The materials of one `for_system` location entry to list: not bookmarked at that location
    (`bookmarks`, its records), and only `focus` when given. Case-insensitive."""
    marked = {(record.get("commodity") or "").lower() for record in bookmarks}
    return [name for name in entry["materials"] if name.lower() not in marked
            and (not focus or name.lower() == focus.lower())]


def own_sets(db=None):
    """Own rows (`seen_by` NULL) as upload sets: [{system, body, location, materials, saved_at}].

    Materials not in spotmark.MATERIALS (Bromellite, saved by 8.7.2) are left out, a row left
    with none is not listed: the server skips a whole set for one. Raises sqlite3.Error on a
    failed read.
    """
    statement = ("SELECT system, body, location, materials, saved_at FROM seen"
                 " WHERE seen_by IS NULL")
    with database.connect(db) as conn:
        rows = conn.execute(statement).fetchall()

    sets = []
    for system, body, location, materials, saved_at in rows:
        kept = [name for name in json.loads(materials) if name in spotmark.MATERIALS]
        if kept:
            sets.append({"system": system, "body": body, "location": location,
                         "materials": kept, "saved_at": saved_at})

    return sets


def _name_ok(value):
    """A non-empty str that passes share.text_ok."""
    return isinstance(value, str) and bool(value.strip()) and share.text_ok(value)


def _entry(entry):
    """One downloaded seen row -> (system, body, location, material, owner, saved_at, deleted),
    or None when a field fails the checks (names as share.text_ok, location 1..MAX_LOCATION,
    material in spotmark.MATERIALS)."""
    if not isinstance(entry, dict):
        return None

    system, body, location = entry.get("system"), entry.get("body"), entry.get("location")
    material = _SPELLING.get(str(entry.get("material") or "").strip().lower())
    located = (isinstance(location, int) and not isinstance(location, bool)
               and 1 <= location <= spotmark.MAX_LOCATION)
    if not (_name_ok(system) and _name_ok(body) and located and material):
        return None

    owner = entry.get("seen_by") if _name_ok(entry.get("seen_by")) else "@Team"
    saved_at = entry.get("saved_at") if isinstance(entry.get("saved_at"), str) else ""
    deleted = entry.get("deleted") is True

    return system.strip(), body.strip(), location, material, owner, saved_at, deleted


def _put_location(conn, key, latest):
    """Write one location's downloaded state into `seen`. `latest`: {material: (owner, saved_at,
    deleted)}, the newest row per material. True when the row was written or deleted."""
    statement = ("SELECT materials, note, seen_by FROM seen"
                 " WHERE system = ? AND body = ? AND location = ?")
    row = conn.execute(statement, key).fetchone()
    live = {name: state for name, state in latest.items() if not state[2]}
    if not live:
        if row is None or row[2] not in {owner for owner, _, _ in latest.values()}:
            return False

        statement = "DELETE FROM seen WHERE system = ? AND body = ? AND location = ?"
        conn.execute(statement, key)
        return True

    owner, saved_at, _ = max(live.values(), key=lambda state: state[1])
    kept = [name for name in spotmark.MATERIALS if name in live]
    statement = ("INSERT OR REPLACE INTO seen (system, body, location, materials, note,"
                 " saved_at, seen_by) VALUES (?, ?, ?, ?, ?, ?, ?)")
    conn.execute(statement, (*key, json.dumps(kept), row[1] if row else None, saved_at, owner))

    return True


def apply(entries, db=None):
    """Write the seen rows of one download (team server "seen_owner", oldest change first).

    The rows of a location carry its whole live set (server 2.5.2 resends them on a change):
    the newest row per material decides, the live ones replace the local row, `seen_by` = their
    owner, the note kept. Only deleted rows: the local row goes when its owner is among theirs.
    "mine": true rows are skipped: the local row is the source. Returns the set of (system,
    body, location) written. Raises sqlite3.Error on a failed write.
    """
    if not isinstance(entries, list):
        return set()

    teammates = [raw for raw in entries if not (isinstance(raw, dict) and raw.get("mine") is True)]
    checked = [_entry(raw) for raw in teammates]
    locations = {}
    for system, body, location, material, owner, saved_at, deleted in filter(None, checked):
        locations.setdefault((system, body, location), {})[material] = (owner, saved_at, deleted)

    with database.connect(db) as conn:
        conn.execute("BEGIN IMMEDIATE")     # put() on the Tk thread writes the same rows
        written = {key for key, latest in locations.items() if _put_location(conn, key, latest)}

    bad = checked.count(None)
    if bad:
        logger.warning(f"Download: {bad} seen rows skipped, a field failed the checks")
    if written:
        database.changed()

    return written
