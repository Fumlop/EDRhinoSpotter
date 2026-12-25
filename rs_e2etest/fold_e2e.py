"""E2E harness: folding in RhinoData moves only what folds. Checks and blind spots: fold.md.

Run from the plugin folder:  py -3.13 rs_e2etest/headless.py fold
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
"""

import os
import statistics
import sys
import time
import traceback

import e2eout

sys.stdout.reconfigure(encoding="utf-8")
PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = e2eout.fresh(__file__)
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)

import tkinter as tk                                                # noqa: E402

from rs_core import coverage, database, yields                      # noqa: E402
from rs_ui import main, scan, widgets                               # noqa: E402

assert database.PATH.startswith(OUT), database.PATH
SYSTEM, ADDR, RADIUS = "E2E Fold", 2_870_514_689_419, 1_200_000.0     # m
BODY = f"{SYSTEM} 1"
COUNTS = {3: 4, 7: 12, 9: 16, 12: 4}        # location: bookmarks
results, errors, status = [], [], {}


def check(name, ok, detail=""):
    results.append(("PASS  " if ok else "FAIL  ") + name
                   + (f"  [{detail}]" if detail != "" else ""))
    print(results[-1], flush=True)


def plant(location, number, commodity="Monazite"):
    """A bookmark on BODY, one degree of latitude per location, 300 m between two of one."""
    record = {"system": SYSTEM, "system_address": ADDR, "planet_name": BODY, "body_id": 1,
              "planet_radius": RADIUS, "latitude": 10.0 + location + number * 0.0143,
              "longitude": 20.0, "commodity": commodity, "rigs": 1 + number % 6, "amount": "High",
              "density": "Low", "location_index": location, "commander": "E2E Me",
              "marked_at": f"2026-12-01T10:{number:02d}:00+00:00"}
    with database.connect() as conn:
        row = database.write_bookmark(conn, record)
    database.changed()
    return dict(record, id=row)


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def shown(top):
    """Every packed widget under `top`: what it is, says, its colour and its box on the screen."""
    found, pending = [], [top]
    while pending:
        widget = pending.pop()
        if not widget.winfo_manager():
            continue
        keys = widget.keys()
        # An empty frame keeps its old size in Tk, seen by nobody.
        if widget.winfo_children() or not isinstance(widget, tk.Frame):
            found.append((widget.winfo_class(), str(widget.cget("text")) if "text" in keys else "",
                          str(widget.cget("bg")) if "bg" in keys else "", widget.winfo_rootx(),
                          widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height()))
        pending.extend(widget.winfo_children())
    return sorted(found)


def same(name, top, redraw):
    """The window part after folds equals the one a fresh draw makes."""
    settle()
    folded = shown(top())
    redraw()
    settle()
    fresh = shown(top())
    odd = [pair for pair in zip(folded, fresh) if pair[0] != pair[1]]
    check(name, folded == fresh and len(folded) > 20,
          f"{len(folded)} and {len(fresh)} widgets {odd[:2] or ''}")


def anew():
    """The window built from nothing: a _draw keeps its frames and the rail."""
    scan._panes.clear()
    scan._draw()


def settle():
    for _ in range(3):
        root.update()


def line(location):
    """The fold line of a location: its 'loc N' label in the list (the card under it says 'loc N' too)."""
    return next(w for w in walk(scan._panes["tab"])
                if isinstance(w, tk.Label) and w.cget("text") == f"loc {location}")


def click(widget):
    widget.event_generate("<Button-1>")
    settle()


def button(*texts):
    return next(w for w in walk(scan._panes["tab"])
                if isinstance(w, tk.Button) and w.cget("text") in texts)


def packed(widget):
    """Whether it and everything above it up to the window is laid out."""
    while widget is not scan._window:
        if not widget.winfo_manager():
            return False
        widget = widget.master
    return True


def rows():
    """The location numbers of the rows in the window, each key once, top to bottom."""
    seen = sorted((row.winfo_rooty(), key) for key, row in scan._rows.items() if packed(row))
    return [location_of[key] for _y, key in seen]


def lit():
    return [key for key, row in scan._rows.items()
            if packed(row) and row.cget("bg") == widgets.LIT]


def card():
    return [str(w) for w in scan._panes["card"].winfo_children()]


