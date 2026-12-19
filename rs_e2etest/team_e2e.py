"""E2E harness: team bookmarks in the RhinoData window and Settings (8.1.0, #51, #52). Checks and blind spots: team.md.

Run from the plugin folder, screen clear, hands off ~30 s:  python rs_e2etest/team_e2e.py
Writes rs_e2etest/out/<harness>/report.txt and card.png. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the live db is copied in with
sqlite3's backup API, read only. Real clicks (mouse_event) into the real window; Windows
message boxes answered with a real click on their button. Tk runs on the main thread, this driver on another.
"""

import ctypes
import json
import os
import e2eout
import sqlite3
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


class Config:
    """EDMC's config: every getter returns its default; set() keeps the value."""

    def __init__(self):
        self.values = {}

    def set(self, key, value):
        self.values[key] = value

    def __getattr__(self, name):
        return lambda key, default=None: self.values.get(key, default)


# EDMC's Settings widgets, as plain tk: rs_ui.upload.prefs() draws its rows only when myNotebook imports.
sys.modules["myNotebook"] = types.SimpleNamespace(Frame=tk.Frame, Label=tk.Label, Checkbutton=tk.Checkbutton,
                                                  Button=tk.Button, Entry=tk.Entry)
sys.modules["config"] = types.SimpleNamespace(config=Config())

from PIL import ImageGrab                                # noqa: E402

