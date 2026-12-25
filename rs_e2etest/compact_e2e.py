"""E2E harness: compact EDMC panel (issue #34). Checks and blind spots: compact.md.

Run from the plugin folder:  python rs_e2etest/compact_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db starts empty.
"""

import json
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

from rs_core import coverage, database, paths            # noqa: E402
from rs_ui import main, minimap, scan                    # noqa: E402
import uipress  # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, BODY = "E2E Compact", "E2E Compact 1 a"
ON_GROUND = 0x200000 | 0x10

results = []
heights = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Config:
    """EDMC's config as far as minimap reads and writes it."""
    def __init__(self, **values):
        self.values = values

    def get_bool(self, key, default=False):
        return self.values.get(key, default)

    get_str = get_int = get_bool

    def get_list(self, key, default=None):
        return self.values.get(key, default if default is not None else [])

    def set(self, key, value):
        self.values[key] = value

    def delete(self, key, suppress=False):
        self.values.pop(key, None)


class Notebook:
    Frame, Label, Button, Checkbutton = tk.Frame, tk.Label, tk.Button, tk.Checkbutton

    @staticmethod
    def OptionMenu(master, variable, default, *values):
        return tk.OptionMenu(master, variable, default, *values)


class Upload:
    """main._upload_core as _set_upload_status reads it."""
    enabled = True
    progress = None