def outside(location):
    """Every widget of the window but the rows of `location`."""
    own = set(walk(scan._sections[location].box)) if location in scan._sections else set()
    return {str(w) for w in walk(scan._window) if w not in own}


def folds():
    open_window()
    check("4 every location folded: no row, empty card", rows() == [] and not lit(), rows())
    before, top = outside(7), line(9).winfo_rooty()
    click(line(7))
    check("1 unfold loc 7: its 12 rows", rows() == [7] * 12, rows())
    check("3 the line below moved down by them", line(9).winfo_rooty() - top > 12 * 18,
          line(9).winfo_rooty() - top)
    middle_before = {w for w in before if not w.startswith(str(scan._panes["card"]))}
    check("1 nothing else was built anew", middle_before <= outside(7),
          len(middle_before - outside(7)))
    check("6 one lit row, the card's", lit() == [scan._panes["picked"]], len(lit()))
    same("2 unfolded: as a fresh draw", lambda: scan._window, anew)

    everything, card_was, picked = outside(3), card(), scan._panes["picked"]
    click(line(3))
    check("4 unfold loc 3 above: nothing anew, the card stays",
          everything <= outside(3) and card() == card_was and scan._panes["picked"] == picked)
    check("3 rows in the order of the lines", rows() == [3] * 4 + [7] * 12, rows())
    everything, top = outside(3), line(7).winfo_rooty()
    click(line(3))
    check("3 folded again: its rows gone, its materials on the line",
          rows() == [7] * 12 and "Monazite" in scan._sections[3].line.cget("text"),
          scan._sections[3].line.cget("text"))
    check("3 the line below back up", top - line(7).winfo_rooty() > 4 * 18,
          top - line(7).winfo_rooty())
    check("1 folding builds nothing anew", everything <= outside(3))
    check("4 and the card stays", card() == card_was and lit() == [picked])

    chosen = scan._key(records[7][5])
    scan._pick_record(records[7][5])
    settle()
    check("6 another row picked: one lit row", lit() == [chosen], len(lit()))
    click(line(9))
    click(line(7))
    check("5 the card's location folded: card on the first open row",
          location_of[scan._panes["picked"]] == 9 and lit() == [scan._panes["picked"]]
          and rows() == [9] * 16, rows())
    same("2 after these folds: as a fresh draw", lambda: scan._window, anew)
    click(line(7))
    check("5 unfolded: the card is back on the picked one",
          scan._panes["picked"] == chosen and lit() == [chosen], len(lit()))


def all_at_once():
    check("7 something open: Fold all", button("Fold all", "Open all").cget("text") == "Fold all")
    button("Fold all").invoke()
    settle()
    check("7 Fold all: no row, the button says Open all, card empty",
          rows() == [] and scan._panes["picked"] is None
          and button("Fold all", "Open all").cget("text") == "Open all", rows())
    button("Open all").invoke()
    settle()
    want = [location for location, count in COUNTS.items() for _ in range(count)]
    check("7 Open all: every row", rows() == want, len(rows()))
    check("7 and the card back on the picked one, one lit row",
          scan._panes["picked"] == scan._key(records[7][5]) and lit() == [scan._panes["picked"]])
    same("2 all open: as a fresh draw", lambda: scan._window, anew)


def presses():
    """What of a location line folds it, and what not."""
    section = scan._sections[9]
    buttons = [w for w in section.arrow.master.winfo_children() if isinstance(w, tk.Button)]
    was = rows()
    for widget in buttons:
        widget.event_generate("<Button-1>")
        widget.event_generate("<Leave>")            # no release on it: its command stays out
    settle()
    check("14 Share map, + Seen and the thumbs do not fold", rows() == was and len(buttons) == 4,
          len(buttons))
    click(section.arrow)
    gone = 9 not in rows()
    click(section.line)
    check("14 the arrow folds, the summary unfolds", gone and rows() == was)


