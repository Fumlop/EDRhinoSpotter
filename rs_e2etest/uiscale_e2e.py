"""E2E harness: RhinoData and the overlays under EDMC's UI scale (#41). Checks and blind spots: uiscale.md.

Run from the plugin folder:  python rs_e2etest/uiscale_e2e.py
One child process per case (the px constants are read at import). Writes
rs_e2etest/out/<harness>/report.txt and case-*.json. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder; the live db is copied in with sqlite3's backup API, read only.
"""

import json
import os
import e2eout
import sqlite3
import subprocess
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SYSTEM, BODY, LOC = "Aramo", "Aramo AB 1 a", 11
# name, EDMC ui_scale % applied to Tk, ui_scale % uiscale sees (100 at 200: the code before #41)
# seen 0: no `theme` module at all (standalone.py). Last: Windows' display scaling %, in Tk's own
# scaling before EDMC touches it (EDMC.exe is dpiAware).
CASES = [("100", 100, 100, 100), ("150-old", 150, 100, 100), ("150", 150, 150, 100),
         ("200", 200, 200, 100), ("no-theme", 100, 0, 100), ("win125", 100, 100, 125),
         ("win150", 100, 100, 150), ("win125-150", 150, 150, 125)]


def child(out, applied, seen, windows):
    data = os.path.join(out, "localappdata")
    os.environ["LOCALAPPDATA"] = data
    sys.path.insert(0, PLUGIN)
    import tkinter as tk
    import tkinter.font as tkfont

    root = tk.Tk()
    root.withdraw()
    default = 96 / 72 * windows / 100.0
    root.tk.call("tk", "scaling", default * applied / 100.0)
    # EDMC's theme as far as uiscale reads it: set before any plugin import, as EDMC does.
    if seen:
        sys.modules["theme"] = types.SimpleNamespace(theme=types.SimpleNamespace(
            default_ui_scale=default, startup_ui_scale=seen))

    from rs_core import cards, coverage, database
    from rs_ui import main, minimap, rigradar, scan, uiscale
    assert database.PATH.startswith(data), database.PATH
    if seen and seen != applied:
        uiscale.fixed = lambda font: (font[0], round(font[1]), *font[2:])      # the code before #41: point fonts

    coverage.clear_old_textures = lambda: None
    scan.spotmark.read_status = lambda: {}
    main.start(PLUGIN)
    main.journal_entry("CMDR Test", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
    record = next((r for r in cards.for_system(SYSTEM)
                   if r.get("planet_name") == BODY and r.get("location_index") == LOC), None)
    if record is None:
        sys.exit(f"precondition: the live db has no bookmark on {BODY} loc {LOC}; set BODY/LOC to one it has")
    window = scan.show(root, main._register, main._sheet, None, variable=tk.StringVar(),
                       materials=(main.ALL_MATERIALS,), here=BODY, location=LOC)
    window.geometry("+20+20")
    scan._pick_record(record)
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        root.update()
        time.sleep(0.02)

    clipped = {}
    rail, card = scan._panes["rail"], scan._panes["card"]
    middle = next(c for c in rail.master.winfo_children() if c not in (rail, card))
    for pane, frame in (("rail", rail), ("middle", middle), ("card", card)):
        fx, fy = frame.winfo_rootx(), frame.winfo_rooty()
        fw, fh = frame.winfo_width(), frame.winfo_height()
        found = []

        def walk(widget):
            for w in widget.winfo_children():
                if not w.winfo_ismapped():
                    continue
                try:
                    text = str(w.cget("text"))
                except tk.TclError:
                    text = ""
                if text.strip() and isinstance(w, (tk.Label, tk.Button)):
                    x, y = w.winfo_rootx() - fx, w.winfo_rooty() - fy
                    short = w.winfo_reqwidth() - w.winfo_width() > 2 or w.winfo_reqheight() - w.winfo_height() > 2
                    out = x + w.winfo_width() > fw + 2 or y + w.winfo_height() > fh + 2 or x < -2
                    if short or out:
                        found.append(f"{text[:40]!r} req {w.winfo_reqwidth()}x{w.winfo_reqheight()} "
                                     f"got {w.winfo_width()}x{w.winfo_height()} at {x},{y} in {fw}x{fh}")
                walk(w)
        walk(frame)
        clipped[pane] = found

    # The real minimap drawn at 1080p game height: text items must not overlap (#41 screenshot 2).
    # The real minimap as in the #41 screenshot: centre set 4.2 km east, three-digit km2,
    # at the 180 px floor, 1080p and 2160p game height. Text must not overlap or be dropped.
    import math
    minimap._build(root)
    lat0, lon0 = record["latitude"], record["longitude"]
    cover = coverage.Coverage(BODY, lat0, lon0, 1_500_000.0)
    cover.launched(lat0, lon0)
    k = math.degrees(1 / 1_500_000.0)
    for e in range(-8000, 8001, 2000):
        for n in range(-8000, 8001, 2000):
            cover.add(lat0 + n * k, lon0 + e * k / math.cos(math.radians(lat0)))
    cover.recenter(lat0, lon0)
    minimap._coverage = cover
    boxes, overlaps, outside, keys = {}, [], [], {}
    for side in (coverage.MAP_MIN_PX, coverage.map_side(1080), coverage.map_side(2160)):
        minimap._draw(side, -4200.0, 0.0, 90, True, f"loc {LOC}  AB 1 a", base=side)
        c = minimap._canvas
        _, _, _, width, _ = minimap._layout(side, side)
        items = [(c.itemcget(i, "text"), c.bbox(i)) for i in c.find_all() if c.type(i) == "text"]
        boxes[side] = [t for t, _ in items]
        keys[side] = len(c.find_withtag("key"))
        overlaps += [f"{side}px {a[0]!r} {a[1]} x {b[0]!r} {b[1]}" for n, a in enumerate(items)
                     for b in items[n + 1:]
                     if a[1][0] < b[1][2] and b[1][0] < a[1][2] and a[1][1] < b[1][3] and b[1][1] < a[1][3]]
        outside += [f"{side}px {t!r} {box}" for t, box in items if box[0] < 0 or box[2] > width]

    fonts = {name: tkfont.Font(root=root, font=uiscale.fixed(font)).metrics("linespace")
             for name, font in (("minimap keys", minimap.KEY_FONT), ("minimap bold", ("Segoe UI", 10, "bold")),
                                ("rigradar", rigradar.FONT), ("guide", ("Segoe UI", 16, "bold")))}
    result = {"tk_scaling": float(root.tk.call("tk", "scaling")), "factor": uiscale.factor(),
              "window": [window.winfo_width(), window.winfo_height()],
              "screen": [root.winfo_screenwidth(), root.winfo_screenheight()],
              "rail": scan._panes["rail"].winfo_width(), "card": scan._panes["card"].winfo_width(),
              "clipped": clipped, "overlay_linespace": fonts,
              "minimap_texts": boxes, "minimap_keys": keys, "minimap_overlaps": overlaps,
              "minimap_outside": outside, "minimap_band": minimap.KEY_ROW,
              "pt9_linespace": tkfont.Font(root=root, font=("Consolas", 9)).metrics("linespace")}
    root.destroy()
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)


