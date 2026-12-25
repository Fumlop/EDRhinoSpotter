"""E2E harness: a switch in RhinoData replaces only what changes. Checks, blind spots: switch.md.

Run from the plugin folder:  py -3.13 rs_e2etest/headless.py switch
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
"""

import ctypes
import math
import os
import random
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

from rs_core import cards, coverage, coverstore, database, share, store, system  # noqa: E402
from rs_ui import main, minimap, scan, widgets                      # noqa: E402


def toggle_depleted(record):
    """Mark `record` depleted or active again and redraw, as the panel's Empty chip does
    (scan._toggle_depleted went with the card buttons in 9.1.0)."""
    cards.set_depleted(record, not cards.depleted(record))
    scan._draw()

assert database.PATH.startswith(OUT), database.PATH
HOME, AWAY, ADDR, RADIUS = "E2E Switch", "E2E Elsewhere", 2_870_514_689_419, 1_200_000.0   # m
BODY, SECOND, BARE = (f"{HOME} {n}" for n in (1, 2, 3))
results, errors, location_of = [], [], {}


def check(name, ok, detail=""):
    results.append(("PASS  " if ok else "FAIL  ") + name
                   + (f"  [{detail}]" if detail != "" else ""))
    print(results[-1], flush=True)


def plant(body, location, number, rigs=1, commodity="Monazite", place=HOME):
    """A bookmark: 1 degree of latitude per location, 300 m between two of one."""
    record = {"system": place, "system_address": ADDR, "planet_name": body, "body_id": 1,
              "planet_radius": RADIUS, "latitude": 10.0 + location + number * 0.0143,
              "longitude": 20.0, "commodity": commodity, "rigs": rigs, "amount": "High",
              "density": "Low", "location_index": location, "commander": "E2E Me",
              "marked_at": f"2026-12-01T{location:02d}:{number:02d}:00+00:00"}
    with database.connect() as conn:
        row = database.write_bookmark(conn, record)
    database.changed()
    location_of[scan._key(record)] = location
    return dict(record, id=row)


def drive(body, name, location, reach=1000):
    """A saved map, `reach` m north and south of `location`."""
    cover = coverage.Coverage(body, 10.0 + location, 20.0, RADIUS, ADDR)
    for metres in range(-reach, reach + 1, 50):
        cover.add(10.0 + location + math.degrees(metres / RADIUS), 20.0)
    coverstore.save(body, name, cover.to_dict())


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def shown(top):
    """Every laid out widget under `top`: what it is, says, its colour, its box, its map."""
    found, pending = [], [top]
    while pending:
        widget = pending.pop()
        if not widget.winfo_manager():
            continue
        keys = widget.keys()
        # An empty frame keeps its old size in Tk, seen by nobody.
        if widget.winfo_children() or not isinstance(widget, tk.Frame):
            map_ = getattr(widget, "image", None) if isinstance(widget, tk.Canvas) else None
            found.append((widget.winfo_class(), str(widget.cget("text")) if "text" in keys else "",
                          str(widget.cget("bg")) if "bg" in keys else "",
                          str(widget.cget("fg")) if "fg" in keys else "",
                          str(widget.cget("font")) if "font" in keys else "",
                          # Medals, arrows and rig bars: one picture each, kept by what it shows.
                          str(widget.cget("image")) if isinstance(widget, tk.Label) else "",
                          widget.winfo_rootx(),
                          widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height(),
                          hash(str(root.tk.call(map_, "data"))) if map_ else 0))
        pending.extend(widget.winfo_children())
    return sorted(found)


def settle():
    for _ in range(3):
        root.update()


def from_nothing():
    """The window built anew, every frame and picture of it."""
    scan._panes.clear()
    scan._map_pictures.clear()
    scan._passive = None
    scan._draw()
    settle()


def same(name, least=60):
    settle()
    switched, parts = shown(scan._window), kept()
    from_nothing()
    fresh = shown(scan._window)
    odd = [pair for pair in zip(switched, fresh) if pair[0] != pair[1]]
    check(f"2 {name}: as a window built from nothing", switched == fresh and len(fresh) >= least,
          f"{len(switched)} and {len(fresh)} widgets {odd[:2] or ''}")
    if not parts & kept():
        return
    check(f"2 control, {name}: it was built from nothing", False, parts & kept())


