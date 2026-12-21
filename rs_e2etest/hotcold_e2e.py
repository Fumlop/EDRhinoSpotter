"""E2E harness: AMOUNT FILTER in RhinoData. Checks and blind spots: hotcold.md.

Run from the plugin folder:  python rs_e2etest/hotcold_e2e.py
Writes rs_e2etest/out/<harness>/report.txt and rail-*.png. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; the db holds made-up bookmarks.
"""

import json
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
sys.path.insert(0, os.path.join(PLUGIN, "rs_uicheck"))
sys.stdout.reconfigure(encoding="utf-8")

import tkinter as tk                                                # noqa: E402
import tkinter.messagebox                                           # noqa: E402,F401

from rs_core import cards, coverage, database, paths, spotcard     # noqa: E402
from rs_ui import main, minimap, scan                               # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, BODY = "E2E Hotcold", "E2E Hotcold 2 b"                     # made up
RADIUS = 1_500_000.0
# note -> (commodity, amount, depleted_at). Made up.
SPOTS = {
    "high": ("Monazite", "High", None),
    "medium": ("Musgravite", "Medium", None),
    "low": ("Monazite", "Low", None),
    "unread": ("Musgravite", None, None),
    "empty": ("Monazite", "Depleted", None),
    "marked": ("Monazite", "High", "2026-12-10T10:00:00Z"),
}
WANT = {"All": set(SPOTS), "Hot": {"high", "medium"}, "Cold": {"low", "unread"},
        "Depleted": {"empty", "marked"}}
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Config(dict):
    def get_bool(self, name, default=False):
        return self.get(name, default)

    get_str = get_int = get_bool

    def get_list(self, name, default=None):
        return self.get(name, default if default is not None else [])

    def set(self, name, value):
        self[name] = value

    def delete(self, name, suppress=False):
        self.pop(name, None)


def texts(widget):
    """Every text of `widget` and its descendants, in pack order."""
    found = []
    try:
        found.append(str(widget.cget("text")))
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        found.extend(texts(child))
    return found


def listed(keys):
    """The notes of the bookmarks drawn as rows."""
    return {note for note, key in keys.items() if key in scan._rows}


def picker():
    """The AMOUNT FILTER OptionMenu in the rail."""
    found = []

    def walk(widget):
        if isinstance(widget, tk.OptionMenu) and str(widget.cget("textvariable")) == str(scan._amount_var):
            found.append(widget)
        for child in widget.winfo_children():
            walk(child)
    walk(scan._panes["rail"])
    return found[0] if found else None


def tooltip_text(root, widget):
    """<Enter> on `widget`, past widgets.TOOLTIP_MS: the text of the tooltip it opens, or ''."""
    import time
    from rs_ui import widgets
    widget.event_generate("<Enter>")
    until = time.monotonic() + widgets.TOOLTIP_MS / 1000 + 0.5
    while time.monotonic() < until:
        root.update()
        time.sleep(0.02)
    shown = [t for box in widget.winfo_children() if isinstance(box, tk.Toplevel)
             for t in texts(box) if t]
    widget.event_generate("<Leave>")
    root.update()
    return shown[0] if shown else ""


def pick(root, label):
    menu = picker()["menu"]
    menu.invoke(scan.AMOUNTS.index(label))
    root.update()


def grab(root, name):
    from PIL import ImageGrab
    import run as uicheck
    rail = scan._panes["rail"]
    scan._window.lift()
    root.update()
    x, y = rail.winfo_rootx(), rail.winfo_rooty()
    w, h = rail.winfo_width(), min(rail.winfo_height(), 360)
    covered = uicheck.foreign_windows(x, y, x + w, y + h)
    if covered:
        return f"covered at {covered[:2]}"
    ratio = ImageGrab.grab().width / root.winfo_screenwidth()
    ImageGrab.grab(bbox=tuple(int(v * ratio) for v in (x, y, x + w, y + h))).save(
        os.path.join(OUT, name))
    return ""


