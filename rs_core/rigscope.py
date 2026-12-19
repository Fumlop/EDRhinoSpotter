"""The rig radar's picture: a round scope over the ground, teal where a rig has taken it.

VIEW_M across, north up, the SRV in the middle. Within the rig spacing of a placed rig the ground
is drawn as the map draws the driven area (coverage.driven), everywhere else it is the ground
outside: drive out of the teal for the next one. The line round it is ALERT inside, GOOD outside. A
body without a known ground gets the plain map's colours. No tkinter.
"""

import math

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from rs_core import coverage, palette, spotcard

VIEW_M = 250.0              # ground shown across, m
TEXTURE_PX = 1920           # the texture's own size
PX_PER_M = 1.15             # texture px: 1.7 km of ground in all, the first rig in its middle
DEEP_SIGMA = 12             # px at 220 px: how far in the light of the rim goes
SS = 2                      # drawn this much larger, then reduced
BEZEL = 12                  # px from the window's edge to the ground, at 220 px

_bezels = {}                # (side, clear) -> RGBA
_shadows = {}               # side -> L mask


def picture(rigs, heading, spacing_m, side, ground=None, body=None, outside=palette.BG):
    """side x side RGB. `rigs`: (m east, m north) of each from the SRV, the first one placed first.
    `outside`: the colour round the scope, exactly: the overlay's see-through key."""
    big = side * SS
    scale, mid, unit = big / VIEW_M, big / 2, big / 220
    spots = [(mid + x * scale, mid - y * scale) for x, y in rigs]
    nearest = min(range(len(rigs)), key=lambda index: math.hypot(*rigs[index]))
    metres = math.hypot(*rigs[nearest])
    clear = metres >= spacing_m
    colour = palette.GOOD if clear else palette.ALERT

    scene, relief = _ground(rigs[0], big, ground, body)
    taken = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(taken)
    reach = spacing_m * scale
    for x, y in spots:
        draw.ellipse([x - reach, y - reach, x + reach, y + reach], fill=255)
    shadow = taken.filter(ImageFilter.GaussianBlur(5 * unit)).point(coverage.SHADOW)
    scene.paste(palette.rgb(palette.BG), mask=shadow)
    if relief is None:
        area = coverage.FILL
    else:
        deep = taken.filter(ImageFilter.GaussianBlur(DEEP_SIGMA * unit)).point(coverage.DEEP)
        area = coverage.driven(relief, deep)
    scene.paste(area, mask=taken)

    draw = ImageDraw.Draw(scene)
    for spot in spots:
        _dashes(draw, spot, reach - scale, unit, coverage._mix(palette.BG, colour, 0.85))
    draw.line([spots[nearest], (mid, mid)], fill=colour, width=round(2 * unit))
    for spot in spots:
        _rig(draw, *spot, 8 * unit)
    marker = coverage._marker(heading, round(26 * unit))
    scene.paste(marker, (round(mid - marker.width / 2), round(mid - marker.height / 2)), marker)
    if metres > 25:
        _say(draw, f"{metres:.0f} m", spots[nearest], mid, unit)

    return _framed(scene, side, clear, outside)


def _ground(first, big, ground, body):
    """(the ground by day, its relief in teal or None) round the SRV. The ground lies still under
    the rigs: `first` is the texture's middle."""
    pictures = coverage.area_pictures(ground, TEXTURE_PX, body)
    if pictures is None:
        return Image.new("RGB", (big, big), palette.rgb(palette.BG)), None

    half = VIEW_M / 2 * PX_PER_M
    x, y = (min(TEXTURE_PX - half, max(half, TEXTURE_PX / 2 + off * PX_PER_M))
            for off in (-first[0], first[1]))
    box = (x - half, y - half, x + half, y + half)

    return tuple(whole.resize((big, big), Image.BICUBIC, box=box) for whole in pictures)


def _dashes(draw, centre, radius, unit, colour):
    count = 44
    for k in range(count):
        ends = [(centre[0] + math.cos(a) * radius, centre[1] + math.sin(a) * radius)
                for a in (2 * math.pi * k / count, 2 * math.pi * (k + 0.5) / count)]
        draw.line(ends, fill=colour, width=round(unit))


def _rig(draw, x, y, r):
    """A rig from above: four legs, a roof, its lamp."""
    for colour, width in ((palette.BG, r * 0.75), (palette.SILVER, r * 0.32)):
        for side in (1, -1):
            draw.line([x - r, y - side * r, x + r, y + side * r], fill=colour, width=round(width))
    roof = r * 0.58
    draw.rectangle([x - roof, y - roof, x + roof, y + roof], fill="#8d9bab", outline=palette.BG)
    draw.rectangle([x - roof + 1, y - roof + 1, x + roof - 1, y - roof * 0.3], fill="#eef4fb")
    lamp = r * 0.26
    draw.ellipse([x - lamp, y - lamp, x + lamp, y + lamp], fill=palette.WARN, outline=palette.BG)


def _say(draw, text, spot, mid, unit):
    """`text` beside the middle of the line from `spot` to the SRV, on the side with room."""
    left = spot[0] > mid
    draw.text(((spot[0] + mid) / 2 + (-9 if left else 9) * unit, (spot[1] + mid) / 2), text,
              anchor="rm" if left else "lm", font=spotcard._font("consolab.ttf", round(13 * unit)),
              fill=palette.FG, stroke_width=round(2 * unit), stroke_fill=palette.BG)


def _framed(ground, side, clear, outside):
    """The glass and the bezel over the ground; `outside` from the bezel on, no pixel in between."""
    big = ground.width
    if side not in _shadows:
        fall = ImageOps.invert(Image.radial_gradient("L")).resize((big, big), Image.BILINEAR)
        _shadows[side] = fall.point([round(150 * max(0.0, 1 - value / 150))
                                     for value in range(256)])
    ground.paste(palette.rgb(palette.BG), mask=_shadows[side])
    if (side, clear) not in _bezels:
        _bezels[side, clear] = _bezel(big, clear)
    bezel = _bezels[side, clear]
    ground.paste(bezel, mask=bezel)
    ground = ground.reduce(SS)

    shape = Image.new("1", (side, side), 0)
    ImageDraw.Draw(shape).ellipse([1, 1, side - 2, side - 2], fill=1)
    made = Image.new("RGB", (side, side), palette.rgb(outside))
    made.paste(ground, mask=shape)

    return made


def _bezel(big, clear):
    """The ring: metal lit from above, a line in the state's colour, a mark every 10 degrees."""
    unit, mid, edge = big / 220, big / 2, BEZEL * big / 220
    metal = ImageOps.colorize(Image.linear_gradient("L"), "#6a8199", "#0c1218", mid="#22303d")
    made = metal.resize((big, big)).convert("RGBA")
    hole = Image.new("L", (big, big), 255)
    ImageDraw.Draw(hole).ellipse([edge, edge, big - edge, big - edge], fill=0)
    made.putalpha(hole)

    draw = ImageDraw.Draw(made)
    draw.ellipse([edge - unit, edge - unit, big - edge + unit, big - edge + unit],
                 outline=palette.GOOD if clear else palette.ALERT, width=round(1.6 * unit))
    for k in range(36):
        quarter = k % 9 == 0
        inner, outer = mid - edge + 3 * unit, mid - edge + (9 if quarter else 6.5) * unit
        turn = math.radians(k * 10)
        draw.line([(mid + math.cos(turn) * r, mid + math.sin(turn) * r) for r in (inner, outer)],
                  fill=palette.FG if quarter else palette.FG_SOFT,
                  width=round((2 if quarter else 1) * unit))

    return made
