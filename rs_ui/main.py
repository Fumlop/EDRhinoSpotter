"""The panel EDMC draws, and the state behind it.

Two things live here and nothing else does: the widgets, and the handful of
variables that only make sense while a window is open. Everything that can be
answered without a screen is in rs_core, which is why rs_tests can run it.

Threads: the card render and the update check both run off the UI thread and
come back through _on_ui. Tk is not thread-safe, and a widget written from a
worker fails minutes later somewhere unrelated.
"""

import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from datetime import datetime, timezone

from rs_core import (bodies, cards, coverage, database, deposit, grounds, icons, instance, medal,
                     migrate, palette, spansh, spotcard, spotmark, store, system, update, yields)

from rs_core.logging import logger
from rs_ui import (hotkey, minimap, overlay, press, rigradar, scan, seenbox, tracelog, uiscale,
                   widgets)
import rs_core.upload
import rs_ui.upload

try:
    from theme import theme
except ImportError:      # running outside EDMC
    theme = None

try:
    from config import config
except ImportError:      # running outside EDMC
    config = None

# Who holds rs_core.instance when this process does, and the holder's text
# when another one does: then no panel, journal, hotkeys or writes here.
OWNER = "the EDMC plugin"
# How long start() waits for a previous EDMC to let the lock go, seconds.
LOCK_WAIT_S = 5.0
_refused = None

_system = ""
_cmdr = None
_card_token = 0          # only the newest render may write to the status line

# One write per burst rather than one per body. A honk is forty-odd changes
# that all say the same file, and the last of them is the only one worth
# having - see store.Debounced for what a crash costs.
_writes = store.Debounced()
_register = bodies.Register(on_change=_writes, on_arrive=store.load)
_sheet = None            # rs_core.grounds.Sheet, read once at startup
_worth_names = None     # _worth(), from _sheet
# SystemAddress -> this session's Spansh state: "undiscovered", "asking" or
# "answered". Any entry means Spansh is not asked again this session.
_spansh = {}
_honked = {}             # SystemAddress -> the honk's BodyCount (stars and planets)
_spansh_known = {}       # SystemAddress -> stars and planets Spansh knows there
_all_found = set()       # SystemAddresses with FSSAllBodiesFound: nothing left to FSS
_prefilled = None        # the material MiningRefined last put in the dropdown
# Tons refined near a bookmark, counted into it. Written every yields.FLUSH_S
# and flushed when the SRV docks, on liftoff, at plugin_stop and before a
# Depleted mark closes a cycle.
_tally = yields.TALLY
# EDMC replays the journal file it is watching at startup, so MiningRefined
# arrives in bursts on load. Those tons were counted when they happened and
# have no Status.json position behind them now.
_started_at = None
_replayed = 0
# No ton for this long: the burst is over, the tally is written and an open
# RhinoData redraws its Mined column. s.
QUIET_S = 5.0
_quiet = None            # the Tk after() id of that timer
_hint_label = None       # the hint's Label, in _status's grid cell
_hint = ""               # honk, or FSS when the honk brought nothing; shown by _show_line
_status_text = ""        # notes and errors; shown by _show_line
_upload_text = ""        # upload state while uploads are on; shown by _show_line
_hotkey_text = ""        # a hotkey RegisterHotKey refused; shown by _show_line while _hint is empty
# EDMC config: combos already shown in the taken-hotkey popup; one that registers again is dropped.
HOTKEY_WARNED_KEY = "rhinospotter_hotkey_warned"

_frame = None
_status = None           # the one line under the buttons: _status_text > _upload_text > _hint
_hidden = ()             # widgets _show_fields hides: the fields and Bookmark
_dock_buttons = None     # the panel in RhinoData, _panel's dict (its own variables); fill_dock
_rhino = None            # the RhinoData button
_toggle = None           # the Hide / Show button on the version line
_done_after = None       # the pending return of the button to "Bookmark"
_scan_count = None       # how many landable bodies the current system has

_upload_core = None
_upload_bar = None

# What the dropdown says before anything is picked. A real string rather than
# an empty one: an OptionMenu with "" in it draws as a blank sunken box with a
# marker floating in it, which reads as a broken text field.
NO_MATERIAL = "select material"
# The RhinoData picker's "everything" entry. Only that picker offers it: the
# panel's Material box names one deposit, and "All" is not a material to name
# it after. make_card and _prefill_material still test for it, because a
# session that ran an older version can have it in the box.
ALL_MATERIALS = "All"

_card_button = None      # Bookmark, until there is an update to install
_exit_for_setup = None   # standalone exe: closes the app after Update started Setup.exe; None in EDMC
_target = None           # (BodyName, index): the last mining location Status.json had as Destination
# Status.json Altitude under which a targeted location fills Loc, m: the 2 km radar range.
PREFILL_M = 2000
_filled = None           # the _target Loc was last filled from
_seen_body = None        # BodyName _fill_sitting looked at; None in space and after a Location event
_popup = None            # mark_key's window while it is open
_landed_after = None     # the pending look at whether we are on the ground
_poll_error = None       # the last failure the poll logged, so it logs each kind once
_loc = None              # tk.StringVar - mining location index
_rigs = None             # tk.StringVar - rigs on the patch
_material = None         # tk.StringVar - the material a new bookmark is named after
_filter = None           # tk.StringVar - the material RhinoData filters to
_density = None          # tk.StringVar - the deposit's HUD Density, or NOT_READ
_amount = None           # tk.StringVar - the deposit's HUD Amount (starts High), or NOT_READ
_terrain = None          # tk.StringVar - a cards.TERRAINS name, "" = not set; cleared by each save
_terrain_icons = {}      # (cards.TERRAINS name, colour) -> RGBA picture, or None when it did not load
_search = None           # tk.StringVar - bookmark search text, not used yet
_menu = None             # the Material OptionMenu, refilled when the settings change
_docked = {}             # the panel copy in RhinoData (_panel's dict) while that window has one
_fields = {}             # Location Spinbox -> their Tk colours before _theme_fields
# EDMC config "theme": 0 default, 1 dark, 2 transparent.
THEME_DEFAULT = 0
SEARCH_SHOWN = False     # the Search row under Bookmark, off until search works
# Density and Amount before anything is picked. Not required: a bookmark without
# them is still a bookmark, it just cannot say how many tons are left.
NOT_READ = "-"
RHINO_GAP = uiscale.px(10)  # between Bookmark and RhinoData
HINT_ON_LIGHT = "#44566c"    # the hint line on EDMC's light theme, 6.6:1 on #f0f0f0


def start(plugin_dir, owner=OWNER):
    global _sheet, _refused, _started_at, _upload_core
    logger.info(f"running on {system.describe()}")
    # Before the lock: acquire() creates the data folder, and adopt_legacy()
    # copies only into a folder that is not there yet.
    database.adopt_legacy()
    # Before anything else touches the data folder. A folder that cannot hold
    # the lock file runs unlocked, as before the lock existed.
    try:
        _refused = instance.acquire(owner)
        # Held by an EDMC still exiting after a restart: up to LOCK_WAIT_S
        # for it to go. Standalone holding it is refused at once.
        waited = 0.0
        while _refused and _refused.startswith(OWNER) and waited < LOCK_WAIT_S:
            time.sleep(0.25)
            waited += 0.25
            _refused = instance.acquire(owner)
    except OSError as err:
        logger.warning(f"no instance lock, running without one: {err}")
    if _refused is not None:
        logger.warning(f"not started: {_refused} holds {instance.PATH}")
        return "RhinoSpotter"
    # Before anything reads the database: the JSON files of 4.1 go in once.
    try:
        migrate.run()
    except Exception:
        logger.exception("importing the old JSON files into the database failed - "
                         "the next start tries again")
    # The PNG texture set of 5.5.0 and older, where an install was unzipped
    # over the last one by hand.
    coverage.clear_old_textures()
    minimap.apply_golden()
    yields.regrow()
    _started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _sheet = grounds.Sheet()
    if not _sheet.loaded:
        logger.warning(f"no mining_sheet.json: {_sheet.error}")
    minimap.seed_materials(_worth(), cards.materials_marked())

    if config:
        upload_enabled = config.get_bool(rs_core.upload.UPLOAD_ENABLED_KEY, default=False)
        _upload_core = rs_core.upload.UploadCore()
        _upload_core.update(upload_enabled)

    return "RhinoSpotter"


def refused():
    """The refusal line when another RhinoSpotter holds the data folder, else None."""
    if _refused is None:
        return None
    return f"RhinoSpotter off: {_refused} is running on the same data. Close it and restart."


