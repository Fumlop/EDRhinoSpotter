"""The minimap: how much ground the Rhino's scanner has been driven over.

Every fix out of Status.json while you are in the SRV stamps a disc of
SCAN_RADIUS_M onto a mask anchored at the map's centre. The discs overlap into one
painted area, and the map shows that area around the SRV, north up.

Painted means driven within scanner range, not scanned. Nothing the game
writes says a scan happened, so the map cannot know, and it does not claim to.

SCAN_RADIUS_M is the community figure - Frontier has not published one. Change
it here and nothing else moves.

Flat earth, through measure.to_metres: REACH_M is 10 km on bodies a thousand
kilometres in radius, and at that distance the projection is off by less than
a disc edge is wide.

No tkinter - rs_ui/minimap.py puts the picture on the screen. See
rs_tests/test_coverage.py.
"""

import functools
import math
import zlib
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from rs_core import arrow, guide, measure, medal, palette, spotcard, spotmark, trail
from rs_core.logging import logger

# Status.json Flags bit for "in the SRV", as EDMC's edmc_data names it.
IN_SRV = 0x4000000

# What the scanner sees from where the SRV is, in metres.
SCAN_RADIUS_M = 2000.0

# Half the width of what the map shows around the SRV. 12 km across is 50 m a
# pixel on a 1080p map - the mask's own resolution - and a 1 km grid still has
# 20 px between its lines.
VIEW_M = 6000.0

# Half the width of the mask around the centre. Few drive further than 6-7
# km from the ship in any direction; 10 km leaves room past that.
REACH_M = 10000.0

# Mask resolution. 50 m a pixel is 400 x 400, 160 KB, and still sharp on a map
# drawn 480 px wide.
MASK_M_PER_PX = 50.0

# A disc every this many metres driven. Two discs 250 m apart leave a 4 m dent
# in the edge between them, which nobody sees at 50 m a pixel.
STAMP_M = 250.0

# Grid lines, pinned to the centre so they move with the ground.
GRID_M = 1000.0

# The circles to drive round the centre, counted out from it: the first at
# 3.75 km, each next 1.75 km further. Measured from the centre, not back from
# the border - the drive goes round the centre, and the border is only where
# to stop. Without a border there are two; with one, rings are added until one
# scans out to it.
FIRST_RING_M = 3750.0
RING_STEP_M = 1750.0
RINGS_WITHOUT_BORDER = 2


def ring_radii(border_m=None):
    """Radii of the circles to drive, inside out."""
    radii = [FIRST_RING_M + k * RING_STEP_M for k in range(RINGS_WITHOUT_BORDER)]
    if not border_m:
        return radii
    radii = radii[:1]
    while radii[-1] + SCAN_RADIUS_M < border_m:
        radii.append(radii[-1] + RING_STEP_M)
    return radii

# How big the map is drawn, as a share of the game window's height, and the
# limits either side - a laptop window should not get a stamp, a 4K screen
# should not get a poster.
MAP_SHARE = 0.22
MAP_MIN_PX = 180
MAP_MAX_PX = 480

# What the size hotkey steps through, and how big the player may ask for.
# MAP_MAX_PX is what a map picks for itself; this is the ceiling on top of it,
# and it is a speed limit rather than a room limit: _draw_layer is redone on
# the Tk thread every STAMP_M driven, measured here at 41 ms at 428 px, 90 ms
# at 640 and 160 ms at 855. 640 keeps the worst press in the same range as a
# 4K window already sits in without touching the hotkey at all.
MAP_ZOOMS = (1.0, 2.0, 4.0)
MAP_ZOOM_MAX_PX = 640

# The window grows with the zoom up to this; past it the window keeps its size
# and the map shows less ground instead - 4x is the 2x window with 6 km across
# in it rather than 12.
WINDOW_ZOOM = 2.0


def view_m(zoom=1.0):
    """Half the ground the map shows across, in metres, at this zoom."""
    return VIEW_M * min(zoom, WINDOW_ZOOM) / zoom

# The layer is drawn twice the size and reduced, for edges that are not
# staircases.
SS = 2

# px drawn round a patch of the layer and cut off again (_draw_layer's box).
LAYER_MARGIN = 4

MASK_PX = int(2 * REACH_M / MASK_M_PER_PX)


def srv_fix(status):
    """(body, lat, lon, planet radius, heading) while in the SRV, else None."""
    if not int(status.get("Flags") or 0) & IN_SRV:
        return None
    body = status.get("BodyName")
    lat, lon = status.get("Latitude"), status.get("Longitude")
    radius = status.get("PlanetRadius")
    if not body or lat is None or lon is None or not radius:
        return None
    return body, lat, lon, radius, status.get("Heading")


def map_side(window_height, zoom=1.0):
    """The map's side in pixels, for a game window this tall.

    `zoom` is the size hotkey's factor. It multiplies the side past MAP_MAX_PX
    - that cap is what a map picks by itself, not what the player may ask for -
    and stops at MAP_ZOOM_MAX_PX.
    """
    if not window_height:
        side = MAP_MIN_PX + (MAP_MAX_PX - MAP_MIN_PX) // 4
    else:
        side = max(MAP_MIN_PX, min(MAP_MAX_PX, int(round(window_height * MAP_SHARE))))
    return min(int(round(side * min(zoom, WINDOW_ZOOM))), MAP_ZOOM_MAX_PX)