def status(flags):
    with open(os.path.join(JOURNALS, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump({"Flags": flags, "BodyName": BODY, "Latitude": 10.0, "Longitude": 20.0,
                   "Altitude": 0, "PlanetRadius": 1_500_000.0, "Heading": 0}, handle)


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.05)


def pump_until(until, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        if until():
            return True
        time.sleep(0.05)
    return False


def gridded(widget):
    return bool(widget.grid_info())


def height(label):
    root.update_idletasks()
    h = main._frame.winfo_reqheight()
    heights.append(f"{label}: {h} px")
    return h


GAP = (f"{main.RHINO_GAP} 0", f"({main.RHINO_GAP}, 0)")      # grid_info's padx, by Tk version


def line():
    """(status text or None, hint text or None): what the EDMC panel's line shows."""
    return (main._status.cget("text") if gridded(main._status) else None,
            main._hint_label.cget("text") if gridded(main._hint_label) else None)


def find(frame, kind, **match):
    stack = [frame]
    while stack:
        widget = stack.pop(0)
        if isinstance(widget, kind) and all(str(widget.cget(k)) == str(v) for k, v in match.items()):
            return widget
        stack.extend(widget.winfo_children())
    return None


paths.journal_dir = lambda: JOURNALS
coverage.clear_old_textures = lambda: None
config = Config()
minimap.config = config
minimap.nb = Notebook
main.config = config
main.start(PLUGIN)
main.journal_entry("E2E", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
root = tk.Tk()
root.withdraw()

try:
    main.build(root)
    status(0)
    root.update()
    version = f"Version {main.update.RUNNING}"
    rhino = find(main._frame, tk.Button, text="RhinoData")

    # 1. default on
    placed = [{k: str(v) for k, v in w.grid_info().items() if k != "in"} for w in main._hidden]
    check("1 key unset: panel_fields() True", minimap.panel_fields() is True)
    check("1 13 field widgets gridded",
          len(main._hidden) == 13 and all(gridded(w) for w in main._hidden),
          f"{sum(gridded(w) for w in main._hidden)}/{len(main._hidden)}")

    # 2. empty line takes no row
    main._set_status("")
    main._set_upload_status("")
    main._hint = ""
    main._show_line()
    full_empty = height("fields on, line empty")
    check("2 empty line: status and hint off the grid", line() == (None, None), repr(line()))
    main._set_status("x")
    full_one = height("fields on, one line")
    main._set_status("")
    check("2 one line adds height, empty adds none", full_one > full_empty, f"{full_empty} -> {full_one}")

    # 3. hint only
    main._refresh_hint()
    hint = main.SIGNS["next"][0] + main._hint if main._hint else ""
    check("3 hint only: hint label shows it, status off", hint and line() == (None, hint), repr(line()))
    full_hint = height("fields on, hint line")

    # 4. priority
    real_upload, main._upload_core = main._upload_core, Upload()
    main._set_upload_status("1 bookmarks uploaded")
    check("4 upload over hint", line() == ("\u2713 1 bookmarks uploaded", None), repr(line()))
    main._set_status("no scan window: E2E")
    check("4 status over upload", line() == ("no scan window: E2E", None), repr(line()))
    main._set_status("")
    check("4 status cleared: upload", line() == ("\u2713 1 bookmarks uploaded", None), repr(line()))
    said, failed = "2 team bookmarks received", "Upload failed - details in the EDMC log"
    main.UPLOAD_NOTE_S = 0.2
    for text, stays in ((said, False), (failed, True)):
        main._set_upload_status(text)
        shown = line()[0]
        pump(0.4)
        main._set_upload_status(text)
        check(f"4 '{text}' {'stays' if stays else 'gone'} after UPLOAD_NOTE_S, as polled every second",
              shown and text in shown and (line()[0] == shown if stays else line() == (None, hint)),
              f"{shown} -> {line()}")
    main._set_upload_status(" ".join(said.split()))
    check("4 the same words from the next download: shown again", line()[0] and said in line()[0], repr(line()))
    main.UPLOAD_NOTE_S = 60.0
    main._set_upload_status("Upload server unreachable - check the URL in Settings")
    check("4 an upload that failed: crossed, in ALERT",
          line()[0].startswith("\u2715 Upload server") and str(main._status.cget("fg")) == main.palette.ALERT,
          f"{line()} {main._status.cget('fg')}")
    main._set_upload_status("")
    check("4 upload cleared: hint", line() == (None, hint), repr(line()))

    # 5. uploads off
    Upload.enabled = False
    main._set_upload_status("1 bookmarks uploaded")
    check("5 uploads off: upload text not shown", line() == (None, hint), repr(line()))
    Upload.enabled = True

    # 6. note expiry
    main.NOTE_MS = 200
    main._note("E2E note")
    check("6 note shown", line() == ("\u2713 E2E note", None), repr(line()))
    pump(0.5)
    check("6 note cleared after NOTE_MS", line() == (None, hint), repr(line()))
    main._note("E2E note 2")
    main._set_status("E2E later status")
    pump(0.5)
    check("6 status written after a note survives its expiry", line() == ("E2E later status", None), repr(line()))
    main._set_status("")
    main._upload_core = real_upload

    # 7. setting off
    config.set(minimap.FIELDS_KEY, False)
    main.prefs_changed()
    root.update()
    check("7 setting off: 13 widgets off the grid", not any(gridded(w) for w in main._hidden),
          f"{sum(gridded(w) for w in main._hidden)} still gridded")
    check("7 RhinoData, version, count still gridded",
          gridded(rhino) and gridded(find(main._frame, tk.Label, text=version)) and gridded(main._scan_count))
    check("7 RhinoData at the left edge", rhino.winfo_x() == 0, f"x {rhino.winfo_x()}")
    check("7 RhinoData padx 0", str(rhino.grid_info().get("padx")) == "0", str(rhino.grid_info().get("padx")))
    compact = height("fields off, hint line")
    check("7 panel shorter than with fields", compact < full_hint, f"{compact} < {full_hint}")

    # 8. hidden Bookmark follows the ground
    status(ON_GROUND)
    check("8 hidden Bookmark goes normal on the ground",
          pump_until(lambda: str(main._card_button.cget("state")) == "normal", 2.5),
          str(main._card_button.cget("state")))

    # 9. RhinoData copy keeps its fields
    config.set(minimap.PANEL_KEY, True)
    main._set_status("E2E copy line")
    main.open_scan()
    scan._window.geometry("+-4000+-4000")
    pump(0.3)
    dock = main._docked.get("frame")
    spins = [w for w in (dock.winfo_children() if dock else []) if isinstance(w, tk.Spinbox)]
    beam = uipress.rays(dock) if dock else None
    check("9 copy: Location and Rigs gridded, Bookmark gridded",
          len(spins) == 1 and gridded(spins[0]) and beam is not None and gridded(beam.master)
          and gridded(main._docked["card"]), f"{len(spins)} spinboxes, beam {beam}")
    check("9 copy shows the same line",
          main._docked["status"].cget("text") == "E2E copy line" and gridded(main._docked["status"])
          and not gridded(main._docked["hint"]), repr(main._docked["status"].cget("text")))
    main._set_status("")
    check("9 copy line back to the hint", gridded(main._docked["hint"]) and not gridded(main._docked["status"])
          and main._docked["hint"].cget("text") == hint)
    scan._window.destroy()
    pump(0.2)

    # 10. RhinoData panel off or on: the EDMC fields follow FIELDS_KEY alone (9.1.0)
    config.set(minimap.PANEL_KEY, False)
    main.prefs_changed()
    check("10 scan panel off: EDMC fields stay as FIELDS_KEY says", not any(gridded(w) for w in main._hidden))
    config.set(minimap.PANEL_KEY, True)
    main.prefs_changed()
    check("10 scan panel on again: still hidden", not any(gridded(w) for w in main._hidden))

    # 11. setting on again
    config.set(minimap.FIELDS_KEY, True)
    main.prefs_changed()
    card = main._card_button.grid_info()
    check("11 fields back", all(gridded(w) for w in main._hidden))
    again = [{k: str(v) for k, v in w.grid_info().items() if k != "in"} for w in main._hidden]
    check("11 all 13 widgets at their check-1 grid row, column and span", again == placed,
          f"{sum(a != b for a, b in zip(again, placed))} moved")
    check("11 Bookmark column 0, RhinoData column 1, padx RHINO_GAP",
          (int(card["column"]), int(rhino.grid_info()["column"])) == (0, 1)
          and str(rhino.grid_info()["padx"]) in GAP, str(rhino.grid_info()["padx"]))
    back = height("fields on again, hint line")
    check("11 height = check 3's", back == full_hint, f"{back} / {full_hint}")

    # 13. Update with the fields off
    config.set(minimap.FIELDS_KEY, False)
    main.prefs_changed()
    main._show_update("v99.0.0", True)
    check("13 fields off, update out: Bookmark button gridded and reads Update",
          gridded(main._card_button) and str(main._card_button.cget("text")) == "Update",
          f"{gridded(main._card_button)} {main._card_button.cget('text')}")
    check("13 the other 10 stay off the grid",
          not any(gridded(w) for w in main._hidden if w is not main._card_button))
    check("13 RhinoData padx RHINO_GAP", str(rhino.grid_info()["padx"]) in GAP,
          str(rhino.grid_info()["padx"]))
    main.prefs_changed()
    check("13 prefs_changed keeps the Update button", gridded(main._card_button))
    config.set(minimap.FIELDS_KEY, True)
    main.prefs_changed()

    # 12. Hide / Show button on the version line (Bookmark reads Update since check 13)
    toggle = main._toggle
    others = [w for w in main._hidden if w is not main._card_button]
    check("12 button on row 0 next to the version, reads Hide",
          gridded(toggle) and int(toggle.grid_info()["row"]) == 0 and str(toggle.cget("text")) == "Hide",
          f"{toggle.grid_info()} {toggle.cget('text')}")
    toggle.invoke()
    check("12 Hide pressed: key False, 10 fields off, button reads Show",
          config.values.get(minimap.FIELDS_KEY) is False and not any(gridded(w) for w in others)
          and str(toggle.cget("text")) == "Show", f"{config.values.get(minimap.FIELDS_KEY)} {toggle.cget('text')}")
    check("12 Update button still there", gridded(main._card_button))
    shown_h = height("fields off by button")
    check("12 panel height = check 7's", shown_h == compact, f"{shown_h} / {compact}")
    toggle.invoke()
    check("12 Show pressed: key True, fields back, button reads Hide",
          config.values.get(minimap.FIELDS_KEY) is True and all(gridded(w) for w in main._hidden)
          and str(toggle.cget("text")) == "Hide")
    config.set(minimap.PANEL_KEY, False)
    main.prefs_changed()
    check("12 scan panel off: button stays, fields as before (9.1.0)", gridded(toggle)
          and all(gridded(w) for w in main._hidden))
    config.set(minimap.PANEL_KEY, True)
    main.prefs_changed()
    check("12 scan panel on: button still there", gridded(toggle))
    main.open_scan()
    scan._window.geometry("+-4000+-4000")
    pump(0.3)
    dock = main._docked.get("frame")
    check("12 RhinoData copy has no Hide / Show button", dock is not None
          and find(dock, tk.Button, text="Hide") is None and find(dock, tk.Button, text="Show") is None)
    scan._window.destroy()
    tab = main.prefs(root)
    check("12 Settings tab has no fields row",
          find(tab, tk.Checkbutton, text="Show Location, Rigs, Material, Amount, Density and Bookmark "
                                         "in the EDMC panel") is None)
    tab.destroy()
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

failed = [r for r in results if not r[1]]
lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"\n{len(results) - len(failed)}/{len(results)} passed")
lines.append("\nPanel heights (winfo_reqheight, no EDMC theme):")
lines.extend(heights)
report = "\n".join(lines)
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write(report + "\n")
print(report)
print(OUT)
sys.exit(1 if failed else 0)
