"""E2E harness: the panel's Amount starts at High. Checks and blind spots: amount.md.

Run from the plugin folder:  python rs_e2etest/amount_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db starts empty.
"""

import json
import math
import os
import e2eout
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
JOURNALS = os.path.join(OUT, "journals")
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.makedirs(JOURNALS)
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)
sys.stdout.reconfigure(encoding="utf-8")

import tkinter as tk                                     # noqa: E402

from rs_core import cards, coverage, database, palette, paths  # noqa: E402
from rs_ui import main                                   # noqa: E402
import uipress  # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, BODY = "E2E Amount", "E2E Amount 1 a"
RADIUS = 1_500_000.0
LAT, LON = 10.0, 20.0

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def status(lat):
    with open(os.path.join(JOURNALS, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump({"Flags": 0x200000 | 0x10, "BodyName": body_name, "Latitude": lat,
                   "Longitude": LON, "Altitude": 0, "PlanetRadius": RADIUS, "Heading": 0}, handle)


def rows():
    return [r for r in cards.for_system(SYSTEM) if r.get("planet_name") == BODY]


def pump_until(until, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        if until():
            return True
        time.sleep(0.05)
    return False


body_name = BODY
paths.journal_dir = lambda: JOURNALS
coverage.clear_old_textures = lambda: None
main.start(PLUGIN)
main.journal_entry("E2E", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
root = tk.Tk()
root.withdraw()

try:
    main.build(root)
    root.update()

    # 1. the default
    check("1 Amount starts at High", main._amount.get() == "High", repr(main._amount.get()))

    # 3. one button per amount, High pressed
    row = uipress.chips(main._frame, "Low", "Med", "High", "Empty")
    check("3 buttons Low, Med, High, Depleted, High pressed",
          row is not None and [b.cget("look") for b in row.buttons.values()]
          == ["plain", "plain", "filled", "plain"], row)

    # 3b. the picked chip as drawn (#74): its word in BG, the rest FG_SOFT; BG 4.5:1 or more on
    # every pixel of the real face's middle line; a pick moves the fill; the terrain icon goes BG.
    def luminance(rgb):
        lin = [c / 255 / 12.92 if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4
               for c in rgb[:3]]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    def worst(button):
        """Least contrast of the button's word colour over the middle line of its face."""
        face, word = button._face, palette.rgb(button.cget("fg"))
        y = face.height() // 2
        ratios = []
        for x in range(3, face.width() - 3):
            high, low = sorted((luminance(word), luminance(face.get(x, y))), reverse=True)
            ratios.append((high + 0.05) / (low + 0.05))
        return min(ratios)

    if row is not None:
        words = [str(b.cget("fg")) for b in row.buttons.values()]
        check("3b words: BG on the picked, FG_SOFT on the rest, Empty in ALERT (9.1.0)",
              words == [palette.FG_SOFT, palette.FG_SOFT, palette.BG, palette.ALERT], words)
        for value in ("High", "Depleted"):
            main._amount.set(value)
            root.update()
            ratio = worst(row.buttons[value])
            check(f"3b {value} picked: its word 4.5:1 or more on its face", ratio >= 4.5,
                  f"{ratio:.1f}:1")
        check("3b fill moved: only Depleted filled",
              [b.cget("look") for b in row.buttons.values()] == ["plain", "plain", "plain", "filled"])
        # Keyboard on the picked chip: the fill keeps its colour, the border goes BG.
        empty = row.buttons["Depleted"]
        empty._mark("_keyboard", True)
        middle = empty._face.get(empty._face.width() // 2, 4)
        edge = empty._face.get(0, empty._face.height() // 2)
        empty._mark("_keyboard", False)
        check("3b focused filled chip: fill still ALERT, border BG",
              all(abs(a - b) <= 40 for a, b in zip(middle, palette.rgb(palette.ALERT)))
              and tuple(edge) == palette.rgb(palette.BG), f"fill {middle}, border {edge}")
        main._amount.set("High")
    terrain = uipress.chips(main._frame, "Flat", "Hills", "Rough")
    if terrain is not None:
        main._terrain.set("rough")
        root.update()
        rough = terrain.buttons["rough"]
        check("3b Rough picked: the BG icon, Flat keeps its own",
              rough.cget("icon") is rough.icons[1] is not None
              and terrain.buttons["flat"].cget("icon") is terrain.buttons["flat"].icons[0])
        main._terrain.set("")
        root.update()
        check("3b Rough cleared: its own icon back", rough.cget("icon") is rough.icons[0])
    else:
        check("3b Terrain chips found", False)

    # 2. untouched panel, material picked, pressed
    material = main._materials()[0]
    main._material.set(material)
    main._loc.set("1")      # an empty Loc opens the No location popup (location_e2e)
    status(LAT)
    main.make_card()
    check("2 bookmark saved", pump_until(lambda: len(rows()) == 1), f"{len(rows())} rows")
    check("2 its amount is High", rows() and rows()[0].get("amount") == "High",
          rows() and rows()[0].get("amount"))

    # 4. High clicked off, 300 m north: no amount
    row.buttons["High"].invoke()
    check("4 a click on the pressed one clears it", main._amount.get() == "", repr(main._amount.get()))
    status(LAT + math.degrees(300 / RADIUS))
    main.make_card()
    check("4 second bookmark saved", pump_until(lambda: len(rows()) == 2), f"{len(rows())} rows")
    newest = max(rows(), key=lambda r: r.get("latitude") or 0) if rows() else {}
    check("4 none pressed saves no amount", newest.get("amount") is None, repr(newest.get("amount")))
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

failed = [r for r in results if not r[1]]
lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"\n{len(results) - len(failed)}/{len(results)} passed")
report = "\n".join(lines)
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write(report + "\n")
print(report)
print(OUT)
sys.exit(1 if failed else 0)