def build(parent, updates=True, docked=False, exit_for_setup=None):
    """The panel. `updates`: look for a release once, at start; standalone.py passes it for the exe only.
    `docked`: standalone.py, the panel inside RhinoData: no version, count or RhinoData button.
    `exit_for_setup`: standalone exe; Update runs the release's Setup.exe (update.run_setup_async),
    then calls this to close the app."""
    global _frame, _status, _upload_bar, _scan_count, _card_button, _landed_after, _hidden, _rhino, _hint_label, _toggle
    global _dock_buttons
    global _loc, _rigs, _material, _density, _amount, _search, _menu, _filter, _fields, _exit_for_setup
    global _terrain
    _exit_for_setup = exit_for_setup

    if _refused is not None:
        frame = tk.Frame(parent)
        tk.Label(frame, text=refused(), anchor="w", wraplength=320, justify="left",
                 fg=palette.ALERT).grid(row=0, column=0, sticky="w", padx=2, pady=4)
        return frame

    _loc = tk.StringVar(value="")
    _rigs = tk.StringVar(value="")
    _material = tk.StringVar(value=NO_MATERIAL)
    # The window's filter, not the panel's material. Separate variables: naming
    # the deposit under the ship and narrowing the system list are two
    # questions, and one control answering both meant mining gold refiltered
    # RhinoData to gold.
    _filter = tk.StringVar(value=ALL_MATERIALS)
    _density = tk.StringVar(value=NOT_READ)
    _amount = tk.StringVar(value="High")         # a deposit is High when first found
    _terrain = tk.StringVar(value="")
    _search = tk.StringVar(value="")

    widgets = _panel(parent, docked=docked)
    _frame, _status, _scan_count = widgets["frame"], widgets["status"], widgets["count"]
    _upload_bar = widgets["upload_bar"]
    _card_button, _hint_label, _menu = widgets["card"], widgets["hint"], widgets["menu"]
    if docked:
        _dock_buttons = widgets         # standalone: the one panel is RhinoData's
    if not docked:
        _fields = {spin: {key: spin.cget(key) for key in FIELD_KEYS} for spin in widgets["fields"]}
        _theme_fields()
        _hidden, _rhino, _toggle = widgets["hidden"], widgets["rhino"], widgets["toggle"]
        _show_fields()

    if theme:
        theme.update(_frame)

    # Test mode fills the register before the panel exists, and EDMC may also
    # start mid-session with a system already tracked. Either way the count
    # beside RhinoData has to say so without waiting for the next journal line.
    # One watcher for the whole session, on the filter only. The picker in the
    # scan window is the only other control that writes it.
    _filter.trace_add("write", _on_filter_changed)

    # Bookmark starts out grey and the poll turns it on, rather than the other
    # way round: EDMC usually starts while the commander is docked. Cancel
    # first: a second build would otherwise leave two chains polling forever.
    _card_button.config(state="disabled")
    _landed_after = _cancel_landed()
    _poll_landed()

    _refresh_scan_count()
    if updates:
        _check_updates()
    hotkey.start({hotkey.CENTER: lambda: _on_ui(minimap.center_here),
                  hotkey.BORDER: lambda: _on_ui(minimap.border_here),
                  hotkey.SIZE: lambda: _on_ui(minimap.bigger),
                  # The window is the only thing here that could not be
                  # reached without leaving the game: alt-tab, find EDMC,
                  # press the button. The key opens it where you are.
                  hotkey.SCAN: lambda: _on_ui(open_scan),
                  hotkey.TRACE: lambda: _on_ui(tracelog.toggle, _frame),
                  hotkey.PLACED: lambda: _on_ui(tracelog.placed),
                  hotkey.MARK: lambda: _on_ui(mark_key),
                  hotkey.LOCATION: lambda: _on_ui(location_key)})
    _check_hotkeys()
    # winfo_toplevel() on the Tk thread, inside the posted call, not on the press thread.
    press.start(lambda *release: _on_ui(lambda: press.released(_frame.winfo_toplevel(), *release)))
    scan.dock_with(_dock_panel)
    return _frame


def _panel(parent, docked=False, wide=False, variables=None, popup=False):
    """The panel's widgets in a new frame under `parent`, on `variables` (FIELD_NAMES -> StringVar;
    None: build()'s). `docked`: the copy inside RhinoData, without the version, landable count
    and RhinoData button. `wide`: three rows instead of six, the list below keeps the height.
    `popup`: the hotkey window; docked, with Bookmark under the fields instead of beside Location.

    Returns {"frame", "status", "hint", "upload_bar", "count", "card", "menu", "fields", "rigs",
    "hidden", "rhino", "toggle", "variables"} ("count", "rhino" and "toggle" None when docked):
    the widgets that change after the build. Called by build() and by _dock_panel().
    """
    v = variables or _variables()
    frame = tk.Frame(parent)
    frame.columnconfigure(1, weight=1)

    count = toggle = None
    if not docked:
        # A line of its own: in the fields' first column the title pushed every field to the right.
        head = tk.Frame(frame)
        head.grid(row=0, column=0, columnspan=4, sticky="we")
        head.columnconfigure(1, weight=1)
        tk.Label(head, text=f"Version {update.RUNNING}", anchor="w").grid(
            row=0, column=0, sticky="w", padx=2, pady=(4, 2))

        # Up here with the system-level things, not down beside the button. How
        # many bodies are in this system is true before anyone presses anything,
        # and it was the only line in the panel that moved on its own.
        count = tk.Label(head, text="", anchor="w", fg=palette.MUTED)
        count.grid(row=0, column=1, sticky="w", padx=(8, 2), pady=(4, 2))
        # Text set by _show_fields: "Hide" while the fields show, "Show" while hidden.
        toggle = widgets.button(head, "Hide", _toggle_fields)
        toggle.config(pady=uiscale.px(2))
        toggle.grid(row=0, column=2, sticky="e", padx=2, pady=(4, 4))

    # Location, Material, then what the HUD says about the deposit, top to bottom; the same order in
    # the Bookmark and the Edit window. Neither Amount nor Density is in the journal: with the rigs
    # they give the bookmark a range of tons left, see rs_core/deposit.py.
    loc_label = tk.Label(frame, text="Location", anchor="w")
    # tk.Spinbox writes from_ into an empty variable; empty = not typed, so put it back.
    typed = v["loc"].get()
    spin = tk.Spinbox(frame, from_=spotmark.NO_LOCATION, to=spotmark.MAX_LOCATION,
                      textvariable=v["loc"], width=4)
    loc_box = widgets.whole_number(spin, spotmark.MAX_LOCATION)
    v["loc"].set(typed)
    material_label = tk.Label(frame, text="Material", anchor="w")
    menu = tk.OptionMenu(frame, v["material"], NO_MATERIAL, *_materials())
    _style_menu(menu)
    widgets.letter_jump(menu, skip=(NO_MATERIAL,))
    if not _materials():
        widgets.no_materials_hint(menu)
    rigs_label = tk.Label(frame, text="Rigs", anchor="w")
    rigs_box = rig_beam(frame, v["rigs"], word=not wide)
    amount_label = tk.Label(frame, text="Amount", anchor="w")
    amount_row = amount_chips(frame, v["amount"])
    density_label = tk.Label(frame, text="Density", anchor="w")
    density_row = density_chips(frame, v["density"])
    terrain_label = tk.Label(frame, text="Terrain", anchor="w")
    terrain_row = terrain_chips(frame, v["terrain"])

    # Own frame: column 1 stretches, and the buttons have to sit against each
    # other rather than spread to the far edge of the panel. Both are one
    # press with no confirmation, so they get a gap between them.
    row = tk.Frame(frame)
    rows = ((loc_label, loc_box), (material_label, menu), (rigs_label, rigs_box),
            (amount_label, amount_row), (density_label, density_row), (terrain_label, terrain_row))
    if wide:
        _cut_to_fit(menu, v["material"])
        _place_wide(frame, rows, row)
    else:
        for line, (label, field) in enumerate(rows, 1):
            label.grid(row=line, column=0, sticky="w", padx=(2, uiscale.px(8)))
            field.grid(row=line, column=1, columnspan=3, sticky="we" if field is menu else "w",
                       padx=2, pady=uiscale.px(4))
        if docked and not popup:
            # Beside Location, at the right end of the fields: the panel ends with Terrain, and
            # the card row beside it ends level with that (scan._dock_row_px).
            row.grid(row=1, column=1, columnspan=3, sticky="e", padx=2)
        else:
            row.grid(row=7, column=0, columnspan=4, sticky="we", padx=2,
                     pady=(uiscale.px(8), uiscale.px(4)))
            row.columnconfigure(0, weight=1)
    # grid, not pack: _show_fields takes Bookmark out and puts it back left of RhinoData.
    card = widgets.button(row, CARD_TEXT, make_card)
    widgets.main_button(card, 3 if wide else 6, least=uiscale.px(84 if wide else 110))
    card.grid(row=0, column=0, sticky="we")
    rhino = None
    if not docked:
        rhino = widgets.button(row, "RhinoData", open_scan)
        rhino.config(pady=uiscale.px(6))
        rhino.grid(row=0, column=1, padx=(RHINO_GAP, 0))

    # The place the bookmark search goes. Hidden until it does something.
    if SEARCH_SHOWN:
        tk.Label(frame, text="Search", anchor="w").grid(row=7, column=0, sticky="w", padx=2)
        tk.Entry(frame, textvariable=_search).grid(row=7, column=1, columnspan=3,
                                                   sticky="we", padx=2, pady=(0, 2))

    # One line under the buttons (_show_line): status or upload in `status`, else
    # the honk/FSS hint in `hint`, MUTED. Same cell; both off the grid while empty.
    # Docked: in `frame.line`, a frame of its own that RhinoData packs across its middle pane
    # above the panel (scan._pack_dock); None in the EDMC panel.
    frame.line = tk.Frame(parent) if docked else None
    holder = frame.line if docked else frame
    status = tk.Label(holder, text="", anchor="w", justify="left",
                      wraplength=uiscale.px(900 if docked else 270))
    status.grid(row=8, column=0, columnspan=6, sticky="w", padx=2, pady=(0, 2))
    status.grid_remove()
    hint = tk.Label(holder, text="", anchor="w", fg=palette.MUTED)
    hint.grid(row=8, column=0, columnspan=6, sticky="w", padx=2, pady=(0, 2))
    hint.grid_remove()
    upload_bar = ttk.Progressbar(holder, mode="determinate", length=200)
    upload_bar.grid(row=9, column=0, columnspan=4, sticky="w", padx=2, pady=(0, 2))
    upload_bar.grid_remove()

    hidden = (loc_label, loc_box, rigs_label, rigs_box, material_label, menu,
              amount_label, amount_row, density_label, density_row,
              terrain_label, terrain_row, card)
    return {"frame": frame, "status": status, "hint": hint, "upload_bar": upload_bar,
            "count": count, "card": card, "menu": menu, "fields": (loc_box,), "rigs": rigs_box,
            "terrain": terrain_row, "hidden": hidden, "rhino": rhino, "toggle": toggle,
            "variables": v}


