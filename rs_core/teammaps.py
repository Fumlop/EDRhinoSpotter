"""Teammates' driven ground (team server 2.6.0 "maps"): table `team_maps`.

One row per (system, body, commander) as the server sends it: drive points [[lat, lon], ...] and
the centres + borders that commander owns. maps() paints them into the maps of a body; own_sets()
builds the own sets for upload. docs/UPLOAD.md, Team maps. No tkinter.
"""

import json
import sqlite3

from rs_core import coverage, coverstore, database, share, spotmark
from rs_core.logging import logger

# Team server MAX_POINTS (a set over it is skipped whole) and MAX_BORDER_M.
MAX_POINTS = 4000
MAX_BORDER_M = 20000


def _name_ok(value):
    """A non-empty str that passes share.text_ok."""
    return isinstance(value, str) and bool(value.strip()) and share.text_ok(value)


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _point(value):
    """[lat, lon] -> (lat, lon) floats in range, or None."""
    if not isinstance(value, list) or len(value) != 2:
        return None

    if not all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in value):
        return None

    lat, lon = value
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None

    return float(lat), float(lon)


def _centre(value):
    """A downloaded centre -> {location, center, border_m}, or None."""
    if not isinstance(value, dict):
        return None

    location, center = value.get("location"), _point(value.get("center"))
    border = value.get("border_m")
    if not (_integer(location) and 1 <= location <= spotmark.MAX_LOCATION) or center is None:
        return None

    numeric = isinstance(border, (int, float)) and not isinstance(border, bool)
    border = border if numeric and 0 < border <= MAX_BORDER_M else None

    return {"location": location, "center": list(center), "border_m": border}


def _row(entry):
    """One downloaded map set -> the team_maps row as a tuple, or None when it fails the checks.
    A bad point skips the set; a bad centre is left out."""
    if not isinstance(entry, dict):
        return None

    system, body, points = entry.get("system"), entry.get("body"), entry.get("points")
    if not (_name_ok(system) and _name_ok(body) and isinstance(points, list)):
        return None

    cleaned = [_point(point) for point in points[:MAX_POINTS + 1]]
    if len(cleaned) > MAX_POINTS or None in cleaned:
        return None

    centres = entry.get("centres") if isinstance(entry.get("centres"), list) else []
    commander = entry.get("commander") if _name_ok(entry.get("commander")) else "@Team"
    address, body_id = entry.get("system_address"), entry.get("body_id")
    first_rev, rev = entry.get("first_rev"), entry.get("rev")

    return (system.strip(), body.strip(), commander.strip(),
            address if _integer(address) else None, body_id if _integer(body_id) else None,
            1 if entry.get("mine") is True else 0,
            first_rev if _integer(first_rev) else None, rev if _integer(rev) else None,
            entry.get("saved_at") if isinstance(entry.get("saved_at"), str) else None,
            json.dumps([list(point) for point in cleaned]),
            json.dumps(list(filter(None, map(_centre, centres)))))


def apply(entries, db=None):
    """Write the map sets of one download page. A set replaces the row of its commander and body;
    "deleted": true removes it. A "mine": true set is kept without points or centres, for its
    first_rev (own_sets). Returns the number of teammates' sets written or removed. Raises
    sqlite3.Error on a failed write."""
    if not isinstance(entries, list):
        return 0

    rows = [(_row(entry), isinstance(entry, dict) and entry.get("deleted") is True)
            for entry in entries]
    with database.connect(db) as conn:
        written = sum(_write(conn, row, deleted) for row, deleted in rows if row is not None)

    bad = sum(row is None for row, _ in rows)
    if bad:
        logger.warning(f"Download: {bad} team map sets skipped, a field failed the checks")
    if written:
        database.changed()

    return written