def run(root):
    for i, (note, (material, amount, gone)) in enumerate(SPOTS.items()):
        spot = {"system": SYSTEM, "planet_name": BODY, "location_index": 3, "commodity": material,
                "amount": amount, "rigs": 3, "latitude": 10.0 + i * 0.001, "longitude": 20.0,
                "planet_radius": RADIUS, "marked_at": f"2026-12-0{i + 1}T10:00:00+00:00", "note": note}
        if gone:
            spot["depleted_at"] = gone
        spotcard.save(spot)
    keys = {r["note"]: scan._key(r) for r in cards.for_system(SYSTEM)}
    check("0 six made-up bookmarks stored", set(keys) == set(SPOTS), sorted(keys))

    main.build(root).pack()
    scan._state["body"] = BODY
    main.open_scan()
    root.update()
    scan._state["opened"].add((BODY, 3))        # open folds every location without a SRV near
    scan._draw()
    root.update()

    # 1. The dropdown: under MATERIAL FILTER, its four choices, All first.
    rail_text = texts(scan._panes["rail"])
    menu = picker()
    entries = [menu["menu"].entrycget(i, "label") for i in range(menu["menu"].index("end") + 1)] \
        if menu else []
    check("1a AMOUNT FILTER under MATERIAL FILTER", "MATERIAL FILTER" in rail_text
          and "AMOUNT FILTER" in rail_text
          and rail_text.index("MATERIAL FILTER") < rail_text.index("AMOUNT FILTER"), rail_text[:12])
    check("1b choices All, Hot, Cold, Depleted; All picked", entries == list(scan.AMOUNTS)
          and scan._amount_var.get() == "All", f"{entries}, {scan._amount_var and scan._amount_var.get()}")
    check("1c no hint line under either filter (both gone, 2026-12-21)",
          not any(t.startswith(("Hot: High", "The rail counts", "Only ")) for t in rail_text),
          rail_text[:14])
    tip = tooltip_text(root, menu)
    check("1d Hot and Cold explained in the dropdown's tooltip",
          tip == "Hot: High, Medium. Cold: Low, not read.", tip)

    # 2. Each pick: the list, the rail line, the tab.
    for label in ("Hot", "Cold", "Depleted", "All"):
        pick(root, label)
        rows = listed(keys)
        want = WANT[label]
        line = next((t for t in texts(scan._panes["rail"]) if "landable" in t), "")
        tab = next((t for t in texts(scan._panes["middle"]) if t.startswith("Bookmarks ")), "")
        n = len(want)
        check(f"2 {label}: list {sorted(want)}", rows == want, sorted(rows))
        check(f"2 {label}: rail line {n} bookmark(s)",
              f"·  {n} bookmark{'' if n == 1 else 's'}" in line, line)
        check(f"2 {label}: tab says {n}" + ("" if n == 6 else " of 6"),
              tab == (f"Bookmarks {n}" if n == 6 else f"Bookmarks {n} of 6"), tab)
        check(f"2 {label}: the menu keeps the pick after the redraw",
              picker() is not None and scan._amount_var.get() == label, scan._amount_var.get())
        if label == "Hot":
            reason = grab(root, "rail-hot.png")
            check("2 grab rail-hot.png", not reason, reason)

    # 3. With the material filter: both hold.
    main._filter.set("Monazite")
    root.update()
    pick(root, "Hot")
    check("3a Monazite + Hot: only 'high'", listed(keys) == {"high"}, sorted(listed(keys)))
    pick(root, "Cold")
    check("3b Monazite + Cold: only 'low'", listed(keys) == {"low"}, sorted(listed(keys)))
    pick(root, "Depleted")
    check("3c Monazite + Depleted: 'empty' and 'marked'", listed(keys) == {"empty", "marked"},
          sorted(listed(keys)))

    # 4. Everything hidden: the card says what to do.
    main._filter.set("Musgravite")
    root.update()
    pick(root, "Depleted")
    card = texts(scan._panes["card"])
    check("4 all hidden: the card says to set the filters to All",
          "The filters on the left hide every bookmark here. Set them to All." in card
          and not any(t.startswith("No bookmarks on this body yet") for t in card), card[:4])
    main._filter.set(main.ALL_MATERIALS)
    root.update()

    # 5. The SRV at a hidden bookmark: not put on the card.
    marked = next(r for r in cards.for_system(SYSTEM) if r["note"] == "marked")
    with open(os.path.join(OUT, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump({"Flags": coverage.IN_SRV, "BodyName": BODY, "Latitude": marked["latitude"],
                   "Longitude": marked["longitude"], "PlanetRadius": RADIUS}, handle)
    pick(root, "Hot")
    scan._state["here"] = scan._state["here_picked"] = None
    scan._mark_here()
    check("5a Hot, SRV at a depleted bookmark: not picked", scan._state["here"] is None,
          f"{scan._state['here']}")
    pick(root, "Depleted")
    scan._mark_here()
    check("5b Depleted, same place: picked", scan._state["here"] == keys["marked"],
          f"{scan._state['here']}")
    pick(root, "All")
    check("6 back to All: every bookmark listed", listed(keys) == set(SPOTS), sorted(listed(keys)))


# A running EDMC holds the hotkeys: main.start's 'keys taken' warning would wait for OK.
tk.messagebox.showwarning = lambda title, text, **_: print(f"popup not shown: {title}")
minimap.config = main.config = Config({minimap.PANEL_KEY: True})
paths.journal_dir = lambda: OUT
coverage.clear_old_textures = lambda: None
main.start(PLUGIN)
main.journal_entry("E2E", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
root = tk.Tk()
root.geometry("+20+20")
try:
    run(root)
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"{sum(ok for _n, ok, _d in results)}/{len(results)} passed")
print("\n".join(lines))
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
sys.exit(0 if results and all(ok for _n, ok, _d in results) else 1)
