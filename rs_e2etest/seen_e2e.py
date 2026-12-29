"""E2E harness: manual location and seen materials (8.7.0-9.0.0). Checks and blind spots: seen.md.

Run from the plugin folder:  py -3.13 rs_e2etest/seen_e2e.py
Writes rs_e2etest/out/<harness>/report.txt, popup-*.png and list-*.png. Exit code 1 on a failure.
LOCALAPPDATA points at the run folder before rs_core loads; system, bodies and bookmarks are made up.
"""

import json
import os
import e2eout
import sqlite3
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

import rs_api                                                       # noqa: E402
from rs_core import coverage, database, paths, seen, spotmark            # noqa: E402
from rs_ui import hotkey, main, minimap, scan, seenbox, widgets     # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, ADDR = "E2E Seenwick", 4242                                 # made up
OTHER = ("E2E Otherwick", "E2E Otherwick 1", 3, ["Gold"], "other system")  # made up
BODIES = {1: "Rocky body", 2: "Metal rich body", 3: "High metal content body"}
B1, B2, B3 = (f"{SYSTEM} {n}" for n in BODIES)
RADIUS = 1_500_000.0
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


def find(widget, text, kind=widgets.Button):
    """The first `kind` under `widget` whose text is `text`, or None."""
    if isinstance(widget, kind) and str(widget.cget("text")) == text:
        return widget
    for child in widget.winfo_children():
        hit = find(child, text, kind)
        if hit is not None:
            return hit
    return None


