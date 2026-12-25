"""E2E harness: terrain and note icons on a RhinoData bookmark row (#45). Checks and blind spots: note.md.

Run from the plugin folder, screen clear, hands off ~40 s:  python rs_e2etest/note_e2e.py
Writes rs_e2etest/out/<harness>/report.txt and rows.png. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the live db is copied in
with sqlite3's backup API, read only. Real mouse clicks (mouse_event) and key presses
(keybd_event) into the real window; Tk runs on the main thread, this driver on another.
"""

import ctypes
import os
import e2eout
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import types

sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
LIVE_DB = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter", "db", "rhinospotter.db")
OUT = e2eout.fresh(__file__)
DATA = os.path.join(OUT, "localappdata")
SYSTEM, BODY, LOC = "Aramo", "Aramo AB 1 a", 11
OTHER_LOC = 7                       # another location on BODY with bookmarks
NOTE = "max 5 rigs here"

os.makedirs(os.path.join(DATA, "RhinoSpotter", "db"))
src = sqlite3.connect(f"file:{LIVE_DB}?mode=ro", uri=True)
dst = sqlite3.connect(os.path.join(DATA, "RhinoSpotter", "db", "rhinospotter.db"))
src.backup(dst)
src.close()
dst.close()
os.environ["LOCALAPPDATA"] = DATA
sys.path.insert(0, PLUGIN)
sys.path.insert(0, os.path.join(PLUGIN, "rs_uicheck"))

import tkinter as tk                                     # noqa: E402

from PIL import ImageGrab                                # noqa: E402

import run as uicheck                                    # noqa: E402  foreign_windows()
from rs_core import cards, coverage, database, palette, share, spotcard   # noqa: E402
from rs_ui import main, scan                             # noqa: E402

assert database.PATH.startswith(DATA), database.PATH
u = ctypes.WinDLL("user32")
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def on_tk(function):
    done, out = threading.Event(), []

    def call():
        try:
            out.append(function())
        finally:
            done.set()
    root.after(0, call)
    done.wait(10)
    return out[0] if out else None


def fresh():
    """The target bookmark as the db holds it now."""
    return next(r for r in cards.for_system(SYSTEM) if r["id"] == target["id"])


def row_buttons():
    """(terrain, note, edit) Buttons of the target row, left to right; window px boxes."""
    def read():
        row = scan._rows[scan._key(target)]
        buttons = sorted((w for w in row.winfo_children() if isinstance(w, tk.Button)),
                         key=lambda w: w.winfo_rootx())
        return [(w, (w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height())) for w in buttons]
    return on_tk(read)


def click_at(box):
    x, y, w, h = box
    if uicheck.foreign_windows(x, y, x + w, y + h):
        raise RuntimeError(f"another window covers {box}: clear the screen")
    u.SetCursorPos(x + w // 2, y + h // 2)
    time.sleep(0.05)
    u.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    u.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.5)
    on_tk(lambda: scan._window.update_idletasks())     # pending redraw done before any grab
    time.sleep(0.1)


def click(index):
    """Real left click on row button `index` (0 terrain, 1 note, 2 Edit), after pending layout:
    a fold restores the list's scroll after idle and moves the rows."""
    on_tk(lambda: scan._window.update_idletasks())
    time.sleep(0.3)
    click_at(row_buttons()[index][1])


def key(vk, up_only=False):
    u.keybd_event(vk, 0, 0, 0)
    u.keybd_event(vk, 0, 0x0002, 0)
    time.sleep(0.03)


def type_text(text):
    for char in text:
        key(0x20 if char == " " else ord(char.upper()))
    time.sleep(0.2)


