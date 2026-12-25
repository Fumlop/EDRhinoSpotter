"""E2E harness: the Note and Edit windows stay open with what was typed when RhinoData redraws
(8.2.6). Checks and blind spots: dialog_redraw.md.

Run from the plugin folder:  py -3.13 rs_e2etest/headless.py dialog_redraw
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
"""

import json
import os
import sqlite3
import sys
import traceback
import types

import e2eout

sys.stdout.reconfigure(encoding="utf-8")
PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = e2eout.fresh(__file__)
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)

import tkinter as tk                                                # noqa: E402

from rs_core import cards, coverage, database, update, upload, yields  # noqa: E402
from rs_ui import main, scan                                        # noqa: E402
import uipress  # noqa: E402

assert database.PATH.startswith(OUT), database.PATH
SYSTEM, ADDR, RADIUS = "E2E Dialog", 2_870_514_689_419, 1_200_000.0     # m
BODY = f"{SYSTEM} 1"
results, errors = [], []


def check(name, ok, detail=""):
    results.append(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail != "" else ""))
    print(results[-1], flush=True)


def plant(location):
    """A bookmark on BODY, one degree of latitude per location. Its record with id."""
    record = {"system": SYSTEM, "system_address": ADDR, "planet_name": BODY, "body_id": 1,
              "planet_radius": RADIUS, "latitude": 10.0 + location, "longitude": 20.0, "commodity": "Monazite",
              "rigs": 3, "amount": "High", "density": "Low", "location_index": location,
              "commander": "E2E Me", "marked_at": "2026-12-01T10:00:00+00:00"}
    with database.connect() as conn:
        row = database.write_bookmark(conn, record)
    database.changed()
    return dict(record, id=row)


def stored(record):
    with sqlite3.connect(database.PATH) as conn:
        return json.loads(conn.execute("SELECT data FROM bookmarks WHERE id = ?", (record["id"],)).fetchone()[0])


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def dialog(title):
    return next((w for w in scan._window.winfo_children()
                 if isinstance(w, tk.Toplevel) and w.title() == title), None)


def panes():
    """The frames in the window, and those of the heading: every _draw builds the heading anew."""
    tops = [w for w in scan._window.winfo_children()
            if type(w) is tk.Frame and w is not scan._dock and w is not getattr(scan._dock, "line", None)]
    heading = scan._panes.get("head")           # none without a body: all is built anew then
    return [str(w) for w in (*tops, *(heading.winfo_children()[:1] if heading else ()))]


def press(box, text):
    next(w for w in walk(box) if isinstance(w, tk.Button) and w.cget("text") == text).invoke()


def during(title, opener, steps):
    """opener() opens the modal window `title` and blocks; steps(box) runs meanwhile, then it is closed."""
    def run():
        box = dialog(title)
        if box is None or box.grab_current() is not box:        # grab_set is the opener's last step
            root.after(20, run)
            return
        try:
            steps(box)
        except Exception:
            check(f"steps of the {title} window ran to their end", False, traceback.format_exc())
        finally:
            if box.winfo_exists():
                box.destroy()
    root.after(20, run)
    opener()
    root.update()


def redrawn(name, box, text, typed, trigger):
    """trigger() redraws RhinoData: new panes, `box` still there and usable. Types one more word."""
    old = panes()
    trigger()
    root.update()
    new = panes()
    alive = bool(box.winfo_exists())
    check(f"{name}: RhinoData redrawn, one pane frame", len(new) == 1 + ("head" in scan._panes) and new != old, f"{old} -> {new}")
    check(f"{name}: window still open", alive)
    if not alive:
        return False
    got = text.get("1.0", "end-1c")
    check(f"{name}: text, cursor, focus and grab kept",
          got == typed[0] and text.index("insert") == f"1.{len(got)}" and box.focus_lastfor() is text
          and root.focus_get() is text and box.grab_current() is box,
          f"{got!r} {text.index('insert')} focus {root.focus_get()}")
    text.insert("insert", " more")
    typed[0] += " more"
    return True


def mark(record, **more):
    """The Bookmark press on the spot of `record`."""
    spot = {key: value for key, value in record.items() if key != "id"}
    main._render_card({**spot, **more}, main._card_token)


def ton(record):
    status = {"BodyName": BODY, "Latitude": record["latitude"], "Longitude": record["longitude"],
              "PlanetRadius": RADIUS, "Altitude": 0, "Flags": coverage.IN_SRV | 1 << 21, "Flags2": 0}
    if yields.TALLY.refined(status, SYSTEM, "Monazite") is None:
        raise RuntimeError("ton not counted")
    main._burst_over()


def jump(system):
    main.journal_entry("E2E", False, system, None,
                       {"event": "FSDJump", "StarSystem": system, "SystemAddress": ADDR}, {})


def spansh():
    scan._panes["body"] = None          # the picked body is another one: refresh_rail draws all
    scan.refresh_rail()


def open_window():
    jump(SYSTEM)
    scan._state["body"], scan._state["view"] = BODY, "bookmarks"
    scan.show(root, main._register, main._sheet, None, variable=tk.StringVar(),
              materials=(main.ALL_MATERIALS,), here=BODY, location=1)
    root.update()


def note_button(record):
    row = scan._rows[scan._key(record)]
    return sorted((w for w in row.winfo_children() if isinstance(w, tk.Button)), key=lambda w: w.winfo_rootx())[1]


def open_note(record):
    scan._pick_record(record)
    root.update()
    note_button(record).invoke()


