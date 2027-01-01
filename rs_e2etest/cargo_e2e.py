"""E2E harness: the minimap's cargo row. Checks and blind spots: cargo.md.

Run from the plugin folder:  python rs_e2etest/cargo_e2e.py
Writes rs_e2etest/out/<harness>/report.txt and minimap-*.png. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads.
"""

import json
import math
import os
import e2eout
import shutil
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)
sys.path.insert(0, os.path.join(PLUGIN, "rs_uicheck"))
sys.stdout.reconfigure(encoding="utf-8")

import tkinter as tk                                                # noqa: E402

from rs_core import coverage, database, palette, paths             # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

JOURNAL = "Journal.2026-09-21T211951.01.log"
FED = ("Cargo", "CargoTransfer", "Loadout", "LaunchSRV", "DockSRV")
SYSTEM, BODY = "E2E Cargo", "E2E Cargo 4 a"        # made up
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Config:
    """EDMC config: the calls minimap and framed make."""

    def __init__(self, values=None):
        self.values = dict(values or {})

    def get_str(self, key, default=None):
        return self.values.get(key, default)

    def get_int(self, key, default=0):
        return self.values.get(key, default)

    def get_bool(self, key, default=None):
        return self.values.get(key, default)

    def get_list(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value


def replay(minimap, load):
    """The journal's FED lines through load.journal_entry; the hold at the marks cargo.md names."""
    source = os.path.join(paths.journal_dir(), JOURNAL)
    if not os.path.isfile(source):
        raise SystemExit(f"{JOURNAL} not found under the journal folder - nothing to replay")
    copy = os.path.join(OUT, JOURNAL)
    shutil.copy2(source, copy)
    seen = {"rhino_peak_before_transfer": None, "after_transfer": None, "before_dock_srv": None}
    first_transfer = True
    with open(copy, encoding="utf-8") as handle:
        for line in handle:
            entry = json.loads(line)
            if entry.get("event") not in FED:
                continue
            hold = minimap._ship_hold()
            if entry["event"] == "CargoTransfer" and first_transfer:
                seen["rhino_peak_before_transfer"] = hold.rhino
            if entry["event"] == "DockSRV" and seen["before_dock_srv"] is None and hold.rhino:
                seen["before_dock_srv"] = (hold.used, hold.capacity)
            load.journal_entry("E2E", False, SYSTEM, None, entry, {})
            if entry["event"] == "Cargo" and seen["after_transfer"] is None and not first_transfer:
                seen["after_transfer"] = (hold.rhino, hold.used)
            if entry["event"] == "CargoTransfer":
                first_transfer = False
    return seen


def feed(load, entry, cmdr="E2E"):
    load.journal_entry(cmdr, False, SYSTEM, None, entry, {})


def saved(config, minimap, cmdr="E2E"):
    """The commander's "used,capacity" in the config, or None."""
    return json.loads(config.values.get(minimap.HOLD_KEY) or "{}").get(cmdr)


def texts(canvas):
    """{text: (item, fill, bbox)} of the canvas's text items."""
    found = {}
    for item in canvas.find_all():
        if canvas.type(item) == "text":
            found[canvas.itemcget(item, "text")] = (item, canvas.itemcget(item, "fill"),
                                                    canvas.bbox(item))
    return found


def run():
    from rs_ui import framed, minimap
    import load
    import run as uicheck

    config = Config({framed.KEY: True})
    minimap.config = framed.config = config
    load.plugin_start3(PLUGIN)

    # 1. The real session.
    seen = replay(minimap, load)
    hold = minimap._ship_hold()
    peak = seen["rhino_peak_before_transfer"]
    check("1a Rhino at 56 t before the first CargoTransfer", peak == 56, f"{peak}")
    check("1b Rhino 0 t after it, no hold made up from the transfer",
          seen["after_transfer"] == (0, None), f"{seen['after_transfer']}")
    check("1c hold unread up to DockSRV (login in the SRV), capacity from Loadout only",
          seen["before_dock_srv"] == (None, 1282), f"{seen['before_dock_srv']}")
    check("1d after DockSRV: 171 t of 1282 t, 1111 t free", (hold.used, hold.capacity, hold.free())
          == (171, 1282, 1111), f"{hold.used}, {hold.capacity}, {hold.free()}")
    check("1e hold saved to config", saved(config, minimap) == "171,1282",
          f"{config.values.get(minimap.HOLD_KEY)!r}")
    check("1f last LaunchSRV was the Rhino", minimap.in_rhino(), minimap._srv_type)

    # 2. Next login in the SRV: the saved hold, then transfers move it.
    minimap._hold = None
    hold = minimap._ship_hold()
    check("2a saved hold read back: 1111 t free", hold.free() == 1111, f"{hold.free()}")
    feed(load, {"event": "Cargo", "Vessel": "SRV", "Count": 56})
    load.journal_entry("E2E", False, SYSTEM, None, {"event": "CargoTransfer", "Transfers": [
        {"Type": "diamond", "Count": 56, "Direction": "toship"}]}, {})
    load.journal_entry("E2E", False, SYSTEM, None, {"event": "CargoTransfer", "Transfers": [
        {"Type": "diamond", "Count": 10, "Direction": "tosrv"}]}, {})
    check("2b toship +56, tosrv -10: 217 t used, saved",
          (hold.used, saved(config, minimap)) == (217, "217,1282"),
          f"{hold.used}, {saved(config, minimap)}")

    feed(load, {"event": "Loadout", "CargoCapacity": 256})
    check("2c Loadout of another hold size: hold unread, saved pair kept",
          (hold.used, hold.free(), saved(config, minimap)) == (None, None, "217,1282"),
          f"{hold.used}, {hold.free()}, {saved(config, minimap)}")
    feed(load, {"event": "Cargo", "Vessel": "Ship", "Count": 40})
    check("2d its Cargo Vessel Ship: 216 t free, saved",
          (hold.free(), saved(config, minimap)) == (216, "40,256"),
          f"{hold.free()}, {saved(config, minimap)}")

    # 2e-2g. Another commander logs in, in the SRV, then in a ship; the first comes back.
    feed(load, {"event": "Cargo", "Vessel": "SRV", "Count": 11}, "E2E Other")
    other = minimap._ship_hold()
    check("2e another commander in the SRV: hold unread, not the first one's",
          (other.rhino, other.used, other.free()) == (11, None, None),
          f"{other.rhino}, {other.used}, {other.free()}")
    feed(load, {"event": "Loadout", "CargoCapacity": 16}, "E2E Other")
    feed(load, {"event": "Cargo", "Vessel": "Ship", "Count": 8}, "E2E Other")
    check("2f both holds saved", (saved(config, minimap), saved(config, minimap, "E2E Other"))
          == ("40,256", "8,16"), config.values[minimap.HOLD_KEY])
    feed(load, {"event": "Cargo", "Vessel": "SRV", "Count": 5})
    hold = minimap._ship_hold()
    check("2g the first one back in the SRV: their own hold, 216 t free",
          (hold.rhino, hold.free()) == (5, 216), f"{hold.rhino}, {hold.free()}")
    hold.used, hold.capacity = 217, 1282

    # 3. The window, through the real _show_map.
    root = tk.Tk()
    root.withdraw()
    lat0, lon0 = 12.4, -98.7
    cover = coverage.Coverage(BODY, lat0, lon0, 1_500_000.0)
    cover.launched(lat0, lon0)
    k = math.degrees(1 / 1_500_000.0)
    for e in range(-3000, 3001, 500):
        for n in range(-3000, 3001, 500):
            cover.add(lat0 + n * k, lon0 + e * k / math.cos(math.radians(lat0)))
    minimap._coverage = cover
    fix = (lat0 + 900 * k, lon0 + 2100 * k / math.cos(math.radians(lat0)))

    def show(ship=False):
        minimap._drawn = None
        minimap._show_map(root, {}, SYSTEM, *fix, 90, True, BODY, ship=ship)
        for _ in range(5):
            root.update()
        return minimap._canvas, texts(minimap._canvas)

    def grab(name):
        from PIL import ImageGrab
        win = minimap._window
        win.lift()
        for _ in range(20):
            root.update()
        canvas = minimap._canvas
        x, y = canvas.winfo_rootx(), canvas.winfo_rooty()
        w, h = canvas.winfo_width(), canvas.winfo_height()
        covered = uicheck.foreign_windows(x, y, x + w, y + h)
        if covered:
            return f"covered at {covered[:2]}"
        ratio = ImageGrab.grab().width / root.winfo_screenwidth()
        ImageGrab.grab(bbox=tuple(int(v * ratio) for v in (x, y, x + w, y + h))).save(
            os.path.join(OUT, name))
        return ""

    hold.rhino = 12
    sizes = {}
    real_side = coverage.map_side
    for screen in (720, 1080, 1440):
        side = real_side(screen)
        coverage.map_side = (lambda s: lambda height, zoom=1.0: s)(side)    # noqa: B023
        canvas, found = show()
        unit, pad, band, width, height = minimap._layout(side, side, True)
        sizes[screen] = (canvas.winfo_reqheight(), minimap._layout(side, side, False)[4], height)
        body = BODY[len(SYSTEM) + 1:]
        header = next(v for t, v in found.items() if t.startswith("loc ") or t == body)
        north = found["N ↑"]
        way = found.get(next((t for t in found if t.startswith("Droppoint")), ""))
        area = canvas.bbox("area")
        ok = way is not None and header[2][2] < way[2][0] and way[2][2] < north[2][0]
        check(f"3a {screen} px: Droppoint in the header between body and N, no overlap", ok,
              f"body {header[2]}, way {way and way[2]}, N {north[2]}")
        check(f"3b {screen} px: km² on the map", area and pad <= area[0] and area[2] <= pad + side
              and pad + band <= area[1] and area[3] <= pad + band + side,
              f"{area}, map {pad}..{pad + side}")
        check(f"3c {screen} px: window one cargo row higher in the Rhino",
              canvas.winfo_reqheight() == height and height == sizes[screen][1]
              + round(minimap.LOAD_GROW * unit), f"{sizes[screen]}")
        keys_top = min(canvas.bbox(i)[1] for i in canvas.find_withtag("keys_head"))
        bars_bottom = max(canvas.bbox("rhino_bar")[3], canvas.bbox("ship_bar")[3])
        check(f"3d {screen} px: bars end above the shortcuts", bars_bottom < keys_top,
              f"bars {bars_bottom}, shortcuts {keys_top}")
        check(f"3e {screen} px: texts", "Rhino 12/72 t" in found and "Ship 1065 t free" in found,
              ", ".join(t for t in found if t.startswith(("Rhino", "Ship"))))
        rhino, ship = canvas.bbox("rhino"), canvas.bbox("ship")
        tagged = lambda tag, kind: [canvas.coords(i) for i in canvas.find_withtag(tag)
                                    if kind in canvas.gettags(i)][0]
        r_frame, r_fill = tagged("rhino_bar", "frame"), tagged("rhino_bar", "fill")
        share = (r_fill[2] - r_fill[0]) / (r_frame[2] - r_frame[0])
        check(f"3i {screen} px: Rhino bar filled 12/72", abs(share - 12 / 72) < 0.03,
              f"{share:.3f}")
        check(f"3g {screen} px: Rhino and Ship texts apart, inside the window",
              rhino[2] + 4 <= ship[0] and rhino[0] >= 0 and ship[2] <= width,
              f"{rhino}, {ship}, w {width}")
        if screen == 720:
            reason = grab("minimap-rhino-720.png")
            check("3h grab minimap-rhino-720.png", not reason, reason)
        if screen == 1080:
            reason = grab("minimap-rhino.png")
            check("3f grab minimap-rhino.png", not reason, reason)

    # 4. Bar width is the ship's for every hold, only the fill moves.
    frames = {}
    for used, capacity in ((217, 1282), (56, 256)):
        hold.used, hold.capacity = used, capacity
        canvas, found = show()
        bar = [(canvas.coords(i), canvas.gettags(i)) for i in canvas.find_withtag("ship_bar")]
        frame = [xy for xy, tags in bar if "frame" in tags][0]
        fill = [xy for xy, tags in bar if "fill" in tags][0]
        hatch = [xy[0] for xy, tags in bar if "hatch" in tags]
        frames[capacity] = (frame, fill, hatch)
    (f1, fill1, h1), (f2, fill2, h2) = frames[1282], frames[256]
    check("4a ship bar frame the same for 1282 t and 256 t", f1 == f2, f"{f1} / {f2}")
    share1 = (fill1[2] - fill1[0]) / (f1[2] - f1[0])
    share2 = (fill2[2] - fill2[0]) / (f2[2] - f2[0])
    check("4b fill = used / capacity: 217/1282 and 56/256",
          abs(share1 - 217 / 1282) < 0.02 and abs(share2 - 56 / 256) < 0.02,
          f"{share1:.3f}, {share2:.3f}")
    ghost2 = fill2[2] + (f2[2] - f2[0]) * 12 / 256      # 12 t of 256 t after the fill
    check("4c Rhino load hatched after the fill (1 line at least), wider on the smaller hold",
          h1 and h2 and min(h1) >= fill1[2] and min(h2) >= fill2[2] and len(h2) > len(h1),
          f"{len(h1)} / {len(h2)} lines")
    check("4d hatch inside the Rhino's share: 12/1282 within 3 px, 12/256 up to its end",
          max(h1) <= fill1[2] + 3 and max(h2) <= ghost2 and max(h2) >= ghost2 - 3,
          f"{h1} after {fill1[2]:.1f}; {h2} up to {ghost2:.1f}")

    # 5. Warnings and the unread hold.
    hold.used, hold.capacity, hold.rhino = 1270, 1282, 72
    canvas, found = show()
    full = found["Rhino 72/72 t"][1]
    check("5a full Rhino in WARN", full == palette.WARN, full)
    short = found.get("Ship only 12 t free")
    check("5b load bigger than the free hold: 'Ship only 12 t free' in WARN",
          short and short[1] == palette.WARN, f"{[t for t in found if t.startswith('Ship')]}")
    hold.rhino = 30
    hold.used = None
    canvas, found = show()
    ship_items = canvas.find_withtag("ship_bar") + canvas.find_withtag("ship")
    check("5c unread hold: no ship text, no ship bar, the Rhino's text and bar there",
          not [t for t in found if t.startswith("Ship")] and not ship_items
          and "Rhino 30/72 t" in found and canvas.find_withtag("rhino_bar"),
          f"{[t for t in found if t.startswith('Ship')]}, ship items {len(ship_items)}")

    # 6. Not in the ship view, not in another SRV.
    hold.used = 217
    plain = minimap._layout(coverage.map_side(1080), coverage.map_side(1080), False)[4]
    canvas, found = show(ship=True)
    check("6a ship view: no row, Droppoint under the map, old height",
          not canvas.find_withtag("rhino") and not canvas.find_withtag("way")
          and canvas.winfo_reqheight() == plain, f"height {canvas.winfo_reqheight()} / {plain}")
    minimap._srv_type = "testbuggy"
    canvas, found = show()
    check("6b other SRV: no row, Droppoint under the map, old height",
          not canvas.find_withtag("rhino") and not canvas.find_withtag("way")
          and canvas.winfo_reqheight() == plain,
          f"{minimap._srv_type}, height {canvas.winfo_reqheight()} / {plain}")
    reason = grab("minimap-other-srv.png")
    check("6c grab minimap-other-srv.png", not reason, reason)
    root.destroy()


def main():
    try:
        run()
    except Exception:
        results.append(("harness ran", False, traceback.format_exc()))
    lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
             for name, ok, detail in results]
    passed = sum(ok for _, ok, _ in results)
    lines.append(f"\n{passed}/{len(results)} checks passed")
    report = "\n".join(lines)
    with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as handle:
        handle.write(report + "\n")
    print(report)
    return 0 if results and passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