def colour_of(index):
    """Nearest of MUTED / ACCENT / GOLD / ALERT by hue (r, g, b over their sum) to the
    brightest 3 % pixels of row button `index`, from a screen grab. Hue, not RGB distance:
    icons.image() shades a colour down to 35 %, and a shaded ACCENT (117, 179, 204) lies
    nearer MUTED (124, 149, 184) by RGB distance."""
    x, y, w, h = row_buttons()[index][1]
    box = tuple(int(v * ratio) for v in (x, y, x + w, y + h))
    pixels = sorted(ImageGrab.grab(bbox=box).convert("RGB").getdata(), key=sum, reverse=True)
    top = pixels[:max(1, len(pixels) * 3 // 100)]
    mean = [sum(p[k] for p in top) / len(top) for k in range(3)]

    def hue(rgb):
        return [c / (sum(rgb) or 1) for c in rgb]

    named = {"MUTED": palette.MUTED, "ACCENT": palette.ACCENT,
             "GOLD": palette.GOLD, "ALERT": palette.ALERT}
    return min(named, key=lambda n: sum((a - b) ** 2 for a, b in zip(hue(mean), hue(palette.rgb(named[n])))))


def dialog(title):
    return on_tk(lambda: next((w for w in scan._window.winfo_children()
                               if isinstance(w, tk.Toplevel) and w.title() == title), None))


def dialog_button(box, text):
    def read():
        for w in walk(box):
            if isinstance(w, tk.Button) and w.cget("text") == text:
                return (w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height())
    return on_tk(read)


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def card_texts():
    return on_tk(lambda: [str(w.cget("text")) for w in walk(scan._panes["card"]) if isinstance(w, tk.Label)])


def buttons_inside(detail=False):
    """True when the card's Guide me there and Share bookmark buttons (9.1.0: the two left) end inside the window."""
    def read():
        bottom = scan._window.winfo_rooty() + scan._window.winfo_height()
        found = [(w.cget("text"), w.winfo_rooty() + w.winfo_height(), bottom) for w in walk(scan._panes["card"])
                 if isinstance(w, tk.Button) and w.cget("text") in
                 ("Guide me there", "Stop the arrow", "Share bookmark", "Mark depleted", "Set active",
                  "Copy coords", "Delete")]
        return found if detail else (len(found) == 2 and all(end <= bottom for _, end, bottom in found))
    return on_tk(read)


def body():
    try:
        u.SetForegroundWindow(int(on_tk(lambda: scan._window.wm_frame()), 16))
        time.sleep(0.4)

        # 1 start state
        record = fresh()
        check("1 precondition: target has no terrain and no note",
              not record.get("terrain") and not record.get("note"), repr((record.get("terrain"), record.get("note"))))
        got = (colour_of(0), colour_of(1))
        check("1 terrain '?' and note drawn MUTED", got == ("MUTED", "MUTED"), repr(got))

        # 2 terrain cycle by real clicks; no _draw: rail and middle frames are the same widgets after
        panes = on_tk(lambda: (str(scan._panes["rail"]), str(scan._panes["middle"])))
        seen = []
        for want, colour in (("flat", "ACCENT"), ("hills", "ACCENT"), ("rough", "ALERT"),
                             (None, "MUTED"), ("flat", "ACCENT")):
            click(0)
            got = fresh().get("terrain")
            seen.append((got, colour_of(0)))
            check(f"2 click -> terrain {want}", seen[-1] == (want, colour), repr(seen[-1]))
        check("2 icon clicks redraw no pane: rail and middle kept",
              on_tk(lambda: (str(scan._panes["rail"]), str(scan._panes["middle"]))) == panes)
        check("2 card readings line says flat ground", any("flat ground" in t for t in card_texts()))
        check("2 status line names it", "terrain flat ground" in scan._state.get("status", ""),
              repr(scan._state.get("status")))

        # 3 note: type, Save
        click(1)
        box = dialog("Note")
        check("3 note click opens the Note window", box is not None)
        type_text(NOTE)
        click_at(dialog_button(box, "Save"))
        check("3 Save stores the typed note", fresh().get("note") == NOTE, repr(fresh().get("note")))
        got = colour_of(1)
        check("3 note icon GOLD with a note", got == "GOLD", got)
        texts = card_texts()
        check("3 card line: terrain and note", f"flat ground  ·  {NOTE}" in texts, repr(texts[-8:]))
        check("3 card buttons inside the window", buttons_inside(), repr(buttons_inside(detail=True)))
        check("3 window closed", dialog("Note") is None)

        # 4 Esc keeps the note
        click(1)
        type_text(" xx")
        key(0x1B)
        time.sleep(0.4)
        check("4 Esc closes, note unchanged", dialog("Note") is None and fresh().get("note") == NOTE,
              repr(fresh().get("note")))

        # 5 600 chars cut to NOTE_MAX
        click(1)
        box = dialog("Note")
        on_tk(lambda: next(w for w in walk(box) if isinstance(w, tk.Text)).insert("end", " " + "y" * 600))
        click_at(dialog_button(box, "Save"))
        check(f"5 note kept to {cards.NOTE_MAX} chars", len(fresh().get("note") or "") == cards.NOTE_MAX,
              len(fresh().get("note") or ""))
        line = next((t for t in card_texts() if t.startswith("flat ground  ·  ")), "")
        check("5 long note: one card line ending '...'", line.endswith("...") and "\n" not in line, repr(line))
        check("5 card buttons inside the window with a long note", buttons_inside(),
              repr(buttons_inside(detail=True)))

        # 6 empty + Save removes it: Ctrl+A (Tk <<SelectAll>> on Windows), Delete
        click(1)
        u.keybd_event(0x11, 0, 0, 0)
        key(0x41)
        u.keybd_event(0x11, 0, 0x0002, 0)
        key(0x2E)
        click_at(dialog_button(dialog("Note"), "Save"))
        check("6 emptied note removed", not fresh().get("note"), repr(fresh().get("note")))
        got = colour_of(1)
        check("6 note icon MUTED again", got == "MUTED", got)
        check("6 card line back to the terrain alone", "flat ground" in card_texts()
              and not any(NOTE in t for t in card_texts()), repr(card_texts()[-8:]))

        # 7 Edit dialog save and Mark depleted keep terrain + note
        click(1)
        type_text(NOTE)
        click_at(dialog_button(dialog("Note"), "Save"))
        record = fresh()
        on_tk(lambda: scan._save_edit(tk.Toplevel(root), record, record.get("commodity"), "3", "", "",
                                      str(record.get("location_index")), record.get("terrain"),
                                      record.get("note")))
        after = fresh()
        check("7 Edit save keeps terrain and note", (after.get("terrain"), after.get("note"), after.get("rigs"))
              == ("flat", NOTE, 3), repr((after.get("terrain"), after.get("note"), after.get("rigs"))))
        cards.set_depleted(after, True)
        on_tk(scan._draw)
        after = fresh()
        check("7 Mark depleted keeps terrain and note", (after.get("terrain"), after.get("note")) == ("flat", NOTE),
              repr((after.get("terrain"), after.get("note"))))
        cards.set_depleted(after, False)
        on_tk(scan._draw)

        # 8 share: terrain travels, note does not; 7.3.0 decode() takes the new code
        code = share.encode(fresh())
        _, spot = share.decode(code)
        check("8 shared code carries terrain flat, no note", spot.get("terrain") == "flat" and "note" not in spot,
              repr({k: spot.get(k) for k in ("terrain", "note")}))
        old = types.ModuleType("share_730")
        exec(subprocess.run(["git", "show", "v7.3.0:rs_core/share.py"], cwd=PLUGIN, capture_output=True,
                            text=True, encoding="utf-8").stdout, old.__dict__)
        decoded = old.decode(code)
        check("8 7.3.0 decode() accepts it, terrain dropped", decoded is not None and "terrain" not in decoded[1])
        bad = share.encode(dict(fresh(), terrain="lava"))
        check("8 terrain outside cards.TERRAINS refused on import", share.decode(bad) is None)

        # 9 Est. left: no ' left', '≈' in one column, not cut; row order terrain, note, Edit
        def cells():
            out = []
            for row in scan._rows.values():
                # The last label with '≈': Est. left; Worth before it carries one too (9.1.0).
                left = [w for w in row.winfo_children()
                        if isinstance(w, tk.Label) and "≈" in str(w.cget("text"))]
                if left:
                    w = left[-1]
                    out.append((str(w.cget("text")), w.winfo_rootx(), w.winfo_reqwidth() - w.winfo_width()))
            return out
        found = on_tk(cells)
        check("9 Est. left cells drop ' left'", found and not any(t.endswith("left") for t, _, _ in found),
              repr([t for t, _, _ in found][:3]))
        check("9 '≈' at one x on every row", len({t.index("≈") for t, _, _ in found}) == 1
              and len({x for _, x, _ in found}) == 1)
        check("9 no Est. left cell cut at the default size", all(c <= 0 for _, _, c in found),
              repr(max(c for _, _, c in found)))
        order = [w.cget("text") or "icon" for w, _ in row_buttons()]
        check("9 row ends terrain, note, guide arrow", order[-3:] == ["icon"] * 3, repr(order))

        # 10 reopen: state read back from the db
        on_tk(lambda: scan._window.destroy())
        on_tk(lambda: scan.show(root, main._register, main._sheet, None, variable=tk.StringVar(),
                                materials=(main.ALL_MATERIALS,), here=BODY, location=LOC))
        on_tk(lambda: scan._window.geometry("+0+0"))
        on_tk(lambda: scan._pick_record(fresh()))
        time.sleep(0.8)
        got = (colour_of(0), colour_of(1))
        check("10 reopened: terrain ACCENT, note GOLD", got == ("ACCENT", "GOLD"), repr(got))

        # 11 fold: middle pane only; the card only when its bookmark is folded away
        target = scan._key(fresh())
        rail = on_tk(lambda: str(scan._panes["rail"]))
        card_first = on_tk(lambda: str(scan._panes["card"].winfo_children()[0]))
        on_tk(lambda: scan._fold(BODY, OTHER_LOC))
        check("11 fold another location: rail and card kept",
              on_tk(lambda: (str(scan._panes["rail"]), str(scan._panes["card"].winfo_children()[0])))
              == (rail, card_first))
        check("11 the picked row still drawn", on_tk(lambda: target in scan._rows))
        on_tk(lambda: scan._fold(BODY, LOC))
        check("11 fold the picked location: card shows another bookmark, rail kept",
              on_tk(lambda: (scan._panes["picked"] != target, str(scan._panes["rail"]) == rail)) == (True, True))
        on_tk(lambda: scan._fold(BODY, LOC))
        on_tk(lambda: scan._fold(BODY, OTHER_LOC))
        check("11 unfolded again: card back on the picked bookmark",
              on_tk(lambda: (scan._panes["picked"], target in scan._rows)) == (target, True))
        check("11 status line still there", on_tk(lambda: scan._status_label.winfo_exists()))
        check("11 every refresh_mined label still on screen",
              on_tk(lambda: all(label.winfo_exists() for _, label, _ in scan._spent_labels)))

        # 12 a full _draw (journal event) while the note window is open: the window stays (8.2.6), Esc
        # closes it, the note unchanged
        before = fresh().get("note")
        click(1)
        box = dialog("Note")
        check("12 note window open", box is not None, repr([b for _, b in row_buttons()]))
        on_tk(scan._draw)
        check("12 a redraw keeps it open", dialog("Note") is not None)
        on_tk(lambda: scan.show(root, main._register, main._sheet, None, variable=tk.StringVar(),
                                materials=(main.ALL_MATERIALS,), here=BODY, location=LOC))     # the hotkey
        time.sleep(0.5)
        type_text("xyz")
        typed = on_tk(lambda: next(w for w in walk(box) if isinstance(w, tk.Text)).get("1.0", "end"))
        check("12 keys still go into the note after the RhinoData hotkey", "xyz" in typed.lower(), repr(typed))
        key(0x1B)
        time.sleep(0.3)
        check("12 Esc closes it, note unchanged", dialog("Note") is None and fresh().get("note") == before,
              repr(fresh().get("note")))

        # artifact: after the pending redraw, else the grab can catch a half-built middle pane
        on_tk(lambda: scan._window.update_idletasks())
        time.sleep(0.5)
        x, y = on_tk(lambda: (scan._window.winfo_rootx(), scan._window.winfo_rooty()))
        w, h = on_tk(lambda: (scan._window.winfo_width(), scan._window.winfo_height()))
        if uicheck.foreign_windows(x, y, x + w, y + h):
            check("artifact: window not covered", False)
        else:
            ImageGrab.grab(bbox=tuple(int(v * ratio) for v in (x, y, x + w, y + h))).save(
                os.path.join(OUT, "rows.png"))
    except Exception:
        check("harness ran to the end", False, traceback.format_exc())
    finally:
        root.after(0, root.destroy)


coverage.clear_old_textures = lambda: None
scan.spotmark.read_status = lambda: {}
main.start(PLUGIN)
root = tk.Tk()
root.withdraw()
ratio = ImageGrab.grab().width / root.winfo_screenwidth()
errors = []
root.report_callback_exception = lambda *exc: errors.append("".join(traceback.format_exception(*exc)))
main.journal_entry("CMDR Test", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
target = next((r for r in cards.for_system(SYSTEM)
               if r.get("planet_name") == BODY and r.get("location_index") == LOC), None)
if target is None:
    sys.exit(f"the live db has no bookmark on {BODY} loc {LOC}")
for key_ in ("terrain", "note"):          # a live db that already has them: start clean
    if target.get(key_):
        spotcard.save(cards.edited(target, {key_: None}), id=target["id"])
window = scan.show(root, main._register, main._sheet, None, variable=tk.StringVar(),
                   materials=(main.ALL_MATERIALS,), here=BODY, location=LOC)
window.geometry("+0+0")
scan._pick_record(target)
window.lift()
for _ in range(30):
    root.update()
    time.sleep(0.03)
threading.Thread(target=body, name="e2e-driver", daemon=True).start()
root.mainloop()

check("no Tk callback exception", not errors, "\n".join(errors)[-600:])
lines = [f"{'PASS' if ok else 'FAIL'} {name}" + (f"  [{detail}]" if detail else "") for name, ok, detail in results]
passed = sum(ok for _, ok, _ in results)
lines.append(f"{passed}/{len(results)} passed  ->  {OUT}")
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
print("\n".join(lines))
sys.exit(0 if passed == len(results) else 1)