def plugin_window():
    first = plant(1)
    open_window()

    def steps(box):
        text = next(w for w in walk(box) if isinstance(w, tk.Text))
        text.insert("insert", "half a note")
        text.focus_force()
        root.update()
        typed = ["half a note"]
        for name, trigger in (("1 Bookmark press", lambda: mark(first, rigs=6)),
                              ("2 first ton", lambda: ton(first)),
                              ("3 jump", lambda: jump("E2E Elsewhere")),
                              ("4 Spansh answer", spansh),
                              ("4 RhinoData hotkey", main.open_scan)):
            if not redrawn(name, box, text, typed, trigger):
                return
        cards.set_depleted(dict(stored(first), id=first["id"]), True)
        press(box, "Save")
        root.update()
        now = stored(first)
        check("5 Save after the redraws: note stored", now.get("note") == typed[0], repr(now.get("note")))
        check("5 rigs, tons and depleted mark that came meanwhile are kept",
              now["rigs"] == 6 and yields.totals(now) == {"Monazite": 1} and now.get("depleted_at") is not None,
              f"rigs {now['rigs']} yield {now.get('yield')} depleted {now.get('depleted_at')}")
    during("Note", lambda: open_note(first), steps)

    second = plant(2)
    jump(SYSTEM)
    scan._state["body"] = BODY
    scan._state["opened"].update({(BODY, 1), (BODY, 2)})
    scan.refresh()

    def cancel(box):
        text = next(w for w in walk(box) if isinstance(w, tk.Text))
        text.insert("insert", "not wanted")
        scan.refresh()
        root.update()
        check("6 still open after a redraw", bool(box.winfo_exists()))
        if box.winfo_exists():
            press(box, "Cancel")
        check("6 Cancel: no note stored", not stored(second).get("note"))
    during("Note", lambda: open_note(second), cancel)

    def renamed(box):
        text = next(w for w in walk(box) if isinstance(w, tk.Text))
        text.insert("insert", "other material")
        mark(second, commodity="Platinum")
        root.update()
        press(box, "Save")
        root.update()
        now = dict(stored(second), id=second["id"])
        check("6 material changed meanwhile: kept, note stored, its row still the picked one",
              (now["commodity"], now.get("note")) == ("Platinum", "other material")
              and scan._state["selected"] == scan._key(now) and scan._key(now) in scan._rows,
              f"{now['commodity']} {now.get('note')} {scan._state['selected']}")
        second.update(now)
    during("Note", lambda: open_note(second), renamed)

    def edit(box):
        beam = uipress.rays(box)
        while not beam.winfo_ismapped():        # Tk drops a press on a window not shown yet
            root.update()
        blank = beam.cget("image")
        uipress.rig(beam, 5)
        lit = beam.cget("image")
        mark(second, terrain="hills")
        root.update()
        check("7 Edit dialog still open after a redraw, entry kept",
              bool(box.winfo_exists()) and beam.cget("image") == lit != blank)
        if box.winfo_exists():
            press(box, "Save")
        now = stored(second)
        check("7 Edit saved, the terrain set meanwhile kept", (now["rigs"], now.get("terrain")) == (5, "hills"),
              f"{now['rigs']} {now.get('terrain')}")
    during("Edit bookmark", lambda: scan._edit_bookmark(dict(second)), edit)

    def close(box):
        scan._window.destroy()
        root.update()
        check("8 closing RhinoData closes the Note window", not box.winfo_exists())
    during("Note", lambda: open_note(dict(stored(second), id=second["id"])), close)


def standalone_window():
    """scan.host as standalone.py does: RhinoData in the root itself."""
    third = plant(3)
    scan.host(root, tk.Frame(root))
    root.deiconify()
    open_window()
    scan._state["opened"].add((BODY, 3))
    scan.refresh()
    settings = tk.Toplevel(root)
    settings.title("RhinoSpotter settings")

    def steps(box):
        text = next(w for w in walk(box) if isinstance(w, tk.Text))
        text.insert("insert", "standalone")
        text.focus_force()
        root.update()
        redrawn("9 standalone, refresh", box, text, ["standalone"], scan.refresh)
        check("9 standalone: Settings window still open", bool(settings.winfo_exists()))
        if box.winfo_exists():
            press(box, "Save")
        check("9 standalone: note stored", stored(third).get("note") == "standalone more", stored(third).get("note"))
    during("Note", lambda: open_note(third), steps)


coverage.clear_old_textures = lambda: None              # plugin folder, not under test
update.check_async = lambda callback: None              # no network
main.spansh.fetch_async = lambda *args: None            # no network
scan.spotmark.read_status = lambda: {}
upload.config = types.SimpleNamespace(get_str=lambda key, default="": default,
                                      get_bool=lambda key, default=False: default)
main.start(PLUGIN)
root = tk.Tk()
root.report_callback_exception = lambda *exc: errors.append("".join(traceback.format_exception(*exc)))
root.withdraw()
panel = tk.Toplevel(root)                               # EDMC's window
main.build(panel)
main._cancel_landed()
root.after(60_000, root.destroy)                         # a window that never opened: no endless wait
for part in (plugin_window, standalone_window):
    try:
        part()
    except Exception:
        check(f"{part.__name__} ran to its end", False, traceback.format_exc())
check("10 no Tk callback raised", not errors, "\n".join(errors))
try:
    root.destroy()
except tk.TclError:
    check("finished within 60 s", False)

failed = sum(line.startswith("FAIL") for line in results)
results.append(f"\n{len(results) - failed}/{len(results)} passed")
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as report:
    report.write("\n".join(results) + "\n")
print(results[-1])
sys.exit(1 if failed else 0)
