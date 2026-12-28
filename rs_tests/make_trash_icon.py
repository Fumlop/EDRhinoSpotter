"""Draw icons/trash.png, the bookmark row's Delete icon, with PIL (no Blender).

    py -3.13 rs_tests/make_trash_icon.py

Same format as make_icons.py's masters: 256 x 256 RGBA, grey 217 (0.85) = full colour,
grey 31 (0.12) for the detail strokes; rs_core/icons.py tints and crops it.
Bin 136 px wide at the top, 112 px at the foot, 160 px high; lid 168 x 20 px, handle 56 x 20 px;
3 slots 12 px wide.
"""

import os

from PIL import Image, ImageDraw

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PLUGIN, "icons", "trash.png")
SIZE = 256
SCALE = 4                       # drawn at 1024 px, shrunk with LANCZOS for clean edges
BODY = (217, 217, 217, 255)
DARK = (31, 31, 31, 255)
TOP_W, FOOT_W, HIGH = 136, 112, 160
LID_W, LID_H, HANDLE_W, HANDLE_H = 168, 20, 56, 20
SLOT_W, SLOT_INSET = 12, 24


def main():
    side = SIZE * SCALE
    picture = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    s = SCALE
    middle = SIZE // 2
    handle_top = (SIZE - HANDLE_H - LID_H - 8 - HIGH) // 2
    lid_top = handle_top + HANDLE_H
    bin_top = lid_top + LID_H + 8
    bin_foot = bin_top + HIGH
    draw.rectangle(((middle - HANDLE_W // 2) * s, handle_top * s,
                    (middle + HANDLE_W // 2) * s, lid_top * s), fill=BODY)
    draw.rectangle(((middle - LID_W // 2) * s, lid_top * s,
                    (middle + LID_W // 2) * s, (lid_top + LID_H) * s), fill=BODY)
    corners = [(middle - TOP_W // 2, bin_top), (middle + TOP_W // 2, bin_top),
               (middle + FOOT_W // 2, bin_foot), (middle - FOOT_W // 2, bin_foot)]
    draw.polygon([(x * s, y * s) for x, y in corners], fill=BODY)
    for offset in (-32, 0, 32):                                                     # slots
        x = middle + offset
        draw.rectangle(((x - SLOT_W // 2) * s, (bin_top + SLOT_INSET) * s,
                        (x + SLOT_W // 2) * s, (bin_foot - SLOT_INSET) * s), fill=DARK)
    picture.resize((SIZE, SIZE), Image.LANCZOS).save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