FIELD_NAMES = ("loc", "material", "rigs", "amount", "density", "terrain")


def _variables():
    """build()'s field variables by FIELD_NAMES: the EDMC panel's, and the hotkey window's."""
    return {"loc": _loc, "material": _material, "rigs": _rigs, "amount": _amount,
            "density": _density, "terrain": _terrain}


# (row, label column, columns of the field) of Location, Material, Rigs, Amount, Density, Terrain in
# the panel above the bookmark list, then (row, column) of Bookmark: side by side, and in a window
# too narrow for that.
WIDE = (((1, 0, 1), (2, 0, 1), (3, 0, 1), (1, 2, 2), (3, 2, 1), (2, 2, 2)), (3, 4))
NARROW = (((1, 0, 1), (2, 0, 4), (1, 2, 2), (3, 0, 4), (4, 0, 3), (5, 0, 4)), (4, 4))
WIDE_PX = uiscale.px(550)
MATERIAL_CHARS = 17         # of the Material box there: "Quartz Pyroxenite"


def _place_wide(frame, rows, buttons):
    """The fields of `rows` by WIDE or NARROW, as the width of `frame` allows."""
    def place(cells):
        fields, (line, column) = cells
        for (label, field), (at, left, span) in zip(rows, fields):
            label.grid(row=at, column=left, sticky="w", padx=(uiscale.px(14) if left else 2, 2))
            field.grid(row=at, column=left + 1, columnspan=span, sticky="w", padx=2,
                       pady=uiscale.px(2))
        buttons.grid(row=line, column=column, sticky="e", padx=2)
        frame.cells = cells

    def fit(event):
        cells = WIDE if event.width >= WIDE_PX else NARROW
        if cells is not frame.cells:
            place(cells)

    frame.columnconfigure(1, weight=0)
    frame.columnconfigure(9, weight=1)          # takes what the fields leave
    place(WIDE)
    frame.bind("<Configure>", fit, add="+")


def rig_beam(parent, variable, word=True):
    """1 to deposit.MAX_RIGS on `variable` as widgets.beam, in the colour of their medal."""
    def say(rigs):
        if not rigs:
            return "not set"

        return f"{rigs} rig{'s' if rigs > 1 else ''}"

    return widgets.beam(parent, variable, deposit.MAX_RIGS,
                        lambda rigs: medal.colour(rigs) or palette.ACCENT, say if word else None)


def amount_chips(parent, variable):
    """Low to High, then Depleted (Empty, in ALERT: it marks the bookmark depleted), on
    `variable`; none picked reads ""."""
    row = widgets.chips(parent, variable, [
        (name, text, palette.ALERT if name == "Depleted" else palette.ACCENT, f"Amount {name}")
        for name, text in (("Low", "Low"), ("Medium", "Med"), ("High", "High"),
                           ("Depleted", "Empty"))])
    empty = row.buttons["Depleted"]
    empty.dim = palette.ALERT
    if variable.get() != "Depleted":
        empty.config(fg=palette.ALERT, activeforeground=palette.ALERT)
    return row


def density_chips(parent, variable):
    """Low to High on `variable`; none picked reads ""."""
    return widgets.chips(parent, variable, [
        (name, text, palette.ACCENT, f"Density {name}")
        for name, text in (("Low", "Low"), ("Medium", "Med"), ("High", "High"))])


def terrain_chips(parent, variable):
    """The Terrain chips, one per cards.TERRAINS name, with its icon and word; the picked
    chip's icon in BG on its filled face."""
    return widgets.chips(parent, variable, [
        (name, word, scan.terrain_colour(name), scan.TERRAIN_WORDS[name].capitalize(),
         _terrain_icon(name), _terrain_icon(name, palette.BG))
        for name, word in zip(cards.TERRAINS[1:], ("Flat", "Hills", "Rough"))])


def _terrain_icon(name, colour=None):
    """icons.clear() in `colour`, default its terrain_colour; None, logged, when it does not load:
    the chip has its word."""
    colour = colour or scan.terrain_colour(name)
    if (name, colour) not in _terrain_icons:
        try:
            _terrain_icons[name, colour] = icons.clear(f"terrain-{name}", colour,
                                                       uiscale.px(scan.ICON_PX))
        except Exception:           # PIL / file: any raise must not cost the panel
            logger.exception(f"could not load the terrain icon {name}")
            _terrain_icons[name, colour] = None
    return _terrain_icons[name, colour]


def _show_fields():
    """EDMC panel: the fields and Bookmark on or off by minimap.panel_fields().
    Off leaves the version, landable count, RhinoData and the line under it;
    the Bookmark button stays while it reads Update, Updating..., Retry update or Restart EDMC."""
    shown = minimap.panel_fields()
    card = shown or str(_card_button.cget("text")) not in (CARD_TEXT, DONE_TEXT)
    for widget in _hidden:
        if widget.winfo_exists():
            on = card if widget is _card_button else shown
            widget.grid() if on else widget.grid_remove()
    if _rhino is not None and _rhino.winfo_exists():
        _rhino.grid_configure(padx=(RHINO_GAP, 0) if card else 0)
        _rhino.master.columnconfigure(0, weight=1 if card else 0)       # 0: RhinoData at the left
    if _toggle is not None and _toggle.winfo_exists():
        _toggle.config(text="Hide" if shown else "Show")


def fill_dock(record):
    """RhinoData's panel from `record`, to edit it in place (scan._save_dock on a click there).
    Returns dock_values() as filled, or None without a panel."""
    if _dock_buttons is None or not _dock_buttons["card"].winfo_exists():
        return None
    index, rigs = record.get("location_index"), record.get("rigs")
    v = _dock_buttons["variables"]
    v["loc"].set("" if index is None else str(index))
    v["material"].set(record.get("commodity") or NO_MATERIAL)
    v["rigs"].set("" if rigs is None else str(rigs))
    v["amount"].set(record.get("amount") or "")
    v["density"].set(record.get("density") or "")
    v["terrain"].set(record.get("terrain") or "")
    return dock_values()