def keys_walk():
    """Down through the list: open rows only, each in sight."""
    if not scan._unfolded(BODY, 3):
        click(line(3))
    click(line(7))
    scan._pick_record(records[3][0])
    scan._canvases["list"].yview_moveto(0)
    settle()
    canvas, walked, hidden = scan._canvases["list"], [], 0
    for _ in range(30):
        scan._step(1)
        settle()
        row = scan._rows[scan._panes["picked"]]
        walked.append(location_of[scan._panes["picked"]])
        top = row.winfo_rooty() - canvas.winfo_rooty()
        hidden += not (-2 <= top and top + row.winfo_height() <= canvas.winfo_height() + 2)
    check("8 Down skips the folded location", 7 not in walked and {9, 12} <= set(walked),
          sorted(set(walked)))
    check("8 every row walked to is in sight", hidden == 0, f"{hidden} of {len(walked)} not")
    check("8 the list had to scroll for it", canvas.yview()[0] > 0, canvas.yview())
    for _ in range(30):
        scan._step(-1)
        settle()
    top = scan._rows[scan._panes["picked"]].winfo_rooty() - canvas.winfo_rooty()
    check("8 Up, back to the first row, in sight",
          scan._panes["picked"] == scan._key(scan._order[0]) and top >= -2, top)
    canvas.yview_moveto(0)
    click(line(7))


def meanwhile():
    """Tons, a bookmark and a move of the ship between two folds."""
    click(line(3))
    key = scan._key(records[3][0])
    label = scan._mined[key]
    was, short = label.cget("text"), scan.yields.short
    scan.yields.short = lambda record: "45 t" if scan._key(record) == key else short(record)
    scan.refresh_mined()
    click(line(3))
    check("9 tons mined while folded: there on unfold",
          "45 t" in scan._mined[key].cget("text") and packed(scan._mined[key]), repr(was))
    scan.yields.short = short

    click(line(3))
    new = plant(12, 30, "Olivine")
    location_of[scan._key(new)] = 12
    scan.refresh()
    settle()
    check("9 12 a bookmark saved: its row is there, the folds are kept",
          rows() == [7] * 12 + [9] * 16 + [12] * 5, rows())
    at = scan._sections[9].away
    far = at.cget("text")
    status.update(Flags=0x200000, BodyName=BODY, Latitude=19.5, Longitude=20.0,
                  PlanetRadius=RADIUS)
    click(line(3))
    # 0.2855 degrees to the northernmost of loc 9
    check("13 the ship moved: the distances follow on the next fold",
          at.cget("text") == "6.0 km", f"{far!r} -> {at.cget('text')!r}")
    status.clear()


def ton(record):
    """One ton refined on the spot of `record`, as main counts and writes it."""
    here = {"BodyName": BODY, "Latitude": record["latitude"], "Longitude": record["longitude"],
            "PlanetRadius": RADIUS, "Altitude": 0, "Flags": coverage.IN_SRV | 1 << 21, "Flags2": 0}
    if yields.TALLY.refined(here, SYSTEM, "Monazite") is None:
        raise RuntimeError("ton not counted")
    main._burst_over()


def written():
    """Bookmarks written while the window is up, with no redraw by anyone."""
    scan._state["opened"].clear()
    scan._draw()
    settle()
    ton(records[12][1])
    click(line(12))
    key = scan._key(records[12][1])
    check("9 a ton mined on a location never unfolded: there on unfold",
          "1 t" in scan._mined[key].cget("text"), scan._mined[key].cget("text"))
    new = plant(9, 40, "Olivine")
    location_of[scan._key(new)] = 9
    click(line(9))
    check("12 a bookmark written by a download: there on the next unfold",
          scan._key(new) in scan._rows and rows().count(9) == 17, rows().count(9))

    draws, draw = [], scan._draw
    scan._draw = lambda: (draws.append(1), draw())
    row = scan._rows[scan._panes["picked"]]
    icons = sorted((w for w in row.winfo_children() if isinstance(w, tk.Button)),
                   key=lambda w: w.winfo_rootx())
    icons[0].invoke()                               # terrain: saved, the row kept
    settle()
    terrain = next(r for r in scan._order if scan._key(r) == scan._panes["picked"])["terrain"]
    click(line(9))
    click(line(9))
    check("12 terrain pressed, then folded twice: no full draw", terrain and not draws,
          f"{terrain}, {len(draws)} draws")
    plant(3, 41)
    click(line(9))
    check("12 control: after a write the next fold draws all", len(draws) == 1, len(draws))
    scan._draw = draw


