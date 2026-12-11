"""E2E harness: rig button choice and the GuiFocus block (#43). Checks and blind spots: rigbutton.md.

Run from the plugin folder, Elite closed, hands off mouse and keyboard ~90 s:
    python rs_e2etest/rigbutton_e2e.py
Writes rs_e2etest/out/<timestamp>/report.txt, presses.csv. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db starts empty.
"""

import csv
import ctypes
import glob
import json
import os
import shutil
import sys
import threading
import time
import traceback
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
OUT = os.path.join(HERE, "out", time.strftime("%Y%m%d-%H%M%S"))
JOURNALS = os.path.join(OUT, "journals")
os.makedirs(os.path.join(OUT, "RhinoSpotter", "db"))
os.makedirs(JOURNALS)
os.environ["LOCALAPPDATA"] = OUT
os.environ["RHINOSPOTTER_DEBUG"] = "1"                   # presses CSV is DEBUG only
sys.path.insert(0, PLUGIN)
sys.stdout.reconfigure(encoding="utf-8")

import tkinter as tk                                     # noqa: E402

from rs_core import coverage, database, paths            # noqa: E402
from rs_ui import main, minimap, overlay, press, rigradar   # noqa: E402

assert database.PATH.startswith(OUT), database.PATH
assert press.DIR.startswith(OUT), press.DIR

SYSTEM, BODY = "E2E Rigbutton", "E2E Rigbutton 1 a"
RADIUS = 1_500_000.0
LAT, LON = 10.0, 20.0
u = ctypes.WinDLL("user32", use_last_error=True)
u.FindWindowW.restype = wintypes.HWND

results = []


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