def kept():
    """What no switch may build again, as Tk paths."""
    entry = next(w for w in scan._panes["middle"].winfo_children()
                 if any(isinstance(c, tk.Entry) for c in w.winfo_children()))
    # head and tab: none while a filter leaves nothing picked (8.7.3).
    parts = (scan._panes["rail"], scan._panes["card"], scan._panes.get("head"),
             scan._panes.get("tab"), scan._status_label, entry)
    return {str(w) for w in parts if w is not None}


def label(top, text):
    return next(w for w in walk(top) if isinstance(w, tk.Label) and w.cget("text") == text)


def button(top, starts):
    return next(w for w in walk(top) if isinstance(w, tk.Button)
                and str(w.cget("text")).startswith(starts))


def click(widget):
    widget.event_generate("<Button-1>")
    settle()


def body(short):
    """The rail's row of the body clicked, its ground unfolded first if it is not."""
    ground = next(g for g, section in scan._grounds.items()
                  if f"{HOME} {short}" in {entry["name"] for entry in section.entries})
    if not scan._grounds[ground].box.winfo_manager():
        click(scan._grounds[ground].arrow)
    click(label(scan._panes["rail"], short))


def gold():
    """The names the rail shows as picked."""
    return [name for name, text in scan._rail_names.items() if text.winfo_exists()
            and text.winfo_manager() and "bold" in str(text.cget("font"))
            and text.cget("fg") == scan.GOLD]


def painting():
    """Windows paints every part of the window: no WM_SETREDRAW left off."""
    parts = [scan._window, *(scan._panes[name] for name in ("rail", "card", "head", "tab")
                             if name in scan._panes)]
    if not system.WINDOWS:
        return True
    return all(ctypes.windll.user32.IsWindowVisible(part.winfo_id()) for part in parts)


def switches():
    open_window()
    dock = str(scan._dock)
    scan._fold_all(BODY, [(1, 0), (2, 0), (3, 0)], False)
    settle()
    parts, rail = kept(), {str(w) for w in walk(scan._panes["rail"])}
    check("4 the body of the start in gold", gold() == [BODY], gold())
    rows = dict(scan._rows)
    click(next(w for w in scan._rows[scan._key(records[2][3])].winfo_children()
               if isinstance(w, tk.Label)))
    check("1 a bookmark in another location: only the card is new",
          scan._rows == rows and scan._panes["picked"] == scan._key(records[2][3])
          and kept() == parts)
    same("a bookmark in another location")

    parts, rail = kept(), {str(w) for w in walk(scan._panes["rail"])}
    inside = {str(w) for w in walk(scan._dock)}
    body("2")
    check("1 another body: panel, status line, import box and rail kept",
          kept() == parts and rail <= {str(w) for w in walk(scan._panes["rail"])}
          and inside == {str(w) for w in walk(scan._dock)} and str(scan._dock) == dock)
    check("4 it alone in gold, its ground open", gold() == [SECOND]
          and len(scan._state["grounds"]) == 1
          and scan._grounds[min(scan._state["grounds"])].box.winfo_manager() == "pack", gold())
    same("another body")
    body("3")
    same("a body without bookmarks", 50)
    body("1")
    same("back on the first body")


