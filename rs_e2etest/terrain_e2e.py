"""E2E harness: Terrain on the Bookmark form and "too rough to land".

Checks and blind spots: terrain.md.

Run from the plugin folder:  python rs_e2etest/terrain_e2e.py
Writes rs_e2etest/out/<harness>/report.txt, form.png, row.png. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db starts empty.
"""

import base64
import json
import os
import e2eout
import subprocess
import sys
import time
import traceback
import types
import zlib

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
import tkinter.font as tkfont                            # noqa: E402
from PIL import Image, ImageGrab                              # noqa: E402

import rs_api                                            # noqa: E402
from rs_core import cards, coverage, database, palette, paths, share  # noqa: E402
from rs_ui import hotkey, main, minimap, overlay, scan   # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, BODY = "E2E Terrain", "E2E Terrain 1 a"
ON_GROUND = 0x4000000 | 0x200000 | 0x10
ROUGH = "too rough to land"
results, raised = [], []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Config:
    values = {}

    def get_bool(self, key, default=False):
        return self.values.get(key, default)

    get_str = get_int = get_bool

    def get_list(self, key, default=None):
        return self.values.get(key, default if default is not None else [])

    def set(self, key, value):
        self.values[key] = value

    def delete(self, key, suppress=False):
        self.values.pop(key, None)


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.03)


