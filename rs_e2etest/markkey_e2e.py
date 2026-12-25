"""E2E harness: Bookmark hotkey popup and Location from the ship's target. Checks and blind spots: markkey.md.

Run from the plugin folder:  python rs_e2etest/markkey_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db starts empty.
"""

import ctypes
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

from rs_core import cards, coverage, database, paths     # noqa: E402
from rs_ui import hotkey, main, minimap, overlay, scan   # noqa: E402
import uipress  # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, BODY, OTHER = "E2E Markkey", "E2E Markkey 1 a", "E2E Markkey 2 b"
RADIUS = 1_500_000.0
ON_GROUND = 0x200000 | 0x10
IN_SRV = 0x4000000 | 0x200000
GAME = (0, 0, 1920, 1080)

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Config:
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


def status(flags, body=BODY, altitude=0, target=None, lat=10.0, lon=20.0):
    data = {"Flags": flags, "BodyName": body, "Latitude": lat, "Longitude": lon,
            "Altitude": altitude, "PlanetRadius": RADIUS, "Heading": 0}
    if target is not None:
        data["Destination"] = {"System": 1, "Body": 5, "Name": f"$SAA_Unknown_Signal:#index={target};"}
    with open(os.path.join(JOURNALS, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    pump(1.5)                    # LANDED_POLL_MS at least once


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.05)


def rows():
    return [r for r in cards.for_system(SYSTEM) if r.get("planet_name") == BODY]


def popups():
    return [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.title() == "Bookmark"
            and w.winfo_exists()]


def find(frame, kind, **match):
    stack = [frame]
    while stack:
        widget = stack.pop(0)
        if isinstance(widget, kind) and all(str(widget.cget(k)) == str(v) for k, v in match.items()):
            return widget
        stack.extend(widget.winfo_children())
    return None


def press():
    """The hotkey as the listener thread delivers it: the callback, bounced to Tk."""
    hotkey._callbacks[hotkey.MARK]()
    pump(0.5)


def journal(event, **fields):
    main.journal_entry("E2E", False, SYSTEM, None, {"event": event, "StarSystem": SYSTEM, **fields}, {})
    pump(0.2)


def notice():
    return minimap._notice[0] if minimap._notice else ""


# 15. before main.build registers the plugin's own keys. A running EDMC with this
# branch holds Ctrl+Alt+X itself: reported as SKIP, not as a pass.
import subprocess                                        # noqa: E402
edmc = "EDMarketConnector.exe" in subprocess.run(["tasklist"], capture_output=True, text=True, errors="replace").stdout
user32 = ctypes.windll.user32
flags, vk = hotkey.parse("Ctrl+Alt+X")
free = bool(user32.RegisterHotKey(None, 0x7E7E, flags | hotkey.MOD_NOREPEAT, vk))
error = ctypes.GetLastError() if not free else 0
if free:
    user32.UnregisterHotKey(None, 0x7E7E)
if edmc and not free:
    skipped = "15 Ctrl+Alt+X free (RegisterHotKey): SKIP, EDMC is running and may hold it"
else:
    skipped = None
    check("15 Ctrl+Alt+X free on this machine (RegisterHotKey)", free, f"error {error}")

paths.journal_dir = lambda: JOURNALS
coverage.clear_old_textures = lambda: None
overlay._game_rect = lambda: GAME
focused = []
main._focus_game = lambda: focused.append(1)
asked = []
main._ask_location = lambda: (asked.append(1), None)[1]
config = Config()
minimap.config = config
minimap.nb = Notebook
main.start(PLUGIN)
root = tk.Tk()
root.withdraw()
journal("FSDJump")

try:
    main.build(root)
    material = main._materials()[0]

    # 1-2. target above and under 2 km
    status(0, altitude=5000, target=9)
    check("1 target at 5,000 m: Loc empty", main._loc.get() == "", repr(main._loc.get()))
    check("1 _target = (BODY, 9)", main._target == (BODY, 9), repr(main._target))
    status(0, altitude=1500, target=9)
    check("2 target at 1,500 m: Loc 9", main._loc.get() == "9", repr(main._loc.get()))

    # 3. typed number stays
    main._loc.set("7")
    status(0, altitude=1400, target=9)
    check("3 typed 7 stays over the next polls", main._loc.get() == "7", repr(main._loc.get()))

    # 4. liftoff, descend again
    journal("Liftoff", PlayerControlled=True)
    check("4 liftoff: Loc empty, _target cleared", main._loc.get() == "" and main._target is None,
          f"{main._loc.get()!r} {main._target!r}")
    status(0, altitude=1500, target=9)
    check("4 same target still set under 2 km after liftoff: Loc stays empty", main._loc.get() == "",
          repr(main._loc.get()))
    status(IN_SRV, altitude=0)
    journal("LaunchSRV", PlayerControlled=True)
    check("4 SRV dropped there: Loc 9 from the target", main._loc.get() == "9", repr(main._loc.get()))
    journal("DockSRV")
    check("4 DockSRV: _target cleared", main._target is None, repr(main._target))
    status(0, altitude=1500, target=11)
    check("4 new target 11 under 2 km: Loc 11", main._loc.get() == "11", repr(main._loc.get()))

    # 5. target on another body
    status(0, body=OTHER, altitude=1500, target=12)
    check("5 _target follows OTHER", main._target == (OTHER, 12), repr(main._target))
    main._loc.set("")
    status(IN_SRV, altitude=0)
    journal("LaunchSRV", PlayerControlled=True)
    check("5 LaunchSRV on BODY with OTHER's target: Loc empty", main._loc.get() == "", repr(main._loc.get()))

    # 6. target kept past the drop
    status(0, altitude=800, target=9)
    main._loc.set("")
    status(IN_SRV, altitude=0)
    journal("LaunchSRV", PlayerControlled=True)
    check("6 LaunchSRV, SRV Status.json without Destination: Loc 9", main._loc.get() == "9",
          repr(main._loc.get()))

    # 8. popup
    main._loc.set("")
    main._target = None
    status(ON_GROUND | IN_SRV, altitude=0)
    press()
    boxes = popups()
    check("8 hotkey opens one Bookmark window", len(boxes) == 1, f"{len(boxes)}")
    box = boxes[0] if boxes else None
    if box:
        root.update_idletasks()
        cx = box.winfo_rootx() + box.winfo_width() // 2
        cy = box.winfo_rooty() + box.winfo_height() // 2
        check("8 centred on the game rect within 40 px (frame and title bar not in reqheight)", abs(cx - 960) <= 40 and abs(cy - 540) <= 40,
              f"centre {cx},{cy}")
    press()
    check("8 second press: still one window", len(popups()) == 1, f"{len(popups())}")

    # 9. shared variables
    loc_box = find(box, tk.Spinbox, textvariable=str(main._loc))
    beam = uipress.rays(box)
    density = uipress.chips(box, "Low", "Med", "High")
    check("9 popup has Location, the rig beam, Density", None not in (loc_box, beam, density))

    # 10. no material
    main._material.set(main.NO_MATERIAL)
    box.event_generate("<Return>")
    pump(0.5)
    popup_status = find(box, tk.Label, text=main.SIGNS["bad"][0] + "pick a material")
    check("10 Enter, no material: nothing saved", len(rows()) == 0, f"{len(rows())} rows")
    check("10 popup still open, says why", box.winfo_exists() and popup_status is not None
          and bool(popup_status.grid_info()))
    got = root.focus_get()
    check("8 Location spinbox has the focus", got is loc_box,
          f"{got!r} title={got.winfo_toplevel().title() if got else None!r} popup={box!r}")

    # 11. save with no location
    main._material.set(material)
    uipress.rig(beam, 3)
    main._density.set("")
    density.buttons["Low"].invoke()
    before = len(focused)
    box.event_generate("<Return>")
    pump(1.0)
    saved = rows()
    row = saved[0] if saved else {}
    check("11 one row: location 0, rigs 3, density Low",
          len(saved) == 1 and (row.get("location_index"), row.get("rigs"), row.get("density")) == (0, 3, "Low"),
          repr([(r.get("location_index"), r.get("rigs"), r.get("density")) for r in saved]))
    check("11 popup closed, game focused", not popups() and len(focused) == before + 1)
    check("11 no location dialog", not asked, f"{len(asked)} asked")
    check("11 notice names loc 0 and Edit", "loc 0" in notice() and "Edit" in notice(), repr(notice()))

    # 12. target used by the popup, button press, at another spot
    main._loc.set("")
    main._target = (BODY, 9)
    status(ON_GROUND | IN_SRV, altitude=0, lat=10.5, lon=20.5)
    press()
    box = popups()[0]
    button = find(box, tk.Button, text=main.CARD_TEXT)
    terrain = find(box, tk.Label, text="Terrain")
    button_row, terrain_row = int(button.master.grid_info()["row"]), int(terrain.grid_info()["row"])
    check("12 Bookmark button under the fields, not beside Location", button_row > terrain_row,
          f"button row {button_row}, Terrain row {terrain_row}")
    button.invoke()
    pump(1.0)
    nine = [r for r in rows() if r.get("location_index") == 9]
    check("12 Bookmark button: row with location 9", len(nine) == 1, f"{len(rows())} rows")
    check("12 popup closed", not popups())
    check("12 notice says loc 9", "loc 9" in notice(), repr(notice()))

    # 13. Esc
    count = len(rows())
    press()
    popups()[0].event_generate("<Escape>")
    pump(0.3)
    check("13 Esc closes, nothing saved", not popups() and len(rows()) == count)
    press()
    cancel = find(popups()[0], tk.Button, text="Cancel")
    cancel.invoke() if cancel else None
    pump(0.3)
    check("13 Cancel button closes, nothing saved", cancel is not None and not popups() and len(rows()) == count)
    press()
    main._material.set(main.NO_MATERIAL)
    popups()[0].event_generate("<Return>")
    pump(0.3)
    popups()[0].event_generate("<Escape>")
    pump(0.3)
    main._material.set(material)
    check("13 refusal then Esc: panel status line empty again", main._status_text == "", repr(main._status_text))

    # 17. Update button survives a hotkey bookmark
    main._show_update("v99.0.0", True)
    status(ON_GROUND | IN_SRV, altitude=0, lat=12.0, lon=22.0)
    main._loc.set("3")
    press()
    popups()[0].event_generate("<Return>")
    pump(1.0)
    main._report(None, main._card_token)
    pump(0.2)
    main._restore_card_button()
    button = main._card_button
    check("17 update out, hotkey bookmark saved: button still Update with _install_update",
          str(button.cget("text")) == "Update" and "install_update" in str(button.cget("command"))
          and any(r.get("location_index") == 3 for r in rows()),
          f"{button.cget('text')} {button.cget('command')} rows {[(r.get('location_index'), r.get('latitude')) for r in rows()]} status {main._status_text!r}")

    # 7. a bookmark nearby wins over the target
    main._loc.set("")
    main._target = (BODY, 15)
    status(IN_SRV, altitude=0, lat=10.5, lon=20.5)
    journal("LaunchSRV", PlayerControlled=True)
    check("7 LaunchSRV at the loc 9 bookmark, target 15: Loc 9", main._loc.get() == "9", repr(main._loc.get()))

    # 14. table, callback, settings
    entry = [a for a in hotkey.ACTIONS if a[0] == hotkey.MARK]
    check("14 ACTIONS: Bookmark, Ctrl+Alt+X, rhinospotter_hotkey_bookmark",
          entry == [(hotkey.MARK, "Bookmark", "Ctrl+Alt+X", "rhinospotter_hotkey_bookmark")], repr(entry))
    check("14 callback registered", hotkey.MARK in hotkey._callbacks)
    tab = main.prefs(root)
    check("14 Settings tab has a Bookmark row", find(tab, tk.Label, text="Bookmark") is not None)
    tab.destroy()

    # 16. the panel button still asks
    main._loc.set("")
    main._target = None
    status(ON_GROUND, altitude=0, lat=11.0, lon=21.0)
    count = len(rows())
    main.make_card()
    pump(0.5)
    check("16 button, no location: dialog asked, Cancel saves nothing", asked == [1] and len(rows()) == count,
          f"{len(asked)} asked, {len(rows()) - count} new")
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

failed = [r for r in results if not r[1]]
lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"\n{len(results) - len(failed)}/{len(results)} passed")
if skipped:
    lines.insert(0, skipped)
report = "\n".join(lines)
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write(report + "\n")
print(report)
print(OUT)
sys.exit(1 if failed else 0)
