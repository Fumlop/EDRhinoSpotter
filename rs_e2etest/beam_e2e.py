"""E2E harness: rig beam, greyed button, note in Edit, narrow window. Checks and blind spots: beam.md.

Run from the plugin folder:  python rs_e2etest/beam_e2e.py
Writes rs_e2etest/out/<harness>/report.txt and beam-*.png. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db holds one made-up bookmark.
"""

import os
import e2eout
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = e2eout.fresh(__file__)
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.environ["LOCALAPPDATA"] = OUT
sys.path.insert(0, PLUGIN)
sys.stdout.reconfigure(encoding="utf-8")

import tkinter as tk                                                # noqa: E402

from rs_core import (cards, coverage, database, deposit, medal, palette, paths, shade,  # noqa: E402
                     spotcard)
from rs_ui import main, minimap, scan, widgets                      # noqa: E402
import uipress                                                      # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, BODY = "E2E Beam", "E2E Beam 1 a"
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def luminance(colour):
    parts = [v / 255 for v in colour]
    parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def key(widget, name):
    widget.focus_force()
    root.update()
    widget.event_generate(f"<Key-{name}>")
    root.update()


def beam_checks(beam, words):
    """Mouse, drag and keys on the panel's beam."""
    rigs = main._rigs
    got = []
    for n in range(1, deposit.MAX_RIGS + 1):
        rigs.set("")
        uipress.rig(beam, n)
        got.append(rigs.get())
    check("1 a press on each bar sets its number", got == [str(n) for n in range(1, 7)], got)
    uipress.rig(beam, 6)
    check("1 the same bar again clears", rigs.get() == "", repr(rigs.get()))

    uipress.rig(beam, 1, to=5)
    check("2 drag from 1 to 5", rigs.get() == "5", repr(rigs.get()))
    uipress.rig(beam, 5, to=2)
    check("2 drag back from 5 to 2", rigs.get() == "2", repr(rigs.get()))
    for x, want in ((-40, "1"), (900, "6")):
        beam.event_generate("<ButtonPress-1>", x=uipress.bar_x(3), y=10)
        beam.event_generate("<B1-Motion>", x=x, y=10)
        beam.event_generate("<ButtonRelease-1>", x=x, y=10)
        check(f"2 drag to {x} px ends at {want}", rigs.get() == want, repr(rigs.get()))

    check("3 Tab reaches the beam", str(beam.cget("takefocus")) == "1", beam.cget("takefocus"))
    rigs.set("")
    for name, want in (("Right", "1"), ("Right", "2"), ("Left", "1"), ("Left", ""), ("Left", ""),
                       ("End", "6"), ("Right", "6"), ("4", "4"), ("7", "4"), ("x", "4"), ("0", ""),
                       ("3", "3"), ("Delete", "")):
        before = rigs.get()
        key(beam, name)
        check(f"3 key {name} on {before or 'none'}: {want or 'none'}", rigs.get() == want,
              repr(rigs.get()))

    seen = []
    for n in range(deposit.MAX_RIGS + 1):
        rigs.set(str(n) if n else "")
        root.update()
        seen.append((words.cget("text"), main._frame.winfo_reqwidth()))
    check("4 the count in words",
          [text for text, _w in seen] == ["not set", "1 rig", "2 rigs", "3 rigs", "4 rigs",
                                          "5 rigs", "6 rigs"], seen)
    check("4 one width for every count", len({width for _t, width in seen}) == 1, seen)


def button_checks():
    """The greyed Bookmark: nothing runs, its word readable."""
    pressed = []
    button = widgets.button(root, "Bookmark", lambda: pressed.append(1))
    button.pack()
    button.config(look="main", state="disabled")
    root.update()
    button.invoke()
    button.event_generate("<ButtonPress-1>", x=5, y=5)
    button.event_generate("<ButtonRelease-1>", x=5, y=5)
    key(button, "Return")
    check("5 greyed: click, Return and invoke run nothing", not pressed, pressed)
    face = shade.face(90, 26, palette.RULE, "off").getpixel((45, 13))
    ratio = contrast(palette.rgb(widgets.DIM), face)
    check("5 greyed: its word 3:1 or more on its face", ratio >= 3, f"{ratio:.1f}:1")
    for look, rim in (("plain", widgets.EDGE), ("main", palette.ACCENT), ("picked", palette.ACCENT)):
        ratio = min(contrast((255, 255, 255), shade.face(90, 26, rim, look).getpixel((45, y)))
                    for y in range(3, 23))
        check(f"5 {look}: white 4.5:1 or more over the whole face", ratio >= 4.5, f"{ratio:.1f}:1")
    # A picked chip (widgets.chips): filled in its colour, the word in BG. Every chip colour.
    for rim in (palette.ACCENT, palette.ALERT):
        ratio = min(contrast(palette.rgb(palette.BG),
                             shade.face(90, 26, rim, "filled").getpixel((45, y)))
                    for y in range(3, 23))
        check(f"5 filled {rim}: BG 4.5:1 or more over the whole face", ratio >= 4.5, f"{ratio:.1f}:1")
    button.config(state="normal")
    button.invoke()
    key(button, "Return")
    check("5 on again: invoke and Return run it", len(pressed) == 2, pressed)
    button.destroy()


def stored():
    return cards.for_system(SYSTEM)[0]


