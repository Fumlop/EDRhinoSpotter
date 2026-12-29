"""The rig radar's picture: a round scope over the game, teal where a rig has taken the ground.

VIEW_M across, north up, the SRV in the middle. Within the rig spacing of a placed rig every second
pixel is TAKEN, the others and everything else show the game: drive out of the teal for the next
one. The line round it is ALERT inside, GOOD outside. No tkinter.
"""

import math

from PIL import Image, ImageChops, ImageDraw, ImageOps

from rs_core import coverage, palette, spotcard

VIEW_M = 250.0              # ground shown across, m
SPACING_M = 80.0           # rig-to-rig minimum: 77 m measured, 80 m set by user 2026-09-29
TAKEN = coverage._mix("#000000", coverage.DRIVEN, 0.8)
SS = 2                      # drawn this much larger, then reduced
BEZEL = 12                  # px from the window's edge to the scope, at 220 px

_bezels = {}                # (side, clear) -> RGBA
_meshes = {}                # side -> L mask, every second pixel


def picture(rigs, heading, spacing_m, side, outside=palette.BG):
    """side x side RGB. `rigs`: (m east, m north) of each from the SRV, the first one placed first.
    `outside`: the colour where nothing is drawn, exactly: the overlay's see-through key."""
    big = side * SS
    scale, mid, unit = big / VIEW_M, big / 2, big / 220
    spots = [(mid + x * scale, mid - y * scale) for x, y in rigs]
    nearest = min(range(len(rigs)), key=lambda index: math.hypot(*rigs[index]))
    metres = math.hypot(*rigs[nearest])
    clear = metres >= spacing_m
    colour = palette.GOOD if clear else palette.ALERT
    reach = spacing_m * scale

    drawn = Image.new("RGBA", (big, big))
    draw = ImageDraw.Draw(drawn)
    for spot in spots:
        _dashes(draw, spot, reach - scale, unit, colour)
    line = [spots[nearest], (mid, mid)]
    draw.line(line, fill=palette.BG, width=round(4 * unit))
    draw.line(line, fill=colour, width=round(2 * unit))
    for spot in spots:
        _rig(draw, *spot, 8 * unit)
    marker = coverage._marker(heading, round(26 * unit))
    at = (round(mid - marker.width / 2), round(mid - marker.height / 2))
    drawn.alpha_composite(marker.convert("RGBA"), at)
    if metres > 25:
        _say(draw, f"{metres:.0f} m", spots[nearest], mid, unit)

    return _framed(drawn, _taken(spots, reach, big), side, clear, outside)


def _taken(spots, reach, big):
    """Mask of the ground within `reach` of a rig."""
    taken = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(taken)
    for x, y in spots:
        draw.ellipse([x - reach, y - reach, x + reach, y + reach], fill=255)

    return taken


def _dashes(draw, centre, radius, unit, colour):
    count = 44
    for k in range(count):
        ends = [(centre[0] + math.cos(a) * radius, centre[1] + math.sin(a) * radius)
                for a in (2 * math.pi * k / count, 2 * math.pi * (k + 0.5) / count)]
        draw.line(ends, fill=palette.BG, width=round(3.5 * unit))
        draw.line(ends, fill=colour, width=round(1.7 * unit))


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


def _framed(drawn, taken, side, clear, outside):
    """The mesh over the taken ground, then the drawn things and the bezel; `outside` elsewhere."""
    big = drawn.width
    if side not in _meshes:
        _meshes[side] = Image.new("L", (side, side))
        _meshes[side].putdata([255 * ((x + y) % 2) for y in range(side) for x in range(side)])
    if (side, clear) not in _bezels:
        _bezels[side, clear] = _bezel(big, clear)
    edge = BEZEL * big / 220
    glass = Image.new("L", (big, big), 0)
    ImageDraw.Draw(glass).ellipse([edge, edge, big - edge, big - edge], fill=255)
    taken = ImageChops.multiply(taken, glass)
    drawn.putalpha(ImageChops.multiply(drawn.getchannel("A"), glass))
    drawn.alpha_composite(_bezels[side, clear])
    drawn = drawn.reduce(SS)

    made = Image.new("RGB", (side, side), palette.rgb(outside))
    whole = taken.reduce(SS).point(lambda value: 255 if value > 127 else 0)
    made.paste(TAKEN, mask=ImageChops.multiply(whole, _meshes[side]))
    made.paste(drawn, mask=drawn)

    return made


def _bezel(big, clear):
    """The ring: metal lit from above, a line in the state's colour, a mark every 10 degrees."""
    unit, mid, edge = big / 220, big / 2, BEZEL * big / 220
    metal = ImageOps.colorize(Image.linear_gradient("L"), "#6a8199", "#0c1218", mid="#22303d")
    made = metal.resize((big, big)).convert("RGBA")
    ring = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(ring)
    draw.ellipse([unit, unit, big - unit, big - unit], fill=255)
    draw.ellipse([edge, edge, big - edge, big - edge], fill=0)
    made.putalpha(ring)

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