def bare_body():
    scan._pick_body(f"{SYSTEM} 2")
    settle()
    check("15 a body without bookmarks: no row, no error",
          rows() == [] and not errors and any("no bookmarks" in str(w.cget("text"))
                                              for w in walk(scan._panes["middle"])
                                              if isinstance(w, tk.Label)))
    scan._pick_body(BODY)
    settle()


def rail():
    """The grounds of the rail, a body of two grounds needed: the register is made up."""
    grounds = list(scan._grounds)
    check("10 two grounds in the rail", len(grounds) == 2, len(grounds))
    kept = {str(w) for w in walk(scan._window)
            if not any(str(w).startswith(str(g.box)) for g in scan._grounds.values())}
    other = next(g for g in grounds if g not in scan._state["grounds"])
    click(scan._grounds[other].arrow)
    is_open = [g for g in grounds if scan._grounds[g].box.winfo_manager()]
    arrows = [scan._grounds[g].arrow.cget("text") for g in grounds]
    check("10 the clicked one open, the other folded", is_open == [other] and
          sorted(arrows) == sorted("▼▶"), arrows)
    check("10 nothing else built anew, search box and list too",
          kept <= {str(w) for w in walk(scan._window)})
    same("10 as a fresh draw of the rail", lambda: scan._panes["rail"], anew)
    click(scan._grounds[other].arrow)
    check("10 clicked again: none open",
          not any(g.box.winfo_manager() for g in scan._grounds.values()))


def speed():
    def cost(act):
        begun = time.perf_counter()
        act()
        root.update()
        return (time.perf_counter() - begun) * 1000

    scan._state["opened"] = {(BODY, 9)}             # what the unfold below ends in
    draw = statistics.median(cost(anew) for _ in range(5))
    scan._state["opened"].clear()
    scan._draw()
    root.update()
    first = cost(lambda: scan._fold(BODY, 9))
    again = statistics.median(cost(lambda: scan._fold(BODY, 9)) for _ in range(10))
    check("11 fold and unfold of 17 rows under a third of a window from nothing", again < draw / 3,
          f"{again:.0f} ms, from nothing {draw:.0f} ms")
    check("11 the first unfold, its rows and the card built, under two thirds of it",
          first < draw * 2 / 3, f"{first:.0f} ms")


def open_window():
    main.journal_entry("E2E", False, SYSTEM, None,
                       {"event": "FSDJump", "StarSystem": SYSTEM, "SystemAddress": ADDR}, {})
    for number, kind in ((1, "Rocky body"), (2, "Icy body")):
        main.journal_entry("E2E", False, SYSTEM, None, {
            "event": "Scan", "ScanType": "Detailed", "StarSystem": SYSTEM, "SystemAddress": ADDR,
            "BodyName": f"{SYSTEM} {number}", "BodyID": number, "PlanetClass": kind,
            "Landable": True, "DistanceFromArrivalLS": 100.0 * number, "SurfaceGravity": 1.0,
            "Radius": RADIUS, "Volcanism": ""}, {})
    scan.show(root, main._register, main._sheet, None, variable=tk.StringVar(),
              materials=(main.ALL_MATERIALS,), here=BODY)
    scan._window.geometry("1500x700+0+0")
    settle()
    while scan._resize_job is not None:         # the window's own redraw for the new size
        root.update()
    settle()


coverage.clear_old_textures = lambda: None
scan.spotmark.read_status = lambda: dict(status)
records = {location: [plant(location, number) for number in range(count)]
           for location, count in COUNTS.items()}
location_of = {scan._key(r): location for location, group in records.items() for r in group}
root = tk.Tk()
root.withdraw()
root.report_callback_exception = lambda *exc: errors.append(
    "".join(traceback.format_exception(*exc)))
main.start(PLUGIN)
host = tk.Toplevel(root)
main.build(host).pack()
host.withdraw()
try:
    for part in (folds, all_at_once, presses, keys_walk, meanwhile, written, rail, bare_body,
                 speed):
        part()
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
check("no Tk callback error", not errors, "\n".join(errors)[-600:])
root.destroy()

passed = sum(row.startswith("PASS") for row in results)
results.append(f"{passed}/{len(results)} passed")
print(results[-1])
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as handle:
    handle.write("\n".join(results) + "\n")
sys.exit(0 if passed == len(results) - 1 else 1)
