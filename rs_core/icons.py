"""Bookmark row icons from icons/*.png, tinted to one colour on a background.

Masters: 256 x 256 RGBA grey shade masks from rs_tests/make_icons.py (Blender).
A pixel's grey g gives colour * (0.35 + 0.65 * g / 217): 0.85 grey (217) = full colour.

No tkinter - rs_ui/scan.py converts what comes out of here.
"""

import os

from PIL import Image, ImageDraw

from rs_core import palette

FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons")
FULL_GREY = 217                 # 0.85 in the Blender render: the body shade
FLOOR = 0.35                    # share of the colour at grey 0 (cavity, the note's lines)

_masks = {}


def _mask(name):
    """Master `name` cropped to its alpha box, centred in a square; read once."""
    if name not in _masks:
        picture = Image.open(os.path.join(FOLDER, f"{name}.png")).convert("RGBA")
        box = picture.getchannel("A").getbbox()
        picture = picture.crop(box)
        side = max(picture.size)
        square = Image.new("RGBA", (side, side))
        square.paste(picture, ((side - picture.width) // 2, (side - picture.height) // 2))
        _masks[name] = square
    return _masks[name]


def image(name, colour, px, background=palette.BG):
    """Icon `name` in `colour` on `background`, px x px RGB."""
    mask = _mask(name).resize((px, px), Image.LANCZOS)
    rgb = palette.rgb(colour)
    lut = [min(1.0, FLOOR + (1 - FLOOR) * g / FULL_GREY) for g in range(256)]
    shade = mask.getchannel("R")
    tinted = Image.merge("RGB", [shade.point([int(c * f) for f in lut]) for c in rgb])
    out = Image.new("RGB", (px, px), palette.rgb(background))
    out.paste(tinted, (0, 0), mask.getchannel("A"))
    return out


def chip(name, colour, px, background, edge):
    """Icon `name` centred on `background` with a 1 px `edge` border, (px + 12) x (px + 8) RGB.
    The border is in the picture: EDMC's theme recolours the widget behind it."""
    out = Image.new("RGB", (px + 12, px + 8), palette.rgb(background))
    out.paste(image(name, colour, px, background), (6, 4))
    border = (0, 0, out.width - 1, out.height - 1)
    ImageDraw.Draw(out).rectangle(border, outline=palette.rgb(edge))

    return out