class Coverage:
    """One map: everything painted around its centre.

    The centre is where the SRV first came out of the ship, until the player
    picks one with the hotkey - see recenter().
    """

    def __init__(self, body, lat, lon, radius, system_address=None):
        self.body = body
        # The game's IDs for the body, once known. Maps are kept by body name,
        # and a name is only unique inside its system.
        self.system_address = system_address
        self.body_id = None
        self.origin = (lat, lon)
        self.radius = radius
        # Built on first use - see the mask property.
        self._mask = None
        # Goes up only when a disc paints ground that was not painted before.
        # Driving around inside what is already painted leaves it alone, and
        # so leaves the drawn layer alone.
        self.version = 0
        # What goes to disk: every point that painted new ground, as (lat,
        # lon). A point that painted nothing new adds nothing to a repaint.
        self.stamps = []
        # Teammates' drive points (team server maps), (lat, lon): painted, never in `stamps` or
        # the file.
        self.team = []
        # Own ground only, while team points are painted: a drive point is kept when it paints
        # new ground here, not on `mask`.
        self._own = None
        # {"origin", "center", "border_m", "border_at"} of the own map while the shown centre and
        # border are a teammate's (teammaps.maps): saved in their place; own points outside
        # the shown border are kept, not painted. None: the shown frame is the own one.
        self.own_frame = None
        # True once the player has set the centre; then `origin` is it.
        self.centered = False
        # The location's border as the player drove it: metres from the centre,
        # or None. Only set once there is a centre to measure from.
        self.border_m = None
        # (lat, lon) of a Ctrl+Alt+B pressed before any centre; becomes
        # border_m on recenter(). Nothing is clipped while it waits.
        self.border_at = None
        # Where the SRV last came out of the ship, (lat, lon). The rings and
        # the footer use it until a centre is set. `dropped`: a real drop, not
        # the origin of a file saved without one; saved as "drop".
        self.drop = (lat, lon)
        self.dropped = True
        # The file this map is saved as - coverstore's 'map N' - once it is.
        self.name = None
        # The mining location last targeted on this map. A label, not a key.
        self.location = None
        self._last = None
        self._clip = None       # the border as a mask, while one is set
        self._layer = None      # (Coverage.layer's key, image)
        # Mask boxes (px) painted since the layer was drawn; None: redraw it whole.
        self._dirty = None
        # The body's ground key (rs_core.grounds), which picks the texture the
        # unpainted ground is drawn in. None: the plain background.
        self.ground = None

    def to_dict(self):
        """The map as coverstore writes it. New lists, so a writer on another
        thread never sees one change under it."""
        def points(fixes):
            return [[round(lat, 6), round(lon, 6)] for lat, lon in fixes]
        data = {"origin": points([self.origin])[0], "radius": self.radius,
                "location": self.location, "stamps": points(self.stamps)}
        if self.centered:
            data["center"] = points([self.origin])[0]
        if self.dropped:
            data["drop"] = points([self.drop])[0]
        if self.border_m is not None:
            data["border_m"] = round(self.border_m)
        if self.border_at is not None:
            data["border_at"] = points([self.border_at])[0]
        if self.system_address is not None:
            data["system_address"] = self.system_address
        if self.body_id is not None:
            data["body_id"] = self.body_id
        if self.own_frame is not None:
            for key, value in self.own_frame.items():
                data.pop(key, None)
                if value is not None:
                    data[key] = value
        return data

    @classmethod
    def from_dict(cls, body, data, name=None):
        """A map back from disk, repainted from its points. None when the data
        is not a map. The "drops" list of older files is ignored; "drop" is read."""
        try:
            lat, lon = data.get("center") or data["origin"]
            cover = cls(body, float(lat), float(lon), float(data["radius"]))
            cover.centered = bool(data.get("center"))
            border = data.get("border_m")
            cover.border_m = float(border) if cover.centered and border else None
            at = data.get("border_at")
            cover.border_at = (float(at[0]), float(at[1])) if at and not cover.centered else None
            cover.team = [(float(lat), float(lon)) for lat, lon in data.get("team") or ()]
            frame = data.get("own_frame")
            cover.own_frame = dict(frame) if isinstance(frame, dict) else None
            cover._repaint([(float(lat), float(lon)) for lat, lon in data["stamps"]])
            drop = data.get("drop")
            cover.dropped = bool(drop)
            if drop:
                cover.drop = (float(drop[0]), float(drop[1]))
        except (KeyError, TypeError, ValueError):
            return None
        # A map made of team points only (teammaps.maps) is saved under a new name once driven.
        cover.name = None if data.get("team_only") else name
        cover.location = data.get("location")
        cover.system_address = data.get("system_address")
        cover.body_id = data.get("body_id")
        return cover

    @property
    def mask(self):
        """The painted ground: 400 x 400 pixels at 50 m each.

        Made on first use rather than in __init__, because map_at() builds one
        Coverage per saved map only to ask whether a point lies inside it, and
        never touches the mask. At 156 KiB each that was 31 MB of allocation on
        a body with ten maps and twenty bookmarks - every time the window drew.
        """
        if self._mask is None:
            self._mask = Image.new("L", (MASK_PX, MASK_PX), 0)
        return self._mask

    @mask.setter
    def mask(self, image):
        self._mask = image

    def _repaint(self, points):
        """Paint these (lat, lon) points onto a clear mask, keeping each one
        in `stamps` - including those past the mask's edge, which paint
        nothing here but belong to the map on disk."""
        self.mask = Image.new("L", (MASK_PX, MASK_PX), 0)
        self._clip = None
        if self.border_m is not None:
            self._clip = Image.new("L", (MASK_PX, MASK_PX), 0)
            cx, cy = _mask_px(0.0, 0.0)
            r = self.border_m / MASK_M_PER_PX
            ImageDraw.Draw(self._clip).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
        self._own = Image.new("L", (MASK_PX, MASK_PX), 0) if self.team else None
        self.stamps = []
        for lat, lon in points:
            x, y = self.xy(lat, lon)
            # Outside an own border the point is gone, from the mask and the file: the player
            # said the location ends there. Outside a teammate's border it is kept, not shown.
            inside = self._inside(x, y)
            if not inside and self.own_frame is None:
                continue
            if abs(x) <= REACH_M + SCAN_RADIUS_M and abs(y) <= REACH_M + SCAN_RADIUS_M:
                self._paint_own(x, y, inside)
            self.stamps.append((lat, lon))
        for lat, lon in self.team:
            x, y = self.xy(lat, lon)
            if self._inside(x, y) and max(abs(x), abs(y)) <= REACH_M + SCAN_RADIUS_M:
                self._stamp(x, y)
        self.version += 1
        self._last = None
        self._dirty = None

    def recenter(self, lat, lon):
        """The player says this is the middle of the location: the mask is
        rebuilt around it from the saved points, and the rings follow. A
        teammate's frame shown so far gives way to the own border."""
        if self.own_frame is not None:
            at = self.own_frame.get("border_at")
            self.border_m = self.own_frame.get("border_m")
            self.border_at = (float(at[0]), float(at[1])) if at else None
            self.own_frame = None
        self.origin = (lat, lon)
        self.centered = True
        # A kept border point becomes the border, measured from this centre.
        if self.border_at is not None:
            self.border_m = math.hypot(*self.xy(*self.border_at))
            self.border_at = None
        # A border already set keeps its radius around the new centre, and
        # what falls outside it now is dropped.
        self._repaint(list(self.stamps))

    def set_border(self, lat, lon):
        """The player stands on the location's edge: its distance from the
        centre is the border. Without a centre the point is kept in border_at,
        nothing clipped, and False."""
        if not self.centered:
            self.border_at = (lat, lon)
            return False
        self.own_frame = None
        self.border_m = math.hypot(*self.xy(lat, lon))
        self._repaint(list(self.stamps))
        return True

    def keep_new(self, points):
        """The (lat, lon) `points` whose disc paints ground not painted yet, each painted in
        turn. A point past the mask's edge is kept: nothing there to compare with."""
        kept = []
        for lat, lon in points:
            x, y = self.xy(lat, lon)
            if max(abs(x), abs(y)) > REACH_M + SCAN_RADIUS_M or self._stamp(x, y):
                kept.append((lat, lon))

        return kept

    def _inside(self, x, y):
        return self.border_m is None or math.hypot(x, y) <= self.border_m

    def anchor(self):
        """(x, y) metres the rings are drawn around: the centre once set, the
        latest droppoint until then."""
        return (0.0, 0.0) if self.centered else self.xy(*self.drop)

    def xy(self, lat, lon):
        """Metres east and north of the map's centre."""
        # Longitude taken the short way round: a body straddling the 180th
        # meridian is one step across it, not most of the way round the planet.
        lon = self.origin[1] + (lon - self.origin[1] + 180.0) % 360.0 - 180.0
        return measure.to_metres([(lat, lon)], self.radius, origin=self.origin)[0]

    def reaches(self, lat, lon):
        x, y = self.xy(lat, lon)
        return abs(x) <= REACH_M and abs(y) <= REACH_M

    def launched(self, lat, lon):
        """The SRV has come out of the ship again, here. The first fix is
        painted rather than measured against where the last launch ended - the
        ship flew between them and painted nothing."""
        self.drop = (lat, lon)
        self.dropped = True
        self._last = None

    def add(self, lat, lon):
        """Paint here. False when here is outside the mask."""
        x, y = self.xy(lat, lon)
        if abs(x) > REACH_M or abs(y) > REACH_M:
            return False
        if self._last is not None and math.hypot(x - self._last[0], y - self._last[1]) < STAMP_M:
            return True
        self._last = (x, y)
        inside = self._inside(x, y)
        if not inside and self.own_frame is None:
            return True             # outside the own border: in reach, not painted
        if self._paint_own(x, y, inside):
            self.stamps.append((lat, lon))
        return True

    def _paint_own(self, x, y, inside):
        """An own point: shown when `inside` the shown border. True when it painted new own
        ground: on `_own` while team points are painted (unclipped under a teammate's frame),
        else on the mask."""
        shown = self._stamp(x, y) if inside else False
        if self._own is None:
            return shown

        return self._disc(self._own, x, y, self.own_frame is None) is not None

    def _stamp(self, x, y):
        """One disc at (x, y) metres on the mask. True when it painted new ground."""
        box = self._disc(self.mask, x, y, True)
        if box is None:
            return False

        self.version += 1
        if self._dirty is not None:
            self._dirty.append(box)
        return True

    def _disc(self, mask, x, y, clip):
        """One disc at (x, y) metres on `mask`, cut to the border when `clip`. Its box (px)
        when it painted new ground, else None."""
        px, py = _mask_px(x, y)
        r = SCAN_RADIUS_M / MASK_M_PER_PX
        # Clamped to the mask. A crop past the edge is padded with zeros, the
        # disc paints them, and every stamp by the edge would look like new
        # ground and rebuild the layer.
        box = (max(0, int(px - r) - 1), max(0, int(py - r) - 1),
               min(MASK_PX, int(px + r) + 2), min(MASK_PX, int(py + r) + 2))
        region = mask.crop(box)
        before = region.histogram()[255]
        ImageDraw.Draw(region).ellipse(
            [px - r - box[0], py - r - box[1], px + r - box[0], py + r - box[1]], fill=255)
        if clip and self._clip is not None:
            region = ImageChops.multiply(region, self._clip.crop(box))
        if region.histogram()[255] <= before:
            return None

        mask.paste(region, box[:2])
        return box

    def painted_km2(self):
        return sum(self.mask.histogram()[1:]) * (MASK_M_PER_PX / 1000.0) ** 2

    def layer(self, side, view=VIEW_M):
        """The whole mask drawn at the scale of a map this big showing `view`
        metres either side, kept until something new is painted."""
        ring_at = tuple(round(v) for v in self.anchor())
        key = (self.version, side, view, ring_at, self.border_m, self.ground)
        if self._layer is None or self._dirty is None or self._layer[0][1:] != key[1:]:
            self._layer = (key, _draw_layer(self.mask, side, ring_at, self.border_m, view=view,
                                            ground=self.ground, body=self.body))
        elif self._layer[0] != key:
            # Only discs painted since: redraw the layer around them, 4.5 x 4.5 km
            # a disc of 20 x 20 km. Same pixels as a full draw (rs_e2etest/layer.md).
            image = self._layer[1]
            k = image.width / MASK_PX
            more = 1 + (BLUR_REACH if self.ground else 0)
            x0 = min(b[0] for b in self._dirty) - more
            y0 = min(b[1] for b in self._dirty) - more
            x1 = max(b[2] for b in self._dirty) + more
            y1 = max(b[3] for b in self._dirty) + more
            box = (max(0, int(x0 * k)), max(0, int(y0 * k)),
                   min(image.width, int(x1 * k) + 1), min(image.height, int(y1 * k) + 1))
            image.paste(_draw_layer(self.mask, side, ring_at, self.border_m, view=view,
                                    ground=self.ground, box=box, body=self.body), box[:2])
            self._layer = (key, image)
        self._dirty = []
        return self._layer[1]


