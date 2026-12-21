"""E2E harness for the picked bookmark's diamond on the card map. Checks and
blind spots: diamond.md.

Run from the plugin folder:  python rs_e2etest/diamond_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
"""

import functools
import os
import e2eout
import sqlite3
import subprocess
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)


def child():
    sys.path.insert(0, PLUGIN)
    import math
    import tkinter as tk
    from rs_core import cards, coverage, coverstore, database, grounds, palette
    from rs_ui import scan, widgets
    assert database.PATH.startswith(os.environ["LOCALAPPDATA"]), database.PATH
    fails = []

    def check(name, ok, detail=""):
        print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"  ({detail})" if detail else ""))
        if not ok:
            fails.append(f"{name} {detail}")

    with database.connect() as conn:
        systems = [s for (s,) in conn.execute("SELECT DISTINCT system FROM bookmarks")]
    records = [r for s in systems for r in cards.for_system(s)]
    maps_of = functools.lru_cache(None)(coverstore.maps)

    def mapped(record):
        spot = record.get("latitude"), record.get("longitude")
        return None not in spot and coverage.map_at(maps_of(record["planet_name"]),
                                                    record["planet_name"], *spot) is not None

    # Two locations at least: the last check picks a row of a folded one.
    locations = {}
    for r in records:
        locations.setdefault(r.get("planet_name"), set()).add(r.get("location_index"))
    (body_name, _), _ = Counter((r.get("planet_name"), r.get("location_index"))
                                for r in records
                                if len(locations[r.get("planet_name")]) > 1
                                and mapped(r)).most_common(1)[0]
    body = {"name": body_name, "marks": [r for r in records if r.get("planet_name") == body_name]}
    maps = coverstore.maps(body_name)
    sheet = grounds.Sheet()
    root = tk.Tk()
    root.withdraw()
    dots = [coverage.MARK, coverage.MARK_DEPLETED]

    def near_dot(photo, x, y):
        """Some pixel within 2 px of (x, y) is a dot colour, within 40 a channel."""
        for dx in range(-2, 3):
            for dy in range(-2, 3):
                px, py = int(x) + dx, int(y) + dy
                if 0 <= px < scan.MAP_PX and 0 <= py < scan.MAP_PX:
                    got = photo.get(px, py)
                    if any(all(abs(a - b) <= 40 for a, b in zip(got, dot)) for dot in dots):
                        return True
        return False

    on_map = coverage.map_at(maps, body_name, body["marks"][0]["latitude"],
                             body["marks"][0]["longitude"])
    picks = [r for r in body["marks"]
             if coverage.map_at(maps, body_name, r["latitude"], r["longitude"]) == on_map][:4]
    print(f"{body_name} {on_map}: {len(picks)} picks")
    scan._window = tk.Toplevel(root)            # _location_map fits the map to its height
    scan._window.geometry("1200x900+-4000+-4000")
    root.update()
    photo = centres = None
    for n, record in enumerate(picks, 1):
        frame = tk.Frame(root)
        scan._location_map(frame, sheet, body, record, maps)
        canvases = [w for w in frame.winfo_children() if isinstance(w, tk.Canvas)]
        check(f"pick {n}: a card map", len(canvases) == 1)
        if not canvases:
            continue
        canvas = canvases[0]
        item = canvas.find_withtag("picked")
        check(f"pick {n}: a diamond", len(item) == 1)
        if not item:
            continue
        xs = canvas.coords(item[0])
        x, y = sum(xs[0::2]) / 4, sum(xs[1::2]) / 4
        if photo is None:
            photo = canvas.image
        check(f"pick {n}: picture not re-rendered", canvas.image is photo)
        check(f"pick {n}: on its dot at {x:.0f},{y:.0f}", near_dot(photo, x, y),
              f"pixel {photo.get(int(x), int(y))}")
        check(f"pick {n}: blue, BG outline",
              canvas.itemcget(item[0], "fill") == scan.ACCENT
              and canvas.itemcget(item[0], "outline") == scan.BG)
        if centres and (x, y) in centres:
            fails.append(f"pick {n}: diamond did not move")
        centres = (centres or []) + [(x, y)]
        frame.destroy()

    frame = tk.Frame(root)
    nowhere = dict(picks[0], latitude=-picks[0]["latitude"], longitude=picks[0]["longitude"] + 90,
                   team=False)
    scan._location_map(frame, sheet, body, nowhere, maps)
    check("own bookmark, no saved map: no canvas", not frame.winfo_children())
    frame.destroy()

    # A team bookmark no saved map reaches and a second team one 600 m east of it: the card map
    # with nothing driven, centred on the first.
    radius = next(r["planet_radius"] for r in body["marks"] if r.get("planet_radius"))
    team_at = dict(nowhere, team=True, planet_radius=radius)
    # degrees of longitude per metre east at this latitude
    east = 180 / (math.pi * radius * max(0.05, math.cos(math.radians(team_at["latitude"]))))
    mate = dict(team_at, id=-2, longitude=team_at["longitude"] + 600 * east)
    team_body = {"name": body_name, "marks": body["marks"] + [team_at, mate],
                 "ground": "rock 80%+ [metallic magma]"}
    frame = tk.Frame(root)
    scan._location_map(frame, sheet, team_body, team_at, maps)
    canvases = [w for w in frame.winfo_children() if isinstance(w, tk.Canvas)]
    check("team bookmark, no saved map: a card map", len(canvases) == 1)
    if canvases:
        canvas = canvases[0]
        side = int(canvas.cget("width"))
        item = canvas.find_withtag("picked")
        xs = canvas.coords(item[0]) if item else []
        x, y = (sum(xs[0::2]) / 4, sum(xs[1::2]) / 4) if xs else (None, None)
        check("team map: diamond in the middle", xs and abs(x - side / 2) < 1 and abs(y - side / 2) < 1,
              f"{x},{y} of {side}")
        mate_x = side / 2 + 600 * side / (2 * coverage.REACH_M)
        check(f"team map: the mate's dot 600 m east, x {mate_x:.1f}",
              near_dot(canvas.image, mate_x, side / 2),
              f"pixel {canvas.image.get(round(mate_x), side // 2)}")
        # The same distance west holds no bookmark: a dot there means the marks are misplaced.
        west_x = side - mate_x
        check(f"team map: no dot 600 m west, x {west_x:.1f}",
              not near_dot(canvas.image, west_x, side / 2),
              f"pixel {canvas.image.get(round(west_x), side // 2)}")
        # DRIVEN #14bfa6 and its shades: R under 40, G and B 10+ over R (BG #0f1419: B 10 over,
        # G 5; FG_SOFT dots and codes: R 184). Every 2nd pixel; the premise on the saved map's
        # picture from the picks above.
        def teal(image):
            return sum(1 for px in range(0, side, 2) for py in range(0, side, 2)
                       for r, g, b in [image.get(px, py)] if r < 40 and g - r >= 10 and b - r >= 10)
        driven = teal(photo) if photo is not None else 0
        check("premise: the saved map's card picture has teal", driven > 50, driven)
        check("team map: nothing driven (no teal pixels)", teal(canvas.image) == 0,
              teal(canvas.image))
        canvas.image.write(os.path.join(os.environ["LOCALAPPDATA"], "team_map.png"), format="png")
        print("     team_map.png written")
    frame.destroy()

    no_radius = [dict(r, planet_radius=None) for r in team_body["marks"]]
    frame = tk.Frame(root)
    scan._location_map(frame, sheet, dict(team_body, marks=no_radius),
                       dict(team_at, planet_radius=None), maps)
    check("team bookmark, no planet_radius anywhere: frame left empty", not frame.winfo_children(),
          frame.winfo_children())

    scan._window.destroy()
    scan._window = None

    # A pick in the list: two rows relit, the card rebuilt, nothing else.
    import time
    from rs_core import bodies
    print("pick in the list")
    register = bodies.Register()
    register.adopt(picks[0]["system"], [{"name": body_name, "ground": "rock 80%+ [metallic magma]",
                                         "distance": 10.0, "locations": 19, "volcanism": "",
                                         "planet_class": "Rocky body"}])
    loc = picks[0]["location_index"]
    same_loc = [r for r in body["marks"] if r.get("location_index") == loc][:3]
    window = scan.show(root, register, sheet, None, variable=tk.StringVar(),
                       materials=("All",), here=body_name, location=loc)
    window.geometry("+-4000+-4000")
    scan._pick_record(same_loc[0])
    root.update()
    draws, real_draw = [], scan._draw

    def counted():
        start = time.perf_counter()
        real_draw()
        draws.append(time.perf_counter() - start)
    scan._draw = counted
    rows_before = dict(scan._rows)
    rail = window.winfo_children()[0].winfo_children()[0]
    diamond_at = []
    for record in same_loc[1:]:
        old = scan._state["selected"]
        start = time.perf_counter()
        scan._pick_record(record)
        root.update()
        took = time.perf_counter() - start
        key = scan._key(record)
        check("pick: no _draw", len(draws) == 0, len(draws))
        check("pick: rows and rail are the same widgets",
              scan._rows == rows_before and bool(rail.winfo_exists()))
        lit = (scan._rows[old].cget("bg"), scan._rows[key].cget("bg"))
        check("pick: old row unlit, new row lit", lit == (scan.BG, widgets.LIT), lit)
        canvas = next((w for w in scan._panes["card"].winfo_children()
                       if isinstance(w, tk.Canvas)), None)
        item = canvas.find_withtag("picked") if canvas is not None else ()
        xs = canvas.coords(item[0]) if item else []
        diamond_at.append((round(sum(xs[0::2]) / 4), round(sum(xs[1::2]) / 4)) if xs else None)
        check("pick: card on the new bookmark", scan._card_tons.get("key") == key,
              scan._card_tons.get("key"))
        print(f"     pick {took * 1000:.1f} ms")
    check("pick: diamond moved", len(set(diamond_at)) == len(diamond_at) and None not in diamond_at,
          diamond_at)
    scan._draw()
    print(f"     _draw {draws[-1] * 1000:.1f} ms")
    draws.clear()
    hidden = next(r for r in body["marks"] if r.get("location_index") != loc)
    scan._pick_record(hidden)
    check("pick of an undrawn row: one _draw", len(draws) == 1, len(draws))
    window.destroy()
    root.destroy()

    print(f"\nfails {len(fails)}")
    for line in fails:
        print("FAIL " + line)
    return 1 if fails else 0


def main():
    out = e2eout.fresh(__file__)
    live = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter", "db", "rhinospotter.db")
    copy = os.path.join(out, "RhinoSpotter", "db", "rhinospotter.db")
    os.makedirs(os.path.dirname(copy))
    with sqlite3.connect(f"file:{live}?mode=ro", uri=True) as src, sqlite3.connect(copy) as dst:
        src.backup(dst)
    env = dict(os.environ, LOCALAPPDATA=out, PYTHONIOENCODING="utf-8")
    run = subprocess.run([sys.executable, os.path.abspath(__file__), "--child"], cwd=PLUGIN,
                         env=env, capture_output=True, text=True, encoding="utf-8")
    report = run.stdout.splitlines()
    if run.stderr.strip():
        report.append(run.stderr.strip())
    report.append(f"\nresult: {'PASS' if run.returncode == 0 else 'FAIL'}")
    text = "\n".join(report)
    with open(os.path.join(out, "report.txt"), "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    print(text)
    print(out)
    return run.returncode


if __name__ == "__main__":
    if "--child" in sys.argv:
        raise SystemExit(child())
    raise SystemExit(main())