def painted_once():
    """The boxes of all widgets when painting starts again, and once Tk is done."""
    real, at_paint = widgets._painting, []

    def noted(handle, on):
        if on and not at_paint:
            at_paint.append(shown(scan._window))
        real(handle, on)

    for what, act in (("body 2", lambda: scan._pick_body(SECOND)),
                      ("body 1", lambda: scan._pick_body(BODY)),
                      ("bookmark", lambda: scan._pick_record(records[3][1]))):
        at_paint.clear()
        widgets._painting = noted
        act()
        widgets._painting = real
        settle()
        done = shown(scan._window)
        moved = [a for a, b in zip(at_paint[0], done) if a != b] if at_paint else None
        check(f"7 {what}: laid out when it is painted", system.WINDOWS and moved == []
              and len(at_paint[0]) == len(done), moved if moved is None else moved[:2])
    check("6 painting is on after the switches", painting())

    for name in ("_rail", "_heading", "_bookmark_list", "_status_line", "_card"):
        real = getattr(scan, name)
        setattr(scan, name, lambda *_: 1 / 0)
        if name in ("_rail", "_status_line"):
            scan._panes.clear()                 # built only then
        try:
            scan._pick_body(SECOND)
            raised = False
        except ZeroDivisionError:
            raised = True
        setattr(scan, name, real)
        alive = raised and widgets._held is None and bool(ctypes.windll.user32.IsWindowVisible(
            scan._window.winfo_id()))
        scan._pick_body(BODY)
        settle()
        check(f"6 an error in {name}: painting is on again", alive and painting())
        same(f"after an error in {name}, the next switch")


def tabs():
    dock, parts = scan._dock, kept()
    click_tab = button(scan._panes["head"], "Mapped")
    check("2 the map tab is there", click_tab.cget("state") == "normal", click_tab.cget("text"))
    click_tab.invoke()
    check("12 Mapped: no panel, the rest kept", not dock.winfo_manager() and kept() == parts)
    same("tab Mapped", 50)
    click(next(w for w in walk(scan._panes["tab"])
               if isinstance(w, tk.Label) and "map 2" in str(w.cget("text"))))
    check("2 another map row picked", scan._state["map"] == scan._panes["picked"] == "loc 2",
          scan._panes["picked"])
    same("another map row", 50)
    button(scan._panes["head"], "Bookmarks").invoke()
    settle()
    check("12 Bookmarks: the same panel again, under the heading",
          scan._dock is dock and dock.winfo_manager() == "pack"
          and scan._panes["head"].winfo_rooty() < dock.winfo_rooty()
          < scan._panes["tab"].winfo_rooty())
    same("tab Bookmarks")

    shows = minimap.panel_in_scan
    minimap.panel_in_scan = lambda: False
    reopen()
    check("12 panel switched off in Settings: gone", scan._dock is None)
    minimap.panel_in_scan = shows
    reopen()
    check("12 and on again: there", scan._dock is not None and scan._dock.winfo_ismapped())
    same("the panel off and on")


def reopen(focus=None):
    """scan.show() on the open window, as a filter or Settings do it."""
    scan.show(root, main._register, main._sheet, focus, variable=variable, materials=MATERIALS,
              on_select=lambda parent: None)
    settle()


def rail_follows():
    box = scan._panes["rail"]
    best = label(box, "1")
    six = next(r for r in scan._panes["body"]["marks"] if r.get("rigs") == 6)
    medals = sum(1 for w in walk(best.master) if isinstance(w, tk.Label) and w.cget("image"))
    scan._pick_record(six)
    toggle_depleted(six)
    settle()
    after = sum(1 for w in walk(label(box, "1").master)
                if isinstance(w, tk.Label) and w.cget("image"))
    check("3 the only 6 rigs depleted: its medal leaves the rail", (medals, after) == (1, 0),
          (medals, after))
    same("a deposit depleted")

    totals = scan._totals()[1]
    plant(BARE, 1, 1)
    scan.refresh()
    settle()
    said = " ".join(str(w.cget("text")) for w in walk(scan._panes["rail"])
                    if isinstance(w, tk.Label))
    check("10 a bookmark saved: the count above the rail", scan._totals()[1] == totals + 1
          and f"{totals + 1} bookmark" in said, f"{totals} -> {scan._totals()[1]}")
    same("a bookmark saved")
    with database.connect() as conn:                # as the standalone app: no database.changed()
        conn.execute("DELETE FROM bookmarks WHERE planet_name = ?", (BARE,))
    scan.refresh()
    settle()
    check("10 another program took it out: the count follows",
          scan._panes["rail_says"][9][1] == totals, scan._panes["rail_says"][9])

    journal_body(4, "Rocky body")
    scan.refresh()
    settle()
    check("3 a body just scanned is in the rail", f"{HOME} 4" in {
        entry["name"] for ground in scan._grounds.values() for entry in ground.entries})
    same("a body scanned")
    reopen("Olivine")
    check("3 material filter: the rail counts Olivine", scan._panes["rail_says"][4] == "Olivine")
    same("a material filter", 50)
    reopen()
    same("the filter off again")