def follow(coverage, fix, was_in_srv, saved=None, system_address=None):
    """The Coverage this fix belongs to.

    The same one while the body is the same and the fix is inside its mask,
    so a ship hop of a few km carries on painting the same map. Anything else
    is a map saved on this body that reaches here - the last one saved - or a
    new map.

    `saved(body)` gives coverstore.maps' [(name, data), ...]. A body of the same
    name in another system - both addresses known and different - is another
    body.
    """
    body, lat, lon, radius, _ = fix
    same = _same(coverage, body, system_address)
    if not same or (not was_in_srv and not coverage.reaches(lat, lon)):
        loaded = _pick_saved(saved(body) if saved else [], body, lat, lon,
                                skip=coverage.name if same else None)
        if loaded is None:
            return Coverage(body, lat, lon, radius, system_address)
        coverage = loaded
        was_in_srv = False
    if not was_in_srv:
        coverage.launched(lat, lon)
    return coverage


def _same(coverage, body, system_address):
    """Whether `coverage` is of `body`: same name, and the same system when both
    addresses are known."""
    return (coverage is not None and coverage.body == body
            and (None in (coverage.system_address, system_address)
                 or coverage.system_address == system_address))


def over(coverage, body, lat, lon, saved=None, system_address=None):
    """The map in memory, else the saved map (`saved(body)`, as follow), that
    reaches here; None when none does. Paints, launches and creates nothing."""
    if _same(coverage, body, system_address) and coverage.reaches(lat, lon):
        return coverage
    return _pick_saved(saved(body) if saved else [], body, lat, lon)


def _pick_saved(found, body, lat, lon, skip=None):
    """The saved map that reaches here and was saved last, repainted; nearest
    origin breaks a tie. Last saved, not nearest: while EDMC runs, a launch
    that two maps reach carries on the one in memory, which is the one used
    last, and a restart has to pick the same one or the ground splits across
    two files. Reach is measured from each map's origin first, so only the one
    chosen pays for a repaint. One that will not load gives way to the next."""
    reaching = []
    for name, data in found:
        if name == skip:
            continue
        try:
            probe = Coverage(body, float(data["origin"][0]), float(data["origin"][1]),
                             float(data["radius"]))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if probe.reaches(lat, lon):
            saved_at = data.get("saved")
            order = (-(saved_at if isinstance(saved_at, (int, float)) else 0),
                     math.hypot(*probe.xy(lat, lon)))
            reaching.append((order, name, data))
    for _, name, data in sorted(reaching, key=lambda item: item[0]):
        cover = Coverage.from_dict(body, data, name)
        if cover is not None:
            return cover
    return None


def map_at(found, body, lat, lon):
    """The name of the saved map a point belongs to, or None: of the maps that
    reach it, the one whose centre is nearest. No repaint - reach is
    measured from each map's origin. `found` is coverstore.maps' list."""
    best = None
    for name, data in found:
        try:
            probe = Coverage(body, float(data["origin"][0]), float(data["origin"][1]),
                             float(data["radius"]))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if probe.reaches(lat, lon):
            distance = math.hypot(*probe.xy(lat, lon))
            if best is None or distance < best[0]:
                best = (distance, name)
    return best[1] if best else None


def mapped_locations(found, body, records=()):
    """({location: [map name, ...]}, [map name, ...]) for one body.

    A location is mapped when a map saved it as the location targeted while
    driving, or when one of its bookmarks lies on a map - most maps never had
    a location targeted, so the stored number alone misses them. The second
    list is the maps neither way ties to a location. `found` is
    coverstore.maps' list, `records` the body's bookmarks.
    """
    by_location = {}
    for name, data in found:
        location = data.get("location")
        if isinstance(location, int) and not isinstance(location, bool):
            by_location.setdefault(location, set()).add(name)
    for record in records or ():
        location = record.get("location_index")
        lat, lon = record.get("latitude"), record.get("longitude")
        if location in (None, spotmark.NO_LOCATION) or lat is None or lon is None:
            continue
        try:
            name = map_at(found, body, float(lat), float(lon))
        except (TypeError, ValueError):
            continue
        if name:
            by_location.setdefault(int(location), set()).add(name)
    tied = set().union(*by_location.values()) if by_location else set()

    def number(name):
        tail = name.rsplit(" ", 1)[-1]
        return (0, int(tail), name) if tail.isdigit() else (1, 0, name)

    mapped = {location: sorted(names, key=number) for location, names in by_location.items()}
    unknown = sorted((name for name, _ in found if name not in tied), key=number)
    return mapped, unknown


# The map side that makes the saved picture come out at the mask's own size:
# the whole mask, 400 x 400 at 50 m a pixel.
PICTURE_SIDE = int(round(MASK_PX * VIEW_M / REACH_M))