def dock_card_button():
    """The Bookmark button of RhinoData's panel, or None."""
    return _dock_buttons["card"] if _dock_buttons else None


def dock_terrain_row():
    """The Terrain chips row of RhinoData's panel, its last field, or None."""
    return _dock_buttons["terrain"] if _dock_buttons else None


def dock_values():
    """RhinoData's panel fields as text by FIELD_NAMES; material '' for none picked."""
    v = _dock_buttons["variables"]
    values = {name: v[name].get() for name in FIELD_NAMES}
    if values["material"] in (NO_MATERIAL, ALL_MATERIALS):
        values["material"] = ""
    return values


def _toggle_fields():
    """The Hide / Show button: flip FIELDS_KEY and redraw."""
    minimap.set_panel_fields(not minimap.panel_fields())
    _show_fields()


# The options widgets.style_field sets on a Spinbox.
FIELD_KEYS = ("bg", "fg", "relief", "borderwidth", "highlightthickness", "font", "insertbackground",
              "disabledbackground", "readonlybackground", "selectbackground", "selectforeground",
              "buttonbackground", "highlightbackground", "highlightcolor")


def _theme_fields():
    """EDMC theme dark/transparent: Location in widgets.style_field colours; default: Tk's.

    EDMC's theme.register compares a tk.Spinbox to Label defaults: on Linux it recolours
    fg and keeps the white bg (issue #28). Explicit colours make it skip both."""
    dark = config is not None and config.get_int("theme", default=THEME_DEFAULT) != THEME_DEFAULT
    for spin, original in _fields.items():
        if not spin.winfo_exists():
            continue
        if dark:
            widgets.style_field(spin)
        else:
            spin.config(**original)
    # MUTED is 2.7:1 on the light theme's grey.
    if _hint_label is not None and _hint_label.winfo_exists():
        _hint_label.config(fg=palette.MUTED if dark else HINT_ON_LIGHT)


def _dock_panel(window):
    """scan.dock_with's builder: a _panel() under `window` in the RhinoData
    colours, one per window, or None with minimap.PANEL_KEY off.

    The copy starts with the EDMC panel's texts and Bookmark state and command,
    plus its colour while it is an update button (EDMC's theme colour otherwise);
    _mirror() keeps them alike from then on.
    """
    global _docked, _dock_buttons
    frame = _docked.get("frame")
    alive = frame is not None and bool(frame.winfo_exists())
    if not minimap.panel_in_scan():
        if alive:
            frame.line.destroy()
            frame.destroy()
        _docked = {}
        return None
    if alive:
        return frame
    # Variables of its own, starting as EDMC's stand: the copy edits the picked bookmark
    # (fill_dock), the EDMC panel and the hotkey window keep what the commander set for the next
    # bookmark.
    # Six rows with Bookmark under them, as the standalone's panel (build docked): the two look
    # the same, and the card row beside it takes the width.
    _docked = _panel(window, docked=True,
                     variables={name: tk.StringVar(value=variable.get())
                                for name, variable in _variables().items()})
    _show_line()
    text = str(_card_button.cget("text"))
    options = ("text", "state", "command") + (() if text in (CARD_TEXT, DONE_TEXT) else ("fg",))
    _docked["card"].config(**{option: _card_button.cget(option) for option in options})
    if text == CARD_TEXT:
        _docked["card"].config(command=_dock_card)
    widgets.restyle(_docked["frame"])
    widgets.restyle(_docked["frame"].line)
    _dock_buttons = _docked
    return _docked["frame"]


def _dock_card():
    """Bookmark in RhinoData's copy: its fields, as shown, into build()'s variables, then
    make_card. Standalone's one panel is on build()'s already (build docked)."""
    for name, variable in _variables().items():
        variable.set(_dock_buttons["variables"][name].get())
    make_card()


def _mirror(name, primary, **options):
    """`primary`, and its copy in RhinoData (_docked[name]) while it exists,
    configured with `options`."""
    for widget in (primary, _docked.get(name)):
        if widget is not None and widget.winfo_exists():
            widget.config(**options)


def _style_menu(menu):
    """Make an OptionMenu look like the rest of the panel.

    Tk gives it a two-pixel raised border, centred text and a fat indicator -
    next to EDMC's flat entry fields it looked like a different toolkit. The
    menu it drops down is a separate widget and has to be told the same
    things.
    """
    # A solid one-pixel border, so it sits beside the Location entry as the
    # same kind of thing. Tk gives a Menubutton a two-pixel raised border and
    # centred text by default, which next to EDMC's flat fields looked like a
    # different toolkit.
    #
    # The indicator stays on. Writing a caret into the text instead does
    # nothing - an OptionMenu binds textvariable, and that wins over text.
    menu.config(relief="solid", borderwidth=1, highlightthickness=0,
                anchor="w", padx=6, pady=1, indicatoron=True)
    menu["menu"].config(borderwidth=1, activeborderwidth=0, tearoff=False)


def _cut_to_fit(menu, variable):
    """MATERIAL_CHARS wide, a longer name ends in an ellipsis: Tk draws the indicator over it."""
    menu.config(width=MATERIAL_CHARS, textvariable="")

    def show(*_):
        text = str(variable.get())
        if len(text) > MATERIAL_CHARS:
            text = text[:MATERIAL_CHARS - 1].rstrip() + "\u2026"
        menu.config(text=text)

    widgets.follow(menu, variable, show)


def _on_ui(function, *args):
    """Run something on the UI thread, or drop it.

    Every worker in here comes back through this. `after` is how you get from
    a thread to Tk, and it raises if the mainloop has gone - which is exactly
    what happens when EDMC is closing while an update check is still in
    flight. A daemon thread throwing a traceback into the log on the way out
    is noise, and there is nothing left to update anyway.
    """
    if not _frame:
        return
    try:
        _frame.after(0, function, *args)
    except (RuntimeError, tk.TclError):
        pass


def open_scan(hidden=False):
    """The RhinoData window for the system the journal last named, opened on
    the bookmarks of the body under the ship when there is one.

    Only on the first open: a window already up is redrawn where it stands.
    `hidden`: built off screen, see _prebuild.

    The window gets `_filter`, not `_material`: the picker it draws under the
    system name writes the filter, and the panel's Material box goes on saying
    what the next bookmark is called.
    """
    if not _frame:
        return
    logger.debug(f"open_scan: focus={_focus()!r}")
    try:
        scan.show(_frame.winfo_toplevel(), _register, _sheet, _focus(),
                  variable=_filter,
                  materials=(ALL_MATERIALS,) + _materials(),
                  here=spotmark.body_here(spotmark.read_status()),
                  location=_int(_loc.get()) if _loc is not None else None,
                  on_select=_pick_materials if minimap.config is not None else None,
                  hidden=hidden, bookmark_key=hotkey.label(hotkey.MARK))
    except Exception as err:                       # a broken window must not
        logger.exception("RhinoData failed")       # take the card flow with it
        if not hidden:                             # not asked for: the log only
            _set_status(f"no scan window: {err}", "bad")


def _prebuild():
    """8.7.3: RhinoData built hidden for the system just arrived in (FSDJump, CarrierJump,
    Location, EDMC's StartUp with the game running), so Open only maps it: 843 ms to the first
    open of a 67-bookmark system before, 2026-12-21. An open window is redrawn by
    scan.arrived(); none in the standalone host. After the journal line, on the UI thread."""
    if not _frame or scan.hosted() or scan.is_open():
        return

    _frame.after_idle(lambda: open_scan(hidden=True))


def _on_filter_changed(*_):
    """Redraw the scan window for the material the filter was just set to.

    The filter changes which groups exist and how tall the window is, so the
    view is drawn again rather than updated in place - it is a dozen labels.

    Deferred by one idle tick: the write happens while the menu that caused it
    is still on screen, and destroying that menu's parent from under it is
    what Tk refuses.
    """
    open_now = bool(_frame) and scan.is_open()
    logger.debug(f"filter changed to {_filter.get()!r}, "
                 f"scan open={open_now} - {'redrawing' if open_now else 'nothing to do'}")
    if open_now:
        _frame.after_idle(open_scan)


# How often Status.json is read to see whether Bookmark has anything to mark.
# One small file, and the answer changes at walking pace.
LANDED_POLL_MS = 1000