def systems():
    dock, parts = scan._dock, kept()
    scan._browse(AWAY)
    settle()
    check("1 another system: panel and frames kept", scan._dock is dock and kept() == parts
          and scan._panes["body"]["name"] == f"{AWAY} 7")
    same("another system", 50)
    button(scan._panes["rail"], "◀").invoke()
    settle()
    check("2 back in the ship's system", scan._panes["register"].system == HOME)
    same("back to the ship's system")

    main.journal_entry("E2E", False, "E2E Empty", None, {
        "event": "FSDJump", "StarSystem": "E2E Empty", "SystemAddress": ADDR + 1}, {})
    scan.arrived()
    settle()
    check("13 a system without bodies: the hint, the panel there", scan._panes["body"] is None
          and scan._dock.winfo_ismapped())
    scan._window.event_generate("<Down>")
    scan._window.event_generate("<Return>")
    main._burst_over()
    settle()
    check("13 Down, Enter and tons there: nothing left of the last system", not scan._rows
          and not scan._mined and not scan._order and not errors, len(errors))
    jump()
    scan.arrived()
    settle()
    check("13 and back", scan._panes["body"] is not None and gold() == [scan._state["body"]])
    same("back from a system without bodies")


def lists():
    scan._window.geometry("1500x520+0+0")
    resized()
    scan._pick_body(BODY)
    scan._fold_all(BODY, [(1, 0), (2, 0), (3, 0)], False)
    scan._canvases["list"].yview_moveto(0.5)
    settle()
    was = scan._canvases["list"].yview()[0]
    scan.refresh()
    settle()
    check("5 a redraw of the same body: the list where it was", was > 0.2
          and abs(scan._canvases["list"].yview()[0] - was) < 0.02,
          f"{was:.2f} -> {scan._canvases['list'].yview()[0]:.2f}")
    real, at_paint = widgets._painting, []
    widgets._painting = lambda handle, on: (
        on and at_paint.append(scan._canvases["list"].yview()[0]), real(handle, on))
    record = next(r for r in scan._order if r["location_index"] == 2)
    toggle_depleted(record)
    widgets._painting = real
    settle()
    check("5 a deposit depleted: painted there at once, and it stays", at_paint
          and all(abs(at - was) < 0.03 for at in (*at_paint,
                                                  scan._canvases["list"].yview()[0])), at_paint)
    scan._state["opened"].add((SECOND, 2))
    body("2")
    check("5 another body: its list from the top", scan._canvases["list"].yview()[0] == 0
          and scan._canvases["list"].yview()[1] < 1, scan._canvases["list"].yview())
    first = scan._panes["picked"]
    scan._window.event_generate("<Down>")
    settle()
    check("14 Down after the switch", scan._panes["picked"] != first
          and scan._rows[scan._panes["picked"]].cget("bg") == widgets.LIT)

    scan._window.event_generate("<Up>")
    settle()
    check("14 and Up", scan._panes["picked"] == first)
    search = next(w for w in walk(scan._panes["rail"]) if isinstance(w, tk.Entry))
    scan._window.focus_force()
    search.focus_set()
    settle()
    typing = scan._window.focus_get() is search
    body("1")
    check("14 a body picked out of the search box: the keys go to the list",
          typing and scan._window.focus_get() is scan._window, scan._window.focus_get())
    count = sum(1 for _ in walk(scan._window))
    for _ in range(6):
        body("2")
        body("1")
    check("8 twelve switches on: not one widget more",
          sum(1 for _ in walk(scan._window)) == count, count)
    scan._window.geometry("1500x760+0+0")
    resized()