import run as uicheck                                    # noqa: E402  foreign_windows()
import rs_ui.upload                                      # noqa: E402
from rs_core import cards, coverage, database, spotcard, team   # noqa: E402
from rs_ui import main, pages, scan                             # noqa: E402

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


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def press(box):
    """Real left click at the centre of window px `box`; no wait on Tk (a message box may block it)."""
    x, y, w, h = box
    if uicheck.foreign_windows(x, y, x + w, y + h):
        raise RuntimeError(f"another window covers {box}: clear the screen")
    u.SetCursorPos(x + w // 2, y + h // 2)
    time.sleep(0.05)
    u.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    u.mouse_event(0x0004, 0, 0, 0, 0)


YES, NO, OK = 6, 7, 1        # message box button ids (IDYES, IDNO, IDOK): language-independent


def answer(title, button, timeout=5.0):
    """Wait for the Windows message box `title`, real click on its `button`. Its text, or None when none came."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        hwnd = u.FindWindowW("#32770", title)
        # A box that is closing is found too: wait for one with this button. An OK-only box may use id 2.
        item = hwnd and (u.GetDlgItem(hwnd, button) or (button == OK and u.GetDlgItem(hwnd, 2)))
        if item and u.IsWindowVisible(item):
            text = []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def child(h, _):
                buf = ctypes.create_unicode_buffer(512)
                u.GetWindowTextW(ctypes.c_void_p(h), buf, 512)
                if buf.value:
                    text.append(buf.value)
                return True
            u.EnumChildWindows(hwnd, child, 0)
            u.SetForegroundWindow(hwnd)
            time.sleep(0.2)
            rect = (ctypes.c_long * 4)()
            u.GetWindowRect(item, rect)
            press((rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]))
            time.sleep(0.5)
            return " | ".join(text)
        time.sleep(0.1)
    return None


def box_of(widget):
    return (widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height())


def card_texts():
    return on_tk(lambda: [str(w.cget("text")) for w in walk(scan._panes["card"]) if isinstance(w, tk.Label)])


def card_button(text):
    return on_tk(lambda: next((w for w in walk(scan._panes["card"])
                               if isinstance(w, tk.Button) and w.cget("text") == text), None))


def pick(record):
    on_tk(lambda: scan._pick_record(record))
    on_tk(lambda: scan._window.update_idletasks())
    time.sleep(0.4)


def plant(name, lat_off, marked, **fields):
    """A team bookmark beside the target, on BODY loc LOC. Its id."""
    spot = {key: target.get(key) for key in ("system", "system_address", "planet_name", "body_id", "planet_radius",
                                             "location_index", "density", "amount")}
    spot.update(commodity="Platinum", latitude=target["latitude"] + lat_off, longitude=target["longitude"],
                rigs=6, marked_at=marked, team=True, commander=name, **fields)
    return spotcard.save(spot)


def body():
    try:
        u.SetForegroundWindow(int(on_tk(lambda: scan._window.wm_frame()), 16))
        time.sleep(0.4)
        by_id = {r["id"]: r for r in cards.for_system(SYSTEM)}
        mate, gone, gone2, own = by_id[ids["mate"]], by_id[ids["gone"]], by_id[ids["gone2"]], by_id[target["id"]]
        live_team = by_id[ids["live"]]

        # 1 list: deleted-on-server rows last in the location, dimmed; header counts them
        def rows_of_loc():
            keys = {scan._key(r): name for name, r in (("mate", mate), ("live", live_team), ("gone", gone),
                                                       ("gone2", gone2), ("own", own))}
            found = [(row.winfo_rooty(), keys[k]) for k, row in scan._rows.items() if k in keys]
            return [name for _, name in sorted(found)]
        order = on_tk(rows_of_loc)
        check("1 deleted-on-server rows last in their location (6 rigs, would sort first)",
              len(order) == 5 and set(order[-2:]) == {"gone", "gone2"}, repr(order))
        dim = on_tk(lambda: {str(w.cget("fg")) for w in scan._rows[scan._key(gone)].winfo_children()
                             if isinstance(w, tk.Label) and "Plat" in str(w.cget("text"))})
        check("1 deleted-on-server row: material dimmed (MUTED)", dim == {str(scan.DIM)}, repr(dim))
        live = on_tk(lambda: {str(w.cget("fg")) for w in scan._rows[scan._key(live_team)].winfo_children()
                              if isinstance(w, tk.Label) and "Plat" in str(w.cget("text"))})
        worked = on_tk(lambda: {str(w.cget("fg")) for w in scan._rows[scan._key(mate)].winfo_children()
                                if isinstance(w, tk.Label) and "Plat" in str(w.cget("text"))})
        check("1 depleted team row (not deleted): material dimmed as before 8.1.0", worked == {str(scan.DIM)}, repr(worked))
        check("1 live team row (not deleted, not depleted): material in ACCENT", live == {str(scan.ACCENT)}, repr(live))
        header = on_tk(lambda: [str(w.cget("text")) for w in walk(scan._panes["middle"])
                                if isinstance(w, tk.Label) and "deleted on server" in str(w.cget("text"))])
        check("1 location line says '2 deleted on server'", any("2 deleted on server" in t for t in header), repr(header))

        # 2 card of a teammate's depleted bookmark: spotted by, depleted by
        pick(mate)
        texts = card_texts()
        check("2 team card: lines 'spotted by CMDR Mate' and 'depleted by CMDR Miner'",
              "spotted by CMDR Mate" in texts and "depleted by CMDR Miner" in texts, repr(texts[-6:]))
        wide = on_tk(lambda: [str(w.cget("text")) for w in walk(scan._panes["card"]) if isinstance(w, tk.Label)
                              and w.winfo_reqwidth() > scan._panes["card"].winfo_width()])
        check("2 no card line wider than the card", not wide, repr(wide))
        on_tk(lambda: scan._window.update_idletasks())
        time.sleep(0.4)
        x, y, w, h = on_tk(lambda: box_of(scan._panes["card"]))
        if uicheck.foreign_windows(x, y, x + w, y + h):
            check("artifact: card not covered", False)
        else:
            ImageGrab.grab(bbox=tuple(int(v * ratio) for v in (x, y, x + w, y + h))).save(os.path.join(OUT, "card.png"))

        # 3 own bookmark: no 'spotted by'; deleted one: the line and a live Guide button
        pick(own)
        check("3 own card: no 'spotted by'", not any("spotted by" in t for t in card_texts()), repr(card_texts()[-4:]))
        pick(gone)
        texts = card_texts()
        guide = card_button("Guide me there")
        check("3 deleted-on-server card: says where to remove it, Guide enabled",
              any(t.startswith("deleted on the team server - remove it:") and "Remove those" in t for t in texts) and guide is not None
              and on_tk(lambda: str(guide.cget("state"))) == "normal", repr(texts[-4:]))

        # 4 Delete on the card: Yes in the real dialog, server id on the hide list
        delete = card_button("Delete")
        press(on_tk(lambda: box_of(delete)))
        said = answer("Delete bookmark", NO)
        time.sleep(0.6)
        check("4 card Delete, No: asks first, bookmark stays, hide list empty",
              said is not None and ids["gone"] in {r["id"] for r in cards.for_system(SYSTEM)} and not team.hidden(),
              repr((said, team.hidden())))
        delete = card_button("Delete")
        press(on_tk(lambda: box_of(delete)))
        said = answer("Delete bookmark", YES)
        time.sleep(0.6)
        check("4 card Delete, Yes: bookmark gone, its server id 9102 on the hide list",
              said is not None and ids["gone"] not in {r["id"] for r in cards.for_system(SYSTEM)}
              and 9102 in team.hidden(), repr((said, team.hidden())))

        # 5 Settings: the two buttons, real clicks, real message boxes
        def settings():
            top = tk.Toplevel(root)
            top.geometry("+0+0")
            frame = tk.Frame(top)
            frame.pack()
            rs_ui.upload.prefs(pages.Page(frame, rs_ui.upload.nb), main._upload_core)
            top.update()
            return top, frame
        top, frame = on_tk(settings)

        def settings_button(text):
            return on_tk(lambda: box_of(next(w for w in walk(frame) if isinstance(w, tk.Button) and w.cget("text") == text)))
        u.SetForegroundWindow(int(on_tk(lambda: top.wm_frame()), 16))
        time.sleep(0.3)
        press(settings_button("Remove those deleted on the server"))
        asked = answer("Team bookmarks", NO)
        kept = ids["gone2"] in {r["id"] for r in cards.for_system(SYSTEM)}
        n = flagged + 1
        words = f"Remove {n} bookmark{'s' * (n > 1)} deleted on the team server?"
        check(f"5 Remove..., No: asks '{words}', nothing removed",
              asked and words in asked and kept, repr(asked))
        press(settings_button("Remove those deleted on the server"))
        asked = answer("Team bookmarks", YES)
        told = answer("Team bookmarks", OK)
        left = {r["id"] for r in cards.for_system(SYSTEM)}
        check(f"5 Remove..., Yes: '{n} removed.'; the flagged gone, the teammate's and own stay",
              told and f"{n} removed." in told and ids["gone2"] not in left and ids["mate"] in left
              and ids["live"] in left and target["id"] in left,
              repr(told))
        press(settings_button("Remove those deleted on the server"))
        none = answer("Team bookmarks", OK)
        check("5 Remove... with none left: says so", none and "No team bookmarks are deleted on the server." in none, repr(none))
        press(settings_button("Load team bookmarks again"))
        told = answer("Team bookmarks", OK)
        check("5 Load team bookmarks again: hide list emptied, says when", told and "download again after you press OK" in told
              and not team.hidden(), repr((told, team.hidden())))
        on_tk(top.destroy)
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
               if r.get("planet_name") == BODY and r.get("location_index") == LOC and r.get("latitude") is not None), None)
if target is None:
    sys.exit(f"the live db has no bookmark with coordinates on {BODY} loc {LOC}")
# The live db's own ones count with the two planted below, less the one deleted by hand in 3.
flagged = sum(bool(json.loads(data).get("deleted_on_server"))
              for data, in sqlite3.connect(database.PATH).execute("SELECT data FROM bookmarks"))
ids = {"mate": plant("CMDR Mate", 0.0004, "2026-12-13T09:00:00+00:00", server_id=9101, depleted_at="2026-12-13T10:00:00+00:00",
                     depleted_by="CMDR Miner"),
       "live": plant("CMDR Mate", 0.0016, "2026-12-13T09:03:00+00:00", server_id=9104),
       "gone": plant("CMDR Junk", 0.0008, "2026-12-13T09:01:00+00:00", server_id=9102, deleted_on_server=True),
       "gone2": plant("CMDR Junk", 0.0012, "2026-12-13T09:02:00+00:00", server_id=9103, deleted_on_server=True)}
database.changed()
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
