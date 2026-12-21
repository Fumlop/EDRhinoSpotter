"""Materials seen at a mining location, without a bookmark: table `seen`.

One row per (system, body, location): `materials` a JSON list in spotmark.MATERIALS
spelling, `note` free text. No coordinates, so no guide, map or upload; local only.
"""

import json
from datetime import datetime, timezone

from rs_core import database, spotmark


def put(system, body, location, materials, note="", db=None):
    """Replace the seen materials of `location` on `body` with `materials`; [] deletes the row.

    Names not in spotmark.MATERIALS are dropped. Raises ValueError for an empty system or body,
    or a location outside 1..spotmark.MAX_LOCATION; sqlite3.Error / OSError on a failed write.
    Returns the stored list, in MATERIALS order.
    """
    if not system or not body:
        raise ValueError("no system or body")
    if not isinstance(location, int) or not 1 <= location <= spotmark.MAX_LOCATION:
        raise ValueError(f"location {location!r} not 1 to {spotmark.MAX_LOCATION}")
    kept = [name for name in spotmark.MATERIALS if name in set(materials)]
    with database.connect(db) as conn:
        if kept:
            conn.execute("INSERT OR REPLACE INTO seen (system, body, location, materials, note, saved_at)"
                         " VALUES (?, ?, ?, ?, ?, ?)",
                         (system, body, location, json.dumps(kept), (note or "").strip() or None,
                          datetime.now(timezone.utc).isoformat(timespec="seconds")))
        else:
            conn.execute("DELETE FROM seen WHERE system = ? AND body = ? AND location = ?",
                         (system, body, location))
    database.changed()
    return kept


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