def in_edit(steps):
    """The Edit window of the bookmark; steps(box) runs while it is open."""
    def run():
        box = next((w for w in scan._window.winfo_children() if isinstance(w, tk.Toplevel)
                    and w.title() == "Edit bookmark"), None)
        if box is None or box.grab_current() is not box:
            root.after(20, run)
            return
        try:
            steps(box)
        except Exception:
            check("the Edit window's steps ran to their end", False, traceback.format_exc())
        if box.winfo_exists():
            box.destroy()

    root.after(20, run)
    scan._edit_bookmark(stored())
    root.update()


def edit_checks():
    def long_note(box):
        note = next(w for w in uipress.walk(box) if isinstance(w, tk.Text))
        check("6 Edit shows the note", note.get("1.0", "end").strip() == "first", note.get("1.0", "end"))
        note.delete("1.0", "end")
        note.insert("1.0", "ridge")
        key(note, "Return")
        check("6 Enter in the note: a new line, the window stays",
              box.winfo_exists() and note.get("1.0", "end").startswith("ridge\n"))
        note.insert("end", "x" * 300)
        uipress.rig(uipress.rays(box), 6)
        uipress.chip(box, "Rough").invoke()
        next(w for w in uipress.walk(box) if isinstance(w, tk.Button)
             and w.cget("text") == "Save").invoke()

    def no_note(box):
        next(w for w in uipress.walk(box) if isinstance(w, tk.Text)).delete("1.0", "end")
        key(uipress.chip(box, "Rough"), "Escape")
        check("6 Esc closes the window", not box.winfo_exists())

    def emptied(box):
        next(w for w in uipress.walk(box) if isinstance(w, tk.Text)).delete("1.0", "end")
        box.focus_force()
        root.update()
        box.event_generate("<Return>")

    in_edit(long_note)
    now = stored()
    check("6 saved: the note cut to 200, 6 rigs, too rough",
          (len(now["note"]), now["rigs"], now["terrain"]) == (cards.NOTE_MAX, 6, "rough"),
          (now["note"], now["rigs"], now["terrain"]))
    in_edit(no_note)
    check("6 Esc saves nothing", stored().get("note") == now["note"], stored().get("note"))
    in_edit(emptied)
    check("6 Enter outside the note saves; an empty note is removed", not stored().get("note"),
          stored().get("note"))


def width_checks():
    """The panel above the list, in both orders."""
    # 9.1.1: the panel sits beside the card in the six-row order of the standalone's, Bookmark
    # beside Location (grid row 1), at any width.
    for width in (scan.MIN_WIDTH, 1500, scan.MIN_WIDTH):
        scan._window.geometry(f"{width}x760")
        for _ in range(3):
            root.update()
        dock = main._docked["frame"]
        row = main._docked["card"].master
        check(f"7 window {width} px: six rows, Bookmark beside Location",
              not hasattr(dock, "cells") and int(row.grid_info().get("row", -1)) == 1,
              f"pane {dock.winfo_width()} px, {row.grid_info()}")
        edge = dock.winfo_rootx() + dock.winfo_width()
        fields = [main._docked["card"], uipress.rays(dock), *uipress.chips(dock, "Low", "Med", "High",
                                                                          "Empty").buttons.values()]
        ends = [w.winfo_rootx() + w.winfo_width() for w in fields]
        whole = all(w.winfo_width() >= w.winfo_reqwidth() for w in fields)
        check(f"7 window {width} px: Bookmark, beam and Amount whole and inside the pane",
              whole and max(ends) <= edge, (ends, edge))


class Config(dict):
    """EDMC's config as far as the panel reads it."""
    def get_bool(self, name, default=False):
        return self.get(name, default)

    get_str = get_int = get_bool

    def get_list(self, name, default=None):
        return self.get(name, default if default is not None else [])

    def set(self, name, value):
        self[name] = value

    def delete(self, name, suppress=False):
        self.pop(name, None)


minimap.config = main.config = Config({minimap.PANEL_KEY: True})
paths.journal_dir = lambda: OUT
coverage.clear_old_textures = lambda: None
main.start(PLUGIN)
main.journal_entry("E2E", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
root = tk.Tk()
root.geometry("+20+20")

try:
    spotcard.save({"system": SYSTEM, "planet_name": BODY, "location_index": 3, "commodity": "Monazite",
                   "rigs": 2, "latitude": 10.0, "longitude": 20.0, "planet_radius": 1_500_000.0,
                   "marked_at": "2026-12-01T10:00:00+00:00", "note": "first"})
    main.build(root).pack()
    root.update()
    beam = uipress.rays(main._frame)
    words = next(w for w in beam.master.winfo_children() if w is not beam)
    beam_checks(beam, words)
    button_checks()

    main.open_scan()
    root.update()
    main._rigs.set("")
    copy = uipress.rays(main._docked["frame"])
    uipress.rig(copy, 5)
    root.update()
    check("8 a press on the copy in RhinoData: its own variable, EDMC's panel untouched (9.1.0)",
          main._docked["variables"]["rigs"].get() == "5" and main._rigs.get() == ""
          and words.cget("text") == "not set", words.cget("text"))
    edit_checks()
    width_checks()
    for n in (0, 3, 6):
        shade.beam(n, 6, medal.colour(n) or palette.ACCENT).save(os.path.join(OUT, f"beam-{n}.png"))
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if not ok else "")
         for name, ok, detail in results]
lines.append(f"{sum(ok for _n, ok, _d in results)}/{len(results)} passed")
print("\n".join(lines))
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
sys.exit(0 if all(ok for _n, ok, _d in results) else 1)