def status_json(**fields):
    with open(os.path.join(OUT, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump(fields, handle)


def rows():
    """Every row of table seen in SYSTEM: [(body, location, materials, note)]."""
    with sqlite3.connect(database.PATH) as conn:
        return [(b, loc, json.loads(m), n) for b, loc, m, n in
                conn.execute("SELECT body, location, materials, note FROM seen WHERE system = ?"
                             " ORDER BY body, location", (SYSTEM,))]


def box():
    return seenbox._box if seenbox.is_open() else None


def header_texts(popup):
    """(body name, 'you are here' shown, ground line) of the popup's header."""
    head = popup.winfo_children()[0]
    labels = [w for w in head.winfo_children() if isinstance(w, tk.Label)]
    title = next(w for w in head.winfo_children() if isinstance(w, tk.Frame))
    name, here = [w for w in title.winfo_children() if isinstance(w, tk.Label)]
    return str(name.cget("text")), bool(here.winfo_ismapped()), str(labels[-1].cget("text"))


def status_text(popup):
    return str(popup.winfo_children()[-1].cget("text"))


def rated(ground):
    """The materials mining_sheet.json rates above 0% on `ground`, A-Z."""
    return [name for name in spotmark.MATERIALS if main._sheet.rate(ground, name)]


def filled(popup):
    return {name for name, chip in popup.chips.items() if chip.cget("look") == "filled"}


def key(popup, name):
    """`name` pressed in `popup`: Tk hands a key to the focus window, so the popup takes the focus
    first; a key sent while another program is in front is lost (the earlier 7c/8a flake)."""
    popup.focus_force()
    popup.update()
    (popup.focus_get() or popup).event_generate(name)
    popup.update()


def owner(popup):
    """Win32 owner of the popup's frame window (GW_OWNER), 0 for none; None off Windows."""
    try:
        import ctypes
        user32 = ctypes.windll.user32
    except (ImportError, AttributeError, OSError):
        return None
    return user32.GetWindow(user32.GetParent(popup.winfo_id()), 4) or 0


def spin_of(popup):
    return next(w for w in popup.winfo_children()[1].winfo_children() if isinstance(w, tk.Spinbox))


def grab(root, widget, name):
    from PIL import ImageGrab
    import run as uicheck
    widget.lift()
    root.update()
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    w, h = widget.winfo_width(), min(widget.winfo_height(), 700)
    covered = uicheck.foreign_windows(x, y, x + w, y + h)
    if covered:
        return f"covered at {covered[:2]}"
    ratio = ImageGrab.grab().width / root.winfo_screenwidth()
    ImageGrab.grab(bbox=tuple(int(v * ratio) for v in (x, y, x + w, y + h))).save(
        os.path.join(OUT, name))
    return ""


def section_line(index):
    section = scan._sections.get(index)
    return str(section.line.cget("text")) if section else None


def seen_row_text(index):
    """Texts of the seen row under location `index`, or None without one."""
    section = scan._sections.get(index)
    if section is None:
        return None
    for row in section.box.winfo_children():
        words = texts(row)
        if any(t.strip() == "seen" for t in words):
            return [t.strip() for t in words if t.strip()]
    return None


def run(root):
    # 0. A schema-2 db from before 8.7.0 is upgraded in place on first open.
    check("0a schema 6 (9.0.0), table seen there", version() == 6 and "seen" in tables(),
          (version(), tables()))
    check("0b the bookmark survived the upgrade",
          [r["material"] for r in rs_api.bookmarks()] == ["Monazite"],
          [r.get("material") for r in rs_api.bookmarks()])

    seen.put(*OTHER)
    panel = main.build(root)
    panel.pack()
    root.update()

    # 1. Panel (8.7.1): no + Location, Hide back in column 2; the head no wider than the fields,
    #    with the live count text of 2026-12-21.
    hide = find(panel, "Hide")
    check("1a panel head: no + Location, Hide in column 2", find(panel, seenbox.ADD_TEXT) is None
          and hide is not None and hide.grid_info()["column"] == 2, hide and hide.grid_info())
    head = hide.master
    main._scan_count.config(text="22 landable")
    root.update()
    whole = panel.winfo_reqwidth()
    head.grid_remove()
    root.update()
    fields = panel.winfo_reqwidth()
    head.grid()
    root.update()
    check("1c panel no wider with the head than without it", whole <= fields,
          f"with head {whole} px, without {fields} px, count {main._scan_count.cget('text')!r}")
    main._toggle_fields()
    root.update()
    shown = find(panel, "Show")
    check("1b fields hidden: Show in column 2, still no + Location", shown is not None
          and shown.grid_info()["column"] == 2 and find(panel, seenbox.ADD_TEXT) is None
          and not main._card_button.winfo_ismapped(), shown and shown.grid_info()["column"])
    main._toggle_fields()
    root.update()

    def add():
        """RhinoData's + Location, on the body it shows."""
        find(scan._panes["tab"], seenbox.ADD_TEXT).invoke()
        root.update()

    # 2. Near body 2, location 7 targeted: RhinoData on body 2, its + Location opens on them.
    status_json(Flags=0, BodyName=B2, Latitude=1.0, Longitude=2.0, PlanetRadius=RADIUS,
                Destination={"Body": 2, "Name": "$SAA_Unknown_Signal:#index=7;"})
    main.open_scan()
    scan._window.geometry("1500x700+0+0")
    root.update()
    add()
    popup = box()
    check("2a popup open", popup is not None, "")
    name, here, kind = header_texts(popup)
    check("2b header: body 2, 'you are here', its ground", name == "2" and here
          and "Metal" in kind and "Ls" in kind, (name, here, kind))
    check("2c location 7 from Status.json Destination", spin_of(popup).get() == "7", spin_of(popup).get())
    check("2d window title Add location", popup.title() == "Add location", popup.title())

    # 3. Chips (9.3.0): only those mining_sheet.json rates above 0% on the body's ground, A-Z;
    #    no link to show the rest.
    ground = main._register.ground(SYSTEM, B2)
    want = rated(ground)
    order = list(popup.chips)
    check("3a only the ground's materials, A-Z, fewer than 37, no Bromellite; Platinum, no Water",
          order == want and 0 < len(order) < 37 and "Bromellite" not in order
          and "Platinum" in order and "Water" not in order,
          f"{len(order)} chips, ground rates {len(want)}")
    check("3b no 'All 37 materials' link; ground line 'Found on Metal-Rich World, A-Z'",
          find(popup, f"All {len(spotmark.MATERIALS)} materials", tk.Label) is None
          and find(popup, "Found on Metal-Rich World, A-Z", tk.Label) is not None, "")
    reason = grab(root, popup, "popup-ground.png")
    check("3c grab popup-ground.png", not reason, reason)

    # 4. Change: the system's three bodies; a pick changes header and chips.
    change = find(popup, "Change", tk.Menubutton)
    menu = change.nametowidget(change["menu"]) if change else None
    labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)] if menu else []
    check("4a Change lists the 3 landable bodies", len(labels) == 3
          and [lab.split()[0] for lab in labels] == ["1", "2", "3"], labels)
    menu.invoke(2)
    root.update()
    name3, here3, kind3 = header_texts(popup)
    check("4b body 3 picked: header 3, no 'you are here'", name3 == "3" and not here3, (name3, here3, kind3))
    ground3 = main._register.ground(SYSTEM, B3)
    order3 = list(popup.chips)
    check("4c body 3: another ground, its own materials, A-Z",
          ground3 != ground and order3 == rated(ground3), f"{ground3}: {len(order3)} chips")
    # 4d. Platinum ticked by hand on body 3, then Change to body 1 (Rocky, no Platinum): the tick
    #     keeps its chip there.
    popup.chips["Platinum"].invoke()
    menu.invoke(0)
    root.update()
    ground1 = main._register.ground(SYSTEM, B1)
    order1 = [name for name in popup.chips if name != "Platinum"]
    check("4d body 1 (Rocky): its own materials, not body 2's; line 'Found on Rocky World, A-Z'",
          order1 == rated(ground1) and order1 != want and "Platinum" not in rated(ground1)
          and find(popup, "Found on Rocky World, A-Z", tk.Label) is not None,
          f"{ground1}: {len(order1)} chips")
    check("4e hand-ticked Platinum kept, chip shown on body 1", filled(popup) == {"Platinum"}
          and "Platinum" in popup.chips, sorted(filled(popup)))
    popup.chips["Platinum"].invoke()
    menu.invoke(1)
    root.update()

    # 5. Refusals: nothing ticked; no location.
    key(popup, "<Return>")
    root.update()
    check("5a Save with no material: refused, no row", seenbox.is_open() and rows() == []
          and status_text(popup).startswith("Pick at least 1 material"), status_text(popup))
    spin_of(popup).delete(0, "end")
    popup.chips["Platinum"].invoke()
    key(popup, "<Return>")
    root.update()
    check("5b Save with no location: refused, no row", seenbox.is_open() and rows() == []
          and "Set the location" in status_text(popup), status_text(popup))
    spin_of(popup).insert(0, "0")
    key(popup, "<Return>")
    root.update()
    check("5c Save with location 0: refused, no row", seenbox.is_open() and rows() == []
          and "Set the location" in status_text(popup), status_text(popup))
    # 5d. 9.0.0: a loc typed digit by digit ("1", "12"), nothing stored at either, keeps the hand
    #     ticks; on 8.7.3 the second digit cleared them (the first marked them as loaded).
    spin_of(popup).delete(0, "end")
    spin_of(popup).insert("end", "1")
    spin_of(popup).insert("end", "2")
    root.update()
    check("5d loc typed '1' then '12': Platinum still ticked", filled(popup) == {"Platinum"},
          sorted(filled(popup)))
    spin_of(popup).delete(0, "end")
    spin_of(popup).insert(0, "7")
    root.update()

    # 6. Save: Platinum and Gold, a note; Enter saves and closes. No chip off the ground.
    off_ground = next(m for m in spotmark.MATERIALS if m not in want)
    check("6 no chip for a material off the ground", off_ground not in popup.chips, off_ground)
    popup.chips["Gold"].invoke()
    note = next(w for w in popup.winfo_children()[1].winfo_children() if isinstance(w, tk.Entry))
    note.insert(0, "north rim")
    key(popup, "<Return>")
    root.update()
    stored = sorted(["Platinum", "Gold"], key=spotmark.MATERIALS.index)
    check("6a stored: body 2, loc 7, both materials, note", rows() == [(B2, 7, stored, "north rim")], rows())
    check("6b window closed on Save", not seenbox.is_open(), "")
    check("6c RhinoData status line says what was saved", "loc 7" in scan._state["status"]
          and "seen" in scan._state["status"], scan._state["status"])

    # 7. Reopen: ticks and note loaded. A stored material off the ground (a team row, an old save)
    #    gets its chip, so Save keeps it or the user unticks it.
    add()
    popup = box()
    check("7a reopened on loc 7: both ticked", filled(popup) == set(stored), sorted(filled(popup)))
    key(popup, "<Escape>")
    root.update()
    seen.put(SYSTEM, B2, 7, ["Platinum", off_ground], "north rim")
    add()
    popup = box()
    check("7b stored off-ground material shown and ticked, one chip more than the ground",
          off_ground in filled(popup) and len(popup.chips) == len(want) + 1, len(popup.chips))
    popup.chips[off_ground].invoke()
    key(popup, "<Return>")
    root.update()
    check("7c second Save replaces, one row", rows() == [(B2, 7, ["Platinum"], "north rim")], rows())

    # 8. Typing a loc loads what is stored there; Esc closes without writing.
    add()
    spin_of(box()).delete(0, "end")
    spin_of(box()).insert(0, "3")
    root.update()
    empty = filled(box())
    spin_of(box()).delete(0, "end")
    spin_of(box()).insert(0, "7")
    root.update()
    check("8a typed loc 3: nothing ticked; typed loc 7: Platinum loaded",
          empty == set() and filled(box()) == {"Platinum"}, (sorted(empty), sorted(filled(box()))))
    box().chips["Osmium"].invoke()
    key(box(), "<Escape>")
    root.update()
    check("8b Esc closes, nothing written", not seenbox.is_open()
          and rows() == [(B2, 7, ["Platinum"], "north rim")], rows())

    # 9. Ctrl+Alt+L (main.location_key, 8.7.2): registered; near body 2 it opens there; without a
    #    Status.json body the targeted one; docked (BodyName, no Latitude) that body; a star: no body.
    action = next((a for a in hotkey.ACTIONS if a[0] == hotkey.LOCATION), None)
    check("9 hotkey Add location, default Ctrl+Alt+L, in Settings' list", action is not None
          and action[1:3] == ("Add location", "Ctrl+Alt+L"), action)
    status_json(Flags=0, BodyName=B2, Latitude=1.0, Longitude=2.0, PlanetRadius=RADIUS,
                Destination={"Body": 2, "Name": "$SAA_Unknown_Signal:#index=7;"})
    main.location_key()
    root.update()
    name, here, _kind = header_texts(box())
    check("9d key near body 2: body 2, 'you are here', loc 7, Platinum loaded",
          name == "2" and here and spin_of(box()).get() == "7" and filled(box()) == {"Platinum"},
          (name, here, spin_of(box()).get(), sorted(filled(box()))))
    key(box(), "<Escape>")
    root.update()
    status_json(Flags=0)
    main._target = (B3, 5)
    main.location_key()
    root.update()
    name, here, _kind = header_texts(box())
    check("9a no Status.json body: targeted body 3, its loc 5", name == "3" and not here
          and spin_of(box()).get() == "5", (name, here, spin_of(box()).get()))
    key(box(), "<Escape>")
    root.update()
    main._target = None
    status_json(Flags=0, BodyName=B1)
    main.location_key()
    root.update()
    name, here, _kind = header_texts(box())
    check("9c BodyName without Latitude, landable: body 1, 'you are here'", name == "1" and here,
          (name, here))
    key(box(), "<Escape>")
    root.update()
    status_json(Flags=0, BodyName=f"{SYSTEM} A")         # the star: not landable, not taken
    main.location_key()
    root.update()
    popup = box()
    name, _here, kind = header_texts(popup)
    spin_of(popup).insert(0, "3")
    popup.chips[next(iter(popup.chips))].invoke()
    key(popup, "<Return>")
    root.update()
    check("9a2 no body, so no ground: all 37 chips, line 'All materials, A-Z'",
          len(popup.chips) == 37 and find(popup, "All materials, A-Z", tk.Label) is not None,
          len(popup.chips))
    check("9b no body: 'no body', what to do, nothing written", name == "no body"
          and kind == seenbox.NO_BODY and status_text(popup) == seenbox.NO_BODY and len(rows()) == 1,
          (name, kind, status_text(popup), rows()))
    key(popup, "<Escape>")
    root.update()

    # 9f. Near body 2, a location on body 3 targeted (Destination.Body = its BodyID): the window on
    #     body 3 and that loc; the same target in another system: ignored, body 2.
    status_json(Flags=0, BodyName=B2, Latitude=1.0, Longitude=2.0, PlanetRadius=RADIUS,
                Destination={"System": ADDR, "Body": 3, "Name": "$SAA_Unknown_Signal:#index=5;"})
    main.location_key()
    root.update()
    aimed = header_texts(box()) + (spin_of(box()).get(),)
    key(box(), "<Escape>")
    status_json(Flags=0, BodyName=B2, Latitude=1.0, Longitude=2.0, PlanetRadius=RADIUS,
                Destination={"System": ADDR + 1, "Body": 3, "Name": "$SAA_Unknown_Signal:#index=5;"})
    main.location_key()
    root.update()
    elsewhere = header_texts(box())[0]
    key(box(), "<Escape>")
    root.update()
    check("9f near body 2, loc 5 on body 3 targeted: window on 3, loc 5, no 'you are here'; "
          "a target in another system: body 2",
          aimed[0] == "3" and not aimed[1] and aimed[3] == "5" and elsewhere == "2",
          (aimed, elsewhere))

    # 9e. EDMC low on the screen (2026-12-21: Save went below it): the window is moved up,
    #     Save inside the monitor's work area.
    status_json(Flags=0, BodyName=B2, Latitude=1.0, Longitude=2.0, PlanetRadius=RADIUS)
    place = root.geometry()
    root.geometry(f"+40+{root.winfo_screenheight() - 120}")
    root.update()
    main.location_key()
    root.update()
    popup = box()
    save_button = find(popup, "Save location")
    area = minimap._monitor_rect(popup.winfo_rootx(), popup.winfo_rooty(), 10, 10, work=True) \
        or (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
    low = save_button.winfo_rooty() + save_button.winfo_height()
    under = popup.winfo_rooty() + popup.winfo_height()
    check("9e EDMC at the screen bottom: window and Save inside the work area",
          low <= area[3] and under <= area[3] and popup.winfo_rooty() >= area[1],
          f"Save bottom {low}, window bottom {under}, work area {area}")
    # 9e2. Change to body 1 (Rocky, more chips than Metal-Rich): the taller window moved up again.
    menu = popup.nametowidget(find(popup, "Change", tk.Menubutton)["menu"])
    menu.invoke(0)
    root.update()
    low = save_button.winfo_rooty() + save_button.winfo_height()
    under = popup.winfo_rooty() + popup.winfo_height()
    check("9e2 then Change to body 1 (more chips): window and Save still inside the work area",
          len(popup.chips) > len(rated(main._register.ground(SYSTEM, B2)))
          and low <= area[3] and under <= area[3],
          f"{len(popup.chips)} chips, Save bottom {low}, window bottom {under}, work area {area}")
    key(popup, "<Escape>")
    root.geometry(place)
    root.update()

    # 10. RhinoData on body 2: loc 7 has a Monazite bookmark; seen Monazite + Platinum there,
    #     loc 9 seen only. The Monazite seen drops out (bookmarked).
    seen.put(SYSTEM, B2, 7, ["Monazite", "Platinum"], "north rim")
    seen.put(SYSTEM, B2, 9, ["Osmium", "Gold"])
    status_json(Flags=0, BodyName=B2, Latitude=1.0, Longitude=2.0, PlanetRadius=RADIUS)
    scan._state["opened"].update({(B2, 7), (B2, 9)})
    scan._draw()
    root.update()
    check("10a loc 7: 1 deposit, 1 seen", (section_line(7) or "").startswith("1 deposit  ·  1 seen"),
          section_line(7))
    check("10b loc 7 seen row: Platinum only (Monazite is bookmarked)",
          seen_row_text(7) == ["seen", "Platinum", "north rim"], seen_row_text(7))
    check("10c loc 9 listed with no bookmark: 0 deposits, 2 seen",
          (section_line(9) or "").startswith("0 deposits  ·  2 seen"), section_line(9))
    check("10d loc 9 seen row: Gold, Osmium in MATERIALS order",
          seen_row_text(9) == ["seen", "Gold", "Osmium"], seen_row_text(9))
    tab = scan._panes["tab"]
    plus, fold = find(tab, seenbox.ADD_TEXT), find(tab, "Fold all")
    check("10e + Location left of Fold all", plus is not None and fold is not None
          and plus.winfo_rootx() < fold.winfo_rootx(), "")
    seens = [find(scan._sections[i].arrow.master, scan.SEEN_TEXT) for i in (7, 9)]
    check("10f + Seen on both loc lines", all(seens), seens)
    reason = grab(root, scan._window, "list-seen.png")
    check("10g grab list-seen.png", not reason, reason)

    # 11. + Seen on loc 9: locked, ticks loaded; untick all removes the location.
    seens[1].invoke()
    root.update()
    popup = box()
    name, _here, _kind = header_texts(popup)
    check("11a + Seen: body 2, loc 9 locked, no Change", name == "2" and spin_of(popup).get() == "9"
          and str(spin_of(popup).cget("state")) == "disabled"
          and find(popup, "Change", tk.Menubutton) is None, (name, spin_of(popup).get()))
    check("11f + Seen popup: no owner window, so a click in it does not raise RhinoData",
          popup.wm_transient() == "" and owner(popup) in (0, None), (popup.wm_transient(), owner(popup)))
    check("11b + Seen: Gold and Osmium ticked", filled(popup) == {"Gold", "Osmium"}, sorted(filled(popup)))
    reason = grab(root, popup, "popup-seen.png")
    check("11c grab popup-seen.png", not reason, reason)
    for name in ("Gold", "Osmium"):
        popup.chips[name].invoke()
    check("11d none ticked: Save says it removes", "Save removes" in status_text(popup), status_text(popup))
    key(popup, "<Return>")
    root.update()
    check("11e loc 9 gone from table and list", all(loc != 9 for _b, loc, _m, _n in rows())
          and 9 not in scan._sections, (rows(), list(scan._sections)))

    # 12. RhinoData + Location on body 2, loc 12: list redrawn with it.
    plus = find(scan._panes["tab"], seenbox.ADD_TEXT)
    plus.invoke()
    root.update()
    popup = box()
    spin_of(popup).delete(0, "end")
    spin_of(popup).insert(0, "12")
    popup.chips["Platinum"].invoke()
    key(popup, "<Return>")
    root.update()
    check("12 RhinoData + Location: loc 12 listed after Save", 12 in scan._sections
          and (section_line(12) or "").startswith("0 deposits  ·  1 seen"),
          (list(scan._sections), section_line(12)))

    # 12b. A body with no bookmark: + Location there, the popup on that body.
    scan._state["body"] = B1
    scan._draw()
    root.update()
    plus = find(scan._panes["tab"], seenbox.ADD_TEXT)
    if plus is not None:
        plus.invoke()
        root.update()
    name = header_texts(box())[0] if box() else None
    check("12b body 1, no bookmark: + Location listed, popup on body 1", plus is not None and name == "1",
          name)
    if box():
        key(box(), "<Escape>")
    # 12c. A body neither scanned nor bookmarked, seen materials only: listed with them.
    ghost = f"{SYSTEM} 9"
    seen.put(SYSTEM, ghost, 4, ["Gold"])
    scan._state["body"] = ghost
    scan._state["opened"].add((ghost, 4))
    scan._draw()
    root.update()
    check("12c unscanned body with seen only: listed, loc 4 with Gold",
          scan._panes["body"]["name"] == ghost and seen_row_text(4) == ["seen", "Gold"],
          (scan._panes["body"]["name"], seen_row_text(4)))
    find(scan._sections[4].arrow.master, scan.SEEN_TEXT).invoke()
    root.update()
    popup = box()
    check("12c2 + Seen on the unscanned body: no ground, all 37 chips, Gold ticked",
          popup is not None and len(popup.chips) == 37 and filled(popup) == {"Gold"}
          and find(popup, "All materials, A-Z", tk.Label) is not None,
          len(popup.chips) if popup else None)
    if popup:
        key(popup, "<Escape>")
        root.update()
    seen.put(SYSTEM, ghost, 4, [])
    scan._state["body"] = B2
    scan._draw()
    root.update()

    # 12d. A body clicked in RhinoData's left rail (scan._pick_body, the row's click callback):
    #      the open window follows; a + Seen window (locked) does not.
    status_json(Flags=0, BodyName=B2, Latitude=1.0, Longitude=2.0, PlanetRadius=RADIUS)
    main.location_key()
    root.update()
    scan._pick_body(B3)
    root.update()
    followed = header_texts(box())[0] if box() else None
    key(box(), "<Escape>")
    scan._pick_body(B2)
    scan._state["opened"].add((B2, 7))
    scan._draw()
    root.update()
    find(scan._sections[7].arrow.master, scan.SEEN_TEXT).invoke()
    root.update()
    scan._pick_body(B3)
    root.update()
    kept = header_texts(box())[0] if box() else None
    check("12d rail click on body 3: the open window moves to 3; a + Seen window stays on 2",
          followed == "3" and kept == "2", (followed, kept))
    key(box(), "<Escape>")
    scan._pick_body(B2)
    root.update()

    # 13. Loc 14 seen Osmium only: under the Platinum filter it must stay out.
    seen.put(SYSTEM, B2, 14, ["Osmium"])
    scan._draw()
    root.update()
    check("13 loc 14 (Osmium) listed", 14 in scan._sections, list(scan._sections))

    # 14. Material filter Platinum: loc 7 (seen only) and 12 listed, 14 (Osmium) not.
    main._filter.set("Platinum")
    root.update()
    shown = set(scan._sections)
    check("14a filter Platinum: loc 7 and 12 by their seen rows, not 14", shown == {7, 12}, sorted(shown))
    check("14b loc 7 under Platinum: 0 deposits, 1 seen",
          (section_line(7) or "").startswith("0 deposits  ·  1 seen"), section_line(7))

    # 14f. 9.0.0 (user, 2026-12-22: Grandidierite, 1 a clicked, its seen-only loc 4 folded): a body
    #      clicked under a filter unfolds every listed location, the seen-only one included.
    scan._state["opened"] -= {(B2, index) for index in (7, 12)}
    scan._pick_body(B3)
    scan._pick_body(B2)
    root.update()
    arrows = {i: str(scan._sections[i].arrow.cget("text")) for i in scan._sections}
    check("14f click body 2 under Platinum: loc 7 (seen only) and 12 unfolded, Platinum row shown",
          arrows == {7: "▼", 12: "▼"} and seen_row_text(7) == ["seen", "Platinum", "north rim"],
          (arrows, seen_row_text(7)))
    main._filter.set(main.ALL_MATERIALS)
    root.update()

    # 14g. Without a filter a click unfolds nothing: a hand fold stays.
    scan._state["opened"] -= {(B2, index) for index in scan._sections}
    scan._pick_body(B3)
    scan._pick_body(B2)
    root.update()
    unfolded = sorted(i for i in scan._sections if scan._unfolded(B2, i))
    check("14g click body 2 under All: nothing unfolded", unfolded == [], unfolded)

    # 14c. 8.7.3 (2026-12-21: the picked planet stayed under a filter it does not carry): a material
    #      body 2's ground lacks, carried by another listed ground. Body 2 leaves the rail, nothing
    #      is picked, no other body jumps in; a seen-only body with it is listed; All brings 2 back.
    register, sheet = scan._shown_register(scan._scan[0]), main._sheet
    grounds = {e["name"]: e["ground"] for e in scan._bodies(register, sheet, None)}
    lacking = next(m for m in spotmark.MATERIALS if sheet.rate(grounds[B2], m) is None
                   and any(sheet.rate(g, m) for n, g in grounds.items() if g and n != B2))
    seen.put(SYSTEM, ghost, 4, [lacking])
    main._filter.set(lacking)
    root.update()
    names = [e["name"] for e in scan._bodies(register, sheet, lacking)]
    middle = texts(scan._panes["middle"])
    check(f"14c filter {lacking}: body 2 off the rail, nothing picked, 'Pick a body on the left'",
          B2 not in names and names and scan._panes["body"] is None
          and scan._state["body"] == B2 and "Pick a body on the left" in middle,
          (names, scan._panes["body"] and scan._panes["body"]["name"], middle[:3]))
    check(f"14d seen-only body with {lacking} listed under the filter", ghost in names, names)
    main._filter.set(main.ALL_MATERIALS)
    root.update()
    check("14e filter All: body 2 picked again",
          scan._panes["body"] is not None and scan._panes["body"]["name"] == B2,
          scan._panes["body"] and scan._panes["body"]["name"])
    seen.put(SYSTEM, ghost, 4, [])
    root.update()

    # 15. Local only: no seen material reaches the bookmarks the upload reads.
    check("15 rs_api.bookmarks(): only the one bookmark",
          [r["material"] for r in rs_api.bookmarks()] == ["Monazite"],
          [r.get("material") for r in rs_api.bookmarks()])
    check("16 other bodies untouched", all(b == B2 for b, *_ in rows()), rows())
    other = seen.for_system(OTHER[0])
    check("17 another system's row untouched",
          other == {OTHER[1]: {OTHER[2]: {"materials": OTHER[3], "note": OTHER[4]}}}, other)


def version():
    with sqlite3.connect(database.PATH) as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def tables():
    with sqlite3.connect(database.PATH) as conn:
        return sorted(r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"))


# A dev db stamped 3 by the unreleased 8.2.4 rigs cap (345ad43): no table seen, one bookmark at
# loc 7 of body 2. A released 8.6.0 db is 2; both are under 4 and take the same path.
with sqlite3.connect(database.PATH) as conn:
    conn.executescript(database.SCHEMA)
    conn.execute("DROP TABLE seen")
    conn.execute("PRAGMA user_version = 3")
with sqlite3.connect(database.PATH) as conn:
    record = {"system": SYSTEM, "planet_name": B2, "location_index": 7, "commodity": "Monazite",
              "rigs": 3, "amount": "High", "latitude": 1.0, "longitude": 2.0, "planet_radius": RADIUS,
              "marked_at": "2026-12-01T10:00:00+00:00"}
    database.write_bookmark(conn, record)

# A running EDMC holds the hotkeys: main.start's 'keys taken' warning would wait for OK.
tk.messagebox.showwarning = lambda title, text, **_: print(f"popup not shown: {title}")
minimap.config = main.config = Config({minimap.PANEL_KEY: True})
paths.journal_dir = lambda: OUT
coverage.clear_old_textures = lambda: None
main.start(PLUGIN)
main.journal_entry("E2E", False, SYSTEM, None,
                   {"event": "FSDJump", "StarSystem": SYSTEM, "SystemAddress": ADDR}, {})
for number, kind in BODIES.items():
    main.journal_entry("E2E", False, SYSTEM, None, {
        "event": "Scan", "ScanType": "Detailed", "StarSystem": SYSTEM, "SystemAddress": ADDR,
        "BodyName": f"{SYSTEM} {number}", "BodyID": number, "PlanetClass": kind,
        "Landable": True, "DistanceFromArrivalLS": 100.0 * number, "SurfaceGravity": 1.0,
        "Radius": RADIUS, "Volcanism": ""}, {})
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