def picture(mask, marks=(), title=(), legend=(), border_m=None, golden=(), ground=None,
            body=None):
    """The whole map as a PIL image, north up, bookmarks on it.

    Takes a copy of the mask and the bookmarks (metres) rather than the
    Coverage, so it can run off the Tk thread while the SRV keeps painting.

    `title` is lines of text above the map, the first one larger; `legend` is
    (code, text) or (code, text, depleted) rows below it, one per bookmark. Both optional - without them
    the picture is the bare map. `golden` is golden_best() output, circled in
    gold. `ground` is the body's ground key and `body` its name, which pick
    the texture drawn under the painted area as on the live map; ground None
    is the plain background.
    """
    # No rings: the ground and the bookmarks are what the picture is kept for.
    image = _draw_layer(mask, PICTURE_SIDE, border_m=border_m, drive=False, ground=ground,
                        body=body)
    scale = image.width / (2 * REACH_M)
    _golden(image, golden, scale, PICTURE_SIDE)
    _bookmarks(image, [(image.width / 2 + mx * scale, image.height / 2 - my * scale, *rest)
                       for mx, my, *rest in marks], PICTURE_SIDE)
    if not title and not legend:
        return image

    pad, line = 12, 18
    big = spotcard._font("consolab.ttf", 17)
    small = spotcard._font("consola.ttf", 13)
    code_font = spotcard._font("consolab.ttf", 13)
    top = pad + (len(title) * line + 6 if title else 0)
    bottom = (pad + len(legend) * line + pad) if legend else pad
    # Wider than the map when a long system name needs it; the map centred.
    widths = [big.getlength(t) if i == 0 else small.getlength(t) for i, t in enumerate(title)]
    widths += [36 + small.getlength(text) for _, text, *_ in legend]
    width = max([image.width] + [int(w) + 2 * pad for w in widths])
    sheet = Image.new("RGB", (width, top + image.height + bottom), palette.rgb(palette.BG))
    sheet.paste(image, ((width - image.width) // 2, top))
    draw = ImageDraw.Draw(sheet)
    for i, text in enumerate(title):
        draw.text((pad, pad + i * line), text, font=big if i == 0 else small,
                  fill=palette.rgb(palette.FG if i == 0 else palette.MUTED))
    y = top + image.height + pad
    for code, text, *depleted in legend:
        draw.text((pad, y), code or "-", font=code_font,
                  fill=MARK_DEPLETED if depleted and depleted[0] else MARK)
        draw.text((pad + 36, y), text, font=small, fill=palette.rgb(palette.FG))
        y += line
    return sheet


# A group of bookmarks the Rhino can work from one stop: at least GOLDEN_RIGS
# rig positions, none depleted, all within GOLDEN_RADIUS_M of one point. The
# Rhino carries six rigs; 2/2/1/1, 2/2/2, 2/3/1, 3/3, 1x6 and 2/1/1/1 all count.
GOLDEN_RADIUS_M = 1250.0          # default; 1.5 km drove the ship out of sight
# The radius in use: Settings, 500-2500 m in 250 m steps (minimap.apply_golden).
# Also RhinoData's cluster order.
golden_m = GOLDEN_RADIUS_M
GOLDEN_RIGS = 5
# Used instead when no cluster on the map reaches GOLDEN_RIGS.
GOLDEN_RIGS_LOW = 4
GOLD = palette.rgb(palette.GOLD)


# One rig position in a placement round: 12 pieces, one every 25 s, 11 t in
# all (measured 9-11 t a rig, 67 t off six). The rigs at a spot run together
# and the collection circuit at 75 m spacing takes about as long as the next
# piece needs, so a spot costs RIG_S whatever its rig count.
RIG_TONS = 11.0
RIG_S = 12 * 25.0
# Driving between the spots of a group, on bumpy ground.
DRIVE_MS = 25_000 / 3600
# How many groups the picture carries: the best by Cr/h.
GOLDEN_SHOWN = 3


def _golden_points(spots):
    """[(x, y, rigs, Cr/t), ...] of the spots that hold a rig - the list
    golden_groups() indexes. `spots` are (x, y, rigs) or (x, y, rigs, Cr/t)."""
    return [(float(x), float(y), int(rest[0]), float(rest[1]) if len(rest) > 1 else 0.0)
            for x, y, *rest in spots if rest and rest[0]]


def clusters(points, radius=None):
    """[[i, ...], ...] indexing `points` (x, y, rigs) in metres: the point with the
    most rigs, then every point left within `radius` (default golden_m) of it by
    rigs; repeated on what is left. Ties keep input order. O(n^2)."""
    radius = radius or golden_m
    left = sorted(range(len(points)), key=lambda i: -(points[i][2] or 0))
    found = []
    while left:
        seed = left.pop(0)
        sx, sy = points[seed][:2]
        near = [i for i in left if math.hypot(points[i][0] - sx, points[i][1] - sy) <= radius]
        found.append([seed] + near)
        left = [i for i in left if i not in near]
    return found


def golden_groups(spots):
    """[(cx, cy, radius, members), ...] - metres - for the golden groups among
    `spots`, (x, y, rigs) or (x, y, rigs, Cr/t) in metres with depleted ones
    already left out. `members` index _golden_points(spots).

    A cluster (clusters()) whose rigs add up to GOLDEN_RIGS, or GOLDEN_RIGS_LOW
    when none does. The circle sits on the seed - the spot with the most rigs,
    where the ship parks - and reaches the furthest member, at most
    golden_m.
    """
    points = _golden_points(spots)
    found = [(sum(points[i][2] for i in members), members)
             for members in clusters([p[:3] for p in points])]
    least = GOLDEN_RIGS if any(rigs >= GOLDEN_RIGS for rigs, _ in found) else GOLDEN_RIGS_LOW
    groups = []
    for rigs, members in found:
        if rigs >= least:
            sx, sy = points[members[0]][:2]
            reach = max(math.hypot(points[i][0] - sx, points[i][1] - sy) for i in members)
            groups.append((sx, sy, reach, sorted(members)))
    return groups


def _tour_m(members, points):
    """Metres round a group's spots, nearest neighbour from the one closest to
    the centroid, not returning to it."""
    left = [points[i][:2] for i in members]
    if len(left) < 2:
        return 0.0
    mx = sum(x for x, _ in left) / len(left)
    my = sum(y for _, y in left) / len(left)
    at = min(left, key=lambda p: math.hypot(p[0] - mx, p[1] - my))
    left.remove(at)
    total = 0.0
    while left:
        nxt = min(left, key=lambda p: math.hypot(p[0] - at[0], p[1] - at[1]))
        total += math.hypot(nxt[0] - at[0], nxt[1] - at[1])
        at = nxt
        left.remove(at)
    return total


def golden_best(groups, spots, most=GOLDEN_SHOWN):
    """The `most` groups worth the stop, best Cr/h first:
    [(cx, cy, radius, members, credits), ...]. `spots` is what golden_groups()
    was given, so the members index the same list.

    A trip takes RIG_TONS a rig at that spot's Cr/t; it costs RIG_S a spot
    plus the tour round them at DRIVE_MS. Groups priced at 0 Cr/t keep their
    order from golden_groups().
    """
    points = _golden_points(spots)
    ranked = []
    for group in groups:
        members = group[3]
        credits = sum(points[i][2] * RIG_TONS * points[i][3] for i in members)
        hours = (len(members) * RIG_S + _tour_m(members, points) / DRIVE_MS) / 3600.0
        ranked.append((credits / hours if hours else 0.0, credits, group))
    ranked.sort(key=lambda row: -row[0])
    return [(*group, credits) for _, credits, group in ranked[:most]]


def _golden(image, groups, scale, side):
    """A gold circle round each golden group, under the dots. No label."""
    draw = ImageDraw.Draw(image)
    pad = _mark_radius(side) + 5
    for mx, my, radius, *_ in groups:
        cx, cy = image.width / 2 + mx * scale, image.height / 2 - my * scale
        r = radius * scale + pad
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=GOLD, width=2)


def bearing(x, y, to_x, to_y):
    """Degrees clockwise from north, from (x, y) to (to_x, to_y), in metres."""
    return math.degrees(math.atan2(to_x - x, to_y - y)) % 360.0


def _mask_px(x, y):
    return (x + REACH_M) / MASK_M_PER_PX, (REACH_M - y) / MASK_M_PER_PX


def _mix(a, b, share):
    return tuple(int(round(p + (q - p) * share)) for p, q in zip(palette.rgb(a), palette.rgb(b)))


FILL = _mix(palette.BG, palette.ACCENT, 0.22)
EDGE = _mix(palette.BG, palette.ACCENT, 0.85)
RING = _mix(palette.BG, palette.GOOD, 0.4)
BORDER = palette.rgb(palette.FG_SOFT)      # not WARN: that is the mask edge
# The 1 km grid: dim yellow, reads on the driven area where RULE did not; under
# the mask edge (WARN) and the gold circles.
GRID = _mix(palette.BG, palette.WARN, 0.315)
# Bookmarks: a pale dot, a hollow grey ring once depleted. Told apart by
# shape, not red against green.
MARK = palette.rgb(palette.FG_SOFT)
MARK_DEPLETED = palette.rgb(palette.SPENT)

# With a ground texture (_over_ground): the driven area in DRIVEN, light at its edge and deep in the
# middle, the craters faintly in it; the ground outside is the texture as it is.
DRIVEN = "#14bfa6"
DRIVEN_RIM, DRIVEN_DEEP = _mix("#000000", DRIVEN, 0.5), _mix("#000000", DRIVEN, 0.25)
DRIVEN_EDGE = _mix(DRIVEN, "#ffffff", 0.2)
CRATERS = 0.20              # share of the ground in the driven area
DEEP_SIGMA = 14             # mask px, 50 m each: how far in the rim's light goes
SHADOW_SIGMA = 3            # mask px: the driven area's shadow on the ground outside
BLUR_REACH = 46             # mask px a stamp changes outside its disc, by DEEP_SIGMA
DARKEST = 4                 # of 255: arrow.KEY (1, 1, 1) is see-through on the overlays
GRID_SHARE = 0.10           # of FG in a grid line on a texture
DASH_M, DASH_GAP_M = 80.0, 250.0        # the circles to drive, on a texture
DASH = _mix(palette.BG, palette.GOOD, 0.75)

# The centre the player set. Blue is the accent and nothing else on the map
# wears it, so the eye finds the centre first. It is a mark and not a hub: the
# lines run between the bookmarks, never out to it.
CENTRE = palette.rgb(palette.ACCENT)
# Bookmark to bookmark. Solid to the nearest of the same material, dotted to
# the next material down: the line you would drive to keep mining what you are
# mining, and the line you would drive to settle for less.
LINE_SPOT = _mix(palette.BG, palette.FG_SOFT, 0.5)
LINE_LOWER = _mix(palette.BG, palette.FG_SOFT, 0.35)

# Where a number may sit: how far along its line, and which side of it. Never
# past an end - a number beyond a dot is next to whatever line runs there, and
# reads as that one's. Beside the line rather than on it, so the dots at the
# ends do not push it away from the line it belongs to.
LABEL_ALONG = (0.5, 0.62, 0.38)
# How far square to the line, in multiples of the text height. The second step
# clears the SRV marker, which sits in the middle of the map and so on top of
# any line you happen to be driving along.
LABEL_SIDES = (1, -1)
LABEL_GAPS = (0.9, 2.0)


def _mark_radius(side):
    """A bookmark dot's radius: 1.8% of the map side, and still a dot at 180 px."""
    return max(3.0, side * 0.018)


def _mark_font(side):
    """A bookmark code's face: 5% of the map side, never under 9 px."""
    return spotcard._font("consolab.ttf", max(9, int(round(side * 0.05))))


def _code_at(cx, cy, side):
    """Where a bookmark's code is written: right of its dot, 3 px clear so the
    code's 2 px BG stroke stays off the dot. _distances keeps its numbers out
    of this box, so the two have to agree on it."""
    return cx + _mark_radius(side) + 3, cy


def _on_map(image, cx, cy, r):
    """Whether a dot of radius r at (cx, cy) is on the map at all."""
    return -r <= cx <= image.width + r and -r <= cy <= image.height + r


def _bookmarks(image, points, side):
    """A dot per bookmark at these pixel positions, its material's code beside it.

    `points` are (x, y), then code, depleted, Cr/t, rigs as far as known - grounds.Sheet.codes
    gives the code. A dot in MARK, from 4 rigs on with a thin ring in its medal's colour; depleted:
    an empty ring, the code as grey as it.
    """
    r = _mark_radius(side)
    draw = ImageDraw.Draw(image)
    font = _mark_font(side)
    for cx, cy, *rest in points:
        if _on_map(image, cx, cy, r):
            spent = len(rest) > 1 and bool(rest[1])
            dot = _dot(r, spent, medal.colour(rest[3]) if len(rest) > 3 else None)
            image.paste(dot, (int(cx) - dot.width // 2, int(cy) - dot.height // 2), dot)
            if rest and rest[0]:
                # Outlined in the background colour: readable over the painted
                # area, the grid and the rings alike.
                draw.text(_code_at(cx, cy, side), rest[0], fill=MARK_DEPLETED if spent else MARK,
                          font=font,
                          anchor="lm", stroke_width=2, stroke_fill=palette.rgb(palette.BG))


@functools.lru_cache(maxsize=64)
def _dot(r, spent, ring):
    """A bookmark's dot, RGBA: r px with `ring` (a colour or None) round it, on a BG rim. Drawn at
    four times the size."""
    side = 2 * math.ceil(r + 2.5) + 1
    picture = Image.new("RGBA", (side * 4, side * 4))
    draw = ImageDraw.Draw(picture)

    def circle(radius, **look):
        radius *= 4
        draw.ellipse([side * 2 - radius, side * 2 - radius, side * 2 + radius, side * 2 + radius],
                     **look)

    if spent:
        circle(r + 1, outline=palette.BG, width=16)
        circle(r, outline=palette.SPENT, width=8)
    elif ring:
        circle(r + 2.5, fill=palette.BG)
        circle(r + 1.5, outline=ring, width=6)
        circle(r * 0.75, fill=MARK)
    else:
        circle(r * 0.85 + 1, fill=palette.BG)
        circle(r * 0.85, fill=MARK)

    return picture.reduce(4)


def _dotted(draw, a, b, fill, width):
    """A dotted line from a to b. ImageDraw has no dash pattern, so the line is
    walked and the dots are put down one at a time."""
    (ax, ay), (bx, by) = a, b
    length = math.hypot(bx - ax, by - ay)
    if not length:
        return
    on, off = max(2.0, width * 2.0), max(3.0, width * 3.0)
    step = (bx - ax) / length, (by - ay) / length
    at = 0.0
    while at < length:
        end = min(at + on, length)
        draw.line([(ax + step[0] * at, ay + step[1] * at),
                   (ax + step[0] * end, ay + step[1] * end)], fill=fill, width=width)
        at = end + off


# Ship ring dashes, degrees: 24 dashes of 8 on, 7 off.
SHIP_DASH_DEG = (8, 7)


def _ship_ring(image, side, r):
    """Dashed circle of radius r px around the map's middle, in FG, 2 px."""
    c = side / 2
    draw = ImageDraw.Draw(image)
    on, off = SHIP_DASH_DEG
    for start in range(0, 360, on + off):
        draw.arc([c - r, c - r, c + r, c + r], start, start + on,
                 fill=palette.rgb(palette.FG), width=2)


# Scanner ring dots, degrees: 72 dots of 2 on, 3 off.
SCAN_DOT_DEG = (2, 3)


def _scan_ring(image, side, r):
    """Dotted circle of radius r px around the map's middle, in MUTED, 1 px."""
    c = side / 2
    draw = ImageDraw.Draw(image)
    on, off = SCAN_DOT_DEG
    for start in range(0, 360, on + off):
        draw.arc([c - r, c - r, c + r, c + r], start, start + on,
                 fill=palette.rgb(palette.MUTED), width=1)


def _centre_radius(side):
    """The dot on the centre. _distances keeps its numbers off it: the dot is
    drawn last and would otherwise sit on top of one."""
    return max(3.0, side * 0.016)


def _centre_mark(image, cx, cy, side):
    """The centre the player set with the hotkey: a blue dot, smaller than a
    bookmark so the two are never taken for each other. Outlined in the
    background colour like the bookmarks, so it reads over painted ground, the
    grid and the rings alike."""
    r = _centre_radius(side)
    ImageDraw.Draw(image).ellipse([cx - r, cy - r, cx + r, cy + r], fill=CENTRE,
                                  outline=palette.rgb(palette.BG))


def _distances(image, points, side, centre, per_px, marker=None):
    """How far apart the bookmarks are: two lines out of every spot, each with
    its length on it.

    `points` are the spots in pixels, `centre` the map's centre in pixels or
    None while the player has not set one. `per_px` is metres a pixel.

    Only spots on the map are joined up. A bookmark on the far side of the
    body is in `points` - nothing filters them by distance - and a line to one
    would be a ray off the edge towards something the player cannot see, at the
    cost of drawing it: fourteen bookmarks on one body, thirteen of them off
    the map, measured 3.1 ms a frame against 0.2 ms for the one that is on it.

    Each spot is joined twice: a solid line to the nearest spot holding the
    same material, and a dotted one to the nearest spot holding the next
    material down the sheet's price ranking. Two spots of one material that
    pick each other share their solid line; a dotted line only ever runs
    downhill, so it can never be drawn twice.

    `centre` is not joined to anything - it is only kept clear, since the dot
    marking it is drawn after these lines and would sit on top of a number.

    A number is left off when it would not fit on the map or would land on
    something already drawn - another number, a dot with its code, the SRV, the
    centre, or the scale bar the window writes over the bottom left corner.
    """
    draw = ImageDraw.Draw(image)
    size = max(8, int(round(side * 0.042)))
    font = spotcard._font("consola.ttf", size)
    width = max(1, int(round(side / 300)))
    r = _mark_radius(side)
    spots, code_of, value_of = [], {}, {}
    for point in points:
        if not _on_map(image, point[0], point[1], r):
            continue
        spot = (float(point[0]), float(point[1]))
        spots.append(spot)
        code_of[spot] = point[2] if len(point) > 2 else None
        value_of[spot] = point[4] if len(point) > 4 else 0

    # What goes on over these lines, so the numbers keep out of its way rather
    # than being painted over: the SRV in the middle, the centre ring, the dots
    # with their codes, and the scale bar the window draws into the corner.
    half = (marker or _marker_size(side)) / 2.0
    written = [(side / 2 - half, side / 2 - half, side / 2 + half, side / 2 + half),
               (0, side - side / 12.0, side / 3.0, side)]
    if centre is not None:
        dot = _centre_radius(side)
        written.append((centre[0] - dot, centre[1] - dot, centre[0] + dot, centre[1] + dot))
    mark_font = _mark_font(side)
    for point in points:
        cx, cy = float(point[0]), float(point[1])
        if not _on_map(image, cx, cy, r):
            continue
        written.append((cx - r, cy - r, cx + r, cy + r))
        code = point[2] if len(point) > 2 else None
        if code:
            written.append(draw.textbbox(_code_at(cx, cy, side), code,
                                         font=mark_font, anchor="lm"))

    def label(a, b, colour):
        """The line's length, written beside it, at the first free place.

        Beside and not on: a dot sits at each end with its code, and a number
        placed on a short line is pushed off it by them. Offset square to the
        line and it stays next to the middle of its own line, which is the
        whole point of the number - one put past an end lands beside some other
        line and is read as that line's length.
        """
        (ax, ay), (bx, by) = a, b
        length = math.hypot(bx - ax, by - ay)
        if length < r:
            return                    # two bookmarks from one standing position
        text = guide.metres(length * per_px)
        # Square to the line, far enough out to clear it and its own stroke.
        nx, ny = -(by - ay) / length, (bx - ax) / length
        places = ((a, s * g) for g in LABEL_GAPS for a in LABEL_ALONG for s in LABEL_SIDES)
        for along, sway in places:
            tx = ax + (bx - ax) * along + nx * size * sway
            ty = ay + (by - ay) * along + ny * size * sway
            left, top, right, bottom = draw.textbbox((tx, ty), text, font=font, anchor="mm")
            # The stroke widens the text by two pixels a side, and a gap of one
            # more keeps two numbers from touching.
            box = (left - 3, top - 3, right + 3, bottom + 3)
            if box[0] < 0 or box[1] < 0 or box[2] > side or box[3] > side:
                continue
            if any(box[0] < other[2] and other[0] < box[2]
                   and box[1] < other[3] and other[1] < box[3] for other in written):
                continue
            written.append(box)
            draw.text((tx, ty), text, fill=colour, font=font, anchor="mm",
                      stroke_width=2, stroke_fill=palette.rgb(palette.BG))
            return

    def away(spot):
        return lambda other: math.hypot(other[0] - spot[0], other[1] - spot[1])

    same, lower = set(), []
    for spot in spots:
        kin = [o for o in spots if o != spot and code_of[o] == code_of[spot]]
        if kin:
            same.add(tuple(sorted((spot, min(kin, key=away(spot))))))
        # The next material down, not any material down: the best of what is
        # worth less, and the nearest of those when several share it.
        under = [o for o in spots if value_of[o] < value_of[spot]]
        if under:
            step = max(value_of[o] for o in under)
            lower.append((spot, min((o for o in under if value_of[o] == step), key=away(spot))))
    same = sorted(same)

    # Every line first, then every number: a line drawn after a number would
    # run through it.
    for a, b in same:
        draw.line([a, b], fill=LINE_SPOT, width=width)
    for a, b in lower:
        _dotted(draw, a, b, LINE_LOWER, width)
    # The same material first: it is the number worth the room when a solid and
    # a dotted line want the same piece of map.
    for a, b in same:
        label(a, b, palette.rgb(palette.FG_SOFT))
    for a, b in lower:
        label(a, b, LINE_LOWER)


# The ground the SRV drives on, under the painted area: TEXTURE_VARIANTS pictures
# a ground family, texture/<family>.jpg and <family>-2..6.jpg, made by
# lab/blender_textures/seeds.py from EDIntel's hifi.py.
TEXTURE_DIR = Path(__file__).resolve().parent.parent / "texture"
TEXTURE_OF = {
    'metal-rich': 'metallic',
    'high-metal-content': 'rocky-metal',
    'rocky-ice': 'rocky-ice',
    'icy': 'icy',
}
# JPEG, not PNG: the same five textures are 15.1 MB as PNG and 2.3 MB at
# quality 90 without chroma subsampling, within 3 of 255 a pixel once the
# 1920 px file is drawn at the 330 px the map uses, and they decode in 19 ms
# against 80. 30 files (5 families x TEXTURE_VARIANTS): 15.1 MB.
TEXTURE_EXT = ".jpg"
TEXTURE_VARIANTS = 6
_textures = {}           # (name, pixels) -> RGB image, or None when it would not load


def clear_old_textures():
    """Delete the PNG set 5.5.0 and older shipped, once the JPEG is in place.

    The in-plugin update replaces the whole texture folder; this is for an
    install unzipped over the last one by hand. Only texture/<family>.png and
    a texture/lit/ holding nothing but those five PNGs are touched, and only
    where the .jpg is there. Nothing here raises.
    """
    names = set(TEXTURE_OF.values()) | {'rocky'}
    try:
        for name in sorted(names):
            old = TEXTURE_DIR / f"{name}.png"
            if old.is_file() and (TEXTURE_DIR / f"{name}{TEXTURE_EXT}").is_file():
                old.unlink()
                logger.info(f"minimap: removed the old {old.name}")
        lit = TEXTURE_DIR / "lit"
        if lit.is_dir() and all(p.stem in names and p.suffix == ".png" for p in lit.iterdir()):
            for picture in lit.iterdir():
                picture.unlink()
            lit.rmdir()
            logger.info("minimap: removed the old texture/lit folder")
    except OSError as err:
        logger.warning(f"minimap: could not remove the old textures: {err}")


def texture_name(ground, body=None):
    """The texture file for a ground key, without the extension, or None.

    `body` picks one of TEXTURE_VARIANTS by CRC-32 of the body name: the same
    body gets the same file in every process (hash() is salted per process).
    None gives variant 1, <family>.jpg.
    """
    if not ground:
        return None
    name = 'rocky' if ground.startswith('rock 80%+') else TEXTURE_OF.get(ground)
    variant = zlib.crc32(body.encode('utf-8')) % TEXTURE_VARIANTS + 1 if name and body else 1
    return name if variant == 1 else f"{name}-{variant}"


def _texture(ground, size, body=None):
    """The ground's texture at size x size, or None: loaded and scaled once,
    then kept - the layer is redrawn every STAMP_M driven. A missing variant
    file falls back to variant 1, <family>.jpg."""
    name = texture_name(ground, body)
    if name is None:
        return None
    key = (name, size)
    if key not in _textures:
        try:
            with Image.open(TEXTURE_DIR / f"{name}{TEXTURE_EXT}") as picture:
                _textures[key] = picture.convert("RGB").resize((size, size), Image.BICUBIC)
        except OSError as err:
            if name != texture_name(ground):
                logger.warning(f"minimap: no {name} texture, variant 1 instead: {err}")
                _textures[key] = _texture(ground, size)
            else:
                logger.warning(f"minimap: no {name} texture, plain ground instead: {err}")
                _textures[key] = None
    return _textures[key]


_areas = {}              # (name, pixels) -> (as it is, in DRIVEN) RGB images


def area_pictures(ground, size, body=None):
    """(the ground, the same in shades of DRIVEN) at size x size, or None; kept."""
    texture = _texture(ground, size, body)
    if texture is None:
        return None
    key = (texture_name(ground, body), size)
    if key not in _areas:
        outside = texture.point([max(DARKEST, value) for value in range(256)] * 3)
        relief = ImageOps.colorize(ImageOps.autocontrast(texture.convert("L"), 1),
                                   _mix("#000000", DRIVEN, 0.06), _mix("#000000", DRIVEN, 0.62))
        _areas[key] = (outside, relief)

    return _areas[key]


SHADOW = [value * 2 // 3 for value in range(256)]                       # of a blurred mask
DEEP = [max(0, min(255, (value - 120) * 2)) for value in range(256)]    # of a more blurred one


def driven(relief, deep):
    """A driven area without its outline: DRIVEN_RIM, DRIVEN_DEEP where `deep`, `relief` (the second
    of area_pictures) faintly in it."""
    area = Image.new("RGB", relief.size, DRIVEN_RIM)
    area.paste(DRIVEN_DEEP, mask=deep)

    return Image.blend(area, relief, CRATERS)


def _over_ground(mask, pictures, big, part):
    """The ground, on it the driven area in DRIVEN and its shadow.

    `part`: (x, y, width, height) px of the `big` px wide layer. Blurred and scaled on the whole
    mask: a patch gets the same pixels as a full draw. The three masks are scaled as one RGB image,
    a third of the time.
    """
    x, y, width, height = part
    box = (x, y, x + width, y + height)
    shadow = mask.filter(ImageFilter.GaussianBlur(SHADOW_SIGMA)).point(SHADOW)
    deep = mask.filter(ImageFilter.GaussianBlur(DEEP_SIGMA)).point(DEEP)
    masks = Image.merge("RGB", (mask, shadow, deep)).resize((big, big), Image.BILINEAR)
    painted, shadow, deep = masks.crop(box).split()

    ground, relief = (picture.crop(box) for picture in pictures)
    ground.paste(palette.rgb(palette.BG), mask=shadow)
    ground.paste(driven(relief, deep), mask=painted)
    # The mask scaled up is neither 0 nor 255 along its edge, one mask px wide: the line.
    ground.paste(DRIVEN_EDGE, mask=painted.point([0, *[255] * 254, 0]))

    return ground


def _thin_grid(image, size, x0, y0):
    """The 1 km grid, GRID_SHARE of FG, on a reduced layer (size px wide) cut out at x0, y0."""
    lines = Image.new("L", image.size, 0)
    draw = ImageDraw.Draw(lines)
    steps = int(REACH_M // GRID_M)
    for k in range(-steps, steps + 1):
        at = math.floor(size / 2 + k * GRID_M * size / (2 * REACH_M))
        draw.line([(at - x0, 0), (at - x0, image.height)], fill=round(255 * GRID_SHARE))
        draw.line([(0, at - y0), (image.width, at - y0)], fill=round(255 * GRID_SHARE))
    image.paste(palette.rgb(palette.FG), mask=lines)


def _dashes(draw, centre, radius_m, scale, offset):
    """A dashed circle to drive. Whole px of the whole layer first, then `offset` off: a patch
    lands on the same pixels."""
    count = max(1, round(2 * math.pi * radius_m / (DASH_M + DASH_GAP_M)))
    half = math.pi / count * DASH_M / (DASH_M + DASH_GAP_M)
    for k in range(count):
        turn = 2 * math.pi * k / count
        ends = [(math.floor(centre[0] + math.cos(a) * radius_m * scale) - offset[0],
                 math.floor(centre[1] + math.sin(a) * radius_m * scale) - offset[1])
                for a in (turn - half, turn + half)]
        draw.line(ends, fill=DASH, width=SS)


def _draw_layer(mask, side, ring_at=None, border_m=None, drive=True, view=VIEW_M, ground=None,
                box=None, body=None):
    """Painted area, grid, the edge of the mask, the rings around `ring_at`
    (metres, or None for no rings) and the location's border around the centre
    (metres, or None), over all of REACH_M, at `side` pixels to 2 * view.

    `box`: (x0, y0, x1, y1) px of the finished layer; only that part is drawn
    and returned, pixel for pixel as in the whole layer.
    """
    size = int(round(side * REACH_M / view))
    big = size * SS
    scale = big / (2 * REACH_M)                   # pixels a metre
    # Drawn with LAYER_MARGIN px round the box, cut off at the end: FIND_EDGES
    # and wide lines differ in the outer 1-2 px of whatever is drawn.
    x0, y0, x1, y1 = box or (0, 0, size, size)
    inner = (x0, y0, x1, y1)
    if box:
        x0, y0 = max(0, x0 - LAYER_MARGIN), max(0, y0 - LAYER_MARGIN)
        x1, y1 = min(size, x1 + LAYER_MARGIN), min(size, y1 + LAYER_MARGIN)
    ox, oy, w, h = x0 * SS, y0 * SS, (x1 - x0) * SS, (y1 - y0) * SS

    def at(mx, my):
        return big / 2 + mx * scale - ox, big / 2 - my * scale - oy

    def circle(mx, my, r):
        # Pillow truncates ellipse coords toward 0: floored in whole-layer px
        # first, so a patch (negative coords) lands on the same pixels.
        cx, cy = big / 2 + mx * scale, big / 2 - my * scale
        return [math.floor(cx - r) - ox, math.floor(cy - r) - oy,
                math.floor(cx + r) - ox, math.floor(cy + r) - oy]

    pictures = area_pictures(ground, big, body)
    if pictures:
        image = _over_ground(mask, pictures, big, (ox, oy, w, h))
    else:
        # Resized whole, then cropped: a resize of a sub-box rounds 1 in 255 off the
        # whole-image result at scales like 600/400, flipping edge pixels.
        painted = mask.resize((big, big), Image.BILINEAR)
        if box:
            painted = painted.crop((ox, oy, ox + w, oy + h))
        image = Image.new("RGB", (w, h), palette.rgb(palette.BG))
        image.paste(FILL, mask=painted)
        edge = painted.point(lambda v: 255 if v > 127 else 0).filter(ImageFilter.FIND_EDGES)
        image.paste(EDGE, mask=edge)

    draw = ImageDraw.Draw(image)
    steps = int(REACH_M // GRID_M)
    for k in () if pictures else range(-steps, steps + 1):      # over pictures: _thin_grid
        gx, gy = at(k * GRID_M, k * GRID_M)
        draw.line([(gx, -oy), (gx, big - oy)], fill=GRID, width=SS)
        draw.line([(-ox, gy), (big - ox, gy)], fill=GRID, width=SS)

    # Where the mask ends - past it nothing is painted.
    draw.rectangle([-ox, -oy, big - 1 - ox, big - 1 - oy], outline=palette.rgb(palette.WARN),
                   width=SS)

    # The circles to drive, ring_radii. A pixel wide after the reduce, and dim.
    # With a border they sit round the centre and run out to the border;
    # without one, two round the centre or the latest droppoint.
    if border_m and drive:
        ring_at, radii = (0.0, 0.0), ring_radii(border_m)
    else:
        radii = ring_radii()
    if ring_at is not None:
        centre = big / 2 + ring_at[0] * scale, big / 2 - ring_at[1] * scale
        for radius_m in radii:
            if pictures:
                _dashes(draw, centre, radius_m, scale, (ox, oy))
            else:
                draw.ellipse(circle(*ring_at, radius_m * scale), outline=RING, width=SS)

    # The border the player drove to, bold: it is a claim about the location,
    # which the rings are not.
    if border_m:
        draw.ellipse(circle(0.0, 0.0, border_m * scale), outline=BORDER, width=3 * SS)

    # A box average is all two-times supersampling needs, and a tenth of what
    # LANCZOS costs.
    image = image.reduce(SS)
    if pictures:
        _thin_grid(image, size, x0, y0)
    if box:
        image = image.crop((inner[0] - x0, inner[1] - y0, inner[2] - x0, inner[3] - y0))
    return image


_markers = {}            # (frame or None, pixels) -> RGBA


def _marker_size(side):
    """The SRV marker's side in pixels, on a map this wide."""
    return max(12, int(round(side * 0.09)))


def _trail_width(base, side):
    """Trail line px: 2 on a 1080p game's map (238 px), a quarter more once it is zoomed."""
    return max(2.0, base / 119) * (1.25 if side > base else 1.0)


def _marker(heading, size):
    """The SRV: a chevron turned to the heading, or a dot without one.
    Drawn at four times the size, once per arrow.STEP degrees, and kept."""
    key = (None if heading is None else arrow.bucket(heading), size)
    sprite = _markers.get(key)
    if sprite is None:
        big = size * 4
        sprite = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        draw = ImageDraw.Draw(sprite)
        fg = palette.rgb(palette.SRV) + (255,)
        bg = palette.rgb(palette.BG) + (255,)
        if heading is None:
            draw.ellipse([big * 0.3, big * 0.3, big * 0.7, big * 0.7], fill=fg, outline=bg, width=4)
        else:
            a = math.radians(key[0] * arrow.STEP)
            chevron = [(0, -1.0), (0.7, 0.8), (0, 0.4), (-0.7, 0.8)]
            points = [(big / 2 + (px * math.cos(a) - py * math.sin(a)) * big * 0.45,
                       big / 2 + (px * math.sin(a) + py * math.cos(a)) * big * 0.45)
                      for px, py in chevron]
            draw.polygon(points, fill=fg, outline=bg, width=4)
            nose, _right, tail, left = points
            draw.polygon([nose, tail, left], fill=_mix(palette.SRV, palette.FG, 0.45) + (255,))
            draw.line([*points, nose], fill=bg, width=4, joint="curve")
        sprite = sprite.reduce(4)
        _markers[key] = sprite
    return sprite


def render(coverage, x, y, heading, side, marks=(), distances=False, view=VIEW_M, base=None,
           ship=False, scan=False, way=()):
    """The map, side x side, the SRV at (x, y) in the middle, north up.

    A crop of the kept layer with the bookmarks and the marker on top - the
    painting itself is only redone when coverage.version moves. `marks` are
    bookmarks in metres from the map's centre.

    `distances` draws the lines between them. Off at the smallest size the map
    comes in: 12 km of ground in 180 px has no room for a number, and the lines
    themselves cover the painted area they are drawn over.

    `base` is the side at 1x: the SRV marker is sized from it, so zooming grows
    the ground and not the marker.

    `ship` draws a dashed SCAN_RADIUS_M ring around (x, y): where an SRV dropped here scans (#27).
    `scan` draws a dotted 1 px SCAN_RADIUS_M ring around (x, y): the Rhino's scanner reach (#42).
    `way` is the driving trail, trail.Trail.on, under the lines and bookmarks.
    """
    # The painted ground is never drawn finer than the full view needs: zoomed
    # in, a smaller crop of it is scaled up. Drawn at the zoomed scale, the
    # layer took 205-369 ms at 4x, redone every STAMP_M driven on the Tk thread.
    # Dots, lines and numbers go on afterwards at the full size and stay sharp.
    lside = max(1, int(round(side * view / VIEW_M)))
    layer = coverage.layer(lside, view)
    lscale = lside / (2 * view)
    left = int(round(layer.width / 2 + x * lscale - lside / 2))
    top = int(round(layer.height / 2 - y * lscale - lside / 2))
    image = Image.new("RGB", (lside, lside), palette.rgb(palette.BG))
    image.paste(layer, (-left, -top))
    if lside != side:
        image = image.resize((side, side), Image.BILINEAR)
    scale = side / (2 * view)
    spots = [(side / 2 + (mx - x) * scale, side / 2 - (my - y) * scale, *rest)
             for mx, my, *rest in marks]
    # The centre is the map's origin, so it is where (0, 0) metres lands.
    centre = (side / 2 - x * scale, side / 2 + y * scale) if coverage.centered else None
    size = _marker_size(base or side)
    if way:
        trail.draw(image, [(side / 2 + (wx - x) * scale, side / 2 - (wy - y) * scale, *rest)
                           for wx, wy, *rest in way], _trail_width(base or side, side))
    if distances:
        _distances(image, spots, side, centre, 1.0 / scale, size)
    _bookmarks(image, spots, side)
    if centre is not None:
        _centre_mark(image, centre[0], centre[1], side)
    if ship:
        _ship_ring(image, side, SCAN_RADIUS_M * scale)
    if scan:
        _scan_ring(image, side, SCAN_RADIUS_M * scale)
    marker = _marker(heading, size)
    image.paste(marker, ((side - size) // 2, (side - size) // 2), marker)
    return image