def _poll_landed():
    """Grey Bookmark out while there is nothing under the ship; keep _target and
    fill Loc from Status.json Destination under PREFILL_M.

    The greying only while the button is still Bookmark. It doubles as the update button,
    and an update that is downloading has its own reasons for being disabled.
    """
    global _landed_after, _poll_error, _target, _filled
    if not _frame or not _card_button:
        return
    # Rescheduled first, whatever happens below. This poll is what brings the
    # minimap back after an alt-tab and turns Bookmark on; rescheduled only at
    # the end, one raise anywhere above it stopped both until EDMC restarted,
    # and a Tk callback error never reaches EDMC's log to say so.
    _landed_after = _frame.after(LANDED_POLL_MS, _poll_landed)
    try:
        status = spotmark.read_status()
        # Kept past the drop: the SRV's Status.json has no Destination.
        index, body = spotmark.location_index(status), status.get("BodyName")
        if index is not None and body:
            _target = (body, index)
            # Loc filled once per target under PREFILL_M: a number typed over it stays.
            low = status.get("Altitude") is not None and status["Altitude"] < PREFILL_M
            if low and _loc is not None and _filled != _target:
                _filled = _target
                _loc.set(str(index))
        _fill_sitting(status)
        if str(_card_button.cget("text")) == CARD_TEXT:
            ready = spotmark.on_ground(status)
            _mirror("card", _card_button, state="normal" if ready else "disabled")
        # The same reading, so the minimap costs no second parse.
        minimap.update(_frame.winfo_toplevel(), status, _system, ids=_register.ids,
                       ground=_register.ground)
        if _upload_core:
            _set_upload_status(_upload_core.status_msg)
        _poll_error = None
    except Exception as err:
        # Once per kind of failure, not once a second.
        if repr(err) != _poll_error:
            logger.warning(f"landed poll failed, retrying every second: {err!r}", exc_info=True)
            _poll_error = repr(err)


def _cancel_landed():
    if _landed_after and _frame:
        try:
            _frame.after_cancel(_landed_after)
        except (ValueError, tk.TclError):
            pass
    return None


def stop():
    """EDMC is closing. Drop the polls before the widgets go.

    The landed poll reschedules itself forever, so it is still pending at
    teardown by design; left alone it fires once against a frame that is no
    longer there.
    """
    global _landed_after, _done_after
    if _refused is not None:
        return
    _landed_after = _cancel_landed()
    _done_after = _cancel_done()
    hotkey.stop()
    press.stop()
    rigradar.close()
    tracelog.shutdown()      # closes the CSV, writes the summary, plans nothing
    minimap.stop()

    if _upload_core:
        _upload_core.stop()

    # Last, and not through the timer: EDMC is going, and a scan waiting on a
    # two-second thread would go with it.
    _writes.flush()
    _tally.flush()
    if _tally.unplaced or _tally.byproduct or _tally.unread or _replayed:
        logger.info(f"mining: {_tally.unplaced} t refined near no bookmark, "
                    f"{_tally.byproduct} t by-product not counted, "
                    f"{_tally.unread} t with no Status.json reading, "
                    f"{_replayed} replayed lines skipped")
    # After every write, so the copy has them.
    database.backup()
    instance.release()


def _materials():
    """What the Material dropdown and the RhinoData picker offer.

    Exactly the ones picked on the settings tab (minimap.materials_shown;
    default the ones over grounds.HIGH_VALUE_MIN), plus whatever either
    control holds right now - _prefill_material puts a material in the box
    when it is being mined, and a value with no menu entry behind it cannot
    be chosen again once it is left. A bookmarked material that is not
    picked is not offered: re-marking it needs it picked again.
    """
    held = tuple(var.get() for var in (_material, _filter) if var is not None)
    kept = set(minimap.materials_shown(_worth()))
    return tuple(name for name in spotmark.MATERIALS if name in kept or name in held)


def _pick_materials(parent):
    """The material selection dialog from RhinoData's gear: OK saves MATERIALS_KEY
    and refills the panel dropdown and the RhinoData picker."""
    def picked(names):
        minimap.save_materials(names)
        _fill_menu()
        open_scan()

    minimap.select_materials(parent, _worth(), on_ok=picked)


def _worth():
    """The materials over grounds.HIGH_VALUE_MIN. Once: the sheet is read once."""
    global _worth_names
    if _worth_names is None:
        _worth_names = tuple(_sheet.worth(spotmark.MATERIALS))
    return _worth_names


def _fill_menu():
    """Put _materials() in the dropdown, in place.

    Nothing is reset here. _materials() already carries whatever is in the box,
    so the pick survives a change of the switch rather than being thrown back
    to All by a settings dialog opened for some unrelated reason.
    """
    for menu, variable in ((_menu, _material), (_docked.get("menu"), (_docked.get("variables") or {}).get("material"))):
        if menu is None or not menu.winfo_exists():
            continue
        inner = menu["menu"]
        inner.delete(0, "end")
        for name in (NO_MATERIAL,) + _materials():
            inner.add_command(label=name, command=lambda pick=name, var=variable: var.set(pick))
        widgets.letter_jump(menu, skip=(NO_MATERIAL,))
        if not _materials():
            widgets.no_materials_hint(menu)


def prefs(parent):
    if _refused is not None:
        import myNotebook as nb                    # EDMC's; plugin_prefs must return an nb.Frame
        frame = nb.Frame(parent)
        nb.Label(frame, text=refused()).grid(row=0, column=0, sticky="w", padx=10, pady=10)
        return frame

    return minimap.prefs(parent, worth=_worth(), panel=not scan.hosted(),
                         team=lambda page: rs_ui.upload.prefs(page, _upload_core))


def prefs_changed():
    if _refused is not None:
        return
    minimap.prefs_changed()
    _check_hotkeys()
    rs_ui.upload.prefs_changed()
    _theme_fields()
    _show_fields()
    if _upload_core and config:
        _upload_core.update(config.get_bool(rs_core.upload.UPLOAD_ENABLED_KEY, default=False))
    # The pick may have taken materials out of the list or put them back, and
    # _on_material_changed only fires when the picked one moves.
    _fill_menu()
    scan.drop_hidden()
    if _frame is not None and scan.is_open():
        _frame.after_idle(open_scan)


def _focus():
    """The material RhinoData filters to, or None for everything."""
    chosen = _filter.get() if _filter else ""
    return None if chosen in ("", NO_MATERIAL, ALL_MATERIALS) else chosen


def journal_entry(cmdr, is_beta, system, station, entry, state):
    global _system, _cmdr, _target, _seen_body
    if _refused is not None:
        return

    if system:
        _system = system
    if cmdr:
        _cmdr = cmdr

    minimap.srv_event(entry)
    minimap.cargo_event(entry)
    hotkey.chat(entry)

    # Landing or dropping the SRV fills Loc in. The nearest bookmark within 3 km
    # on this body says which location this is, and it was checked when it was made;
    # only without one does Touchdown's nearest-location guess stand in, which
    # names the wrong one when two locations are close.
    if entry.get("event") in ("Touchdown", "LaunchSRV") and _loc is not None:
        _fill_location(entry, system)
    elif spotmark.leaves_location(entry) and _loc is not None:
        _loc.set("")             # _filled kept: the still-set Destination does not refill it
    if entry.get("event") in ("Liftoff", "DockSRV"):
        _target = None           # an untargeted next spot on this body must not get this number
    if entry.get("event") in ("Location", "StartUp"):
        _seen_body = None        # the system is known only now: look again

    # 1 t into the bookmark of that material it was refined at, and the
    # material into the dropdown so the Bookmark made there is already filled.
    # Never over a material picked by hand: a by-product must not rename it.
    if entry.get("event") == "MiningRefined":
        _refined(entry, system)
    elif entry.get("event") in ("DockSRV", "Liftoff"):
        _tally.flush()

    # Arriving in a system scanned before fills the list straight from disk -
    # EDMC hands plugins only new journal lines, and last week's honk is gone.
    # The register does that itself through on_arrive; this only redraws.
    before = _register.system
    if _register.track(entry, system=system):
        _refresh_scan_count()
        # scan.show() would raise the window over the game on every jump.
        if _register.system != before:
            yields.regrow()     # a session can outlast RETURN_DAYS
            scan.arrived()
            _prebuild()

    # The honk: ask Spansh for the bodies the journal will not describe until
    # they are scanned - once a session per system, see spansh.should_ask. Off
    # the UI thread; what comes back only fills gaps.
    fresh = spansh.undiscovered(entry)
    if fresh:
        _spansh.setdefault(fresh, "undiscovered")
    event = entry.get("event")
    if event == "FSSDiscoveryScan" and entry.get("SystemAddress"):
        _honked[entry["SystemAddress"]] = entry.get("BodyCount")
    elif event == "FSSAllBodiesFound" and entry.get("SystemAddress"):
        _all_found.add(entry["SystemAddress"])
        _refresh_hint()
    address = spansh.should_ask(entry, _register, _spansh)
    if address:
        _spansh[address] = "asking"
        honked = _register.system
        spansh.fetch_async(address,
                           lambda address, answer: _on_ui(_add_spansh, honked, address, answer))
    if fresh or event == "FSSDiscoveryScan":
        _refresh_hint()