def status(focus=None):
    """Status.json in the SRV; `focus` None: no GuiFocus key."""
    data = {"Flags": coverage.IN_SRV, "BodyName": BODY, "Latitude": LAT, "Longitude": LON,
            "Altitude": 0, "PlanetRadius": RADIUS, "Heading": 0}
    if focus is not None:
        data["GuiFocus"] = focus
    with open(os.path.join(JOURNALS, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle)


# button -> (down, up) for mouse_event, with mouseData for X buttons; or a VK for keybd_event.
MOUSE = {"left": (0x0002, 0x0004, 0), "right": (0x0008, 0x0010, 0), "x1": (0x0080, 0x0100, 1)}
KEYS = {"space": 0x20, "G": ord("G")}
spot = {}


def press_raw(button, down):
    if button in MOUSE:
        d, up, data = MOUSE[button]
        u.mouse_event(d if down else up, 0, 0, data, 0)
    else:
        u.keybd_event(KEYS[button], 0, 0 if down else 0x0002, 0)   # KEYEVENTF_KEYUP


def hold(button, seconds, focus_down=None, focus_up="same"):
    """Real press of `seconds`; Status.json GuiFocus `focus_down` at press, `focus_up` before release."""
    status(focus_down)
    time.sleep(0.1)
    u.SetCursorPos(*spot["elite"])
    press_raw(button, True)
    time.sleep(seconds)
    if focus_up != "same":
        status(focus_up)
        time.sleep(0.1)
    press_raw(button, False)
    settle()


def tap(button, gap):
    u.SetCursorPos(*spot["elite"])
    press_raw(button, True)
    time.sleep(0.08)
    press_raw(button, False)
    time.sleep(gap)


def settle():
    time.sleep(0.15)
    on_tk(lambda: None)
    time.sleep(0.1)


def double(button, focus=None):
    status(focus)
    time.sleep(0.1)
    tap(button, 0.15)
    tap(button, 0.3)
    settle()


def rows():
    files = glob.glob(os.path.join(press.DIR, "presses-*.csv"))
    if not files:
        return []
    with open(files[0], encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def hint():
    def read():
        c = rigradar._canvas
        if c is None:
            return None
        return next((c.itemcget(i, "text") for i in c.find_withtag("hint")), None)
    return on_tk(read)


def rigs():
    return len(rigradar._rigs)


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


def choose(label):
    on_tk(lambda: minimap.prefs(root))
    on_tk(lambda: minimap._rig_choice.set(label))
    on_tk(minimap.prefs_changed)
    time.sleep(press.CHOICE_S + 0.5)                    # poll thread re-reads the choice


paths.journal_dir = lambda: JOURNALS
coverage.clear_old_textures = lambda: None
config = Config()
minimap.config = config
minimap.nb = Notebook
main.start(PLUGIN)
main.journal_entry("E2E", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
root = tk.Tk()
root.title("rigbutton harness")
root.geometry("300x80+40+40")

if u.FindWindowW(None, overlay.GAME_TITLE):
    sys.exit("Elite is running: close it, the harness brings its own stand-in window")
stand_in = tk.Toplevel(root)
stand_in.title(overlay.GAME_TITLE)
stand_in.geometry("1200x800+300+120")
stand_in.configure(bg="#203040")
for _ in range(25):
    root.update()
    time.sleep(0.02)
elite = u.FindWindowW(None, overlay.GAME_TITLE)
spot.update(elite=(stand_in.winfo_rootx() + 100, stand_in.winfo_rooty() + 100))
cursor = wintypes.POINT()
u.GetCursorPos(ctypes.byref(cursor))

main.build(root)
minimap.srv_event({"event": "LaunchSRV", "SRVType": minimap.RHINO})
errors = []
root.report_callback_exception = lambda *exc: errors.append("".join(traceback.format_exception(*exc)))


def body():
    try:
        status()
        u.SetForegroundWindow(elite)
        time.sleep(0.4)
        check("0 stand-in Elite is in front", overlay.game_focused())

        # 1
        missing = [v for v in minimap.RIG_BUTTONS.values() if v and v not in press.VKS]
        check("1 every RIG_BUTTONS value has a virtual key", not missing, repr(missing))

        # 2-4: blocked
        hold("right", 2.3, focus_down=6)
        check("2 galaxy map (6) down and up: no rig, nothing learned",
              rigradar._window is None and press._rig_button is None, repr(press._rig_button))
        hold("right", 2.3, focus_down=6, focus_up=0)
        check("3 map at down, closed before release: no rig", rigradar._window is None)
        hold("right", 2.3, focus_down=0, focus_up=7)
        check("3 nothing at down, system map (7) at release: no rig", rigradar._window is None)
        hold("right", 2.3, focus_down=1)
        check("4 panel (1): no rig", rigradar._window is None and press._rig_button is None)

        # 5: control
        hold("right", 2.3, focus_down=None)
        check("5 no GuiFocus key: rig, right learned", rigs() == 1 and press._rig_button == "right",
              f"{rigs()} rigs, learned {press._rig_button!r}")
        hold("right", 2.3, focus_down=0)
        check("5 GuiFocus 0: rig", rigs() == 2, f"{rigs()} rigs")

        # 6: double click closes in a map
        double("right", focus=6)
        check("6 galaxy map open, double click right: radar closed", rigradar._window is None)

        # 7: Space
        choose("Space")
        check("7 Space stored: space", config.values.get(minimap.RIG_BUTTON_KEY) == "space",
              repr(config.values.get(minimap.RIG_BUTTON_KEY)))
        hold("space", 2.3, focus_down=0)
        check("7 2.3 s Space: rig", rigs() == 1, f"{rigs()} rigs")
        check("7 hide line: double tap Space", hint() == "To hide: double tap Space", repr(hint()))
        hold("right", 2.3, focus_down=0)
        check("7 Space chosen, 2.3 s right: no rig", rigs() == 1, f"{rigs()} rigs")
        n = len(rows())
        hold("G", 2.3, focus_down=0)
        check("9 Space chosen, G pressed: G not read, no row", len(rows()) == n and rigs() == 1,
              f"{len(rows()) - n} rows")
        hold("space", 2.3, focus_down=6)
        check("7 Space in galaxy map: no rig", rigs() == 1, f"{rigs()} rigs")
        double("space", focus=0)
        check("7 double tap Space: radar closed", rigradar._window is None)

        # 8: Mouse 4
        choose("Mouse 4")
        check("8 Mouse 4 stored: x1", config.values.get(minimap.RIG_BUTTON_KEY) == "x1",
              repr(config.values.get(minimap.RIG_BUTTON_KEY)))
        hold("x1", 2.3, focus_down=0)
        check("8 2.3 s XBUTTON1: rig", rigs() == 1, f"{rigs()} rigs")
        check("8 hide line: double click mouse 4", hint() == "To hide: double click mouse 4", repr(hint()))
        double("x1", focus=0)
        check("8 double click mouse 4: radar closed", rigradar._window is None)

        # 9: Key G
        choose("Key G")
        hold("G", 2.3, focus_down=0)
        check("9 2.3 s G: rig", rigs() == 1, f"{rigs()} rigs")
        n = len(rows())
        hold("space", 2.3, focus_down=0)
        check("9 G chosen, Space pressed: Space not read, no row", len(rows()) == n, f"{len(rows()) - n} rows")
        seen = sorted({r["button"] for r in rows()})
        check("9 CSV buttons only left/right and the chosen ones", set(seen) <= {"left", "right", "space", "x1", "G"},
              repr(seen))
        double("G", focus=0)

        # 10: unknown stored value
        config.values[minimap.RIG_BUTTON_KEY] = "foo"
        time.sleep(press.CHOICE_S + 0.5)
        check("10 stored 'foo': rig_button() None", minimap.rig_button() is None)
        hold("right", 2.3, focus_down=0)
        check("10 learned right still places a rig", rigs() == 1, f"{rigs()} rigs")
        check("10 press thread alive", press._thread is not None and press._thread.is_alive())
    except Exception:
        check("harness ran without an exception", False, traceback.format_exc())
    finally:
        root.after(0, root.quit)


threading.Thread(target=body, name="e2e-driver", daemon=True).start()
root.mainloop()
u.SetCursorPos(cursor.x, cursor.y)
main.stop()
check("11 no Tk callback exceptions", not errors, errors[0][-400:] if errors else "")
root.destroy()
for f in glob.glob(os.path.join(press.DIR, "presses-*.csv")):
    shutil.copy(f, os.path.join(OUT, "presses.csv"))

failed = [r for r in results if not r[1]]
lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"\n{len(results) - len(failed)}/{len(results)} passed")
report = "\n".join(lines)
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write(report + "\n")
print(report)
print(os.path.relpath(OUT, PLUGIN))
sys.exit(1 if failed else 0)
