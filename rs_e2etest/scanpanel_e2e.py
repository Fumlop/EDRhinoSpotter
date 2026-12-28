"""E2E harness: the panel above the RhinoData bookmark list. Checks and blind spots: scanpanel.md.

Run from the plugin folder:  python rs_e2etest/scanpanel_e2e.py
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
import tkinter.font as tkfont                           # noqa: E402

from rs_core import cards, coverage, database, palette, paths, team   # noqa: E402
from rs_ui import main, minimap, scan                    # noqa: E402
import uipress  # noqa: E402

assert database.PATH.startswith(OUT), database.PATH

SYSTEM, BODY = "E2E Scanpanel", "E2E Scanpanel 1 a"
RADIUS = 1_500_000.0
ON_GROUND = 0x200000 | 0x10          # the Flags amount_e2e bookmarks with

results = []
tree = []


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


def status(flags, altitude=0, lat=10.0):
    with open(os.path.join(JOURNALS, "Status.json"), "w", encoding="utf-8") as handle:
        json.dump({"Flags": flags, "BodyName": BODY, "Latitude": lat, "Longitude": 20.0,
                   "Altitude": altitude, "PlanetRadius": RADIUS, "Heading": 0}, handle)


def rows():
    return [r for r in cards.for_system(SYSTEM) if r.get("planet_name") == BODY]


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


def copy():
    return main._docked


def alive(widget):
    return widget is not None and bool(widget.winfo_exists())


def open_now():
    main.open_scan()
    scan._window.geometry("+-4000+-4000")
    pump(0.3)


def find(frame, kind, **match):
    """The first descendant of `frame` of `kind` whose options equal `match`."""
    stack = [frame]
    while stack:
        widget = stack.pop(0)
        if isinstance(widget, kind) and all(str(widget.cget(k)) == str(v) for k, v in match.items()):
            return widget
        stack.extend(widget.winfo_children())
    return None


def describe(widget, depth=0):
    text = ""
    if "text" in widget.keys():
        text = repr(str(widget.cget("text")))
    tree.append(f"{'  ' * depth}{widget.winfo_class()} {text}".rstrip())
    for child in widget.winfo_children():
        describe(child, depth + 1)


def menu_labels(menu):
    inner = menu["menu"]
    return [inner.entrycget(i, "label") for i in range(inner.index("end") + 1)]


paths.journal_dir = lambda: JOURNALS
coverage.clear_old_textures = lambda: None
config = Config()
minimap.config = config
minimap.nb = Notebook
main.start(PLUGIN)
main.journal_entry("E2E", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
main._register.adopt(SYSTEM, [{"name": BODY, "ground": "rock 80%+ [silicate vapour geysers]",
                               "distance": 1284.0, "locations": 22, "volcanism": "",
                               "planet_class": "Rocky body"}])
root = tk.Tk()
root.withdraw()

try:
    main.build(root)
    status(0)
    root.update()

    # 1. default on; off builds nothing
    check("1 setting unset: panel_in_scan() on", minimap.panel_in_scan() is True, "")
    config.set(minimap.PANEL_KEY, False)
    open_now()
    check("1 setting off: no copy", not copy() and scan._dock is None, f"{copy()} {scan._dock}")

    # 2. setting on
    config.set(minimap.PANEL_KEY, True)
    open_now()
    dock = copy().get("frame")
    check("2 copy is a child of the RhinoData window", alive(dock) and dock.winfo_toplevel() is scan._window,
          f"{dock}")
    check("2 copy mapped", alive(dock) and dock.winfo_ismapped(), "")
    master = root.nametowidget(dock.pack_info()["in"]) if alive(dock) and dock.winfo_manager() else None
    slaves = master.pack_slaves() if master else []
    check("2 copy packed above the list", dock in slaves and slaves.index(dock) < len(slaves) - 1,
          f"index {slaves.index(dock) if dock in slaves else None} of {len(slaves)}")
    check("2 scan._dock is the copy", scan._dock is dock, f"{scan._dock}")
    check("2 copy has no RhinoData button; EDMC's panel has one",
          find(dock, tk.Button, text="RhinoData") is None
          and find(main._frame, tk.Button, text="RhinoData") is not None, "")
    version = f"Version {main.update.RUNNING}"
    check("2 copy has no version label or landable count; EDMC's panel has both",
          find(dock, tk.Label, text=version) is None and copy().get("count") is None
          and find(main._frame, tk.Label, text=version) is not None and main._scan_count is not None, "")
    ends = [w.winfo_rootx() + w.winfo_width() for w in dock.winfo_children() if w.winfo_ismapped()
            and not isinstance(w, tk.Label)]
    edge = master.winfo_rootx() + master.winfo_width()
    check("2 every field of the copy ends inside its pane", ends and max(ends) <= edge, f"{ends} / {edge}")

    # 3. the copy's own variables (9.1.0): what is set there stays out of EDMC's panel
    own = copy()["variables"]
    entry = find(dock, tk.Spinbox, textvariable=str(own["loc"]))
    entry.delete(0, "end")
    entry.insert(0, "7")
    uipress.rig(uipress.rays(dock), 4)
    main._amount.set("Low")
    main._density.set("")
    amount_copy = uipress.chips(dock, "Low", "Med", "High", "Empty")
    uipress.chips(dock, "Low", "Med", "High").buttons["High"].invoke()
    check("3 Location typed in the copy: its own variable, not main._loc",
          own["loc"].get() == "7" and main._loc.get() != "7", f"{own['loc'].get()!r} {main._loc.get()!r}")
    check("3 Rigs pressed in the copy: its own, main._rigs untouched",
          own["rigs"].get() == "4" and main._rigs.get() != "4", f"{own['rigs'].get()!r} {main._rigs.get()!r}")
    check("3 EDMC-side Amount Low does not show in the copy", amount_copy is not None
          and amount_copy.buttons["Low"].cget("look") != "filled", amount_copy)
    check("3 Density picked in the copy: its own, main._density untouched",
          own["density"].get() == "High" and main._density.get() == "", repr(main._density.get()))

    # 4. Bookmark state follows the ground
    card = copy()["card"]
    status(0, altitude=5000)
    check("4 off the ground: copy's Bookmark disabled",
          pump_until(lambda: str(card.cget("state")) == "disabled", 2.5), str(card.cget("state")))
    status(ON_GROUND)
    check("4 on the ground: copy's Bookmark normal",
          pump_until(lambda: str(card.cget("state")) == "normal", 2.5), str(card.cget("state")))
    check("4 EDMC's Bookmark normal too", str(main._card_button.cget("state")) == "normal",
          str(main._card_button.cget("state")))

    # 5. pick and press in the copy
    menu = copy()["menu"]
    labels = menu_labels(menu)
    material = main._materials()[0]
    menu["menu"].invoke(labels.index(material))
    check("5 Material picked in the copy: its own variable", own["material"].get() == material,
          own["material"].get())
    card.invoke()
    check("5 copy's Bookmark saved one bookmark", pump_until(lambda: len(rows()) == 1), f"{len(rows())} rows")
    row = rows()[0] if rows() else {}
    saved = tuple(row.get(k) for k in ("location_index", "rigs", "amount", "density", "commodity"))
    check("5 it has the copy's location 7, rigs 4, amount High (EDMC's when the copy was built), density High, the material",
          saved == (7, 4, "High", "High", material), repr(saved))
    check("5 EDMC's variables now hold what the copy's Bookmark saved",
          (main._loc.get(), main._rigs.get(), main._material.get()) == ("7", "4", material),
          repr((main._loc.get(), main._rigs.get(), main._material.get())))
    # The worker's _on_ui bounce needs a running mainloop; this harness pumps
    # update(), so the bounce is dropped and _report is called here instead.
    main._report(None, main._card_token)
    check("5 copy's button says completed like EDMC's",
          str(card.cget("text")) == str(main._card_button.cget("text")) == main.DONE_TEXT,
          f"{card.cget('text')} / {main._card_button.cget('text')}")

    # 5a. the copy does not edit the picked bookmark (9.2.0); the row's pencil opens Edit
    open_now()
    picked = rows()[0]
    own = copy()["variables"]
    own["loc"].set("9")                 # unlike the bookmark's 7 and 4: a fill would show
    own["rigs"].set("5")
    edmc = (main._loc.get(), main._rigs.get(), main._material.get(), main._amount.get())
    scan._state["body"] = picked["planet_name"]
    scan._state["opened"].add((picked["planet_name"], picked["location_index"]))
    scan._pick_record(picked)
    scan._draw()
    root.update()
    check("5a a pick leaves the copy's fields as the commander set them (9, 5, the material)",
          (own["loc"].get(), own["rigs"].get(), own["material"].get()) == ("9", "5", material),
          repr({k: v.get() for k, v in own.items()}))
    check("5a and EDMC's variables", (main._loc.get(), main._rigs.get(), main._material.get(),
                                      main._amount.get()) == edmc, repr(edmc))

    def click(widget):
        """A real click's events on `widget`: Enter, press, release; then any idle handler runs."""
        widget.focus_force()
        for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
            widget.event_generate(event, x=3, y=3)
        pump(0.3)

    before = dict(rows()[0])
    click(uipress.chips(copy()["frame"], "Low", "Med", "High", "Empty").buttons["Depleted"])
    entry = find(copy()["frame"], tk.Spinbox, textvariable=str(own["loc"]))
    entry.delete(0, "end")
    entry.insert(0, "3")
    entry.focus_force()
    entry.event_generate("<KeyRelease>", keysym="Return")
    uipress.rig(uipress.rays(copy()["frame"]), 2)
    pump(0.5)
    row = rows()[0]
    check("5a Empty clicked, Location 3 and Enter, Rigs 2 in the copy: the picked bookmark is unchanged",
          (row.get("amount"), row.get("depleted_at"), row.get("location_index"), row.get("rigs"),
           row.get("updated_at")) == ("High", None, 7, 4, before.get("updated_at")),
          repr((row.get("amount"), row.get("depleted_at"), row.get("location_index"), row.get("rigs"))))
    check("5a the copy holds Empty, 3, 2", (own["amount"].get(), own["loc"].get(), own["rigs"].get())
          == ("Depleted", "3", "2"), repr((own["amount"].get(), own["loc"].get(), own["rigs"].get())))

    pencil = next((w for w in scan._rows[scan._key(picked)].winfo_children()
                   if getattr(w, "icon", (None,))[0] == "pencil"), None)
    check("5a a pencil icon in the row, right of every widget but the trash",
          pencil is not None and pencil.winfo_ismapped()
          and all(pencil.winfo_x() >= w.winfo_x() for w in pencil.master.winfo_children()
                  if w.winfo_ismapped() and getattr(w, "icon", (None,))[0] != "trash"),
          f"{pencil}")
    seen = {}

    def in_edit():
        box = next((w for w in scan._window.winfo_children() if isinstance(w, tk.Toplevel)
                    and w.title() == "Edit bookmark"), None)
        if box is None or box.grab_current() is not box:
            root.after(20, in_edit)
            return
        try:
            seen["box"] = box
            uipress.chips(box, "Low", "Med", "High", "Empty").buttons["Depleted"].invoke()
            next(w for w in uipress.walk(box) if isinstance(w, tk.Button)
                 and w.cget("text") == "Save").invoke()
        except Exception:
            check("5a the Edit window's steps ran to their end", False, traceback.format_exc())
        if box.winfo_exists():
            box.destroy()

    root.after(20, in_edit)
    pencil.invoke()
    pump(0.5)
    row = rows()[0]
    check("5a the pencil opened Edit; Empty and Save: amount Depleted, depleted_at set, loc 7, rigs 4",
          seen.get("box") is not None and row.get("amount") == "Depleted" and row.get("depleted_at")
          and (row.get("location_index"), row.get("rigs")) == (7, 4),
          repr((seen.get("box"), row.get("amount"), row.get("depleted_at"), row.get("location_index"))))
    check("5a the status line names the change", "marked depleted" in scan._state["status"],
          scan._state["status"])
    check("5a the copy's fields untouched by the Edit", (own["amount"].get(), own["loc"].get(), own["rigs"].get())
          == ("Depleted", "3", "2"), repr((own["amount"].get(), own["loc"].get(), own["rigs"].get())))

    # 5b. the player's case: a bookmark picked, the copy set for the next one, Bookmark pressed
    other = main._materials()[1]
    labels = menu_labels(copy()["menu"])
    copy()["menu"]["menu"].invoke(labels.index(other))
    click(uipress.chips(copy()["frame"], "Low", "Med", "High", "Empty").buttons["High"])
    status(ON_GROUND, lat=10.01)        # 262 m north: past cards.SAME_SPOT_M, a new bookmark
    pump_until(lambda: str(copy()["card"].cget("state")) == "normal", 2.5)
    first = dict(rows()[0])
    copy()["card"].invoke()
    check("5b copy's Bookmark with another bookmark picked: a second bookmark", pump_until(lambda: len(rows()) == 2),
          f"{len(rows())} rows")
    main._report(None, main._card_token)
    kept = next((r for r in rows() if r["id"] == first["id"]), {})
    made = next((r for r in rows() if r["id"] != first["id"]), {})
    check("5b the first bookmark keeps loc 7, rigs 4, its material, Depleted",
          tuple(kept.get(k) for k in ("location_index", "rigs", "commodity", "amount")) == (7, 4, material, "Depleted"),
          repr(tuple(kept.get(k) for k in ("location_index", "rigs", "commodity", "amount"))))
    check("5b the new one has loc 3, rigs 2, the other material, High",
          tuple(made.get(k) for k in ("location_index", "rigs", "commodity", "amount")) == (3, 2, other, "High"),
          repr(tuple(made.get(k) for k in ("location_index", "rigs", "commodity", "amount"))))
    pump(0.3)
    check("5b the copy's fields still read 3, 2, the other material",
          (own["loc"].get(), own["rigs"].get(), own["material"].get()) == ("3", "2", other),
          repr((own["loc"].get(), own["rigs"].get(), own["material"].get())))

    # 5c. the new bookmark picked (as the SRV poll does): the fields set for the next one
    scan._pick_record(made)
    pump(0.3)
    click(uipress.chips(copy()["frame"], "Low", "Med", "High", "Empty").buttons["Low"])
    uipress.rig(uipress.rays(copy()["frame"]), 6)
    entry = find(copy()["frame"], tk.Spinbox, textvariable=str(own["loc"]))
    entry.delete(0, "end")
    entry.insert(0, "5")
    entry.focus_force()
    entry.event_generate("<KeyRelease>", keysym="Return")
    pump(0.5)
    now = next((r for r in rows() if r["id"] == made["id"]), {})
    check("5c the new bookmark picked, Low clicked, Rigs 6, Location 5 and Enter: it keeps 3, 2, High",
          (now.get("location_index"), now.get("rigs"), now.get("amount"), now.get("updated_at"))
          == (3, 2, "High", made.get("updated_at")),
          repr((now.get("location_index"), now.get("rigs"), now.get("amount"))))
    check("5c the copy reads 5, 6, Low", (own["loc"].get(), own["rigs"].get(), own["amount"].get())
          == ("5", "6", "Low"), repr((own["loc"].get(), own["rigs"].get(), own["amount"].get())))

    # 5d. the trash icon at the end of the row deletes the bookmark after a yes
    answers, asked, defaults = [], [], []

    def ask(title, message, **options):
        asked.append(message)
        defaults.append(options.get("default"))
        return answers.pop(0)

    def trash_of(record):
        scan._state["opened"].add((record["planet_name"], record["location_index"]))
        scan._draw()
        root.update()
        row = scan._rows.get(scan._key(record))
        icons = [w for w in row.winfo_children() if getattr(w, "icon", None)] if row else []
        return next((w for w in icons if w.icon[0] == "trash"), None), row

    real_ask = scan.messagebox.askyesno
    scan.messagebox.askyesno = ask
    try:
        made = next(r for r in rows() if r["id"] == made["id"])
        scan._pick_record(made)
        trash, row = trash_of(made)
        mapped = [w for w in row.winfo_children() if w.winfo_ismapped()] if row else []
        check("5d a trash icon, the last mapped widget of the row",
              trash is not None and trash.winfo_ismapped()
              and all(trash.winfo_x() > w.winfo_x() for w in mapped if w is not trash),
              f"{trash}")
        answers.append(False)
        trash.invoke()
        pump(0.3)
        check("5d No: asked once, naming loc 3 and the body; both bookmarks kept",
              len(asked) == 1 and "loc 3" in asked[0] and BODY in asked[0]
              and "cannot be undone" in asked[0] and len(rows()) == 2, repr((asked, len(rows()))))
        check("5d the confirm window's default is No", defaults == ["no"], repr(defaults))
        answers.append(True)
        trash, _ = trash_of(made)
        trash.invoke()
        pump(0.3)
        check("5d Yes: that bookmark gone, the other kept",
              [r["id"] for r in rows()] == [first["id"]], repr([r["id"] for r in rows()]))
        check("5d the card dropped it, its row gone, the status line says deleted",
              scan._state["selected"] is None and scan._key(made) not in scan._rows
              and "deleted" in scan._state["status"], repr(scan._state["status"]))

        copied = ("INSERT INTO bookmarks (system, planet_name, commodity, location_index, rigs,"
                  " depleted_at, data) SELECT system, planet_name, commodity, location_index,"
                  " rigs, depleted_at, data FROM bookmarks WHERE id = ?")
        teamed = ("UPDATE bookmarks SET data = json_set(data, '$.team', json('true'),"
                  " '$.server_id', 4242) WHERE id = ?")
        with database.connect() as conn:
            own_id = conn.execute(copied, (first["id"],)).lastrowid
            conn.execute(teamed, (first["id"],))
        database.changed()
        check("5d an own copy on the same spot is passive: only the team one listed",
              [r["id"] for r in rows()] == [first["id"]], repr([r["id"] for r in rows()]))
        mate = rows()[0]
        answers.append(True)
        trash, _ = trash_of(mate)
        trash.invoke()
        pump(0.3)
        check("5d a team bookmark (server_id 4242) deleted: the own copy listed, 4242 hidden",
              [r["id"] for r in rows()] == [own_id] and team.hidden() == {4242},
              repr(([r["id"] for r in rows()], team.hidden())))
        check("5d the status line says the own bookmark shows again",
              "own bookmark of this spot shows again" in scan._state["status"],
              repr(scan._state["status"]))
        check("5d its question says it stays on the team server", "team server" in asked[-1],
              repr(asked[-1]))
    finally:
        scan.messagebox.askyesno = real_ask

    # 6. texts
    main._set_status("E2E status line")
    main._refresh_scan_count()
    check("6 status line mirrored", copy()["status"].cget("text") == main._status.cget("text") == "E2E status line",
          copy()["status"].cget("text"))
    check("6 landable count still set on EDMC's panel", main._scan_count.cget("text") != "",
          repr(main._scan_count.cget("text")))
    check("6 hint mirrored", copy()["hint"].cget("text") == main._hint_label.cget("text"),
          f"{copy()['hint'].cget('text')!r} / {main._hint_label.cget('text')!r}")

    describe(dock)

    # 8. redraws keep the one copy
    before = copy()["frame"]
    for _ in range(10):
        main.open_scan()
    pump(0.3)
    check("8 ten redraws: the same copy", copy()["frame"] is before and alive(before), "")
    stray = [w for w in scan._window.winfo_children() if isinstance(w, tk.Frame)
             and find(w, tk.Spinbox) is not None and w is not before]
    check("8 no second copy in the window", not stray, f"{len(stray)} extra")

    # 10. Mapped tab
    scan._state["view"] = "mapped"
    scan._draw()
    pump(0.2)
    check("10 Mapped tab: copy not mapped", not before.winfo_ismapped(), "")
    scan._state["view"] = "bookmarks"
    scan._draw()
    pump(0.2)
    check("10 back on Bookmarks: copy mapped", before.winfo_ismapped(), "")

    # 15. the Material box: whole, or cut before the indicator
    material_var = copy()["variables"]["material"]
    was, shown = material_var.get(), {}
    for name in (main.NO_MATERIAL, "Quartz Pyroxenite", "Methanol Monohydrate Crystals"):
        material_var.set(name)
        root.update()
        menu = copy()["menu"]
        wide = tkfont.Font(root=root, font=menu.cget("font")).measure(menu.cget("text"))
        shown[name] = (menu.cget("text"), wide + 12 <= menu.winfo_width() - 18)     # padx, indicator
    material_var.set(was)
    # 9.1.1: the box spans the six-row grid, so the longest name fits whole; else an ellipsis.
    longest = shown["Methanol Monohydrate Crystals"][0]
    check("15 Material box: text clear of the indicator, a long name whole or with an ellipsis",
          all(fits for _text, fits in shown.values())
          and [text for text, _fits in shown.values()][:2] == list(shown)[:2]
          and (longest == "Methanol Monohydrate Crystals" or longest.endswith("\u2026")), shown)

    # 11. materials refill
    main._fill_menu()
    check("11 copy's Material menu = EDMC's", menu_labels(copy()["menu"]) == menu_labels(main._menu),
          f"{len(menu_labels(copy()['menu']))} / {len(menu_labels(main._menu))}")

    # 7. update state (after 5: the done text would otherwise take the button back)
    main._show_update("v99.0.0", True)
    card = copy()["card"]
    check("7 copy reads Update in WARN", (str(card.cget("text")), str(card.cget("fg")))
          == ("Update", palette.WARN), f"{card.cget('text')} {card.cget('fg')}")

    # 9. close and reopen
    old = copy()["frame"]
    scan._window.destroy()
    pump(0.2)
    open_now()
    new = copy().get("frame")
    check("9 reopened: a new copy in the new window", alive(new) and new is not old
          and new.winfo_toplevel() is scan._window and new.winfo_ismapped(), f"{new}")
    check("9 reopened copy starts as Update, like EDMC's",
          str(copy()["card"].cget("text")) == str(main._card_button.cget("text")) == "Update",
          f"{copy()['card'].cget('text')} / {main._card_button.cget('text')}")

    # 12. setting off with the window open
    config.set(minimap.PANEL_KEY, False)
    open_now()
    check("12 setting off: copy destroyed", not alive(new) and not copy() and scan._dock is None,
          f"{copy()} {scan._dock}")

    # 13. settings row
    tab = main.prefs(root)
    check("13 plugin: the setting row is on the tab", minimap._in_scan is not None
          and find(tab, tk.Checkbutton, variable=str(minimap._in_scan)) is not None, "")
    tab.destroy()
    config.set(minimap.PANEL_KEY, True)
    hosted_dock = tk.Frame(root)
    scan.host(root, hosted_dock)
    tab = main.prefs(root)
    check("13 standalone (scan.host): no setting row", minimap._in_scan is None, "")
    tab.destroy()
    scan._window = root
    scan._fetch_dock()
    check("13 standalone with the setting on: its own dock kept, no copy built",
          scan._dock is hosted_dock and not copy(), f"{scan._dock} {copy()}")
    scan._host = scan._dock = None
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    main.stop()
    root.destroy()

failed = [r for r in results if not r[1]]
lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines.append(f"\n{len(results) - len(failed)}/{len(results)} passed")
lines.append("\nThe copy, as built (check 6):")
lines.extend(tree)
report = "\n".join(lines)
with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
    f.write(report + "\n")
print(report)
print(OUT)
sys.exit(1 if failed else 0)