def stand(lat):
    """The SRV on BODY at `lat`, 20.0; 0.01 degrees are 262 m."""
    data = {"Flags": ON_GROUND, "BodyName": BODY, "Latitude": lat, "Longitude": 20.0,
            "Altitude": 0, "PlanetRadius": 1_500_000.0, "Heading": 0}
    with open(os.path.join(JOURNALS, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    pump(1.5)                    # LANDED_POLL_MS at least once


def descend(widget):
    found = []
    for child in widget.winfo_children():
        found.append(child)
        found.extend(descend(child))
    return found


def popup():
    boxes = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]

    return next((w for w in boxes if w.title() == "Bookmark"), None)


def open_popup():
    hotkey._callbacks[hotkey.MARK]()
    pump(0.5)
    return popup()


def buttons(parent):
    """{terrain: Checkbutton} of the form under `parent`."""
    return {str(w.cget("onvalue")): w for w in descend(parent) if isinstance(w, tk.Checkbutton)
            and str(w.cget("variable")) == str(main._terrain)}


def words(parent):
    return next((str(w.cget("text")) for w in descend(parent) if isinstance(w, tk.Label)
                 and str(w.cget("textvariable")) == str(main._terrain_text)), None)


def click(widget):
    for event in ("<Enter>", "<Button-1>", "<ButtonRelease-1>"):
        widget.event_generate(event, x=5, y=5)
    pump(0.1)


def enter(box):
    box.event_generate("<Return>")
    pump(1.0)


def saved(lat):
    return [r for r in cards.for_system(SYSTEM) if abs(r["latitude"] - lat) < 1e-6]


def grab(window, name):
    window.update()
    ImageGrab.grab(window=int(window.wm_frame(), 16)).convert("RGB").save(os.path.join(OUT, name))


def light_pixels(widget, window):
    """Pixels of `widget` with r, g and b over 200, from form.png; the icon has none."""
    picture = Image.open(os.path.join(OUT, "form.png"))
    x = widget.winfo_rootx() - window.winfo_rootx()
    y = picture.height - window.winfo_height() + widget.winfo_rooty() - window.winfo_rooty()
    part = picture.crop((x, y, x + widget.winfo_width(), y + widget.winfo_height()))

    return sum(min(part.getpixel((i, j))) > 200
               for j in range(part.height) for i in range(part.width))


def has_colour(photo, colour):
    """Whether the border pixel of a chip PhotoImage is `colour`."""
    return tuple(root.tk.call(str(photo), "get", 0, 0)) == palette.rgb(colour)


paths.journal_dir = lambda: JOURNALS
coverage.clear_old_textures = lambda: None
overlay._game_rect = lambda: (0, 0, 1920, 1080)
main._focus_game = lambda: None
minimap.config = Config()
main.start(PLUGIN)
root = tk.Tk()
root.withdraw()
root.report_callback_exception = (
    lambda *err: raised.append("".join(traceback.format_exception(*err))))

try:
    main.build(root, updates=False)
    main.journal_entry("E2E", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
    material = main._materials()[0]
    main._material.set(material)
    main._loc.set("3")
    stand(10.0)

    # 1
    box = open_popup()
    form, panel = buttons(box), buttons(main._frame)
    check("1 Bookmark window: flat, hills, rough, all with icons; 'not set'",
          list(form) == ["flat", "hills", "rough"]
          and all(str(b.cget("image")) for b in form.values())
          and words(box) == "not set", f"{list(form)} {words(box)!r}")
    check("1 the panel has them too", list(panel) == ["flat", "hills", "rough"], repr(list(panel)))

    # 2
    size = box.winfo_width(), box.winfo_height()
    click(form["hills"])
    first = main._terrain.get(), words(box)
    click(form["rough"])
    check("2 click hills, click rough: one pick, the words follow, panel the same",
          first == ("hills", "hills") and main._terrain.get() == "rough"
          and words(box) == words(main._frame) == ROUGH,
          f"{first} {main._terrain.get()!r} {words(box)!r}")
    off, on = form["rough"].images
    check("2 picked chip red, others grey",
          has_colour(on, palette.ALERT) and has_colour(off, palette.RULE)
          and str(form["rough"].cget("selectimage")) == str(on))
    grab(box, "form.png")
    light = light_pixels(form["rough"], box)
    check("2 picked button without a light edge", light == 0, f"{light} pixels")

    # 3
    wide = box.winfo_width(), box.winfo_height()
    click(form["rough"])
    check("3 second click clears it", main._terrain.get() == "" and words(box) == "not set",
          f"{main._terrain.get()!r} {words(box)!r}")
    check("3 window keeps its size",
          size == wide == (box.winfo_width(), box.winfo_height()), f"{size} {wide}")

    label = next(w for w in descend(box) if isinstance(w, tk.Label)
                 and str(w.cget("textvariable")) == str(main._terrain_text))
    room, need = label.winfo_width(), tkfont.Font(font=label.cget("font")).measure(ROUGH)
    check("3 room for the longest words", need <= room, f"{need} of {room} px")

    # 4
    click(form["rough"])
    main._material.set(main.NO_MATERIAL)
    enter(box)
    check("4 refused without a material: pick kept, nothing saved",
          popup() is not None and main._terrain.get() == "rough" and not saved(10.0))
    main._material.set(material)

    # 5
    enter(box)
    rows = saved(10.0)
    check("5 Enter saves it", [r.get("terrain") for r in rows] == ["rough"] and popup() is None,
          repr([r.get("terrain") for r in rows]))

    # 6
    check("6 form back to 'not set' after the save",
          main._terrain.get() == "" and words(main._frame) == "not set")
    stand(10.5)
    enter(open_popup())
    rows = saved(10.5)
    check("6 next spot saved without a pick: no terrain",
          len(rows) == 1 and rows[0].get("terrain") is None,
          repr([r.get("terrain") for r in rows]))

    # 7
    stand(10.0)
    main._rigs.set("2")
    enter(open_popup())
    rows = saved(10.0)
    check("7 pressed again on the first spot, no pick: rigs 2, terrain kept",
          [(r.get("rigs"), r.get("terrain")) for r in rows] == [(2, "rough")],
          repr([(r.get("rigs"), r.get("terrain")) for r in rows]))
    box = open_popup()
    click(buttons(box)["hills"])
    enter(box)
    check("7 again with hills: hills", [r.get("terrain") for r in saved(10.0)] == ["hills"])

    # 8
    open_popup().event_generate("<Escape>")
    pump(0.3)
    click(panel["flat"])
    click(panel["flat"])
    check("8 pick on the panel after the window closed: no exception",
          not raised and main._terrain.get() == "",
          (raised or [""])[0][-300:])

    # 9
    row = panel["flat"].master
    minimap.set_panel_fields(False)
    main._show_fields()
    hidden = not row.grid_info()
    minimap.set_panel_fields(True)
    main._show_fields()
    check("9 Hide takes the Terrain row, Show brings it back", hidden and bool(row.grid_info()))

    # 10
    main.open_scan()
    pump(0.5)
    scan._state["body"] = BODY
    scan._state["opened"].add((BODY, 3))
    scan._pick_record(saved(10.0)[0])
    scan._draw()
    pump(0.3)

    def icon():
        """The terrain icon Button of the hills / rough bookmark's row."""
        return next(w for w in descend(scan._panes["middle"]) if isinstance(w, tk.Button)
                    and getattr(w, "icon", ("",))[0] in ("terrain-hills", "terrain-rough"))
    icon().invoke()
    pump(0.3)
    texts = [str(w.cget("text")) for w in descend(scan._window) if isinstance(w, tk.Label)]
    check("10 RhinoData: click on hills saves rough, icon red, card says it",
          saved(10.0)[0].get("terrain") == "rough"
          and icon().icon == ("terrain-rough", palette.ALERT)
          and any(ROUGH in t for t in texts), f"{saved(10.0)[0].get('terrain')!r} {icon().icon}")
    grab(scan._window, "row.png")

    # 11
    record = saved(10.0)[0]
    old = types.ModuleType("share_822")
    source = subprocess.run(["git", "show", "v8.2.2:rs_core/share.py"], cwd=PLUGIN,
                            capture_output=True, check=True)
    exec(compile(source.stdout.decode("utf-8"), "share_822", "exec"), old.__dict__)
    # 8.2.2's cards.TERRAINS[1:]; the cards it imports here is the new one.
    old.CHOICES["terrain"] = ("flat", "hills")
    code = share.encode(record)
    raw = {k: record[k] for k in share.FIELDS if record.get(k) is not None}
    packed = zlib.compress(json.dumps(raw).encode(), 9)
    left_in = share.PREFIX + base64.urlsafe_b64encode(packed).decode()
    check("11 share code: taken by 8.2.2 and here, without the terrain",
          old.decode(code) is not None and share.decode(code) is not None
          and "terrain" not in share.decode(code)[1])
    check("11 control: the terrain left in, 8.2.2 refuses the code",
          raw.get("terrain") == "rough" and old.decode(left_in) is None
          and share.decode(left_in) is not None)
    hills = share.decode(share.encode(dict(record, terrain="hills")))
    check("11 hills still shared", hills[1].get("terrain") == "hills")

    copied, scan.clipboard.copy = [], lambda window, text: copied.append(text)
    scan._share_bookmark(record)
    told = scan._state["status"]
    scan._share_bookmark(dict(record, terrain="hills"))
    check("11 Share bookmark says the terrain is not in the code, for hills it does not",
          copied[0] == code and ROUGH in told and ROUGH not in scan._state["status"], told)

    # 12
    api = [b.get("terrain") for b in rs_api.bookmarks() if abs(b["latitude"] - 10.0) < 1e-6]
    check("12 rs_api (the upload's source) gives rough", api == ["rough"], repr(api))
    check("no exception in a Tk callback", not raised, (raised or [""])[0][-300:])
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

lines = [f"{'PASS' if ok else 'FAIL'} {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
passed = sum(ok for _, ok, _ in results)
lines.append(f"{passed}/{len(results)} passed")
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
print("\n".join(lines))
sys.exit(0 if passed == len(results) else 1)
