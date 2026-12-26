"""Draw icons/pencil.png, the bookmark row's Edit icon, with PIL (no Blender).

    py -3.13 rs_tests/make_pencil_icon.py

Same format as make_icons.py's masters: 256 x 256 RGBA, grey 217 (0.85) = full colour,
grey 31 (0.12) for the detail strokes; rs_core/icons.py tints and crops it.
Pencil at 45 degrees, tip bottom left: body 56 px wide, 176 px long, 36 px tip, 40 px cap.
"""

import os

from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons", "pencil.png")
SIZE = 256
SCALE = 4                       # drawn at 1024 px, shrunk with LANCZOS for clean edges
BODY = (217, 217, 217, 255)
DARK = (31, 31, 31, 255)
WIDE, LONG, TIP, CAP = 56, 176, 36, 40


def main():
    side = SIZE * SCALE
    picture = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    s = SCALE
    # Drawn upright (tip down), centred, then rotated 45 degrees.
    left, right = (SIZE - WIDE) // 2 * s, (SIZE + WIDE) // 2 * s
    top = (SIZE - LONG - TIP) // 2 * s
    body_end = top + LONG * s
    point = body_end + TIP * s
    middle = SIZE // 2 * s
    draw.rectangle((left, top, right, body_end), fill=BODY)
    draw.polygon([(left, body_end), (right, body_end), (middle, point)], fill=BODY)
    draw.rectangle((left, top + CAP * s, right, top + (CAP + 8) * s), fill=DARK)       # ferrule line
    draw.polygon([(left + (WIDE * s) // 3, body_end + (TIP * s) // 3),
                  (right - (WIDE * s) // 3, body_end + (TIP * s) // 3), (middle, point)],
                 fill=DARK)                                                             # lead
    picture = picture.rotate(45, resample=Image.BICUBIC, center=(middle, middle))
    picture.resize((SIZE, SIZE), Image.LANCZOS).save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
