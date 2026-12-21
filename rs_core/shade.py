"""Shaded faces of the buttons and the rig beam, as PIL pictures: lit from above, dark below.

The border is in the picture: Windows draws a tk.Button's own ring in one colour only, and EDMC's
theme recolours the widget behind it. No tkinter - rs_ui/widgets.py converts what comes out of here.
"""

from PIL import Image, ImageDraw

from rs_core import palette

TOP, BOTTOM = "#33485e", "#141d27"              # a button, upper and lower edge
MAIN = ("#35708c", "#173a4f")                   # the one button of a form that saves
PICKED = "#14222f"                              # upper edge of a pressed one: light from inside
TINT = 0.27                                     # share of its colour at a pressed one's lower edge
FILL_DARK = 0.2                                 # share of black at a filled one's lower edge
HOVER = 1.25                                    # brightness under the pointer
SS = 3                                          # the beam is drawn this much larger, then resized

BEAM_STEP = 25                                  # px from bar to bar
BEAM_GAP = 4                                    # px between two bars
BEAM_LOW, BEAM_HIGH = 16, 28                    # px, height of the first and the last bar
BEAM_PAD = 2                                    # px round the bars


def _mix(a, b, share):
    return tuple(round(x + (y - x) * share) for x, y in zip(a, b))


def _fall(width, height, top, bottom):
    """`top` to `bottom`, downwards."""
    column = Image.new("RGB", (1, height))
    for y in range(height):
        column.putpixel((0, y), _mix(top, bottom, y / max(1, height - 1)))
    return column.resize((width, height))


def face(width, height, border=palette.EDGE, look="plain", hover=False, icon=None,
         at=None, fill=None):
    """A button's face: a fall of light, `border`, a bright line under its upper edge.

    `look`: "plain", "main", "off" without light, "picked", lit from inside in the colour of
    its border, or "filled", the whole face in `fill`, default the border's colour (a picked chip).
    `icon`: an RGBA picture, centred, or its left edge at px `at`.
    """
    top, bottom = (palette.rgb(colour) for colour in (MAIN if look == "main" else (TOP, BOTTOM)))
    if look == "picked":
        top, bottom = palette.rgb(PICKED), _mix(palette.rgb(PICKED), palette.rgb(border), TINT)
    if look == "filled":
        top = palette.rgb(fill or border)
        bottom = _mix(top, (0, 0, 0), FILL_DARK)
    if look == "off":
        top = bottom = palette.rgb(palette.PANEL)
    if hover:
        top, bottom = (tuple(min(255, round(c * HOVER)) for c in colour)
                       for colour in (top, bottom))
    picture = _fall(width, height, top, bottom)
    draw = ImageDraw.Draw(picture)
    bright, dark = (_mix(top, (255, 255, 255), 0.22), _mix(bottom, (0, 0, 0), 0.45))
    if look == "picked":
        bright, dark = dark, bright
    if look != "off":
        draw.line((1, 1, width - 2, 1), fill=bright)
        draw.line((1, height - 2, width - 2, height - 2), fill=dark)
    draw.rectangle((0, 0, width - 1, height - 1), outline=palette.rgb(border))
    if icon:
        x = (width - icon.width) // 2 if at is None else at
        picture.paste(icon, (x, (height - icon.height) // 2), icon)

    return picture


def beam_size(count):
    return 2 * BEAM_PAD + count * BEAM_STEP - BEAM_GAP, 2 * BEAM_PAD + BEAM_HIGH


def beam(value, count, colour, scale=1.0, hover=None, focus=False):
    """`count` bars growing to the right like a beam, the first `value` lit in `colour`, numbered.
    RGBA, nothing round the bars: they stand on either theme.

    `hover`: the bar under the pointer; up to it the bars are outlined in `colour`.
    `focus`: FG outlines.
    """
    width, height = beam_size(count)
    unit = SS * scale
    picture = Image.new("RGBA", (round(width * unit), round(height * unit)))
    draw = ImageDraw.Draw(picture)
    tint, middle = palette.rgb(colour), height / 2

    def slope(x):
        """Half the beam's height at x px from its first bar."""
        return (BEAM_LOW + (BEAM_HIGH - BEAM_LOW) * x / (count * BEAM_STEP - BEAM_GAP)) / 2

    for index in range(count):
        left = index * BEAM_STEP
        right = left + BEAM_STEP - BEAM_GAP
        lit = index < value
        top, bottom = ((_mix(tint, (255, 255, 255), 0.35), _mix(tint, (0, 0, 0), 0.45)) if lit
                       else (palette.rgb(TOP), palette.rgb(BOTTOM)))
        shape = [((BEAM_PAD + x) * unit, (middle + side * slope(x)) * unit)
                 for x, side in ((left, -1), (right, -1), (right, 1), (left, 1))]
        mask = Image.new("L", picture.size)
        ImageDraw.Draw(mask).polygon(shape, fill=255)
        box = mask.getbbox()
        picture.paste(_fall(box[2] - box[0], box[3] - box[1], top, bottom), box[:2], mask.crop(box))
        shown = lit or (hover is not None and index < hover)
        rim = palette.rgb(palette.FG) if focus else tint if shown else palette.rgb(palette.EDGE)
        draw.line(shape + shape[:1], fill=rim, width=round(unit))
        shine = [(shape[0][0] + unit, shape[0][1] + 1.5 * unit),
                 (shape[1][0] - unit, shape[1][1] + 1.5 * unit)]
        draw.line(shine, fill=_mix(top, (255, 255, 255), 0.5 if lit else 0.2), width=round(unit))

    picture = picture.resize((round(width * scale), round(height * scale)), Image.LANCZOS)
    draw = ImageDraw.Draw(picture)
    for index in range(count):
        centre = (BEAM_PAD + index * BEAM_STEP + (BEAM_STEP - BEAM_GAP) / 2) * scale
        lit = index < value
        draw.text((centre, middle * scale), str(index + 1), anchor="mm",
                  font=_font(round(13 * scale)),
                  fill=palette.rgb(palette.BG if lit else palette.FG_SOFT))

    return picture


def _font(px):
    from rs_core import spotcard        # imports palette too, not this module
    return spotcard._font("consolab.ttf", px)