def card_maps():
    def pixels():
        canvas = next(w for w in scan._panes["card"].winfo_children() if isinstance(w, tk.Canvas))
        return str(root.tk.call(canvas.image, "data"))

    scan._fold_all(BODY, [(1, 0), (2, 0), (3, 0)], False)
    marks = {r["location_index"]: r for r in scan._panes["body"]["shown"]}
    scan._pick_record(marks[1])
    one = pixels()
    scan._pick_record(marks[2])
    two, real, drawn = pixels(), scan._draw_location_map, []
    scan._draw_location_map = lambda *args: (drawn.append(1), real(*args))[1]
    scan._pick_record(marks[1])
    check("9 back on loc 1: its own map, not drawn again", pixels() == one != two and not drawn,
          f"{len(drawn)} drawn")
    toggle_depleted(marks[1])
    settle()
    check("9 a deposit of it depleted: drawn again", drawn and pixels() != one, len(drawn))
    drawn.clear()
    drive(BODY, "map 1", 1, 1500)
    scan._pick_body(SECOND)
    scan._pick_body(BODY)
    scan._pick_record(next(r for r in scan._order if r["location_index"] == 1))
    check("9 the map of loc 1 driven further: drawn again", drawn, len(drawn))
    scan._draw_location_map = real
    for size in range(15):
        scan._map_pictures[size] = scan._map_pictures.get(size, "x")
    scan._pick_body(SECOND)
    scan._pick_body(BODY)
    scan._fold_all(BODY, [(1, 0)], False)
    for location in (1, 2):
        marks = {r["location_index"]: r for r in scan._panes["body"]["shown"]}
        plant(BARE, 2, 20 + location)
        scan._pick_record(marks[location])
    settle()
    check("9 no more maps kept than MAPS_KEPT", len(scan._map_pictures) <= scan.MAPS_KEPT,
          len(scan._map_pictures))


def importing():
    entry = next(w for w in walk(scan._panes["middle"]) if isinstance(w, tk.Entry)
                 and str(w.cget("textvariable")) == str(scan._panes["import"]))
    entry.insert(0, "half a code")
    body("2")
    check("11 typed, then another body: still there", entry.winfo_exists()
          and entry.get() == "half a code")
    record = plant(SECOND, 9, 9, commodity="Olivine")
    code = share.encode(record)
    cards.delete(record)
    entry.delete(0, "end")
    entry.insert(0, code)
    button(scan._panes["middle"], "Import").invoke()
    settle()
    check("11 imported: the box is empty, the status line says so", entry.get() == ""
          and "imported" in scan._status_label.cget("text"), scan._status_label.cget("text"))
    body("1")


def wander():
    """Forty switches of every kind on one window, then compared: what adds up shows here."""
    dice = random.Random(8)
    for walk_ in range(3):
        for _ in range(40):
            view = scan._state["view"]
            act = dice.choice(("body", "body", "row", "row", "fold", "ground", "tab", "key",
                               "depleted", "system", "filter"))
            if act == "body":
                scan._pick_body(dice.choice((BODY, SECOND, BARE)))
            elif act == "row" and scan._order:
                scan._pick_record(dice.choice(scan._order))
            elif act == "fold" and scan._sections:
                scan._fold(scan._state["body"], dice.choice(list(scan._sections)))
            elif act == "ground" and scan._grounds:
                scan._toggle_ground(dice.choice(list(scan._grounds)))
            elif act == "tab":
                scan._pick_view("bookmarks" if view == "mapped" else "mapped")
            elif act == "key":
                scan._step(dice.choice((-1, 1)))
            elif act == "depleted" and scan._order:
                toggle_depleted(dice.choice(scan._order))
            elif act == "system":
                scan._back_to_live() if scan._state["system"] else scan._browse(AWAY)
            elif act == "filter":
                reopen(dice.choice((None, None, "Olivine", "Monazite")))
            if dice.random() < 0.7:
                root.update()
        same(f"walk {walk_ + 1}, 40 switches of every kind", 40)
        check(f"4 walk {walk_ + 1}: one body in gold at most", len(gold()) <= 1, gold())
    if scan._state["system"]:
        scan._back_to_live()
    reopen()
    body("1")