def _refined(entry, system):
    """One MiningRefined: 1 t into the nearest bookmark of that material, and
    the dropdown.

    One Status.json read for both. A line older than the plugin start is a
    replay of this session's journal and is counted in _replayed, not again.
    """
    global _replayed
    material = spotmark.refined_material(entry)
    if not material:
        return
    stamp = str(entry.get("timestamp") or "")
    if _started_at and stamp and stamp < _started_at:
        _replayed += 1
        return
    status = spotmark.read_status()
    if _tally.refined(status, system or _system, material, entry.get("timestamp")):
        _quiet_later()
    if _material is not None and spotmark.on_ground(status):
        _prefill_material(material)


def _quiet_later():
    """(Re)start the QUIET_S timer: every ton counted into a bookmark pushes it
    back; by-products and unplaced tons do not."""
    global _quiet
    if _frame is None:
        return
    if _quiet is not None:
        _frame.after_cancel(_quiet)
    _quiet = _frame.after(int(QUIET_S * 1000), _burst_over)


def _burst_over():
    """No ton for QUIET_S: write the tally, set RhinoData's Mined in place."""
    global _quiet
    _quiet = None
    _tally.flush()
    scan.refresh_mined()


def _prefill_material(refined):
    global _prefilled
    current = _material.get()
    if current == refined:
        return
    if current not in ("", NO_MATERIAL, ALL_MATERIALS, _prefilled):
        return                  # picked by hand
    _prefilled = refined
    _material.set(refined)
    # The filter may not carry what was just mined. _materials() lets the
    # box through, so the dropdown has to be built again to hold it.
    _fill_menu()


def _add_spansh(system, address, answer):
    """Spansh's answer - (bodies, stars and planets known) or None - back on
    the UI thread."""
    if answer is None:
        # Forgotten: the pause stops a second request, and once it is over
        # the next honk here may ask again. The hint is redrawn then, so it
        # does not keep saying "unreachable".
        _spansh.pop(address, None)
        if _frame:
            _frame.after(int(spansh.PAUSE_S * 1000) + 1000, _refresh_hint)
    elif system != _register.system:
        # Jumped on before it came back. Forgotten, so the honk on the way
        # back in asks again rather than the hint saying Spansh has nothing.
        _spansh.pop(address, None)
    else:
        found, known = answer
        _spansh[address] = "answered"
        _spansh_known[address] = known
        spansh.mark_answered(address)
        # Redrawn in place: scan.show lifts the window and takes the focus
        # from the game, which is where the honk was pressed.
        if _register.add_known(system, address, found):
            _writes.flush()         # now, not in 2 s: teammaps reads Spansh's radius from the db
            scan.refresh_rail()
    _refresh_scan_count()


def _fill_location(entry, system):
    status = spotmark.read_status()
    body = entry.get("Body") or status.get("BodyName")
    lat = entry.get("Latitude", status.get("Latitude"))
    lon = entry.get("Longitude", status.get("Longitude"))
    # Touchdown names the IDs itself; LaunchSRV does not, and the register has them.
    address, body_id = _register.ids(system or _system, body)
    known = cards.location_at(system or _system, body, lat, lon, status.get("PlanetRadius"),
                              system_address=entry.get("SystemAddress", address),
                              body_id=entry.get("BodyID", body_id))
    if known is not None:
        index, metres = known
        _loc.set(str(index))
        _note(f"Location set to {index} - your bookmark {metres:.0f} m away is there")
        return
    index = spotmark.nearest_index(entry) if entry.get("event") == "Touchdown" else None
    if index is None:
        index = _targeted(body)
    if index is not None:
        _loc.set(str(index))


def _fill_sitting(status):
    """Fill an empty Loc when the game or EDMC starts with the ship or Rhino already down: no
    Touchdown, no LaunchSRV. Once per body, at its first reading; in flight that is above ground
    and Touchdown fills Loc."""
    global _seen_body
    body = status.get("BodyName") if status.get("Latitude") is not None else None
    if body == _seen_body or not _system:
        return

    _seen_body = body
    if body and spotmark.on_ground(status) and _loc is not None and not _loc.get():
        _fill_location({}, _system)


def _targeted(body):
    """The location index last targeted on `body` (_target), or None."""
    if _target is not None and body and _target[0] == body:
        return _target[1]
    return None


def location_key():
    """The Add location hotkey: rs_ui/seenbox over the game on the planet of the targeted mining
    location (_aimed_body), else the body Status.json names, else the last targeted one. BodyName
    without Latitude (docked, orbit) counts when it is a landable body of the register. Location:
    the one targeted now, else Loc, else the last targeted on that body."""
    if not _frame:
        return
    status = spotmark.read_status()
    system = _register.system or _system
    landable = _register.bodies() if _register.system == system else []
    near = status.get("BodyName")
    docked = near if any(b["name"] == near for b in landable) else None
    here = spotmark.body_here(status) or docked
    body = _aimed_body(status, system, landable) or here or (_target[0] if _target else None)
    location = spotmark.location_index(status) or _int(_loc.get()) or _targeted(body)

    def saved(text):
        _note(text)
        scan.refresh()

    seenbox.show(_frame, system, landable, body=body, location=location, sheet=_sheet, here=here,
                 on_saved=saved)


def _aimed_body(status, system, landable):
    """The landable body a targeted mining location is on: Status.json Destination.Body (journal
    BodyID) matched in the register, Destination.System the register's address. None without a
    targeted location, for another system, or a BodyID the register has not seen."""
    destination = status.get("Destination") or {}
    if spotmark.location_index(status) is None:
        return None

    if destination.get("System") not in (None, _register.system_address):
        return None

    aimed = destination.get("Body")
    return next((b["name"] for b in landable
                 if aimed is not None and _register.ids(system, b["name"])[1] == aimed), None)


def mark_key():
    """The Bookmark hotkey: the panel's fields in a small window over the game.

    Enter or Bookmark saves (make_card(ask=False)) and closes; Esc or Cancel closes. A refusal
    stays in the window's status line. A second press while open focuses it."""
    global _popup
    if not _frame:
        return
    if _popup is not None and _popup.winfo_exists():
        _popup.lift()
        _popup.focus_force()
        return
    box = _popup = tk.Toplevel(_frame.winfo_toplevel(), bg=palette.BG)
    box.title("Bookmark")
    box.resizable(False, False)
    fields = _panel(box, docked=True, popup=True)
    fields["frame"].pack(padx=uiscale.px(14), pady=uiscale.px(12))

    def save(*_):
        token = _card_token
        make_card(ask=False)
        if _card_token != token:
            close()
        else:
            fields["status"].config(text=SIGNS["bad"][0] + _status_text, fg=SIGNS["bad"][1])
            fields["status"].grid()

    def close(*_):
        if box.winfo_exists():
            box.destroy()
            _set_status("")      # a refusal shown in the box is not the panel's
        _focus_game()

    fields["card"].config(command=save)
    cancel = widgets.button(fields["card"].master, "Cancel", close)
    cancel.config(pady=uiscale.px(6))
    cancel.grid(row=0, column=1, padx=(RHINO_GAP, 0))
    fields["hint"].config(text="Enter saves, Esc closes, 1 to 6 rigs")
    fields["hint"].grid()
    widgets.restyle(fields["frame"])
    fields["hint"].config(fg=palette.MUTED)
    located = bool(_loc.get())
    rays = fields["rigs"].rays
    first = rays if located else fields["fields"][0]

    def digit(event):
        if isinstance(box.focus_get(), (tk.Entry, tk.Spinbox)) or event.widget is rays:
            return
        if event.char in map(str, range(1, deposit.MAX_RIGS + 1)):
            _rigs.set(event.char)
            rays.focus_set()

    box.bind("<Key>", digit)
    box.bind("<Return>", save)
    box.bind("<Escape>", close)
    box.protocol("WM_DELETE_WINDOW", close)
    # Topmost and focus_force: lift() alone loses the foreground race with the game (scan._raise).
    # geometry after -topmost: set before it, Tk on Windows drops the position.
    box.attributes("-topmost", True)
    box.update_idletasks()
    rect = overlay._game_rect()
    if rect:
        left, top, right, bottom = rect
        box.geometry(f"+{left + (right - left - box.winfo_reqwidth()) // 2}"
                     f"+{top + (bottom - top - box.winfo_reqheight()) // 2}")
    box.lift()
    # Windows activates the window after focus_force and gives Tk focus to the toplevel;
    # handed on from there to Location while it is empty, else to Rigs: the first digit lands in it.
    box.bind("<FocusIn>", lambda event: event.widget is box and first.focus_set())
    box.focus_force()