def parent():
    out = e2eout.fresh(__file__)
    live = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter", "db", "rhinospotter.db")
    got = {}
    for name, applied, seen, windows in CASES:
        case = os.path.join(out, f"case-{name}")
        os.makedirs(os.path.join(case, "localappdata", "RhinoSpotter", "db"))
        src = sqlite3.connect(f"file:{live}?mode=ro", uri=True)
        dst = sqlite3.connect(os.path.join(case, "localappdata", "RhinoSpotter", "db", "rhinospotter.db"))
        src.backup(dst)
        src.close()
        dst.close()
        run = subprocess.run([sys.executable, __file__, case, str(applied), str(seen),
                              str(windows)],
                             capture_output=True, text=True, timeout=120)
        path = os.path.join(case, "result.json")
        got[name] = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"error": run.stderr[-800:]}
        with open(os.path.join(out, f"case-{name}.json"), "w", encoding="utf-8") as f:
            json.dump(got[name], f, indent=1)

    results = []

    def check(n, ok, detail=""):
        results.append((n, bool(ok), detail))

    for name in got:
        check(f"0 case {name} ran", "error" not in got[name], got[name].get("error", ""))
    if all("error" not in g for g in got.values()):
        a, mid, new = got["100"], got["150"], got["200"]
        count = {k: sum(len(v) for v in g["clipped"].values()) for k, g in got.items()}
        check("1 100 %: no clipped text in rail, middle, card", count["100"] == 0, json.dumps(a["clipped"]))
        check("2 150 % before the fix: clipped text found (the bug reproduced)", count["150-old"] > 0,
              f"{count['150-old']} labels")
        check("3 150 % fixed: no clipped text", count["150"] == 0, json.dumps(mid["clipped"]))
        # Accepted 2026-12-11: at 200 % the middle list needs ~2460 px; on a narrower screen it is cut.
        check("3 200 %: no clipped text, or the window already as wide as the screen",
              count["200"] == 0 or new["window"][0] == new["screen"][0],
              f"{count['200']} cut, window {new['window']} on {new['screen']}")
        check("4 200 % fixed: rail and card twice the 100 % px (+-2)",
              abs(new["rail"] - 2 * a["rail"]) <= 2 and abs(new["card"] - 2 * a["card"]) <= 2,
              f"rail {a['rail']} -> {new['rail']}, card {a['card']} -> {new['card']}")
        # +-1 px: Tk on Windows keeps font sizes in points, a pixel size goes through Tk scaling and back.
        check("5 overlay fonts: same px line height at 100 % and 200 % (+-1)",
              all(abs(a["overlay_linespace"][k] - v) <= 1 for k, v in new["overlay_linespace"].items()),
              f"{a['overlay_linespace']} vs {new['overlay_linespace']}")
        check("5 control: a point font does grow at 200 %", new["pt9_linespace"] > a["pt9_linespace"],
              f"{a['pt9_linespace']} -> {new['pt9_linespace']}")
        check("6 minimap: keys line fits its band at 200 %",
              new["overlay_linespace"]["minimap keys"] <= new["minimap_band"],
              f"{new['overlay_linespace']['minimap keys']} px in {new['minimap_band']} px")
        for k in ("win125", "win150", "win125-150"):
            g = got[k]
            check(f"9 {k}: overlay fonts as at 100 % (+-2: whole points at this scaling)",
                  all(abs(a["overlay_linespace"][f] - v) <= 2 for f, v in g["overlay_linespace"].items()),
                  g["overlay_linespace"])
            check(f"9 {k}: no clipped text in RhinoData, or the window as wide as the screen",
                  count[k] == 0 or g["window"][0] == g["screen"][0],
                  f"window {g['window']} on {g['screen']}, {json.dumps(g['clipped'])}")
        for k in ("100", "150-old", "200", "win125", "win150", "win125-150"):
            g = got[k]
            dropped = {side: 6 - n for side, n in g["minimap_keys"].items() if n != 6}
            ok = not g["minimap_overlaps"] and not g["minimap_outside"] and not dropped
            label = (f"6 minimap {k} %: 6 hotkeys, no overlap, nothing past the edge at 180/1080p/2160p"
                     if k != "150-old" else "6 control, 150 % before the fix: a hotkey dropped or text overlapping")
            check(label, ok if k != "150-old" else not ok,
                  f"dropped {dropped}, overlaps {g['minimap_overlaps'][:3]}, outside {g['minimap_outside'][:3]}")
        nt = got["no-theme"]
        check("8 no theme module: factor 1.0, rail 280 px, no clipped text",
              nt["factor"] == 1.0 and nt["rail"] == 280 and not sum(len(v) for v in nt["clipped"].values()),
              f"factor {nt['factor']}, rail {nt['rail']}")
        check("7 200 % window fits the screen", new["window"][0] <= new["screen"][0]
              and new["window"][1] <= new["screen"][1], f"{new['window']} on {new['screen']}")
    lines = [f"{'PASS' if ok else 'FAIL'}  {n}" + (f"  [{d}]" if d else "") for n, ok, d in results]
    failed = [r for r in results if not r[1]]
    lines.append(f"\n{len(results) - len(failed)}/{len(results)} passed")
    with open(os.path.join(out, "report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(os.path.relpath(out, PLUGIN))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if len(sys.argv) == 5:
        child(sys.argv[1], *map(int, sys.argv[2:]))
    else:
        parent()