def speed():
    def cost(act):
        begun = time.perf_counter()
        act()
        root.update()
        return (time.perf_counter() - begun) * 1000

    scan._state["opened"].clear()
    whole = statistics.median(cost(from_nothing) for _ in range(5))
    names = [SECOND, BODY] * 4
    folded = statistics.median(cost(lambda n=n: scan._pick_body(n)) for n in names)
    scan._fold_all(BODY, [(1, 0), (2, 0), (3, 0)], False)
    scan._state["opened"].add((SECOND, 2))
    unfolded = statistics.median(cost(lambda n=n: scan._pick_body(n)) for n in names)
    marks = {r["location_index"]: r for r in scan._panes["body"]["shown"]}
    pick = statistics.median(cost(lambda n=n: scan._pick_record(marks[n])) for n in (1, 2, 3) * 3)
    check("15 another body, its locations folded: under 200 ms", folded < 200,
          f"{folded:.0f} ms, a window from nothing {whole:.0f} ms")
    check("15 another body, 12 and 13 rows unfolded: under 450 ms", unfolded < 450,
          f"{unfolded:.0f} ms")
    check("15 a bookmark in another location: under 100 ms", pick < 100, f"{pick:.0f} ms")


def jump():
    main.journal_entry("E2E", False, HOME, None, {
        "event": "FSDJump", "StarSystem": HOME, "SystemAddress": ADDR}, {})
    for number, kind in ((1, "Rocky body"), (2, "Icy body"), (3, "Icy body")):
        journal_body(number, kind)


def journal_body(number, kind):
    main.journal_entry("E2E", False, HOME, None, {
        "event": "Scan", "ScanType": "Detailed", "StarSystem": HOME, "SystemAddress": ADDR,
        "BodyName": f"{HOME} {number}", "BodyID": number, "PlanetClass": kind, "Landable": True,
        "DistanceFromArrivalLS": 100.0 * number, "SurfaceGravity": 1.0, "Radius": RADIUS,
        "Volcanism": ""}, {})


def resized():
    """Until the window's own redraw for its new size is through."""
    settle()
    while scan._resize_job is not None:
        root.update()
    settle()


def open_window():
    jump()
    scan.show(root, main._register, main._sheet, None, variable=variable, materials=MATERIALS,
              here=BODY, on_select=lambda parent: None)
    scan._window.geometry("1500x760+0+0")
    resized()


coverage.clear_old_textures = lambda: None
scan.spotmark.read_status = lambda: {}
records = {1: [plant(BODY, 1, n, 6 if n == 0 else 1) for n in range(4)],
           2: [plant(BODY, 2, n, 2) for n in range(6)],
           3: [plant(BODY, 3, n, 3, "Olivine") for n in range(3)]}
for n in range(12):
    plant(SECOND, 2, n, 2, "Olivine" if n % 2 else "Monazite")
plant(f"{AWAY} 7", 1, 1, 4, place=AWAY)
store.save(AWAY, [{"name": f"{AWAY} 7", "distance": 10.0, "locations": 2, "volcanism": "",
                   "planet_class": "Rocky body", "ground": "rocky"}])
drive(BODY, "map 1", 1)
drive(BODY, "map 2", 2)

root = tk.Tk()
root.withdraw()
root.report_callback_exception = lambda *exc: errors.append(
    "".join(traceback.format_exception(*exc)))
main.start(PLUGIN)
variable = tk.StringVar(value=main.ALL_MATERIALS)
MATERIALS = (main.ALL_MATERIALS, "Monazite", "Olivine")
host = tk.Toplevel(root)
main.build(host).pack()
host.withdraw()
for part in (switches, painted_once, tabs, rail_follows, systems, lists, card_maps, importing,
             wander, speed):
    try:
        part()
    except Exception:
        check(f"{part.__name__} ran without an exception", False, traceback.format_exc())
check("6 painting is on at the end", painting())
check("no Tk callback error", not errors, "\n".join(errors)[-600:])
root.destroy()

passed = sum(row.startswith("PASS") for row in results)
results.append(f"{passed}/{len(results)} passed")
print(results[-1])
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as handle:
    handle.write("\n".join(results) + "\n")
sys.exit(0 if passed == len(results) - 1 else 1)