def _focus_game():
    """SetForegroundWindow on Elite's window, found by overlay.GAME_TITLE; no-op off Windows."""
    try:
        import ctypes
        user32 = ctypes.windll.user32
    except (ImportError, AttributeError, OSError):
        return
    hwnd = user32.FindWindowW(None, overlay.GAME_TITLE)
    if hwnd:
        user32.SetForegroundWindow(hwnd)


def make_card(ask=True):
    """Mark where the ship is standing and render the bookmark for it.
    `ask`: False (hotkey) saves Location 0 instead of opening the dialog and
    repeats the outcome on minimap's hint line."""
    global _card_token

    def say(text):
        _set_status(text, "bad")
        if not ask:
            minimap._notice_now(text)

    _set_done("")
    if _material.get() in ("", NO_MATERIAL, ALL_MATERIALS):
        say("pick a material")
        return

    spot = spotmark.mark(spotmark.read_status(), system=_system, commander=_cmdr)
    # Status.json has no IDs; the register has them from the journal's Scan,
    # ApproachBody or Touchdown for this body.
    spot["system_address"], spot["body_id"] = _register.ids(_system, spot["planet_name"])

    if not spotmark.on_surface(spot):
        say(f"no coordinates in Status.json for "
            f"{spot['planet_name'] or 'no body'} - are you on the surface?")
        return

    # A typed Loc wins: Status.json only knows the location while it is the
    # selected destination, and it is often deselected by the time you land.
    typed = _int(_loc.get())
    if typed is None and spot["location_index"] is None:
        typed = _targeted(spot["planet_name"])
    if typed is None and spot["location_index"] is None and not ask:
        typed = spotmark.NO_LOCATION
    if typed is None and spot["location_index"] is None:
        typed = _ask_location()
        if typed is None:
            _set_status("no bookmark - location cancelled")
            return
    if typed is None:
        _loc.set(str(spot["location_index"]))
    else:
        spot["location_index"] = typed

    # Tk variables belong to the main thread - read them here, not in the worker.
    spot["commodity"] = _material.get()
    spot["rigs"] = _int(_rigs.get())
    spot["density"] = _density.get() if _density.get() in deposit.DENSITIES else None
    spot["amount"] = _amount.get() if _amount.get() in deposit.AMOUNTS else None
    spot["terrain"] = _terrain.get() or None
    _terrain.set("")             # the next spot has its own ground

    _set_status("")
    if not ask:
        where = spot["location_index"] or "0 - set it in Edit"
        minimap._notice_now(f"bookmarked {spot['commodity']}, loc {where}")
    minimap.bookmarked(spot)
    _card_token += 1
    threading.Thread(target=_render_card, args=(spot, _card_token), daemon=True).start()


