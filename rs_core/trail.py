"""The driving trail on the minimap: the last LENGTH_M driven in the Rhino.

Orange since the last bookmark, white before it, fading out towards its old end. In memory only:
neither the saved map nor the shared picture has it.

Points are kept as (lat, lon): Set center and the next map move a map's origin, not the ground.

No tkinter - rs_ui/minimap.py feeds it. See rs_e2etest/trail.md.
"""

import math

from PIL import Image, ImageDraw

from rs_core import measure, palette

# How far back it goes, in metres driven.
LENGTH_M = 5000.0

# A point every this many metres: 2 px on a 1080p map at its closest zoom.
STEP_M = 50.0

# Two readings further apart than this were not driven: a new launch elsewhere.
GAP_M = 250.0

# Share of the trail at full strength, from the Rhino back.
SOLID = 0.2

NEW, OLD = palette.rgb(palette.SRV), palette.rgb(palette.FG)

# The dark edge that keeps the line off the teal and the ground: colour, share, px wider.
HALO, HALO_SHARE, HALO_PX = (8, 12, 16), 0.55, 2.2

# Drawn this much larger and reduced.
SS = 3


class Trail:
    """The way driven, oldest first."""

    def __init__(self):
        self._body = None
        self._points = []           # (lat, lon, metres driven up to here)
        self._leg = None            # metres driven at the last bookmark

    def add(self, body, lat, lon, radius):
        """One reading in the Rhino."""
        if body != self._body:
            self.clear()
            self._body = body

        driven = 0.0
        if self._points:
            *last, driven = self._points[-1]
            apart = math.hypot(*_metres(last, lat, lon, radius))
            if apart < STEP_M:
                return

            if apart > GAP_M:
                self.clear()
                self._body, driven = body, 0.0
            else:
                driven += apart

        self._points.append((lat, lon, driven))
        while driven - self._points[0][2] > LENGTH_M:
            del self._points[0]

    def bookmark(self):
        """A bookmark was made here: what is driven up to now turns white."""
        if self._points:
            self._leg = self._points[-1][2]

    def clear(self):
        self._body = self._leg = None
        self._points = []

    def on(self, cover, x, y):
        """[(x, y, metres back, before the last bookmark), ...] on this map, the Rhino at (x, y)
        metres last. Empty without a way to draw."""
        if not self._points:
            return []

        rows = [(*cover.xy(lat, lon), driven) for lat, lon, driven in self._points]
        ahead = math.hypot(x - rows[-1][0], y - rows[-1][1])
        here = rows[-1][2] + ahead
        leg = -1.0 if self._leg is None else self._leg
        rows = [(px, py, here - driven, driven <= leg) for px, py, driven in rows]

        return rows + [(x, y, 0.0, False)] if ahead else rows


def _metres(origin, lat, lon, radius):
    """(east, north) metres from `origin`, the short way round the 180th meridian."""
    lon = origin[1] + (lon - origin[1] + 180.0) % 360.0 - 180.0

    return measure.to_metres([(lat, lon)], radius, origin=origin)[0]


def _strength(back):
    """1 next to the Rhino, 0 at LENGTH_M."""
    return max(0.0, min(1.0, (1 - back / LENGTH_M) / (1 - SOLID)))


def draw(image, rows, width):
    """Draw Trail.on's rows, as (x, y) px of `image`, as a line `width` px wide."""
    if len(rows) < 2:
        return

    box = _box(image, rows, width + HALO_PX)
    if box is None:
        return

    left, top, right, bottom = box
    size = (right - left, bottom - top)
    points = [((x - left) * SS, (y - top) * SS) for x, y, *_ in rows]
    halo = Image.new("RGBA", (size[0] * SS, size[1] * SS), (*HALO, 0))
    line = Image.new("RGBA", halo.size, (*NEW, 0))
    for layer, wide, share in ((halo, width + HALO_PX, HALO_SHARE), (line, width, 1.0)):
        _stroke(ImageDraw.Draw(layer), points, rows, wide * SS, share, layer is halo)
        small = layer.resize(size, Image.BOX)
        image.paste(small, (left, top), small)


def _box(image, rows, margin):
    """The part of the image the rows touch, px; None when they are off it."""
    xs, ys = [row[0] for row in rows], [row[1] for row in rows]
    left, top = max(0, int(min(xs) - margin)), max(0, int(min(ys) - margin))
    right = min(image.width, int(max(xs) + margin) + 1)
    bottom = min(image.height, int(max(ys) + margin) + 1)

    return (left, top, right, bottom) if right > left and bottom > top else None


def _stroke(pen, points, rows, wide, share, dark):
    """The line piece by piece, oldest first: where it crosses itself the newer one covers."""
    r = wide / 2 - 0.5
    for a, b, start, end in zip(points, points[1:], rows, rows[1:]):
        colour = HALO if dark else OLD if start[3] and end[3] else NEW
        fill = (*colour, round(255 * share * _strength(end[2])))
        pen.line([a, b], fill=fill, width=round(wide))
        pen.ellipse([b[0] - r, b[1] - r, b[0] + r, b[1] + r], fill=fill)