def _write(conn, row, deleted):
    """One checked set into team_maps. 1 when it is a teammate's, else 0."""
    if deleted:
        statement = "DELETE FROM team_maps WHERE system = ? AND body = ? AND commander = ?"
        conn.execute(statement, row[:3])
        return 1 - row[5]

    if row[5]:
        row = row[:9] + ("[]", "[]")
    statement = ("INSERT OR REPLACE INTO team_maps (system, body, commander, system_address,"
                 " body_id, mine, first_rev, rev, saved_at, points, centres)"
                 " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
    conn.execute(statement, row)

    return 1 - row[5]


def clear(db=None):
    """Every team map row gone (another server or Access Key). Raises sqlite3.Error."""
    statement = "DELETE FROM team_maps"
    with database.connect(db) as conn:
        conn.execute(statement)


def _rows(body, system_address, db, mine):
    """[{commander, first_rev, rev, points, centres}] on `body`, by first_rev; `mine` 1 or 0. A
    row naming another system address is left out."""
    statement = ("SELECT commander, first_rev, rev, points, centres FROM team_maps"
                 " WHERE body = ? AND mine = ?"
                 " AND (system_address IS NULL OR ? IS NULL OR system_address = ?)")
    with database.connect(db) as conn:
        rows = conn.execute(statement, (body, mine, system_address, system_address)).fetchall()

    sets = [{"commander": commander, "first_rev": first_rev, "rev": rev or 0,
             "points": [tuple(point) for point in json.loads(points)],
             "centres": json.loads(centres)}
            for commander, first_rev, rev, points, centres in rows]

    return sorted(sets, key=lambda entry: (entry["first_rev"] is None, entry["first_rev"] or 0))


def _owners(sets):
    """{location: centre} of the teammates' centres; of two at one location the set with the
    higher rev wins (a disabled owner keeps theirs in an older set)."""
    owners = {}
    for entry in sorted(sets, key=lambda entry: entry["rev"]):
        for centre in entry["centres"]:
            owners[centre["location"]] = centre

    return owners


def _bookmarks(body, system_address, db):
    """The body's bookmarks as coverage.mapped_locations reads them, plus planet_radius."""
    statement = ("SELECT location_index, data FROM bookmarks WHERE planet_name = ?"
                 " AND (system_address IS NULL OR ? IS NULL OR system_address = ?)")
    with database.connect(db) as conn:
        rows = conn.execute(statement, (body, system_address, system_address)).fetchall()

    records = []
    for location, data in rows:
        data = json.loads(data)
        records.append({"location_index": location, "latitude": data.get("latitude"),
                        "longitude": data.get("longitude"),
                        "planet_radius": data.get("planet_radius")})

    return records


def _locations(found, body, records):
    """{map name: location} of the maps tied to exactly one location (a stored one first)."""
    mapped, _ = coverage.mapped_locations(found, body, records)
    tied = {}
    for location, names in mapped.items():
        for name in names:
            tied.setdefault(name, set()).add(location)
    located = {name: next(iter(places)) for name, places in tied.items() if len(places) == 1}
    for name, data in found:
        if _integer(data.get("location")):
            located[name] = data["location"]

    return located


def _body_radius(body, system_address, db):
    """The body's radius in metres from table bodies (Spansh, on the honk); None without one."""
    statement = ("SELECT data FROM bodies WHERE name = ?"
                 " AND (system_address IS NULL OR ? IS NULL OR system_address = ?)")
    with database.connect(db) as conn:
        rows = conn.execute(statement, (body, system_address, system_address)).fetchall()
    for (data,) in rows:
        value = json.loads(data).get("radius")
        if value is not None:
            return value

    return None


def bodies(system, db=None):
    """The bodies of `system` with a teammate's map set. Raises sqlite3.Error."""
    statement = "SELECT DISTINCT body FROM team_maps WHERE system = ? AND mine = 0"
    with database.connect(db) as conn:
        return {body for (body,) in conn.execute(statement, (system,)).fetchall()}


def _radius(found, records):
    """The body's radius in metres: from an own map, else a bookmark; None when neither has one."""
    for value in [data.get("radius") for _, data in found] + [r["planet_radius"] for r in records]:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return float(value)

    return None


# The map fields a teammate's centre replaces; Coverage.own_frame saves the own ones back.
FRAME = ("origin", "center", "border_m", "border_at")


def _with_owner(data, centre):
    """The map's data with the owner's centre and border shown in place of its own, which are
    kept in "own_frame" (Coverage.to_dict writes them)."""
    frame = {key: data.get(key) for key in FRAME}
    data = {key: value for key, value in data.items() if key not in ("border_m", "border_at")}
    data["own_frame"] = frame
    data["center"] = centre["center"]
    if centre["border_m"] is not None:
        data["border_m"] = centre["border_m"]

    return data


def _probe(body, data):
    """A Coverage around the map's centre (else origin) for reach tests, no mask; None when the
    data has no readable origin or radius."""
    try:
        lat, lon = data.get("center") or data["origin"]
        return coverage.Coverage(body, float(lat), float(lon), float(data["radius"]))
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _team_only(body, owners, merged, team, radius, system_address):
    """Maps of team ground no own map reaches: one around each owner's centre at a location
    without an own map, then one around each team point still not reached."""
    taken = {data.get("location") for _, data in merged}
    probes = [probe for _, data in merged for probe in [_probe(body, data)] if probe]
    made = []

    def add(origin, location=None, centre=None):
        data = {"origin": list(origin), "radius": radius, "stamps": [], "location": location,
                "team_only": True, "system_address": system_address}
        data = _with_owner(data, centre) if centre else dict(data, drop=list(origin))
        made.append((f"team map {len(made) + 1}", data))
        probes.append(_probe(body, data))

    for location, centre in sorted(owners.items()):
        if location not in taken:
            add(centre["center"], location, centre)
    for point in team:
        if not any(probe.reaches(*point) for probe in probes):
            add(point)

    return [(name, dict(data, team=team)) for name, data in made]


def maps(body, db=None, system_address=None):
    """coverstore.maps with the team's ground, for drawing and driving.

    Each own map gets every team point on the body as "team" and, at a location a teammate
    owns, their centre and border. Team points no own map reaches become maps of their own
    ("team map N", "team_only": saved as a new map N once driven). Without a radius (no own
    map, no bookmark on the body, none from Spansh) there are none. A failed team read leaves the
    own maps as they are.
    """
    found = coverstore.maps(body, db, system_address)
    try:
        sets = _rows(body, system_address, db, 0)
        records = _bookmarks(body, system_address, db) if sets else []
    except (sqlite3.Error, OSError, ValueError) as err:
        logger.warning(f"minimap: could not read the team maps of {body}: {err}")
        return found

    if not sets:
        return found

    owners = _owners(sets)
    team = [point for entry in sets for point in entry["points"]]
    located = _locations(found, body, records)
    merged = []
    for name, data in found:
        data = dict(data, team=team, location=located.get(name))
        centre = owners.get(data["location"])
        probe = _probe(body, data)
        # An owner's centre out of the map's reach (location mislabelled): not taken.
        if centre and probe is not None and probe.reaches(*centre["center"]):
            data = _with_owner(data, centre)
        merged.append((name, data))

    radius = _radius(found, records)
    if radius is None:
        try:
            radius = _body_radius(body, system_address, db)     # m > 0: spansh.to_bodies
        except (sqlite3.Error, OSError, ValueError) as err:
            logger.warning(f"minimap: could not read the radius of {body}: {err}")
    if radius is None:
        return merged

    return merged + _team_only(body, owners, merged, team, radius, system_address)


def _system_of(conn, body, system_address):
    """The system name of `body` from table bodies, else bookmarks; None when neither knows."""
    for statement in ("SELECT system FROM bodies WHERE name = ?"
                      " AND (system_address IS NULL OR ? IS NULL OR system_address = ?)",
                      "SELECT system FROM bookmarks WHERE planet_name = ?"
                      " AND (system_address IS NULL OR ? IS NULL OR system_address = ?)"):
        row = conn.execute(statement, (body, system_address, system_address)).fetchone()
        if row and _name_ok(row[0]):
            return row[0]

    return None


def own_sets(db=None):
    """The own map sets to upload: [{system, system_address, body, body_id, points, centres}],
    one per body with own maps.

    `points`: own drive points that paint ground no teammate's earlier set (lower first_rev
    than the own one; all while the own has none) painted, 6 decimals, at most MAX_POINTS.
    `centres`: own centred maps at a location tied to them and owned by no teammate. A body
    whose system name is unknown is left out, logged. Raises sqlite3.Error on a failed read.
    """
    statement = "SELECT DISTINCT body, system_address FROM maps"
    with database.connect(db) as conn:
        bodies = conn.execute(statement).fetchall()
        systems = {key: _system_of(conn, *key) for key in bodies}

    sets = []
    for (body, address), system in systems.items():
        if system is None:
            logger.warning(f"Upload: map of {body} not sent, its system is unknown")
            continue

        entry = _own_set(body, address, db)
        if entry is not None:
            sets.append(dict(entry, system=system))

    return sets


def _own_set(body, address, db):
    """own_sets' entry for one body, without `system`; None without a readable map."""
    found = coverstore.maps(body, db, address)
    if not found:
        return None

    sets = _rows(body, address, db, 0)
    mine = [entry["first_rev"] for entry in _rows(body, address, db, 1)]
    first = mine[0] if mine else None
    earlier = [point for entry in sets for point in entry["points"]
               if first is None or (entry["first_rev"] or 0) < first]
    owners = _owners(sets)
    located = _locations(found, body, _bookmarks(body, address, db))
    points, centres = [], {}
    for name, data in found:
        frame = coverage.Coverage.from_dict(body, dict(data, stamps=[], team=earlier), name)
        if frame is None:
            continue

        points += frame.keep_new([(float(lat), float(lon)) for lat, lon in data["stamps"]])
        location = located.get(name)
        if frame.centered and location is not None and location not in owners | centres:
            border = data.get("border_m")
            border = round(border) if border and 0 < border <= MAX_BORDER_M else None
            centres[location] = {"location": location, "center": list(data["center"]),
                                 "border_m": border}

    if centres and not points:
        # The server drops the centres of a set without points: one own point carries the claim.
        points = [(float(lat), float(lon)) for _, data in found for lat, lon in data["stamps"]][:1]

    if len(points) > MAX_POINTS:
        logger.warning(f"Upload: map of {body}: {len(points)} points, first {MAX_POINTS} sent")

    return {"system_address": address, "body": body,
            "body_id": next((data["body_id"] for _, data in found if data.get("body_id")), None),
            "points": [[round(lat, 6), round(lon, 6)] for lat, lon in points[:MAX_POINTS]],
            "centres": [centres[location] for location in sorted(centres)]}