def _ask_location():
    """Modal: the location number when Loc is empty and none is targeted.

    Returns the number (spotmark.NO_LOCATION when left at 0), or None on Cancel.
    A number above 0 goes into Loc; 0 does not, so the next press asks again.
    Opens over the window under the pointer (EDMC or RhinoData), else EDMC's.
    """
    parent = _frame.winfo_toplevel()
    pressed = parent.winfo_containing(*parent.winfo_pointerxy())
    if pressed is not None:
        parent = pressed.winfo_toplevel()
    box = tk.Toplevel(parent, bg=palette.BG)
    box.title("No location")
    box.transient(parent)
    box.resizable(False, False)
    value = tk.StringVar(value=str(spotmark.NO_LOCATION))
    answer = []

    def ok(*_):
        number = _int(value.get())
        answer.append(number if number is not None and number >= 0 else spotmark.NO_LOCATION)
        box.destroy()

    # RhinoData's dialog colours (widgets.style_field, widgets.button): WARN on the
    # system grey was unreadable.
    tk.Label(box, text="Loc 0 = no map, fix later in Edit", bg=palette.BG, fg=palette.WARN,
             font=("Segoe UI", 9)).grid(row=0, column=0, columnspan=2, sticky="w",
                                        padx=12, pady=(12, 6))
    tk.Label(box, text="Location", bg=palette.BG, fg=palette.FG_SOFT,
             font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", padx=(12, 6))
    spin = widgets.whole_number(tk.Spinbox(box, from_=spotmark.NO_LOCATION, to=spotmark.MAX_LOCATION,
                                           textvariable=value, width=4), spotmark.MAX_LOCATION)
    widgets.style_field(spin)
    spin.grid(row=1, column=1, sticky="w")
    buttons = tk.Frame(box, bg=palette.BG)
    buttons.grid(row=2, column=0, columnspan=2, sticky="e", padx=12, pady=(10, 12))
    widgets.button(buttons, "Cancel", box.destroy).pack(side="right")
    widgets.button(buttons, "Bookmark", ok).pack(side="right", padx=(0, 6))
    box.bind("<Return>", ok)
    box.bind("<Escape>", lambda _: box.destroy())

    box.update_idletasks()
    box.geometry(f"+{parent.winfo_rootx()}+{parent.winfo_rooty()}")
    spin.focus_set()
    spin.selection_range(0, "end")
    box.grab_set()
    box.wait_window()

    if answer and answer[0] != spotmark.NO_LOCATION:
        _loc.set(str(answer[0]))
    return answer[0] if answer else None


def _render_card(spot, token):
    """The file name is not worth reading - either the bookmark is there or
    the reason it is not."""
    try:
        # Any material: a mark on a bookmarked spot corrects that bookmark.
        # Not one flagged deleted_on_server: those take no update.
        live = [r for r in cards.for_system(spot.get("system")) if not r.get("deleted_on_server")]
        old = cards.nearby(spot, any_material=True, records=live)
        if old is None:
            # depleted_at: the card's depleted date and the regen countdown (yields.regrow).
            if spot.get("amount") == "Depleted":
                spot = dict(spot, depleted_at=spot.get("marked_at"))
            spotcard.save(spot)
            message = None
        else:
            spotcard.save(cards.updated(old, spot), id=old["id"])
            was, now = old.get("commodity"), spot.get("commodity")
            what = f"{was} -> {now}" if was and now and was != now else now
            message = f"updated the {what} bookmark {old['distance_m']:.0f} m away"
    except Exception as err:
        message = f"no bookmark: {err}"
    _on_ui(_report, message, token)


def _report(message, token):
    """Stale renders stay quiet - a finished one must not label a running one."""
    # Every finished save, stale or not: the row is in the database either way.
    if not message or message.startswith("updated"):
        scan.refresh()
    if token != _card_token:
        return
    _set_status(message or "")
    _set_done(DONE_TEXT if not message or message.startswith("updated") else "")


def _check_updates():
    """Look for a release, once, at start. Not again: a release found mid-session
    turns the Bookmark button into Update, and a press meant to bookmark
    updated instead."""
    if not _frame:
        return
    update.check_async(_on_update_checked)


def _on_update_checked(tag, newer):
    """Called on a worker thread - bounce to Tk before touching a widget."""
    _on_ui(_show_update, tag, newer)


def _show_update(tag, newer):
    """Bookmark becomes the update, rather than a fourth button appearing.

    A permanent version button only made the panel wider, and a temporary one
    still widens it on the day it matters. The card can wait the thirty
    seconds: a release is rare, and the panel is two buttons either way.

    Offline or already current: nothing changes at all.
    """
    if not _card_button or not newer:
        return
    if str(_card_button.cget("text")) in ("Updating...", "Restart EDMC"):
        return          # a late check must not undo an install under way
    # "Update", not "Update v2.1.0": the tag would be the one string wider
    # than the button, and widening the panel is what this design avoids. The
    # version it is going to goes in the status line instead.
    # Enabled: the button starts disabled and only the landed poll turns it on,
    # and that poll leaves anything not reading "Bookmark" alone - so starting
    # EDMC docked gave a grey Update nobody could press.
    _mirror("card", _card_button, text="Update", fg=palette.WARN, command=_install_update,
            state="normal")
    _show_fields()
    _set_status(f"{tag} is out - press Update", "next")


def _install_update():
    """Fetch the release and put it in place. One press, no confirmation - the
    only thing it can cost is a restart."""
    if not _card_button:
        return
    _mirror("card", _card_button, text="Updating...", state="disabled")
    _set_status(f"downloading from {update.RELEASES_PAGE}")
    if _exit_for_setup:
        update.run_setup_async(_on_update_installed)
    else:
        update.install_async(_on_update_installed)


def _on_update_installed(ok, message):
    """Called on a worker thread - bounce to Tk before touching a widget."""
    _on_ui(_report_update, ok, message)


def _report_update(ok, message):
    _set_status(message, "good" if ok else "bad")
    if ok and _exit_for_setup:
        _exit_for_setup()       # Setup.exe replaces the running exe's files
        return
    if not _card_button:
        return
    if ok:
        # The new code is on disk and the old code is what is running. Nothing
        # this button could do now would be the thing the commander expects.
        _mirror("card", _card_button, text="Restart EDMC", state="disabled", fg=palette.GOOD)
    else:
        # Left pressable on purpose: a failed download is usually a retry.
        _mirror("card", _card_button, text="Retry update", state="normal", fg=palette.ALERT)


def _refresh_scan_count():
    count = len(_register)
    _mirror("count", _scan_count, text=f"{count} landable" if count else "")
    _refresh_hint()


def _refresh_hint():
    """Before the honk: honk. After it: FSS when Spansh brought nothing, or
    fewer bodies than the honk counted. Nothing otherwise."""
    global _hint
    if not _status:
        return
    address = _register.system_address
    state = _spansh.get(address)
    known, counted = _spansh_known.get(address), _honked.get(address)
    if (isinstance(known, int) and isinstance(counted, int) and 0 < known < counted
            and address not in _all_found):
        text = f"Spansh {known}/{counted} bodies - FSS for the rest"
    elif len(_register):
        text = ""
    elif state == "undiscovered":
        text = "New system - FSS planets"
    elif state == "asking":
        text = "Asking Spansh..."
    elif spansh.paused():
        text = "Spansh unreachable - FSS planets"
    elif state == "answered" or (address and spansh.recently_answered(address)):
        text = "No Spansh bodies - FSS planets"
    else:
        text = "Honk on missing data"
    _hint = text
    _show_line()


def _check_hotkeys():
    """After hotkey.start() / restart(): one popup for taken combos not shown
    before (HOTKEY_WARNED_KEY), and the panel line while any is taken."""
    global _hotkey_text
    taken = hotkey.taken()
    lines = [f"{name} ({combo}) is already used by {holder}, so it does nothing." if holder else
             f"{name} ({combo}) is taken by another program, so it does nothing."
             for _, name, combo, holder in taken]
    if not taken:
        _hotkey_text = ""
    elif len(taken) == 1:
        _hotkey_text = f"{taken[0][1]} key {taken[0][2]} taken - change it in Settings"
    else:
        _hotkey_text = f"{len(taken)} hotkeys taken - change them in Settings"
    _show_line()
    if config is None:
        return
    combos = [combo for _, _, combo, _ in taken]
    warned = [combo for combo in config.get_list(HOTKEY_WARNED_KEY) or [] if combo in combos]
    new = [line for line, combo in zip(lines, combos) if combo not in warned]
    if combos:
        config.set(HOTKEY_WARNED_KEY, list(dict.fromkeys(combos)))
    else:
        config.delete(HOTKEY_WARNED_KEY, suppress=True)
    if new and _frame is not None:
        text = "\n".join(new) + "\n\nPick another key: File > Settings > RhinoSpotter > Keys."
        _frame.after_idle(lambda: messagebox.showwarning("RhinoSpotter hotkeys", text,
                                                         parent=_frame.winfo_toplevel()))


# What a message is: the sign before its first word, its colour. None: the hint's colour,
# readable on both themes.
SIGNS = {"plain": ("", None), "good": ("\u2713 ", None), "bad": ("\u2715 ", palette.ALERT),
         "next": ("\u203a ", palette.WARN)}
_status_kind = _upload_kind = "plain"


def _show_line():
    """The line under the buttons, panel and RhinoData copy: _status_text, else
    _upload_text, else _hint, else _hotkey_text; off the grid while all are empty."""
    kind, text = (_status_kind, _status_text) if _status_text else (_upload_kind, _upload_text)
    sign, colour = SIGNS[kind]
    said = sign + text if text else ""
    hinted = _hint or _hotkey_text
    hinted = SIGNS["next"][0] + hinted if hinted else ""
    for status, hint in ((_status, _hint_label), (_docked.get("status"), _docked.get("hint"))):
        if status is None or not status.winfo_exists():
            continue
        status.config(text=said, fg=colour or hint.cget("fg"))
        hint.config(text=hinted)
        status.grid() if said else status.grid_remove()
        hint.grid() if hinted and not said else hint.grid_remove()


def _set_status(text, kind="plain"):
    """`kind`: a key of SIGNS."""
    global _status_text, _status_kind
    _status_text, _status_kind = text, kind
    _show_line()


# How long "uploaded" and "received" stay on the line, s. Failed ones stay: they say what to do.
UPLOAD_NOTE_S = 60.0
_upload_said = None      # the text last given to _set_upload_status
_upload_since = 0.0      # time.monotonic() when it was new


def _set_upload_status(text):
    """`text` on the line while uploads are on; the bar while _upload_core.progress. Called with
    UploadCore.status_msg on every poll."""
    global _upload_text, _upload_kind, _upload_said, _upload_since
    if not _status:
        return

    # `is`: the next upload of as many bookmarks says the same in a new string, shown again.
    if text is not _upload_said:
        _upload_said, _upload_since = text, time.monotonic()
    # UploadCore's texts: the two ends of a good one, all others say what went wrong.
    good = text.endswith(("uploaded", "received"))
    if good and time.monotonic() - _upload_since >= UPLOAD_NOTE_S:
        text = ""
    _upload_text = text if _upload_core and _upload_core.enabled and text else ""
    progress = getattr(_upload_core, "progress", None)
    # "Uploading" stays without progress while the team's bookmarks are fetched.
    under_way = progress or text.startswith("Uploading")
    _upload_kind = "plain" if under_way else "good" if good else "bad"
    _show_line()
    if _upload_bar and progress:
        _upload_bar.config(maximum=progress[1], value=progress[0])
        _upload_bar.grid()
    elif _upload_bar:
        _upload_bar.grid_remove()


# How long a passing note stays on the status line. Errors and updates stay
# until something replaces them; a note only says what was just filled in.
NOTE_MS = 8000


def _note(text):
    """The status line for NOTE_MS, then empty again - unless something else
    has been written there meanwhile."""
    _set_status(text, "good")
    if _frame:
        _frame.after(NOTE_MS, lambda: _status_text == text and _set_status(""))


# What the button says when it is itself, and what it says for a moment after
# a card lands. The result goes on the button because that is where the eye
# already is at the end of a press, and a label that is empty the rest of the
# time was an empty row for the sake of one word.
CARD_TEXT = "Bookmark"
DONE_TEXT = "completed"
DONE_MS = 5000


def _set_done(text):
    """Say it on the button, and take it back after DONE_MS."""
    global _done_after
    if not _card_button or not _frame:
        return
    _done_after = _cancel_done()
    # The hotkey saves while the button is Update; leave Update / Retry / Restart alone.
    if str(_card_button.cget("text")) not in (CARD_TEXT, DONE_TEXT):
        return
    if text:
        _mirror("card", _card_button, text=text)
        _done_after = _frame.after(DONE_MS, _restore_card_button)
    else:
        _restore_card_button()


def _restore_card_button():
    """Only ever takes back our own word. An update can claim the button while
    the message is up, and an update outranks a bookmark that already landed."""
    global _done_after
    _done_after = None
    if _card_button and str(_card_button.cget("text")) == DONE_TEXT:
        _mirror("card", _card_button, text=CARD_TEXT)


def _cancel_done():
    if _done_after and _frame:
        try:
            _frame.after_cancel(_done_after)
        except (ValueError, tk.TclError):
            pass
    return None


def _int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None
