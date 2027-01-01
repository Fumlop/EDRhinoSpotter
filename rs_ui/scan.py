"""RhinoData window: rail of landable bodies | bookmarks of one body | card of the picked one.

Writes only from the card's buttons, the Edit dialog and the import box.
"""

import os
import pathlib
import sqlite3
import io
import json
import tkinter as tk
import webbrowser
from tkinter import font as tkfont
from tkinter import messagebox
from types import SimpleNamespace

from PIL import Image

from rs_core import (arrow, bodies, cards, coverage, coverstore, database, deposit, grounds, guide,
                     icons, measure, medal, palette, seen, share, spotcard, spotmark,
                     team, teammaps, store, thumb, yields)
from rs_core.logging import logger
from rs_ui import clipboard, minimap, overlay, rhino, seenbox, uiscale, widgets

# Materials on the rates line, and the % of locations under which one is left off.
TOP_MATERIALS = 3
MIN_PCT = 2.0

# Wide enough for "15 d a" and every other body designation in a normal system.
NAME_WIDTH = 8

# The bookmark table, in characters: material, rigs, bearing and distance from
# the location's centre, tons taken out of it, what is left of it.
MATERIAL_W = 17     # "Quartz Pyroxenite", the longest _short() name
RIGS_W = 7          # the count and medal.pips()
BEARING_W = 4
FROM_W = 6
MINED_W = 8
LEFT_W = 15          # "≈ 1,430-4,200 t", 15 characters; rows omit " left", the header has it
PRICE_W = 5          # "248k", "1.2M": the sheet's median Cr/t (grounds.Sheet.values), as _price
WORTH_W = 15         # "≈ 1,040-3,120 M": tons left times Cr/t
ICON_PX = 16         # terrain and note icons in a bookmark row, at UI scale 100 %
NOTE_TIP = 80        # characters of a note in its icon's tooltip
TERRAIN_WORDS = {"flat": "flat ground", "hills": "hills", "rough": "too rough to land"}
# The map table: location, the maps on it, how many bookmarks lie on them.
LOCATION_W = 10
MAPS_W = 22
MARKS_W = 14
# What a location line says about itself before it starts taking room from the
# button and the distance packed on its right.
SUMMARY_W = 54
HEADER_MATERIALS = 3     # materials named on a location line
# Indent of a bookmark row under its location line.
INDENT = "  "
BUTTON_GAP = uiscale.px(8)   # between two buttons side by side
# A row beside its text columns, px: accent strip, terrain, note, arrow, pencil and trash buttons
# (16 px icon + 8 px padx each), scrollbar, pane margins.
ROW_PX = uiscale.px(172)

BG = palette.BG
PANEL = palette.PANEL
FG = palette.FG
FG_SOFT = palette.FG_SOFT
DIM = palette.MUTED
ACCENT = palette.ACCENT
GOOD = palette.GOOD
WARN = palette.WARN
ALERT = palette.ALERT
GOLD = palette.GOLD
RULE = palette.RULE

# Window size: a share of the screen both ways, fixed so a pick does not resize it.
# Pixel sizes below are at 100 % EDMC UI scale, times uiscale.factor(): fonts grow with it (#41).
SCREEN_SHARE = 0.7       # at 1920 px the bookmark table fits at 10 pt, see _table()
MIN_WIDTH = uiscale.px(1000)
MIN_HEIGHT = uiscale.px(520)
RAIL_WIDTH = uiscale.px(280)
CARD_WIDTH = uiscale.px(310)     # the card's details column: its one-line texts are cut to it
DETAILS_WIDE = uiscale.px(520)   # the details' two columns side by side need this; less: stacked
MAP_MIN = uiscale.px(160)        # the card's map gives way to the details down to this side
# Square map in the card row, px; the row is as tall as the map (or its tallest box).
# Not times uiscale.factor(): 400 px at 200 % would leave the list no height.
MAP_PX = 160
MAP_SHARE = 0.3          # of the window's height, at most
# Half the picked bookmark's diamond on that map, px: over a dot (~4 px at 240).
DIAMOND_PX = 6
# ms a resize has to settle before the card pane is redrawn at its new width.
RESIZE_MS = 350

# Material names that do not fit a MATERIAL_W column or a one-line sentence.
SHORT_NAMES = {
    "low temperature diamonds": "LTD",
    "low temp. diamonds": "LTD",
    "low temp diamonds": "LTD",
    "methanol monohydrate crystals": "Monohydrate",
    "periclase dunite": "P. Dunite",
}

FAILED = "\u2715 "         # starts a _state["status"] that says what did not work
HINT = "Up / Down pick a bookmark.  Enter guides you there.  F2 edits it."


def _hint():
    """_waiting, else HINT and the Bookmark hotkey:
    '  Ctrl+Alt+X bookmarks where the SRV stands.'"""
    if _waiting:
        return _waiting

    return HINT + (f"  {_bookmark_key} bookmarks where the SRV stands." if _bookmark_key else "")


def waiting(text):
    """standalone.py: `text` on the status line in place of HINT; "" puts HINT back."""
    global _waiting
    if text == _waiting:
        return

    _waiting = text
    _draw()


_drawing = False         # _draw is replacing the panes
_draw_again = False      # a _draw asked for meanwhile
_window = None           # only ever one, so the button cannot bury the panel
_host = None             # standalone.py: the root drawn into instead of a Toplevel
_dock = None             # the panel frame, a child of the window, kept across draws
_docking = None          # plugin: main._dock_panel, called with the window before each draw
_scan = None             # (register, sheet, focus, variable, materials)
_on_select = None        # main._pick_materials(parent), the gear beside MATERIAL FILTER; None: disabled
_on_settings = None      # standalone open_settings: Settings at the foot of the rail; None: none
_bookmark_key = ""       # the Bookmark hotkey as Settings has it, named on the status line
_status_label = None     # the middle pane's status line, see _middle()
_waiting = ""            # standalone.py: the followed commander has no journal, see waiting()
_base_width = _base_height = None      # px, as _size() set the window: the card grows past the width
_sizing = False           # True from _size() to the first settle() of _on_resize
_resize_job = None       # the pending after() of _on_resize
_canvases = {}           # the scrolling canvases of the draw on screen
_scroll = {}             # how far each of them had been scrolled, by name
_widths = {}             # px each of them was wide, by name
_unscrolled = []         # the names of those _restore_scroll has not put in place yet

# What the window shows; survives _draw(), which builds its widgets anew from it.
_state = {
    "body": None,         # the body the rail has picked
    "view": "bookmarks",  # "bookmarks" or "mapped"
    "selected": None,     # _key() of the bookmark the card is showing
    "map": None,          # the map row the card is showing, by its own key
    "opened": set(),      # (body, location index) unfolded; every other one is folded
    "unfold": None,       # body clicked under a material filter: next _draw unfolds its locations
    "grounds": set(),     # the rail grounds unfolded; every other one is folded
    "grounds_for": None,  # the body whose ground was last unfolded by _rail
    "status": "",
    "import": "",         # what is typed in the import box
    "system": None,       # a system browsed (search box, systems list), or None for the live one
    "search": "",         # what is typed in the search box
    "systems": False,     # the rail lists the systems with bookmarks, not the bodies
    "here": None,         # _key() of the bookmark within yields.ATTRIBUTE_M of the SRV
    "here_picked": None,  # the last "here" put on the card; a hand pick after it stays
    "amount": "All",      # AMOUNT FILTER, one of AMOUNTS
    "rigs": "All",        # RIGS filter, one of RIGS
}

# AMOUNT and RIGS under MATERIAL FILTER: _amount_keeps, _rigs_keeps.
AMOUNTS = ("All", "Hot", "Cold", "Depleted")
RIGS = ("All", "4 or more", "5 or more", "6 or more")     # medal.MIN_RIGS and the medal steps
_amount_var = None       # tk.StringVar of the AMOUNT FILTER menu: Tk drops an unreferenced one
_rigs_var = None         # tk.StringVar of the RIGS menu
_prices = {}             # grounds.Sheet.values() of the drawn sheet: {lowercased material: Cr/t}

# The Mined labels of the drawn rows by _key(), and the card's {"key", "label"}
# (label None: no tons line): refresh_mined() sets their text without a redraw.
_mined = {}
_card_tons = {}
# The drawn 'depleted (X t)' and 'worked out (X t)' labels: [(key, label, word)].
_spent_labels = []
# The drawn rows by _key(), and the card pane with what _card() was given:
# _pick_record() relights two rows and rebuilds the card only.
_rows = {}
_panes = {}
# What folds without a redraw: the locations of the list by index (_location_header), the grounds
# of the rail by key (_rail_ground). Rows are drawn on the first unfold and only hidden after.
_sections = {}
_grounds = {}
# The name labels of the rail's drawn bodies, by name: a pick relights two of them.
_rail_names = {}
# cards.spot_marks(), read once a draw: the location lines and their order.
_spots = {}
# _seen_rows() of the drawn body, read once a draw: {location: (materials, note)}.
_seen = {}
# medal.image() PhotoImages by (rigs, background), see _medal().
_medals = {}
# icons.image() PhotoImages by (name, colour, background, px), see _icon().
_icons = {}
# medal.pips() and arrow.icon() PhotoImages by their arguments, see _drawn().
_pictures = {}
# The records of the drawn bookmark rows, top to bottom: Up and Down walk it.
_order = []

# A loc line's button to rs_ui/seenbox.
SEEN_TEXT = "+ Seen"

# On open, a location with a bookmark this close to the ship is unfolded, m.
UNFOLD_M = 5000.0

# The row marker of the bookmark the ship is at; INDENT's width.
HERE_MARK = "◉ "

# The browsed system's register, kept between draws: adopt() re-reads the body
# cache, and a draw happens on every click in the window.
_browsed = None
# (what the database held, cards.passive_ids()) of the last count, see _hidden_ids().
_passive = None

# Search box: letters typed before it lists systems, and systems listed.
SEARCH_MIN = 3
SEARCH_HITS = 3


def is_open():
    """On screen: a window built hidden (show(hidden=True)) is not open."""
    return (_window is not None and bool(_window.winfo_exists())
            and _window.state() != "withdrawn")


def host(window, dock=None, on_settings=None):
    """Draw into `window` instead of a Toplevel, with `dock` on the Bookmarks tab (None: none)
    and `on_settings` on a Settings button at the foot of the rail, there whatever the middle
    shows.

    standalone.py only. `dock` must be a child of `window`: it is packed into
    the middle pane with `in_`, which Tk allows only inside the same toplevel.
    Escape is not bound to destroy `window`.
    """
    global _host, _dock, _on_settings
    _host, _dock, _on_settings = window, dock, on_settings


def hosted():
    return _host is not None


def dock_with(build):
    """Plugin: `build(window)` returns the panel frame for the Bookmarks tab, a
    child of `window`, or None. Called before each draw; ignored under host()."""
    global _docking
    _docking = build


def _fetch_dock():
    global _dock
    if _host is None and _docking is not None:
        _dock = _docking(_window)


def show(parent, register, sheet, focus=None, variable=None, materials=(), here=None,
         location=None, on_select=None, hidden=False, bookmark_key=""):
    """Open the window, or redraw and raise the open one.

    `hidden` (8.7.3, on a jump or Location): built or redrawn withdrawn, as a fresh open would
    draw it; the next show() only maps it, drawing again only when _stamp() moved since.

    `focus`: one material; only grounds that carried it are listed, only its
    bookmarks counted. `here`: Status.json body, picked; a filter its ground has no row for
    drops it, as any picked body (8.7.3). `variable`: the panel's filter StringVar itself, not
    the Material box.
    `location`: the panel's Location on `here`; unfolded on open with those of
    _mark_here and _unfold_near. `on_select(parent)`: the gear beside MATERIAL FILTER.
    `bookmark_key`: the Bookmark hotkey's text, named on the status line.
    """
    global _window, _scan, _on_select, _bookmark_key

    # First, so the draw below reads the material that was just picked.
    _scan = (register, sheet, focus, variable, materials)
    _on_select = on_select
    _bookmark_key = bookmark_key

    if _window is not None and _window.winfo_exists() and _window.state() == "withdrawn":
        _unhide(here, location, hidden)
        return _window

    if _window is not None and _window.winfo_exists():
        logger.debug(f"scan: redraw, system={register.system!r} focus={focus!r}")
        _state["status"] = ""       # about the list being rebuilt
        _fetch_dock()
        _unfold_near()
        _mark_here()
        _draw()
        if _window.state() == "iconic":
            _window.deiconify()
        _raise()
        return _window

    logger.debug(f"scan: open, system={register.system!r} focus={focus!r} hidden={hidden}")
    _window = _host if _host is not None else tk.Toplevel(parent)
    if hidden and _host is None:
        _window.withdraw()
    _window.configure(bg=BG)
    # Debug: Tk can destroy the window with no Python frame to trace.
    _window.bind("<Destroy>", _log_destroy, add="+")
    if _host is None:
        _window.bind("<Escape>", lambda event: _window.destroy())
    _window.bind("<Activate>", _on_front, add="+")
    for key, action in (("<Up>", lambda: _step(-1)), ("<Down>", lambda: _step(1)),
                        ("<Return>", lambda: _with_picked(_toggle_guide)),
                        ("<F2>", lambda: _with_picked(_edit_bookmark))):
        _window.bind(key, lambda event, run=action: _typing(event) or run(), add="+")
    if not hidden:
        _raise()
    _size(_window)
    _window.bind("<Configure>", _on_resize, add="+")

    _open_setup(here, location)
    _draw()
    return _window


def _open_setup(here, location):
    """_state as an open sets it: bookmarks view, `here` picked, `location` on it unfolded; the
    dock fetched, near bookmarks unfolded, the one under the SRV picked."""
    _reset(view="bookmarks", here=None, here_picked=None, systems=False,
           opened={(here, location)} if here and location is not None else set())
    _scroll.clear()
    if here:
        _state["body"] = here
    _fetch_dock()
    _unfold_near()
    _mark_here()


def drop_hidden():
    """Destroy a window built hidden: a settings change (dock, scale, materials) is not in
    _stamp(); the next open builds anew."""
    if _window is not None and _window.winfo_exists() and _window.state() == "withdrawn" \
            and _host is None:
        _window.destroy()


def _stamp():
    """What a draw shows besides _state: system shown, its bodies, filter, offered materials,
    db revision."""
    live, _sheet, focus, _variable, materials = _scan
    register = _shown_register(live)
    return register.system, len(register), focus, tuple(materials), database.revision()


def _picked_state():
    """_state with the body _current() would pick, sets copied: compared across an _unhide.
    Without grounds and grounds_for, which _rail derives from the body as it draws."""
    live, sheet, focus = _scan[:3]
    _current(_bodies(_shown_register(live), sheet, focus), focus)
    return {name: set(value) if isinstance(value, set) else value
            for name, value in _state.items() if name not in ("grounds", "grounds_for")}


def _unhide(here, location, hidden):
    """The window built hidden: set as a fresh open would, drawn again only when that or
    _stamp() differs from the hidden draw; mapped and raised unless `hidden`."""
    drawn = _panes.get("stamp"), _panes.get("state")
    _open_setup(here, location)
    again = (_stamp(), _picked_state()) != drawn
    logger.debug(f"scan: unhide, system={_scan[0].system!r} hidden={hidden} drawn again={again}")
    if again:
        _draw()
    if hidden:
        return

    _window.deiconify()
    _raise()


def _typing(event):
    """Whether the key belongs to the widget it was pressed in: a field, a list or a dialog."""
    return (not isinstance(event.widget, tk.Misc) or event.widget.winfo_toplevel() is not _window
            or isinstance(event.widget, (tk.Entry, tk.Spinbox, tk.Text, tk.Menubutton)))


def _step(by):
    """The bookmark row `by` rows on becomes the picked one and is scrolled into sight."""
    if _state["view"] != "bookmarks" or not _order:
        return
    keys = [_key(record) for record in _order]
    at = keys.index(_panes["picked"]) if _panes.get("picked") in keys else -1
    at = min(len(_order) - 1, max(0, at + by))
    _pick_record(_order[at])

    canvas, row = _canvases.get("list"), _rows.get(keys[at])
    if canvas is None or row is None:
        return
    inner = canvas.winfo_children()[0]
    total, top = max(1, inner.winfo_height()), row.winfo_rooty() - inner.winfo_rooty()
    first, last = (share * total for share in canvas.yview())
    if top < first:
        canvas.yview_moveto(top / total)
    elif top + row.winfo_height() > last:
        canvas.yview_moveto((top + row.winfo_height() - (last - first)) / total)


def _with_picked(action):
    """`action` on the bookmark the card shows; nothing without one, or without its coordinates."""
    record = next((r for r in _order if _key(r) == _panes.get("picked")), None)
    if record is not None and (action is not _toggle_guide or record.get("latitude") is not None):
        action(record)


def _raise():
    """Topmost until the window has the focus (_drop_topmost), then lifted and focused.

    Opened by a key press with the game in front: lift() alone loses the foreground race.
    """
    _window.attributes("-topmost", True)
    _window.bind("<FocusIn>", _drop_topmost, add="+")
    _window.lift()
    _window.focus_force()


def _amount_keeps(record):
    """Whether the AMOUNT filter leaves `record` in the list. Hot: Amount High or Medium; Cold:
    Low or unread; Depleted: cards.depleted, which neither Hot nor Cold takes."""
    picked = _state["amount"]
    if picked == "All":
        return True
    if cards.depleted(record):
        return picked == "Depleted"
    return picked == ("Hot" if record.get("amount") in ("High", "Medium") else "Cold")


def _pick_amount(value):
    _state["amount"] = value
    _reset()
    _to_top()
    _draw()


def _rigs_keeps(record):
    """Whether the RIGS filter leaves `record` in the list: its rig count at least the picked
    number; no rig count, or none picked (All): kept only under All."""
    picked = _state["rigs"]
    if picked == "All":
        return True
    rigs = record.get("rigs")
    return isinstance(rigs, int) and rigs >= int(picked.split()[0])


def _pick_rigs(value):
    _state["rigs"] = value
    _reset()
    _to_top()
    _draw()


def _reset(**changes):
    """Clear the picked bookmark and map, the unfolded ground and the status line; apply `changes`."""
    _state.update(selected=None, map=None, grounds=set(), grounds_for=None, status="")
    _state.update(changes)


def _unfold_near():
    """On open: unfold every location holding a bookmark within UNFOLD_M of the
    Status.json position, whatever number it was filed under - a mistyped
    Location otherwise hides it. Live system only; no position, nothing."""
    live = _scan[0] if _scan else None
    if live is None or not live.system or _state["system"]:
        return
    status = spotmark.read_status()
    body, lat, lon = status.get("BodyName"), status.get("Latitude"), status.get("Longitude")
    radius = status.get("PlanetRadius")
    if not body or lat is None or lon is None or not radius:
        return
    for record in cards.for_system(live.system):
        if (record.get("planet_name") != body or record.get("latitude") is None
                or record.get("longitude") is None):
            continue
        if guide.distance(lat, lon, record["latitude"], record["longitude"], radius) <= UNFOLD_M:
            _state["opened"].add((body, record.get("location_index")))


def _on_front(event):
    """<Activate>: the window came to the front. Redraws only when the bookmark
    the ship is at changed since the last look."""
    if event.widget is _window and _mark_here():
        _draw()


def _mark_here():
    """Pick the bookmark within 175 m of the SRV; True when that bookmark changed.

    Picks: its body, its location unfolded, the card on it. yields.ATTRIBUTE_M.
    In the SRV only (Status.json Flags & coverage.IN_SRV), live system only.
    One Status.json read and one cards.for_system() per call.
    """
    live, focus = (_scan[0], _scan[2]) if _scan else (None, None)
    if live is None or not live.system or _state["system"]:
        return False
    status = spotmark.read_status()
    if not status:
        return False            # torn read: keep what was known
    record = None
    if int(status.get("Flags") or 0) & coverage.IN_SRV:
        found = yields.nearest(cards.for_system(live.system), status.get("BodyName"),
                               status.get("Latitude"), status.get("Longitude"),
                               status.get("PlanetRadius"))
        record = found[0] if found else None
    # A bookmark the material, amount or rigs filter hides cannot be shown or picked.
    if record and (focus and (record.get("commodity") or "").lower() != focus.lower()
                   or not _amount_keeps(record) or not _rigs_keeps(record)):
        record = None
    key = _key(record) if record else None
    if key == _state["here"]:
        return False
    _state["here"] = key
    if record is None:
        if _state["status"].startswith("You are at "):
            _state["status"] = ""
        return True
    if key != _state["here_picked"]:
        _state["here_picked"] = key
        _state["body"] = record.get("planet_name")
        _state["view"] = "bookmarks"
        _state["selected"] = key
        _state["opened"].add((record.get("planet_name"), record.get("location_index")))
        _state["status"] = (f"You are at {_loc(record.get('location_index'))}, "
                            f"{_short(record.get('commodity'))} - picked on the card.")
    return True


def _size(window):
    """SCREEN_SHARE of the screen both ways times uiscale.factor(), at least MIN_WIDTH x MIN_HEIGHT,
    at most the screen; sets _base_width and _base_height."""
    screen_w, screen_h = window.winfo_screenwidth(), window.winfo_screenheight()
    fraction = SCREEN_SHARE * uiscale.factor()
    width = min(screen_w, max(MIN_WIDTH, int(screen_w * fraction)))
    height = min(screen_h, max(MIN_HEIGHT, int(screen_h * fraction)))
    logger.debug(f"scan: {width}x{height}, {SCREEN_SHARE:.0%} of the screen")
    global _base_width, _base_height, _sizing
    window.geometry(f"{width}x{height}")
    window.minsize(min(screen_w, MIN_WIDTH), min(screen_h, MIN_HEIGHT))
    _base_width, _base_height, _sizing = width, height, True


def _window_size():
    """(width, height) px of the window; what _size() set until its first <Configure>s are through:
    Tk shows it at 200 x 200 first. No update_idletasks() for it: that runs a waiting open_scan(),
    which draws the window anew in the middle of a draw."""
    if _sizing:
        return _base_width, _base_height
    return _window.winfo_width(), _window.winfo_height()


def _grown(px):
    """`px` scaled by how far the window is wider than _size() made it; never below `px`."""
    width = _window_size()[0] if _window is not None and _window.winfo_exists() else 0
    return round(px * max(1.0, width / _base_width)) if _base_width else px


def _on_resize(event):
    """<Configure>: once the size has held RESIZE_MS, one _draw if the card width or _table()
    changed."""
    global _resize_job
    if event.widget is not _window:
        return
    if _resize_job is not None:
        _window.after_cancel(_resize_job)

    def settle():
        global _resize_job, _sizing
        _resize_job, _sizing = None, False
        if (_panes.get("card_px") != _grown(CARD_WIDTH)
                or _panes.get("table") not in (None, _table(_window))):
            _draw()
    _resize_job = _window.after(RESIZE_MS, settle)


def _drop_topmost(event):
    """<FocusIn> on any widget of the window: drop topmost (set by _raise) and this binding."""
    if _window is None or not _window.winfo_exists():
        return
    if event.widget.winfo_toplevel() is not _window:
        return
    logger.debug("scan: in front, dropping topmost")
    _window.attributes("-topmost", False)
    _window.unbind("<FocusIn>")


def _log_destroy(event):
    if _window is not None and event.widget is _window:
        logger.debug("scan: the window was destroyed")


def _clear(window):
    """Destroy the panes, not the dock or a Toplevel: an open Note or Edit window holds unsaved input."""
    kept = (_dock, getattr(_dock, "line", None))
    for child in window.winfo_children():
        if child not in kept and not isinstance(child, tk.Toplevel):
            child.destroy()


def _pack_dock(parent, **where):
    """The panel into `parent`, last or `where` pack's options put it; one already there stays.
    Its message line (`_dock.line`, main._panel docked) across the middle pane above the row.
    Unpacked again when `parent` is destroyed."""
    if _dock is None or _dock.winfo_manager():
        return

    # Filled: main._place_wide goes by the width of the pane, its fields stay left.
    # Not filled across the pane: the panel keeps its field width, as beside the card.
    _dock.pack(in_=parent, **(where or {"anchor": "w", "padx": 16, "pady": (10, 0)}))
    # Older than the pane frames in stacking order: without lift() they cover it.
    _dock.lift()
    line = getattr(_dock, "line", None)
    if line is not None:
        above = {"before": _panes["top"]} if parent is _panes.get("top") else {}
        line.pack(in_=_panes["middle"], fill="x", padx=16, pady=(8, 0), **above)
        line.lift()


# ---------------------------------------------------------------- the drawing


def _draw():
    """The window as _state has it. The frames, the panel, the status line and the import box stay
    (_frames); heading, list and card are built anew, the rail only when it would say something
    else. What is replaced stays in sight until the new one is built (_swap).

    _show_card runs waiting idle tasks: an open_scan() among them would draw inside this draw
    and destroy the card it is measuring. Such a draw waits until this one is built."""
    global _drawing, _draw_again
    if _window is None or not _window.winfo_exists() or _scan is None:
        return
    if _drawing:
        _draw_again = True
        return

    _panes.update(stamp=None, state=None)  # a draw that raises leaves none for _unhide to trust
    live, sheet, focus, variable, materials = _scan
    register = _shown_register(live)
    revision = database.revision()      # before the reads: _refold compares it
    stamp = _stamp()
    _spots.clear()
    _spots.update(cards.spot_marks())
    _prices.clear()
    _prices.update(sheet.values())

    listed = _bodies(register, sheet, focus)
    body = _current(listed, focus)
    records = list(body["shown"]) if body else []
    _seen.clear()
    _seen.update(_seen_rows(register.system, body, focus))
    groups = _by_location(records, body["name"] if body else None, _seen)
    # Under a filter every listed location carries the material, by bookmark or seen row.
    if body and _state["unfold"] == body["name"]:
        _state["opened"].update((body["name"], index) for index, _group in groups)
    _state["unfold"] = None
    # Read once a draw: gzipped blobs, used by the list, the location lines and the card.
    maps = teammaps.maps(body["name"], system_address=_system_address()) if body else {}

    _window.title(f"RhinoData - {register.system or 'unknown system'}"
                  + (f" - {body['short']}" if body else "")
                  + (f" - {focus}" if focus else ""))

    with widgets.still(_window, _restore_scroll):
        _drawing, _draw_again = True, False
        try:
            look = _frames(body)
            _panes["revision"] = revision
            for drawn in (_mined, _spent_labels, _rows, _sections, _order):
                drawn.clear()
            _draw_rail(register, listed, body)
            picked = _middle(_panes["middle"], register, sheet, focus, body, records, groups, maps,
                             materials, others=bool(listed))
            _panes.update(register=register, sheet=sheet, body=body, maps=maps)
            _show_card(picked)
            _panes["look"] = look       # last: after an error above, the next draw starts anew
        finally:
            _drawing = False
        if _draw_again:                 # inside this still(): painted once
            _draw()
            return
    if _window.state() == "withdrawn":      # what _unhide compares; ~5 ms, hidden draws only
        _panes.update(stamp=stamp, state=_picked_state())


def _frames(body):
    """Rail and middle pane, the card frame under the middle's list (packed by _middle): those of
    the last draw, or new ones in an emptied window when the window has another size or UI scale,
    or the middle pane no body to show or had none.
    Returns what they are made for; _draw keeps it in _panes["look"] once all is drawn."""
    look = (_grown(CARD_WIDTH), _table(_window), uiscale.factor(), body is None)
    if _panes.pop("look", None) == look and _panes["card"].winfo_exists() and body is not None:
        return look

    _remember_scroll()
    widgets.hold(_window)
    _clear(_window)
    _panes.clear()
    outer = tk.Frame(_window, bg=BG)
    outer.pack(fill="both", expand=True)
    rail = tk.Frame(outer, bg=PANEL, width=RAIL_WIDTH)
    rail.pack(side="left", fill="y")
    rail.pack_propagate(False)
    middle = tk.Frame(outer, bg=BG)
    middle.pack(side="left", fill="both", expand=True)
    card = tk.Frame(middle, bg=BG)
    _panes.update(card_px=look[0], rail=rail, card=card, middle=middle)

    return look


def _swap(parent, build, *args):
    """What `build(*args)` packs into `parent` instead of what is in it. The old widgets go last:
    destroyed first, the pane is blank for as long as the new ones take. Hidden before that: 0.2 ms
    a widget instead of 0.6."""
    widgets.hold(parent)
    old = parent.winfo_children()
    made = build(*args)
    for child in old:
        child.pack_forget()
    for child in old:
        child.destroy()

    return made


def _card_key(picked):
    """What the card shows, as a key: a bookmark's _key, a map row's "key", or None."""
    if picked is None:
        return None
    return picked["key"] if "key" in picked else _key(picked)


def _bodies(register, sheet, focus):
    """Every listed body in rail order.

    Each carries `marks`, all its bookmarks, and `shown`, those `focus` leaves.
    """
    marked = cards.by_body(register.system) if register.system else {}
    prefix = (register.system or "") + " "
    listed = []
    by_ground = register.by_ground()
    if focus:
        # Highest sheet rate of `focus` first, no row last; GROUND_ORDER on ties.
        by_ground.sort(key=lambda item: (sheet.rate(item[0], focus) is None,
                                         -(sheet.rate(item[0], focus) or 0)))
    for ground, found in by_ground:
        # 8.7.3: the picked body goes too; _current then picks none until a click.
        if focus and sheet.rate(ground, focus) is None:
            continue
        for body in found:
            row = dict(body)
            name = body["name"]
            # System prefix dropped: it is in the heading, and pushed the counts off the rail.
            row["short"] = name[len(prefix):] if name.startswith(prefix) else name
            row["ground"] = ground
            row["marks"] = marked.get(name) or []
            row["shown"] = [r for r in row["marks"] if _amount_keeps(r) and _rigs_keeps(r)
                            and (not focus
                                 or (r.get("commodity") or "").lower() == focus.lower())]
            listed.append(row)
    # Bookmarked bodies the register lacks (issue 23), those with seen materials only and those
    # with a teammate's map only (issue 85): listed last, ground None.
    known = {body["name"] for _, found in by_ground for body in found}
    sighted = seen.for_system(register.system) if register.system else {}
    mapped = teammaps.bodies(register.system) if register.system else set()
    for name in sorted((set(marked) | set(sighted) | mapped) - known - {None}):
        marks = marked.get(name) or []
        shown = [r for r in marks if _amount_keeps(r) and _rigs_keeps(r)
                 and (not focus or (r.get("commodity") or "").lower() == focus.lower())]
        saw = any(seen.shown(entry, [], focus) for entry in sighted.get(name, {}).values())
        if focus and not shown and not saw:
            continue
        listed.append({"name": name, "ground": None, "marks": marks, "shown": shown,
                       "short": name[len(prefix):] if name.startswith(prefix) else name})
    return listed


def _current(listed, focus):
    """The picked body, else the first with a `shown` bookmark, else the first; sets _state["body"].

    None when `focus` filtered the picked body away: nothing picked until a click (8.7.3);
    _state["body"] is kept, so setting the filter back to All shows it again.
    """
    if not listed:
        return None

    for entry in listed:
        if entry["name"] == _state["body"]:
            return entry

    if focus and _state["body"]:
        return None

    for entry in listed:
        if entry["shown"]:
            _state["body"] = entry["name"]
            return entry
    _state["body"] = listed[0]["name"]
    return listed[0]


def _key(record):
    """(planet_name, location_index, commodity, marked_at): one bookmark across draws."""
    return (record.get("planet_name"), record.get("location_index"),
            record.get("commodity"), record.get("marked_at"))


def _short(material):
    """The names that do not fit a column: LTD and P. Dunite."""
    return SHORT_NAMES.get((material or "").lower(), material or "unknown")


def _pct(value):
    """40.0 -> '40', 61.9 -> '61.9'."""
    return f"{value:g}"


def _loc(index):
    """'loc 7', or 'loc -' for a bookmark from before location numbers."""
    return f"loc {index}" if index is not None else "loc -"


# ------------------------------------------------------------------- the rail


def _draw_rail(register, listed, body):
    """The rail: the picked body relit and its ground opened, all of it built anew only when it
    would say something else than the one on screen."""
    live, sheet, focus, variable, materials = _scan
    says = _rail_says(register, listed)
    if _panes.pop("rail_says", None) == says and body is not None and not _state["systems"]:
        _panes["rail_says"] = says
        _unfold_ground(body)
        for name, label in _rail_names.items():
            label.config(**_rail_name(name))
        _show_grounds()
        return

    _remember_scroll(("rail", "systems"))
    _swap(_panes["rail"], _rail, _panes["rail"], register, sheet, focus, variable, materials,
          listed, body, live)
    _panes["rail_says"] = says


def _rail_says(register, listed):
    """All the rail shows but the picked body and the open ground."""
    live, sheet, focus, _variable, materials = _scan
    rows = tuple((entry["name"], entry["ground"], entry.get("distance"), len(entry["shown"]),
                  _best_rigs(entry["shown"]),
                  sheet.rate(entry["ground"], focus) if focus else None) for entry in listed)

    return (register.system, live.system, len(register), rows, focus, tuple(materials),
            _on_select is None, sheet.loaded, sheet.generated, _totals(),
            _state["system"], _state["systems"])


def _unfold_ground(body):
    """A newly picked body (open, here, jump, _mark_here) unfolds its ground and folds the rest,
    once; a fold by hand after that stays. Its ground already open (a click in the rail, Open
    all): nothing folds."""
    if _state["grounds_for"] != body["name"]:
        _state["grounds_for"] = body["name"]
        if body["ground"] not in _state["grounds"]:
            _state["grounds"] = {body["ground"]}


def _rail(parent, register, sheet, focus, variable, materials, listed, body, live=None):
    """The search box, the system, the material picker, and every body under it.

    With the systems list unfolded: the search box, the picker, a row per system.
    """
    _grounds.clear()
    _rail_names.clear()
    _panes.pop("rail_fold", None)
    head = tk.Frame(parent, bg=PANEL)
    head.pack(fill="x", padx=13, pady=(14, 0))
    _search_box(head)
    if _state["systems"]:
        if variable is not None and materials:
            _picker(parent, variable, materials, focus)
        _rail_footer(parent, sheet)
        systems = _scrollable(parent, "systems", bg=PANEL, padx=(0, 0))
        for system, marks in _bookmarked_systems(focus):
            _rail_system(systems, system, marks, system == register.system)
        return
    name = tk.Label(head, text=register.system or "no system yet", bg=PANEL, fg=FG,
                    anchor="w", justify="left", font=("Segoe UI", 12, "bold"),
                    wraplength=RAIL_WIDTH - 26)
    name.pack(fill="x", pady=(6, 0))
    # <Button-1> on the system name runs rs_ui/rhino.py; no label says so.
    name.bind("<Button-1>", lambda event: rhino.run(name.winfo_toplevel()))

    # Only while a system other than the ship's is shown.
    if _state["system"] and live is not None and live.system:
        back = widgets.button(head, f"\u25c0  Back to {live.system}", _back_to_live)
        back.config(fg=GOOD, font=("Segoe UI", 9, "bold"))
        back.pack(fill="x", pady=(6, 0))

    count = len(register)
    marks = sum(len(entry["shown"]) for entry in listed)
    line = (f"{count} landable {'body' if count == 1 else 'bodies'} scanned"
            f"  ·  {marks} bookmark{'' if marks == 1 else 's'}")
    tk.Label(head, text=line, bg=PANEL, fg=DIM, anchor="w", justify="left",
             font=("Segoe UI", 8), wraplength=RAIL_WIDTH - 26).pack(fill="x", pady=(3, 0))

    if variable is not None and materials:
        _picker(parent, variable, materials, focus)

    _rail_footer(parent, sheet)
    if listed:
        bar = tk.Frame(parent, bg=PANEL)
        bar.pack(fill="x", padx=13, pady=(10, 0))
        _panes["rail_fold"] = widgets.button(bar, "Open all", _fold_grounds)
        _panes["rail_fold"].pack(side="right")
    listing = _scrollable(parent, "rail", bg=PANEL, padx=(0, 0))
    if body is not None:
        _unfold_ground(body)
    for ground in dict.fromkeys(entry["ground"] for entry in listed):
        _grounds[ground] = _rail_ground(listing, sheet, focus, ground,
                                        [e for e in listed if e["ground"] == ground])
    _show_grounds()
    if not listed:
        tk.Label(listing, text="nothing listed here yet", bg=PANEL, fg=DIM, anchor="w",
                 font=("Segoe UI", 9)).pack(fill="x", padx=13, pady=(8, 0))


def arrived():
    """Redraw an open window for the system just jumped to, without raising it.

    Drops the picked body, bookmark and map of the old system, also with no window open or a
    hidden one (8.7.3: under a filter an old body made the next open pick none). A browsed
    system stays shown.
    """
    if not _state["system"]:
        _reset(body=None, opened=set())
    if not is_open():
        return

    _draw()


def _shown_register(live):
    """The live register, or a browsed system's from the body cache (Register.adopt).

    The browsed one is kept in _browsed between draws: adopt() re-reads the cache.
    """
    global _browsed
    system = _state["system"]
    if not system or system == live.system:
        return live
    if _browsed is None or _browsed.system != system:
        _browsed = bodies.Register()
        _browsed.adopt(system, store.load(system))
    return _browsed


def _bookmarked_systems(focus=None):
    """[(system, bookmarks), ...] of the systems holding bookmarks, most recently marked first.

    `focus`: only its bookmarks are counted; a system without any stays listed, with 0.
    Passive ones (cards.passive) are not counted.
    """
    counted = "count(CASE WHEN lower(commodity) = lower(?) THEN 1 END)" if focus else "count(*)"
    try:
        hidden = json.dumps(sorted(_hidden_ids()))
        with database.connect() as conn:
            return conn.execute(
                f"SELECT system, {counted} FROM bookmarks WHERE system IS NOT NULL "
                "AND id NOT IN (SELECT value FROM json_each(?)) "
                "GROUP BY system ORDER BY max(id) DESC",
                (focus, hidden) if focus else (hidden,)).fetchall()
    except (sqlite3.Error, OSError) as err:
        logger.warning(f"scan: could not list the bookmarked systems: {err}")
        return []


def _hidden_ids():
    """cards.passive_ids(), read again after a write: 25 ms over 2,000 bookmarks, two a draw.
    The rows count too: the standalone app beside EDMC writes the same file."""
    global _passive
    with database.connect() as conn:
        rows = conn.execute("SELECT count(*), max(id) FROM bookmarks").fetchone()
    state = (database.revision(), *rows)
    if _passive is None or _passive[0] != state:
        _passive = (state, cards.passive_ids())

    return _passive[1]


def _totals():
    """(systems, bookmarks, bodies, maps) over the whole database; None on a read error.

    systems counts as _bookmarked_systems() does: systems that hold bookmarks. Passive bookmarks
    (cards.passive) are not counted; their team bookmark keeps system and body in.
    """
    try:
        hidden = len(_hidden_ids())
        with database.connect() as conn:
            systems, marks, bodies_ = conn.execute(
                "SELECT count(DISTINCT system), count(*), count(DISTINCT planet_name) "
                "FROM bookmarks").fetchone()
            maps = conn.execute("SELECT count(*) FROM maps").fetchone()[0]
    except (sqlite3.Error, OSError) as err:
        logger.warning(f"scan: could not count the totals: {err}")
        return None
    return systems, marks - hidden, bodies_, maps


def _totals_line(totals):
    """'235 bookmarks  ·  23 bodies  ·  44 maps'; '' with no bookmarks and no maps."""
    if not totals or not (totals[1] or totals[3]):
        return ""
    _, marks, bodies_, maps = totals
    return (f"{marks} bookmark{'' if marks == 1 else 's'}"
            f"  ·  {bodies_} {'body' if bodies_ == 1 else 'bodies'}"
            f"  ·  {maps} map{'' if maps == 1 else 's'}")


def _search_box(parent):
    """SYSTEMS WITH BOOKMARKS box: up to SEARCH_HITS matches from SEARCH_MIN letters; a pick browses it.

    Under it the totals row; without bookmarks to fold, _state["systems"] is cleared here.
    """
    typed = tk.StringVar(value=_state["search"])
    entry = tk.Entry(parent, textvariable=typed, bg=BG, fg=FG, insertbackground=FG,
                     font=("Segoe UI", 10), **widgets.BORDER)
    totals = _totals()
    title = "SYSTEMS WITH BOOKMARKS" + (f"  ·  {totals[0]}" if totals else "")
    tk.Label(parent, text=title, bg=PANEL, fg=DIM, anchor="w",
             font=("Segoe UI", 8)).pack(fill="x", pady=(0, 2))
    entry.pack(fill="x")

    hits = tk.Frame(parent, bg=PANEL)
    hits.pack(fill="x")
    line = _totals_line(totals)
    foldable = bool(line and totals[0])
    if not foldable:
        _state["systems"] = False     # no fold left to close the list with
    if line:
        _totals_row(parent, line, foldable)

    def redraw(*_):
        text = typed.get().strip().lower()
        _state["search"] = typed.get()
        for child in hits.winfo_children():
            child.destroy()
        if len(text) < SEARCH_MIN:
            return
        found = [(system, n) for system, n in _bookmarked_systems()
                 if text in system.lower()]
        for system, n in found[:SEARCH_HITS]:
            row = tk.Label(hits, text=f"{system[:24]:<24} {n:>2} bm", bg=PANEL,
                           fg=ACCENT if system == _state["system"] else FG_SOFT,
                           anchor="w", font=("Consolas", 9))
            row.pack(fill="x")
            widgets.clickable(row, lambda pick=system: _browse(pick))
        if not found:
            tk.Label(hits, text="no bookmarks in a system of that name", bg=PANEL,
                     fg=DIM, anchor="w", font=("Segoe UI", 8)).pack(fill="x")

    typed.trace_add("write", redraw)
    redraw()


def _totals_row(parent, line, foldable):
    """The totals line. `foldable`: its 'N bookmarks' is the fold of the systems list."""
    row = tk.Frame(parent, bg=PANEL)
    row.pack(fill="x", pady=(3, 0))
    marks, dot, rest = line.partition("  ·  ")
    if foldable:
        marks = ("▼ " if _state["systems"] else "▶ ") + marks
    fold = tk.Label(row, text=marks, bg=PANEL, fg=ACCENT if foldable else DIM,
                    font=("Segoe UI", 8))
    fold.pack(side="left")
    tk.Label(row, text=dot + rest, bg=PANEL, fg=DIM, font=("Segoe UI", 8)).pack(side="left")
    if foldable:
        widgets.clickable(fold, _toggle_systems)


def _toggle_systems():
    """The rail lists the systems with bookmarks, or the bodies again."""
    _state["systems"] = not _state["systems"]
    refresh_rail()


def _rail_system(parent, system, marks, chosen):
    """One system row: name, bookmarks; the whole row shows the system and folds the list."""
    row = tk.Frame(parent, bg=PANEL)
    row.pack(fill="x")
    inner = tk.Frame(row, bg=PANEL)
    inner.pack(side="left", fill="x", expand=True, padx=(13, 13), pady=5)
    # Packed before the name: a name too long for the rail is cut, not the count.
    tk.Label(inner, text=f"{marks} bm" if marks else "", bg=PANEL, fg=GOLD, anchor="e",
             font=("Consolas", 9)).pack(side="right")
    tk.Label(inner, text=system, bg=PANEL,
             fg=GOLD if chosen else FG_SOFT if marks else DIM, anchor="w",
             font=("Consolas", 10, "bold" if chosen else "normal")).pack(side="left")
    widgets.clickable(row, lambda: _pick_system(system))


def _pick_system(system):
    """A row of the systems list. The ship's system: _back_to_live while another
    is browsed, else fold only; the browsed one: fold only; any other: _browse."""
    live = _scan[0] if _scan else None
    target = None if live is not None and system == live.system else system
    if target == _state["system"]:
        _toggle_systems()
    elif target is None:
        _back_to_live()
    else:
        _browse(target)


def _browse(system):
    """Show another system, picked in the search box or the systems list. Nothing
    about marking changes - the panel's Bookmark button reads the journal, not this."""
    if system == _state["system"]:
        if _state["systems"]:
            _toggle_systems()
        return
    _reset(system=system, body=None, systems=False,
           status=f"Showing {system}. Bookmark still marks where the ship is.")
    _draw()


def _back_to_live():
    _reset(system=None, search="", body=None, systems=False)
    _draw()


def _rail_footer(parent, sheet):
    """At the foot of the rail: where the rates come from, or how to restore mining_sheet.json;
    above it Settings with _on_settings (standalone)."""
    if sheet.loaded:
        text = (f"Rates from every mining location read so far, {sheet.generated}. "
                "Where to prospect, not what you will find.")
    else:
        text = ("mining_sheet.json is missing, so only the body types are shown. "
                "Reinstall the plugin, or drop the file back beside load.py.")
    tk.Frame(parent, bg=RULE, height=1).pack(side="bottom", fill="x")
    tk.Label(parent, text=text, bg=PANEL, fg=DIM, anchor="w", justify="left",
             font=("Segoe UI", 8), wraplength=RAIL_WIDTH - 26).pack(
        side="bottom", fill="x", padx=13, pady=(6, 8))
    if _on_settings is not None:
        widgets.button(parent, "Settings", _on_settings).pack(side="bottom", fill="x", padx=13,
                                                              pady=(6, 0))


def _rail_ground(parent, sheet, focus, ground, entries):
    """A ground header in the rail: fold arrow, label, body count; with `focus`
    its sheet rate; bookmark sum. The whole row folds it. Returns what _show_grounds sets:
    the arrow, the box of its bodies, what goes in it."""
    place = tk.Frame(parent, bg=PANEL)
    place.pack(fill="x")
    row = tk.Frame(place, bg=PANEL)
    row.pack(fill="x", pady=(8, 2))
    arrow_label = tk.Label(row, bg=PANEL, fg=ACCENT, width=3, font=("Segoe UI", 8))
    arrow_label.pack(side="left", padx=(8, 0))
    tk.Label(row, text=f"{grounds.label(ground)} ({len(entries)})", bg=PANEL, fg=ACCENT,
             anchor="w", font=("Segoe UI", 9, "bold")).pack(side="left")
    marks = sum(len(e["shown"]) for e in entries)
    pct = sheet.rate(ground, focus) if focus else None
    right = "  ".join(t for t in (f"{_pct(pct)}%" if pct is not None else "",
                                  f"{marks} bm" if marks else "") if t)
    tk.Label(row, text=right, bg=PANEL, fg=GOLD, anchor="e",
             font=("Consolas", 9)).pack(side="right", padx=(0, 13))
    widgets.clickable(row, lambda: _toggle_ground(ground))

    return SimpleNamespace(arrow=arrow_label, box=tk.Frame(place, bg=PANEL), entries=entries)


def _toggle_ground(ground):
    """Unfold one ground and fold the rest, or fold it if open; nothing is rebuilt."""
    _state["grounds"] = _state["grounds"] - {ground} if ground in _state["grounds"] else {ground}
    with widgets.still(_window, _restore_scroll):
        widgets.hold(_panes["rail"])
        _show_grounds()


def _fold_grounds():
    """The rail's Open all: every ground unfolded; Fold all once all are. Nothing is rebuilt."""
    every = set(_grounds)
    _state["grounds"] = set() if every <= _state["grounds"] else every
    with widgets.still(_window, _restore_scroll):
        widgets.hold(_panes["rail"])
        _show_grounds()


def _show_grounds():
    """The grounds in _state["grounds"] open, the rest folded; the rail's button says what it
    does."""
    button = _panes.get("rail_fold")
    if button is not None and button.winfo_exists():
        button.config(text="Fold all" if set(_grounds) <= _state["grounds"] else "Open all")
    for ground, section in _grounds.items():
        open_here = ground in _state["grounds"]
        section.arrow.config(text="▼" if open_here else "▶")
        if not open_here:
            section.box.pack_forget()
            continue

        if not section.box.winfo_children():
            for entry in section.entries:
                _rail_body(section.box, entry)
        section.box.pack(fill="x")


def _rail_name(name):
    """The look of a body's name in the rail; the picked one bold in gold."""
    chosen = name == _state["body"]
    return {"fg": GOLD if chosen else FG_SOFT,
            "font": ("Consolas", 10, "bold" if chosen else "normal")}


def _rail_body(parent, entry):
    """One rail row: name, rig medal, distance, bookmarks; the whole row picks the body."""
    row = tk.Frame(parent, bg=PANEL)
    row.pack(fill="x")
    inner = tk.Frame(row, bg=PANEL)
    inner.pack(side="left", fill="x", expand=True, padx=(13, 13), pady=5)

    marks = len(entry["shown"])
    distance = entry.get("distance")
    name = tk.Label(inner, text=entry["short"][:NAME_WIDTH], bg=PANEL, anchor="w",
                    width=NAME_WIDTH, **_rail_name(entry["name"]))
    name.pack(side="left")
    _rail_names[entry["name"]] = name
    # Medal slot medal.SIZE px wide on every row: the distance column stays aligned.
    best = _best_rigs(entry["shown"])
    if best is not None:
        tk.Label(inner, image=_medal(inner, best, PANEL), bg=PANEL, bd=0).pack(side="left")
    else:
        tk.Frame(inner, bg=PANEL, width=medal.SIZE, height=1).pack(side="left")
    tk.Label(inner, text=f"{distance:,.0f} Ls" if distance is not None else "-",
             bg=PANEL, fg=DIM, anchor="e", width=9,
             font=("Consolas", 9)).pack(side="left")
    tk.Label(inner, text=f"{marks} bm" if marks else "", bg=PANEL, fg=GOLD, anchor="e",
             font=("Consolas", 9)).pack(side="right")

    widgets.clickable(row, lambda: _pick_body(entry["name"]))


def _picker(parent, variable, materials, focus):
    """MATERIAL FILTER: an OptionMenu on the panel's own `variable`, the gear; AMOUNT and RIGS
    under it.

    No trace added here: one per open would draw the window once per open on each pick.
    """
    box = tk.Frame(parent, bg=PANEL)
    box.pack(fill="x", padx=13, pady=(10, 0))
    head = tk.Frame(box, bg=PANEL)
    head.pack(fill="x")
    tk.Label(head, text="MATERIAL FILTER", bg=PANEL, fg=DIM, anchor="w",
             font=("Segoe UI", 8)).pack(side="left", anchor="s")
    # Packed side="right" in a fill="x" row: right edge flush with the picker's.
    # No gear without _on_select (standalone host).
    if _on_select is not None:
        gear = widgets.button(head, "⚙", lambda: _on_select(box.winfo_toplevel()))
        gear.config(padx=4, pady=0, font=("Segoe UI Symbol", 8))
        gear.pack(side="right")
        widgets.tooltip(gear, "Setting available materials")

    picker = _styled(tk.OptionMenu(box, variable, *materials))
    widgets.letter_jump(picker)
    if len(materials) < 2:          # ALL_MATERIALS only
        widgets.no_materials_hint(picker)
    picker.pack(fill="x", pady=(4, 0))
    _amount_picker(box)


def _styled(picker):
    """`picker`, an OptionMenu of the rail, in the rail's colours and fonts."""
    picker.config(**widgets.BORDER, bg=BG, fg=FG, activebackground=BG, activeforeground=ACCENT,
                  anchor="w", padx=6, pady=2, font=("Segoe UI", 10))
    picker["menu"].config(bg=PANEL, fg=FG, activebackground=ACCENT, activeforeground=BG,
                          borderwidth=1, activeborderwidth=0, tearoff=False, font=("Segoe UI", 9))
    return picker


def _amount_picker(box):
    """AMOUNT and RIGS side by side under MATERIAL FILTER, on _state["amount"] and _state["rigs"];
    a pick redraws."""
    global _amount_var, _rigs_var
    row = tk.Frame(box, bg=PANEL)
    row.pack(fill="x", pady=(8, 0))
    _amount_var = tk.StringVar(box, value=_state["amount"])
    _rigs_var = tk.StringVar(box, value=_state["rigs"])
    for name, variable, choices, command, tip, gap in (
            ("AMOUNT", _amount_var, AMOUNTS, _pick_amount,
             "Hot: High, Medium. Cold: Low, not read.", (0, 6)),
            ("RIGS", _rigs_var, RIGS, _pick_rigs,
             "Bookmarks with at least that many rigs. Without a rig count: All only.", (0, 0))):
        half = tk.Frame(row, bg=PANEL)
        half.pack(side="left", fill="x", expand=True, padx=gap)
        tk.Label(half, text=name, bg=PANEL, fg=DIM, anchor="w",
                 font=("Segoe UI", 8)).pack(fill="x")
        picker = _styled(tk.OptionMenu(half, variable, *choices, command=command))
        picker.pack(fill="x", pady=(4, 0))
        widgets.tooltip(picker, tip)


# ----------------------------------------------------------------- the middle


def _middle(parent, register, sheet, focus, body, records, groups, maps, materials=(),
            others=False):
    """Body heading, its two tabs, then the panel and the card side by side, the open tab's list,
    the status line, the import box. Without a body the card stays unpacked.

    `others`: bodies are listed though none is picked. Returns what the card shows: a bookmark,
    a map row or None.
    """
    if body is None:
        _pack_dock(parent)
        _empty(parent, register, focus, others)
        _status_line(parent, _waiting)
        _import_strip(parent)
        return None

    if "head" not in _panes:
        _panes["head"], _panes["tab"] = tk.Frame(parent, bg=BG), tk.Frame(parent, bg=BG)
        _panes["head"].pack(fill="x", padx=16, pady=(14, 0))
        _status_line(parent, _hint())
        _import_strip(parent)
        # The panel (when on) and the card side by side under the heading; the list below.
        _panes["top"] = tk.Frame(parent, bg=BG)
        _panes["top"].pack(fill="x", padx=16, pady=(10, 0))
        _panes["card"].pack(in_=_panes["top"], side="left", fill="x", expand=True, anchor="n")
        _panes["card"].lift()           # made before the row: under it in stacking order
        _panes["tab"].pack(fill="both", expand=True)
    _status_label.config(**_signed(_state["status"], _hint()))
    if _panes["import"].get() != _state["import"]:
        _panes["import"].set(_state["import"])

    # All the body's marks, not `shown`: the material filter does not apply to maps.
    mapped, unknown = coverage.mapped_locations(maps, body["name"], body["marks"])
    _swap(_panes["head"], _heading, _panes["head"], sheet, focus, body, records, maps, mapped,
          materials)
    if _state["view"] == "bookmarks":
        _pack_dock(_panes["top"], side="left", anchor="n", padx=(0, 14), before=_panes["card"])
        _panes["row_px"] = _dock_row_px()
    elif _dock is not None:
        _dock.pack_forget()
        if getattr(_dock, "line", None) is not None:
            _dock.line.pack_forget()
        _panes["row_px"] = 0

    _remember_scroll(("list",))
    if _state["view"] == "mapped":
        return _swap(_panes["tab"], _mapped_list, _panes["tab"], body, mapped, unknown)

    return _swap(_panes["tab"], _bookmark_list, _panes["tab"], body, groups, maps)


def _heading(parent, sheet, focus, body, records, maps, mapped, materials):
    """The body's name and what it is, Stop the arrow, its tabs; under them what its ground
    carries."""
    title = tk.Frame(parent, bg=BG)
    title.pack(fill="x")
    # Packed from the right edge inwards first, so Bookmarks lands left of Mapped and a narrow
    # window squeezes the body text, not the tabs.
    total = body.get("locations")
    _tab(title, f"Mapped {len(mapped)}" + (f"/{total}" if total is not None else ""),
         "mapped", bool(maps))
    held = len(body["marks"])
    _tab(title, f"Bookmarks {len(records)}"
         + (f" of {held}" if held != len(records) else ""), "bookmarks", True)
    tk.Label(title, text=body["short"], bg=BG, fg=FG, anchor="w",
             font=("Segoe UI", 16, "bold")).pack(side="left")
    # Stop the arrow on the heading, whatever body, tab or fold the card is under.
    if overlay.guiding():
        stop = widgets.button(title, "Stop the arrow", _stop_guide)
        stop.config(fg=GOOD)
        stop.pack(side="left", padx=(12, 0))
    tk.Label(title, text=_about(body), bg=BG, fg=DIM, anchor="w",
             font=("Segoe UI", 10)).pack(side="left", anchor="s", padx=(12, 0), pady=(0, 4))

    _rates(parent, sheet, body, focus, materials)


def _status_line(parent, idle):
    """The status line at the bottom of `parent`; `idle`: its text while _state["status"] is empty."""
    global _status_label
    _status_label = tk.Label(parent, bg=BG, anchor="w", justify="left", font=("Segoe UI", 9),
                             **_signed(_state["status"], idle))
    _status_label.pack(side="bottom", fill="x", padx=16, pady=(6, 10))
    _status_label.bind("<Configure>", widgets.wrap_to_width, add="+")


def _signed(status, idle):
    """The status line's text and colour: a check mark before what was done, FAILED as it is."""
    if not status:
        return {"text": idle, "fg": DIM}
    if status.startswith(FAILED):
        return {"text": status, "fg": ALERT}
    return {"text": f"\u2713 {status}", "fg": FG_SOFT}


def _import_strip(parent):
    """One row at the bottom of the middle pane: a box for a RhinoData code and Import.
    The typed text is kept in _state["import"] across draws."""
    strip = tk.Frame(parent, bg=BG)
    strip.pack(side="bottom", fill="x", padx=16, pady=(6, 0))
    text = _panes["import"] = tk.StringVar(master=strip, value=_state["import"])
    text.trace_add("write", lambda *_: _state.__setitem__("import", text.get()))
    pasted = tk.Entry(strip, textvariable=text)
    widgets.style_field(pasted)
    widgets.button(strip, "Import", _import_code).pack(side="right", padx=(6, 0))
    pasted.pack(side="left", fill="x", expand=True)
    pasted.bind("<Return>", lambda _: _import_code())


def _import_code():
    """Import the RhinoData code in the import box; the result on the status line.

    Skips codes this install shared or imported (share.mine) and bookmarks
    already here (cards.nearby). The box is emptied on an import.
    """
    try:
        state, spot = share.take(_state["import"])
    except (sqlite3.Error, OSError) as err:
        logger.warning(f"could not import a shared bookmark: {err}")
        _say(f"{FAILED}Bookmark not imported: {err}")
        return
    if state is None:
        _say(f"{FAILED}No RhinoData code found. Paste the whole RhinoData:... line.")
        return
    what = f"{spot['commodity']} on {spot['planet_name']}"
    if state == "seen":
        _say(f"{what}: this code was shared or imported here before.")
    elif state == "known":
        _say(f"{what} is already bookmarked.")
    else:
        parts = [spot["system"], spot["planet_name"]]
        if spot.get("location_index") is not None:
            parts.append(f"Location {spot['location_index']}")
        parts.append(spot["commodity"])
        if spot.get("rigs") is not None:
            parts.append(f"{spot['rigs']} rigs")
        _state["import"] = ""
        _state["status"] = " ".join(parts) + " bookmark imported"
        _draw()


def _say(text):
    """Set the status line without a _draw(), which builds heading, list and card anew."""
    _state["status"] = text
    if _status_label is not None and _status_label.winfo_exists():
        _status_label.config(**_signed(text, _hint()))
    else:
        _draw()


def _tab(parent, text, view, enabled):
    """The Bookmarks or Mapped tab, packed from the right edge inwards."""
    on = _state["view"] == view
    tab = widgets.button(parent, text, (lambda: _pick_view(view)) if enabled else None)
    tab.config(look="picked" if on else "plain", rim=ACCENT if on else widgets.EDGE,
               fg=ACCENT if on else FG_SOFT)
    tab.pack(side="right", padx=(BUTTON_GAP, 0))


def _bookmark_list(parent, body, groups, maps):
    """Column header and every location of the body, folded per _state["opened"].

    Returns the bookmark the card shows: the selected one if its location is
    open, else the first open row, else None.
    """
    font, full = _panes["table"] = _table(parent)
    header = tk.Frame(parent, bg=BG)
    header.pack(fill="x", padx=16, pady=(12, 0))
    if groups:
        _panes["fold_all"] = widgets.button(
            header, "Fold all", lambda: _fold_all(body["name"], groups, _any_open(body["name"])))
        _panes["fold_all"].pack(side="right")
    widgets.button(header, seenbox.ADD_TEXT, lambda: _add_location(body["name"])).pack(
        side="right", padx=(0, BUTTON_GAP))
    # 4 px: the accent strip each row starts with.
    tk.Frame(header, bg=BG, width=4).pack(side="left", fill="y")
    _cell(header, f"{INDENT}{'Material':<{MATERIAL_W}} ", DIM, BG, font)
    _cell(header, f"{'Rigs':<{RIGS_W}}", DIM, BG, font)
    _cell(header, f"{'Cr/t':>{PRICE_W}} ", DIM, BG, font)
    if full:
        _cell(header, f"{'Worth':>{WORTH_W}} ", DIM, BG, font)
        _cell(header, f"{'Brg':>{BEARING_W}} {'Dist':>{FROM_W}}", DIM, BG, font)
        _cell(header, f"{'Mined':>{MINED_W}} ", DIM, BG, font)
    _cell(header, f"{'Left':>{LEFT_W}}", DIM, BG, font)
    tk.Frame(parent, bg=RULE, height=1).pack(fill="x", padx=16, pady=(3, 0))

    listing = _scrollable(parent, "list")
    if not groups:
        tk.Label(listing, text="   no bookmarks on this body yet", bg=BG, fg=DIM,
                 anchor="w", font=("Segoe UI", 9)).pack(fill="x", pady=(8, 0))
        return None

    # One Status.json read for the table; the distances are as of this draw.
    status = spotmark.read_status()
    # Deleted on the team server: last in their location, dimmed.
    for index, group in groups:
        rows = sorted(cards.ordered(group), key=lambda r: bool(r.get("deleted_on_server")))
        _sections[index] = _location_header(listing, body["name"], index, rows, maps, status)

    return _show_folds(body["name"], maps, font, full)


def _show_folds(body, maps, font, full):
    """Every location open or folded as _state["opened"] has it; returns what the card shows: the
    selected bookmark if its location is open, else the first open row, else None."""
    _order[:] = [record for index, section in _sections.items() if _unfolded(body, index)
                 for record in section.rows]
    # Picked before the rows are drawn: it is the lit one.
    picked = next((record for record in _order if _key(record) == _state["selected"]),
                  _order[0] if _order else None)
    for index, section in _sections.items():
        open_here = _unfolded(body, index)
        section.arrow.config(text="▼" if open_here else "▶")
        section.line.config(text=section.summary[open_here])
        if not open_here:
            section.box.pack_forget()
            continue

        if not section.box.winfo_children():
            for record in section.rows:
                _bookmark_row(section.box, body, record, picked, maps, font, full)
            if index in _seen:
                _seen_row(section.box, *_seen[index], font)
        section.box.pack(fill="x")

    _panes["fold_all"].config(text="Fold all" if _any_open(body) else "Open all")

    return picked


def _any_open(body):
    """Whether a listed location of `body` is unfolded: Fold all, else Open all."""
    return any(_unfolded(body, index) for index in _sections)


def _seen_row(parent, materials, note, font):
    """The seen materials of a location: one row under its deposits, no rigs, bearing or tons."""
    row = tk.Frame(parent, bg=BG)
    row.pack(fill="x", padx=(0, 16), pady=1, ipady=2)
    tk.Frame(row, bg=BG, width=4).pack(side="left", fill="y")
    _cell(row, f"{INDENT}{'seen':<5}", DIM, BG, font)
    for name in materials:
        tk.Label(row, text=_short(name), bg=BG, fg=ACCENT, font=("Segoe UI", 9), padx=6,
                 highlightthickness=1, highlightbackground=widgets.EDGE).pack(side="left", padx=(0, 4))
    if note:
        tk.Label(row, text=note, bg=BG, fg=DIM, anchor="w", font=("Segoe UI", 9)).pack(
            side="left", padx=(8, 0))


def _table(parent):
    """(font, full) of the bookmark table: Consolas 11, else 10, where every column fits the pane;
    `full` False: Worth, Brg, Dist and Mined left out, so Left is never cut."""
    room = _window_size()[0] - RAIL_WIDTH - ROW_PX
    chars = (len(INDENT) + MATERIAL_W + 1 + RIGS_W + PRICE_W + 1 + WORTH_W + 1 + BEARING_W + 1
             + FROM_W + MINED_W + 1 + LEFT_W)
    for size in (11, 10):
        if tkfont.Font(root=parent, family="Consolas", size=size).measure("0") * chars <= room:
            return ("Consolas", size), True
    return ("Consolas", 10), False


def _cell(row, text, colour, bg, font):
    """One column of the table: no padding, so the header stands over its column."""
    label = tk.Label(row, text=text, bg=bg, fg=colour, font=font, bd=0, padx=0)
    label.pack(side="left")
    return label


def _location_header(parent, body, index, group, maps, status):
    """'loc 2', summary, nearest distance, + Seen, Share map, thumb up, thumb down; a click on the
    line folds it.
    Returns what _show_folds and _refold set: arrow, line, away (Labels), summary (folded, open),
    rows and their box.

    Buttons and distance packed first, from the right: pack gives out width in call order.
    Thumbs at the right edge: the distance text varies in width, they stay in place.
    Good: arrow, 'loc N' and summary in GOLD. Bad: arrow, 'loc N', summary and distance in DIM.
    """
    mark = _spot_mark(body, index)
    good, bad = mark == cards.GOOD_SPOT, mark == cards.BAD_SPOT
    place = tk.Frame(parent, bg=BG)
    place.pack(fill="x")
    row = tk.Frame(place, bg=BG)
    row.pack(fill="x", pady=(8, 0))
    arrow_label = tk.Label(row, bg=BG, fg=GOLD if good else DIM if bad else ACCENT, width=3,
                           font=("Segoe UI", 8))
    arrow_label.pack(side="left")
    tk.Label(row, text=_loc(index), bg=BG, fg=GOLD if good else DIM if bad else FG,
             anchor="w", width=8, font=("Segoe UI", 10, "bold")).pack(side="left")
    best = _best_rigs(group)
    if best is not None:
        tk.Label(row, image=_medal(row, best, BG), bg=BG).pack(side="left", padx=(0, 6))

    # The picture is found on the press: that rebuilds a mask per saved map of the body.
    share = widgets.button(row, "Share map", (lambda: _share_map(body, group)) if maps else None)
    # fill: the thumbs as tall as Share map.
    _spot_button(row, body, index, cards.BAD_SPOT, bad).pack(side="right", fill="y", padx=(6, 16))
    _spot_button(row, body, index, cards.GOOD_SPOT, good).pack(side="right", fill="y",
                                                               padx=(BUTTON_GAP, 0))
    share.pack(side="right", fill="y", padx=(BUTTON_GAP, 0))
    if index is not None:
        widgets.button(row, SEEN_TEXT, lambda: _add_location(body, index)).pack(
            side="right", fill="y", padx=(BUTTON_GAP, 0))
    away = tk.Label(row, text=_nearest(group, status), bg=BG, fg=DIM if bad else FG, anchor="e",
                    font=("Consolas", 10))
    away.pack(side="right")

    # Each material once, HEADER_MATERIALS of them, most Cr/t first (Sheet.values()).
    # Unpriced (0, or mining_sheet.json missing) keep the row order: most rigs first.
    values = _scan[1].values()
    kinds = {}
    for record in group:
        kinds.setdefault((record.get("commodity") or "").lower(), record.get("commodity"))
    ranked = sorted(kinds.items(), key=lambda kind: -values.get(kind[0], 0))
    names = ", ".join(_short(name) for _lower, name in ranked[:HEADER_MATERIALS])
    worked = sum(1 for record in group if cards.depleted(record))
    gone = sum(1 for record in group if record.get("deleted_on_server"))
    # Deleted count before the names: the line is cut at SUMMARY_W 54 characters.
    # Open: the rows below name the materials.
    sighted = len(_seen.get(index, ((),))[0])
    summary = [(f"{len(group)} deposit{'' if len(group) == 1 else 's'}"
                + (f"  ·  {sighted} seen" if sighted else "")
                + (f"  ·  {gone} deleted on server" if gone else "")
                + named
                + (f"  ·  {worked} worked out" if worked else ""))[:SUMMARY_W]
               for named in (f"  ·  {names}" if names else "", "")]
    line = tk.Label(row, bg=BG, fg=GOLD if good else DIM, anchor="w", font=("Consolas", 9))
    line.pack(side="left")

    widgets.clickable(row, lambda: _fold(body, index), skip_buttons=True)
    tk.Frame(place, bg=PANEL, height=1).pack(fill="x", padx=(0, 16), pady=(4, 0))

    return SimpleNamespace(arrow=arrow_label, line=line, away=away, summary=summary, rows=group,
                           box=tk.Frame(place, bg=BG))


def _bookmark_row(parent, body, record, picked, maps, font, full):
    """One deposit row: material, rigs, Cr/t, worth, bearing and distance from the map centre,
    mined, left, terrain, note, arrow, pencil (Edit), trash (Delete). `font`, `full`: _table()."""
    lit = picked is not None and _key(record) == _key(picked)
    dead = cards.depleted(record)
    dim = dead or bool(record.get("deleted_on_server"))
    bg = widgets.LIT if lit else BG
    row = tk.Frame(parent, bg=bg)
    row.pack(fill="x", padx=(0, 16), pady=1, ipady=2)
    tk.Frame(row, bg=ACCENT if lit else bg, width=4).pack(side="left", fill="y")
    _rows[_key(record)] = row
    # Packed before the labels: pack gives out width in call order.
    _delete_button(row, record, bg).pack(side="right", padx=(4, 4))
    _edit_button(row, record, bg).pack(side="right", padx=(4, 0))
    _guide_button(row, record, bg).pack(side="right", padx=(4, 0))
    _note_button(row, record, bg).pack(side="right", padx=(4, 0))
    _terrain_button(row, record, bg).pack(side="right", padx=(8, 0))

    rigs = record.get("rigs")
    # One label per colour.
    material = _short(record.get("commodity"))
    mark = HERE_MARK if _key(record) == _state["here"] else INDENT
    _cell(row, mark + f"{material[:MATERIAL_W]:<{MATERIAL_W}} ", DIM if dim else ACCENT, bg, font)
    _rigs_cell(row, rigs, DIM if dim else (medal.colour(rigs) or ACCENT), bg, font)
    price = _prices.get((record.get("commodity") or "").lower(), 0)
    _cell(row, f"{_price(price)[1:-1] if price else '-':>{PRICE_W}} ",
          DIM if dim or not price else GOOD, bg, font)
    if full:
        worth = _worth_cell(record, price)
        _cell(row, f"{worth:>{WORTH_W}} ", DIM if dim or worth == "-" else GOOD, bg, font)
        bearing, away = _from_centre(maps, body, record)
        _cell(row, f"{bearing:>{BEARING_W}} {away:>{FROM_W}}", DIM if dim else FG_SOFT, bg, font)
        # Own label: refresh_mined() sets it in place.
        mined = yields.short(record)
        _mined[_key(record)] = _cell(row, f"{mined or '-':>{MINED_W}} ", GOOD if mined else DIM,
                                     bg, font)
    left_text = _left_cell(record)
    colour = ALERT if dead else WARN if left_text.strip() != "-" else DIM
    left_label = _cell(row, left_text, colour, bg, font)
    if dead:
        _spent_labels.append((_key(record), left_label, "depleted"))

    widgets.clickable(row, lambda: _pick_record(record), skip_buttons=True)


def _worth_cell(record, price):
    """'≈ 355-1,040 M': deposit.tons_left() times `price` Cr/t, both ends in M from 1 M Cr, else
    in k; '-' when depleted, unpriced or without a span."""
    if cards.depleted(record) or not price:
        return "-"
    span = deposit.tons_left(record.get("rigs"), record.get("amount"), record.get("density"))
    if span is None:
        return "-"
    low, high = (end * price for end in span)
    unit, per = ("M", 1_000_000) if high >= 1_000_000 else ("k", 1_000)
    return f"≈ {low / per:,.0f}-{high / per:,.0f} {unit}"


def _rigs_cell(row, rigs, colour, bg, font):
    """RIGS_W characters wide: the count, then a bar per rig."""
    face = tkfont.Font(root=row, font=font)
    box = tk.Frame(row, bg=bg, width=face.measure("0") * RIGS_W,
                   height=max(medal.SIZE, face.metrics("linespace") + 2))      # 2: Label's own rim
    box.pack(side="left")
    box.pack_propagate(False)
    tk.Label(box, text=str(rigs) if rigs is not None else "-", bg=bg, fg=colour, font=font,
             bd=0, padx=0).pack(side="left")
    tk.Label(box, image=_drawn(row, medal.pips, rigs, colour), bg=bg,
             bd=0).pack(side="left", padx=(3, 0))


def _drawn(parent, draw, *args):
    """draw(*args), an RGBA picture, as a PhotoImage built once: Tk drops an unreferenced image."""
    key = (draw.__name__, *args)
    if key not in _pictures:
        out = io.BytesIO()
        draw(*args).save(out, format="PNG")
        _pictures[key] = tk.PhotoImage(master=parent, data=out.getvalue())
    return _pictures[key]


def _guide_button(row, record, bg):
    """The guide arrow of the game, small: GOOD while it points to this bookmark. No coordinates:
    greyed."""
    running = overlay.guiding(record)
    has_fix = record.get("latitude") is not None and record.get("longitude") is not None
    button = _icon_button(row, bg, lambda: _toggle_guide(record),
                          lambda: "Stop the arrow" if running else "Guide me there", "Go")
    colour = GOOD if running else ACCENT if has_fix else DIM
    button.config(image=_drawn(row, arrow.icon, 45, colour, 18),
                  state="normal" if has_fix else "disabled")
    return button


def _left_cell(record):
    """Est. left cell, LEFT_W wide: '≈' in the first char, '370-1,050 t' right-aligned; 'depleted 612 t',
    'depl. 1,234 t' from 1,000 t (16 characters otherwise)."""
    if cards.depleted(record):
        tons = yields.depleted_tons(record)
        text = f"depleted {tons:,} t" if tons else "depleted"
        if len(text) > LEFT_W:
            text = f"depl. {tons:,} t"
        return f"{text:>{LEFT_W}}"
    left = deposit.describe(record.get("rigs"), record.get("amount"), record.get("density"))
    if left.startswith("≈ "):
        left = left[2:].removesuffix(" left")
        return f"≈ {left:>{LEFT_W - 2}}"
    return f"{left or '-':>{LEFT_W}}"


def _spent(record, word):
    """`word`, with the tons the depleted cycle gave: 'depleted (612 t)'."""
    tons = yields.depleted_tons(record)
    return f"{word} ({tons:,} t)" if tons else word


def _from_centre(maps, body, record):
    """('123°', '850 m') from the bookmark's map centre to the bookmark.

    ('-', '-') off any map, or on a map whose `center` was never set (Ctrl+Alt+Z).
    """
    found = _map_data(body, record, maps)
    centre = found[1].get("center") if found else None
    if not centre:
        return "-", "-"
    try:
        clat, clon = float(centre[0]), float(centre[1])
        lat, lon = float(record["latitude"]), float(record["longitude"])
        metres = guide.distance(clat, clon, lat, lon, float(found[1]["radius"]))
    except (IndexError, TypeError, ValueError):
        return "-", "-"
    return f"{round(guide.bearing(clat, clon, lat, lon)) % 360}°", guide.metres(metres)


def _mapped_list(parent, body, mapped, unknown):
    """Locations with a saved map, then the maps tied to none. Returns the map row the card shows.

    Untied rows are keyed by map name: their location is "-" for all of them.
    """
    header = tk.Frame(parent, bg=BG)
    header.pack(fill="x", padx=16, pady=(12, 0))
    tk.Frame(header, bg=BG, width=4).pack(side="left", fill="y")
    tk.Label(header, text="   " + _map_columns("Location", "Maps", "Bookmarks"),
             bg=BG, fg=DIM, anchor="w", font=("Consolas", 8)).pack(side="left")
    tk.Frame(parent, bg=RULE, height=1).pack(fill="x", padx=16, pady=(3, 0))

    listing = _scrollable(parent, "list")
    counts = {}
    for record in body["marks"]:
        index = record.get("location_index")
        counts[index] = counts.get(index, 0) + 1

    rows = [{"key": f"loc {index}", "location": f"loc {index}", "names": mapped[index],
             "count": counts.get(index, 0)} for index in sorted(mapped)]
    rows += [{"key": name, "location": "-", "names": [name], "count": 0}
             for name in unknown]
    if not rows:
        tk.Label(listing, text="   nothing driven on this body yet", bg=BG, fg=DIM,
                 anchor="w", font=("Segoe UI", 9)).pack(fill="x", pady=(8, 0))
        return None

    picked = next((row for row in rows if row["key"] == _state["map"]), rows[0])
    for row in rows:
        _mapped_row(listing, row, row["key"] == picked["key"])
    return picked


def _map_columns(location, maps, marks):
    """The one place the map table's column widths live."""
    return f"{location:<{LOCATION_W}} {maps[:MAPS_W]:<{MAPS_W}} {marks:<{MARKS_W}}"


def _mapped_row(parent, row, lit):
    """loc 7   map 2, map 5   2 bookmarks - the row, not the picture."""
    bg = PANEL if lit else BG
    frame = tk.Frame(parent, bg=bg)
    frame.pack(fill="x", padx=(0, 16), pady=1)
    tk.Frame(frame, bg=ACCENT if lit else bg, width=4).pack(side="left", fill="y")
    count = row["count"]
    marks = f"{count} bookmark{'' if count == 1 else 's'}" if count else "no bookmarks"
    tk.Label(frame, text="   " + _map_columns(row["location"], ", ".join(row["names"]),
                                              marks),
             bg=bg, fg=FG_SOFT, anchor="w", font=("Consolas", 9)).pack(side="left")
    widgets.clickable(frame, lambda: _pick_map(row["key"]))


def _empty(parent, register, focus, others=False):
    """The empty middle pane: what to do in bold, then why."""
    if others:
        action = "Pick a body on the left"
        why = (f"The one you had open has no {_short(focus)}. "
               "Set the material back to All and it is back.")
    elif register.system and focus:
        action = f"No ground here carries {_short(focus)}"
        why = ("Set the material back to All to see what this system does have, "
               "or try the next one.")
    elif register.system:
        action = "Honk - then FSS the bodies if none show up"
        why = ("The honk asks Spansh for the bodies others have scanned. When "
               "Spansh does not know the system, the honk alone does not describe "
               "them - resolve them in the FSS, or fly in and let the auto-scan "
               "sweep the near ones.")
    else:
        action = "Waiting for the journal"
        why = ("Jump somewhere, or restart EDMC if it started while you were "
               "already docked.")
    box = tk.Frame(parent, bg=BG)
    box.pack(fill="both", expand=True, padx=16, pady=16)
    tk.Label(box, text=action, bg=BG, fg=FG, anchor="w",
             font=("Segoe UI", 11, "bold")).pack(fill="x", pady=(6, 4))
    label = tk.Label(box, text=why, bg=BG, fg=DIM, justify="left", anchor="w",
                     font=("Segoe UI", 9))
    label.pack(fill="x")
    label.bind("<Configure>", widgets.wrap_to_width, add="+")


# ------------------------------------------------------------------- the card


def _card(parent, sheet, body, picked, maps):
    """The card of `picked`, one row beside the panel: a map row, empty, or a bookmark: the details
    filling the width, with Guide me there, Share bookmark and Edit in a row under them; the
    location map at the right end."""
    if picked is not None and body is not None and _state["view"] == "bookmarks":
        # The map gives way to MAP_MIN before the details stack their columns.
        room, px = _row_room(), _map_px()
        if room - px < DETAILS_WIDE:
            px = max(MAP_MIN, min(px, room - DETAILS_WIDE))
        column = tk.Frame(parent, bg=BG)
        column.pack(side="left", fill="both", expand=True)
        _card_buttons(column, picked)
        _bookmark_card(_card_box(column, expand=True), sheet, body, picked,
                       stacked=room - px < DETAILS_WIDE)
        _location_map(parent, sheet, body, picked, maps, px)
        return
    box = _card_box(parent, expand=True)
    if picked is None or body is None:
        _empty_card(box, body)
        return
    _map_card(box, body, picked)


def _card_box(parent, expand=False):
    """A PANEL box with a RULE border, packed from the left as tall as the card row; `expand`:
    the rest of the width."""
    box = tk.Frame(parent, bg=PANEL, highlightthickness=1,
                   highlightbackground=RULE, highlightcolor=RULE)
    box.pack(side="left", fill="both" if expand else "y", expand=expand, padx=(0, 14))

    return box


def _empty_card(box, body):
    """'Nothing picked' and which case: no body, no map, no bookmark, all folded."""
    if body is None:
        hint = "No bodies in this system yet. The middle pane says what to do."
    elif _state["view"] == "mapped":
        hint = "No map of this body has been saved yet."
    elif body["marks"] and not body["shown"]:
        hint = "The filters on the left hide every bookmark here. Set them to All."
    elif not body["shown"]:
        hint = "No bookmarks on this body yet. Mark one in the SRV and it lands here."
    else:
        hint = "Every location is folded. Open one and its first deposit lands here."
    tk.Label(box, text="Nothing picked", bg=PANEL, fg=FG_SOFT, anchor="w",
             font=("Segoe UI", 11, "bold")).pack(fill="x", padx=13, pady=(13, 4))
    label = tk.Label(box, text=hint, bg=PANEL, fg=DIM, anchor="w", justify="left",
                     font=("Segoe UI", 9))
    label.pack(fill="x", padx=13, pady=(0, 13))
    label.bind("<Configure>", widgets.wrap_to_width, add="+")


def _bookmark_card(box, sheet, body, record, stacked=False):
    """The details of `record` in two columns: deposit, tons and ground rates; coordinates and
    dates. `stacked`: a narrow row, the columns one under the other."""
    dead = cards.depleted(record)
    columns = tk.Frame(box, bg=PANEL)
    columns.pack(fill="both", expand=True)
    side = "top" if stacked else "left"
    box = tk.Frame(columns, bg=PANEL)
    box.pack(side=side, fill="both", expand=not stacked, anchor="n")
    _field(box, "DEPOSIT")
    amount, density = record.get("amount"), record.get("density")
    read = "  ·  ".join(part for part in (f"{amount} amount" if amount else "",
                                          f"{density} density" if density else "") if part)
    tk.Label(box, text=read or "no HUD readings", bg=PANEL, fg=FG, anchor="w",
             font=("Consolas", 9)).pack(fill="x", padx=13)
    # One line, cut to the card: "Medium amount  ·  Medium density  ·  hills" is 42 characters, wider than the card.
    terrain, note = TERRAIN_WORDS.get(record.get("terrain"), ""), record.get("note") or ""
    if terrain or note:
        font = tkfont.Font(family="Consolas", size=9)
        whole = "  ·  ".join(part for part in (terrain, " ".join(note.split())) if part)
        # CARD_WIDTH less padx 14, label padx 2 x 13, box border 2 x 1, label bd + padx 2 x 2:
        # 46 px.
        text = _clamped(whole, font, _grown(CARD_WIDTH) - 46)
        line = tk.Label(box, text=text, bg=PANEL, fg=FG, anchor="w", font=font)
        line.pack(fill="x", padx=13)
        if text != whole:
            widgets.tooltip(line, whole)
    if dead:
        left_label = tk.Label(box, text=_spent(record, "worked out"), bg=PANEL, fg=ALERT,
                              anchor="w",
                              font=("Consolas", 9))
        left_label.pack(fill="x", padx=13, pady=(2, 0))
        _spent_labels.append((_key(record), left_label, "worked out"))
    # Counted from MiningRefined within yields.ATTRIBUTE_M.
    collected = yields.describe(record)
    label = None
    if collected:
        label = tk.Label(box, text=collected, bg=PANEL, fg=GOOD, anchor="w",
                         font=("Consolas", 9))
        label.pack(fill="x", padx=13, pady=(2, 0))
    _card_tons.update(key=_key(record), label=label)
    for line in _ground_lines(sheet, body, record.get("commodity")):
        tk.Label(box, text=line, bg=PANEL, fg=DIM, anchor="w",
                 font=("Consolas", 8)).pack(fill="x", padx=13, pady=(2, 0))

    box = tk.Frame(columns, bg=PANEL)
    box.pack(side=side, fill="both", expand=True, anchor="n")
    _field(box, "COORDINATES")
    tk.Label(box, text=_coords(record) or "none recorded", bg=PANEL, fg=GOOD, anchor="w",
             font=("Consolas", 10)).pack(fill="x", padx=13)

    _field(box, "MARKED")
    # To the minute, and the depleted date without its time: the two full
    # stamps together ran off the right edge of a 310px card.
    marked = str(record.get("marked_at") or "").replace("T", " ")[:16]
    depleted = str(record.get("depleted_at") or "")[:10]
    tk.Label(box, text=(marked or "unknown")
                       + (f"  ·  depleted {depleted}" if depleted
                          else "  ·  depleted" if dead else "  ·  active"),
             bg=PANEL, fg=FG_SOFT, anchor="w",
             font=("Consolas", 8)).pack(fill="x", padx=13)
    # One line each, cut to the card (46 px: see the terrain line): a name is up to 64 characters.
    small = tkfont.Font(family="Consolas", size=8)
    for whole in (f"spotted by {record.get('commander')}" if record.get("team") and record.get("commander") else "",
                  f"depleted by {record.get('depleted_by')}" if dead and record.get("depleted_by") else ""):
        if whole:
            text = _clamped(whole, small, _grown(CARD_WIDTH) - 46)
            line = tk.Label(box, text=text, bg=PANEL, fg=FG_SOFT, anchor="w", font=small)
            line.pack(fill="x", padx=13)
            if text != whole:
                widgets.tooltip(line, whole)
    if record.get("deleted_on_server"):
        tk.Label(box, text="deleted on the team server - remove it:\nSettings > RhinoSpotter > Team >\nRemove those deleted on the server",
                 bg=PANEL, fg=WARN, anchor="w", justify="left", font=("Consolas", 8)).pack(fill="x", padx=13)
    # yields.regrow() takes the mark off at yields.days_to_lift() 0, on start and each jump.
    days = yields.days_since_depleted(record)
    check = yields.last_check(record)
    if check:
        at = yields.days_since_depleted(record, check)
        left = yields.days_to_lift(record)
        tk.Label(box, text=f"still depleted at {at:.0f} d, look again in {left:.0f} d",
                 bg=PANEL, fg=DIM, anchor="w",
                 font=("Consolas", 8)).pack(fill="x", padx=13)
    elif days is not None:
        text = (f"{days:.0f} d: may be Low (unlikely), back at {yields.RETURN_DAYS} d"
                if days >= yields.REGEN_DAYS else
                f"{days:.0f} d since, back after {yields.RETURN_DAYS} d (assumed)")
        tk.Label(box, text=text,
                 bg=PANEL, fg=DIM, anchor="w",
                 font=("Consolas", 8)).pack(fill="x", padx=13)


def _clamped(text, font, width):
    """`text` cut to `width` px in `font`, ending in '...' when cut."""
    if font.measure(text) <= width:
        return text
    while text and font.measure(text + "...") > width:
        text = text[:-1]
    return text.rstrip() + "..."


def _card_buttons(column, record):
    """A row at the foot of the details `column`, under the box: Guide me there / Stop the arrow
    (GOOD rim; no coordinates: greyed), Share bookmark, Edit."""
    running = overlay.guiding(record)
    has_fix = record.get("latitude") is not None and record.get("longitude") is not None
    rim = GOOD if has_fix else widgets.EDGE
    row = tk.Frame(column, bg=BG)
    row.pack(side="bottom", fill="x", padx=(0, 14), pady=(8, 0))
    go = widgets.button(row, "Stop the arrow" if running else "Guide me there",
                        (lambda: _toggle_guide(record)) if has_fix else None)
    # The Terrain chips' height: their pady, the default font, a 16 px icon.
    go.config(look="picked" if running else "main" if has_fix else "plain", rim=rim,
              fg="#ffffff", font=("Segoe UI", 9, "bold"), pady=uiscale.px(3),
              icon=arrow.icon(45, rim if has_fix else DIM, 16))
    go.pack(side="left", padx=(0, BUTTON_GAP))
    sharing = (lambda: _share_bookmark(record)) if share.shareable(record) else None
    widgets.button(row, "Share bookmark", sharing).config(pady=uiscale.px(3))
    row.winfo_children()[-1].pack(side="left", fill="y")
    widgets.button(row, "Edit", lambda: _edit_bookmark(record)).pack(
        side="left", fill="y", padx=(BUTTON_GAP, 0))


def _map_card(box, body, row):
    """The map row the middle pane has picked: what is on it, and the picture."""
    tk.Label(box, text=row["location"] if row["location"] != "-" else "off any location",
             bg=PANEL, fg=FG, anchor="w",
             font=("Segoe UI", 13, "bold")).pack(fill="x", padx=13, pady=(13, 0))
    tk.Label(box, text=f"{body['short']}  ·  {', '.join(row['names'])}",
             bg=PANEL, fg=DIM, anchor="w", justify="left",
             font=("Segoe UI", 8)).pack(fill="x", padx=13, pady=(3, 0))
    tk.Frame(box, bg=RULE, height=1).pack(fill="x", padx=13, pady=(10, 0))

    _field(box, "ON THIS MAP")
    count = row["count"]
    tk.Label(box, text=f"{count} bookmark{'' if count == 1 else 's'}" if count
                       else "no bookmarks", bg=PANEL, fg=FG, anchor="w",
             font=("Consolas", 9)).pack(fill="x", padx=13)
    note = tk.Label(box, text="A location counts as mapped when it was targeted while "
                              "the map was driven, or when one of its bookmarks lies "
                              "on it.",
                    bg=PANEL, fg=DIM, anchor="w", justify="left", font=("Segoe UI", 8))
    note.pack(fill="x", padx=13, pady=(6, 0))
    note.bind("<Configure>", widgets.wrap_to_width, add="+")

    picture = _newest_picture(body["name"], row["names"])
    button = widgets.button(box, "Open the picture",
                            (lambda: _open_card(picture)) if picture else None)
    button.config(font=("Segoe UI", 9))
    button.pack(fill="x", padx=13, pady=(12, 13))


# The last MAPS_KEPT card maps, key: PhotoImage, the newest last: a render is 70-160 ms.
_map_pictures = {}
MAPS_KEPT = 12


def _location_map(parent, sheet, body, record, maps, px):
    """At the right end of the card row, `px` square: the saved map nearest the bookmark
    (coverage.map_at), no title or legend.

    A team bookmark no saved map reaches: the same picture with nothing driven, centred on it.
    Nothing at all for any other bookmark no saved map reaches, or a team one without planet_radius.
    """
    lat, lon = record.get("latitude"), record.get("longitude")
    if lat is None or lon is None:
        return
    try:
        name = coverage.map_at(maps, body["name"], float(lat), float(lon)) if maps else None
    except (TypeError, ValueError):
        return
    if name:
        data = dict(maps)[name]
    elif record.get("team"):
        radius = record.get("planet_radius") or next(
            (mark["planet_radius"] for mark in body["marks"] if mark.get("planet_radius")), None)
        if not radius:
            return
        data = {"origin": [float(lat), float(lon)], "radius": float(radius), "stamps": []}
    else:
        return
    # The name alone is not the map: it is saved again under it while it is driven.
    saved = (data.get("system_address"), len(data.get("stamps") or ()), str(data.get("drop")),
             data.get("border_m"), str(data.get("center") or data.get("origin")))
    key = (body["name"], name, saved, _marks_key(body), coverage.golden_m, px)
    photo = _map_pictures.pop(key, None) or _draw_location_map(parent, sheet, body, name, data, px)
    if photo is None:
        return

    _map_pictures[key] = photo
    while len(_map_pictures) > MAPS_KEPT:
        del _map_pictures[next(iter(_map_pictures))]
    canvas = tk.Canvas(parent, width=px, height=px, bg=BG,
                       borderwidth=0, highlightthickness=0)
    canvas.create_image(0, 0, image=photo, anchor="nw")
    canvas.image = photo
    # The picked bookmark: a diamond on the canvas, not in the picture, so a
    # pick costs no re-render. Metres -> px as coverage.picture over 2 * REACH_M.
    try:
        centre = data.get("center") or data["origin"]
        probe = coverage.Coverage(body["name"], float(centre[0]), float(centre[1]),
                                  float(data["radius"]))
        mx, my = probe.xy(float(lat), float(lon))
    except (KeyError, IndexError, TypeError, ValueError):
        mx = my = None
    if mx is not None:
        per_m = px / (2 * coverage.REACH_M)
        x, y, r = px / 2 + mx * per_m, px / 2 - my * per_m, DIAMOND_PX
        if 0 <= x <= px and 0 <= y <= px:
            canvas.create_polygon(x, y - r, x + r, y, x, y + r, x - r, y,
                                  fill=ACCENT, outline=BG, width=2, tags="picked")
    canvas.pack(side="left", anchor="n")


def _map_px():
    """Side of the card's map, px: the panel's height down to its Bookmark button, so map and
    details end level with it (_dock_row_px); without the panel MAP_PX grown with the window,
    at most MAP_SHARE of its height."""
    return _panes.get("row_px") or min(_grown(MAP_PX), int(_window_size()[1] * MAP_SHARE))


def _row_room():
    """Width the card row has for map and details, px: the middle pane less its padx (16 each
    side), the 14 px gaps after the map and the details box, and the docked panel with its gap."""
    room = _window_size()[0] - RAIL_WIDTH - 2 * 16 - 2 * 14
    if _dock is not None and _state["view"] == "bookmarks":
        room -= _dock.winfo_reqwidth() + 14
    return room


def _dock_row_px():
    """Top of the docked panel to the bottom of its Terrain row, px (its grid geometry, known
    before the window is on screen): map, details and their buttons end level with the last
    field, the Bookmark button stands alone under them. 0 without the panel."""
    from rs_ui import main          # imports this module
    terrain = main.dock_terrain_row()
    if _dock is None or terrain is None or not terrain.winfo_exists():
        return 0
    _dock.update_idletasks()
    bottom, widget = max(terrain.winfo_height(), terrain.winfo_reqheight()), terrain
    while widget is not _dock and widget is not None:
        bottom += widget.winfo_y()
        widget = widget.master
    return bottom if widget is _dock else 0


def _marks_key(body):
    """The bookmark fields the card map draws: its cache key.

    Not database.revision(): the tally writes the rows every yields.FLUSH_S while mining.
    """
    return tuple((mark.get("latitude"), mark.get("longitude"),
                  mark.get("commodity"), cards.depleted(mark),
                  mark.get("rigs")) for mark in body["marks"])


def _draw_location_map(parent, sheet, body, name, data, px=MAP_PX):
    """Map `name` repainted with the body's bookmarks it reaches, as a PhotoImage.

    None on a failure, logged.
    """
    try:
        cover = coverage.Coverage.from_dict(body["name"], data, name)
        if cover is None:
            return None
        marks, golden = _map_marks(cover, body["marks"], sheet)
        image = coverage.picture(cover.mask, marks, (), (), cover.border_m, golden,
                                 body.get("ground"), body["name"])
        out = io.BytesIO()
        image.resize((px, px), Image.LANCZOS).save(out, format="PNG")
        return tk.PhotoImage(master=parent, data=out.getvalue())
    except Exception:       # PIL and coverage: any raise must not cost the card
        logger.exception(f"scan: could not draw {name} on {body['name']}")
        return None


def _field(parent, name):
    tk.Label(parent, text=name, bg=PANEL, fg=DIM, anchor="w",
             font=("Segoe UI", 8)).pack(fill="x", padx=13, pady=(10, 2))


def _ground_lines(sheet, body, material):
    """Two lines: % of the ground's locations with `material`, and its median Cr/t; [] without a sheet."""
    if not material or not sheet.loaded or not body.get("ground"):
        return []
    rate = sheet.rate(body["ground"], material)
    if rate is None:
        return [f"{_short(material)} never read on this ground"]
    median = None
    for row in sheet.materials(body["ground"]):
        if row["material"].lower() == material.lower():
            median = row.get("median")
            break
    return [f"{_short(material)} in {_pct(rate)}% of the planet's locations",
            f"median {median:,} Cr per tonne" if median else "no price known"]


def _rates(parent, sheet, body, focus, materials=()):
    """The ground's best TOP_MATERIALS by % of locations, with prices; GOOD: bookmarked on this body.

    `materials` (the picker's) filter before the limit. `focus` leads whatever its rate.
    """
    row = tk.Frame(parent, bg=BG)
    row.pack(fill="x", pady=(8, 0))
    if not sheet.loaded:
        tk.Label(row, text="no mining_sheet.json - body types only", bg=BG, fg=WARN,
                 anchor="w", font=("Segoe UI", 10)).pack(side="left")
        return
    measured = sheet.best(body["ground"], minimum=MIN_PCT)
    rows = measured
    if materials:
        offered = {name.lower() for name in materials}
        rows = [row for row in rows if row["material"].lower() in offered]
    rows = rows[:TOP_MATERIALS]
    if focus and not any(entry["material"].lower() == focus.lower() for entry in rows):
        rate = sheet.rate(body["ground"], focus)
        if rate is not None:
            rows = [{"material": focus, "pct": rate}] + rows[:TOP_MATERIALS - 1]
    if not rows:
        # No rows: never measured, or every row under the low value line (Settings).
        tk.Label(row, text="every material here is under the low value line - "
                           "Settings offers them" if measured
                      else "nothing measured on this ground yet",
                 bg=BG, fg=WARN, anchor="w", font=("Segoe UI", 10)).pack(side="left")
        return
    confirmed = {(record.get("commodity") or "").lower() for record in body["marks"]}
    for index, entry in enumerate(rows):
        if index:
            tk.Label(row, text="   ·   ", bg=BG, fg=DIM,
                     font=("Consolas", 10)).pack(side="left")
        tk.Label(row, text=f"{_short(entry['material'])} {_pct(entry['pct'])}% "
                           f"{_price(entry.get('median'))}",
                 bg=BG, fg=GOOD if entry["material"].lower() in confirmed else FG_SOFT,
                 anchor="w", font=("Consolas", 9, "bold")).pack(side="left")


# ---------------------------------------------------------------- the actions


def _pick_body(name):
    _state["body"] = name
    _state["unfold"] = name if _scan and _scan[2] else None
    if _scan:
        seenbox.follow(_shown_register(_scan[0]).system, name)
    _state["selected"] = None
    _state["map"] = None
    _state["view"] = "bookmarks"
    _state["status"] = ""
    _to_top()
    _window.focus_set()     # from the search or import box, which stay: Up and Down work again
    _draw()


def _to_top():
    """The next list starts at its top: _remember_scroll no longer finds the one on screen."""
    _canvases.pop("list", None)
    _scroll["list"] = 0.0


def _pick_view(view):
    _state["view"] = view
    _state["status"] = ""
    _to_top()
    _window.focus_set()     # from the search or import box, which stay: Up and Down work again
    _draw()


def _pick_record(record):
    """The card on this bookmark: two rows relit and the card pane rebuilt, not
    the window (a _draw rebuilds every widget and flickers). _draw when the row
    or the card pane is not there."""
    key, card = _key(record), _panes.get("card")
    if key not in _rows or card is None or not card.winfo_exists():
        _state["selected"] = key
        _state["status"] = ""
        _draw()
        return
    _state["selected"] = key
    _say("")
    with widgets.still(_window, _restore_scroll):
        _show_card(record)


def _show_card(record):
    """The row of `record` lit instead of the last one, the card pane rebuilt; None: empty card."""
    old, key, card = _panes.get("picked"), _card_key(record), _panes["card"]
    for row, lit in ((_rows.get(old), False), (_rows.get(key), True)):
        if row is not None:
            _light(row, lit)

    _card_tons.clear()
    _swap(card, _card, card, _panes["sheet"], _panes["body"], record, _panes["maps"])
    # Fixed height, the row's (_map_px) or the tallest box's: the list under it does not move on
    # a pick, and the buttons stay in sight at any UI scale. Idle tasks first: a box's requested
    # height is summed from its children at idle time.
    card.update_idletasks()
    tallest = max((child.winfo_reqheight() for child in card.winfo_children()), default=0)
    card.config(height=max(_map_px(), tallest))
    card.pack_propagate(False)
    _spent_labels[:] = [entry for entry in _spent_labels if entry[1].winfo_exists()]
    _panes["picked"] = key


def _light(row, lit):
    """A list row's background and left strip as _bookmark_row draws them."""
    bg = widgets.LIT if lit else BG
    row.config(bg=bg)
    for child in row.winfo_children():
        if isinstance(child, tk.Frame) and int(child.cget("width")) == 4:
            child.config(bg=ACCENT if lit else bg)
        elif isinstance(child, tk.Frame):           # _rigs_cell
            for part in (child, *child.winfo_children()):
                part.config(bg=bg)
        elif isinstance(child, tk.Label):
            child.config(bg=bg)
        elif hasattr(child, "icon"):
            _icon_show(child, *child.icon, bg)
        else:                                       # _guide_button
            child.config(bg=bg, activebackground=bg)
            widgets.edge(child, bg)


def _pick_map(key):
    _state["map"] = key
    _state["status"] = ""
    _window.focus_set()
    _draw()


def _unfolded(body, index):
    return (body, index) in _state["opened"]


def _fold(body, index):
    _state["opened"] ^= {(body, index)}
    _refold(body)


def _fold_all(body, groups, fold):
    for index, _group in groups:
        if fold:
            _state["opened"].discard((body, index))
        else:
            _state["opened"].add((body, index))
    _refold(body)


def _refold(body):
    """The list after a fold, in place: rows shown or hidden, the distances as of now. The card is
    rebuilt only when its bookmark was folded away, or is back. _draw when the list is not there,
    or a bookmark was written since it was drawn (tons, team download)."""
    # Nothing picked by hand: the card stays on what it shows, not on the first open row.
    _state["selected"] = _state["selected"] or _panes.get("picked")
    boxes = [section.box for section in _sections.values()]
    shown = _panes.get("body")
    if (not boxes or not boxes[0].winfo_exists() or shown is None or shown["name"] != body
            or _panes["revision"] != database.revision()):
        _draw()
        return

    status = spotmark.read_status()
    for section in _sections.values():
        section.away.config(text=_nearest(section.rows, status))
    with widgets.still(_window, _restore_scroll):
        widgets.hold(_panes["tab"])
        picked = _show_folds(body, _panes["maps"], *_panes["table"])
        if _card_key(picked) != _panes.get("picked"):
            _show_card(picked)



def _toggle_guide(record):
    """Start or stop the arrow, then _draw: another card's Stop turns back into Guide."""
    if overlay.guiding(record):
        overlay.stop()
        _state["status"] = "The arrow is down."
    elif overlay.start(_window, record, on_stop=refresh) is None:
        # No arrow to be had here - it said why in the log.
        logger.info("scan: no overlay, the card is unchanged")
        _state["status"] = f"{FAILED}No arrow: the game is not on this body."
    else:
        _state["status"] = (f"Arrow on {_loc(record.get('location_index'))} - top "
                            "middle of the game window, borderless or windowed.")
    _draw()


def _stop_guide():
    """The arrow down from the heading, whatever the card is showing."""
    overlay.stop()
    _state["status"] = "The arrow is down."
    _draw()


# Edit window: value column minsize px, body name wraplength px.
EDIT_FIELD_PX = uiscale.px(170)
EDIT_WIDTH_PX = uiscale.px(300)


def _pickable(record):
    """Materials the Edit dialog offers: what the picker offers, plus this
    bookmark's own material when the low value filter hides it."""
    offered = [name for name in (_scan[4] if _scan else ()) if name in spotmark.MATERIALS]
    current = record.get("commodity")
    if current and current not in offered:
        offered.insert(0, current)
    return offered or list(spotmark.MATERIALS)


def _edit_bookmark(record):
    """Modal Edit window: the panel's fields in its order; coordinates, heading, marked_at stay.
    Enter saves, except in the note, where it starts a new line; Esc closes."""
    from rs_ui import main          # imports this module
    if _window is None:
        return
    box = tk.Toplevel(_window, bg=BG)
    box.title("Edit bookmark")
    box.transient(_window)
    box.resizable(False, False)
    box.columnconfigure(1, weight=1, minsize=EDIT_FIELD_PX)

    tk.Label(box, text=f"{_loc(record.get('location_index'))} on "
                       f"{record.get('planet_name') or 'no body'}",
             bg=BG, fg=FG, anchor="w", justify="left", wraplength=EDIT_WIDTH_PX,
             font=("Segoe UI", 11, "bold")).grid(
        row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(14, 0))
    tk.Label(box, text=_coords(record) or "no coordinates", bg=BG, fg=DIM, anchor="w",
             font=("Consolas", 8)).grid(row=1, column=0, columnspan=2, sticky="w",
                                        padx=14, pady=(2, 8))

    material = tk.StringVar(value=record.get("commodity") or "")
    rigs = tk.StringVar(value="" if record.get("rigs") is None else str(record["rigs"]))
    amount = tk.StringVar(value=record.get("amount") or "")
    density = tk.StringVar(value=record.get("density") or "")
    terrain = tk.StringVar(value=_terrain_of(record) or "")
    location = tk.StringVar(value="" if record.get("location_index") is None
                            else str(record["location_index"]))

    def field(row, text, widget):
        tk.Label(box, text=text, bg=BG, fg=FG_SOFT, anchor="w",
                 font=("Segoe UI", 9)).grid(row=row, column=0, sticky="w", padx=(14, 8), pady=3)
        picks = isinstance(widget, tk.Frame)
        widgets.restyle(widget)
        widget.grid(row=row, column=1, sticky="w" if picks else "we", padx=(0, 14), pady=3)

    picker = tk.OptionMenu(box, material, *_pickable(record))
    widgets.letter_jump(picker)
    field(2, "Location", widgets.whole_number(tk.Spinbox(box, from_=spotmark.NO_LOCATION,
                                                         to=spotmark.MAX_LOCATION, textvariable=location),
                                              spotmark.MAX_LOCATION))
    field(3, "Material", picker)
    field(4, "Rigs", main.rig_beam(box, rigs))
    field(5, "Amount", main.amount_chips(box, amount))
    field(6, "Density", main.density_chips(box, density))
    field(7, "Terrain", main.terrain_chips(box, terrain))
    note = _note_box(box, record, 3)
    field(8, "Note", note)
    # tk.Spinbox writes from_ into an empty variable: a bookmark with no
    # location would save as loc 0.
    location.set("" if record.get("location_index") is None else str(record["location_index"]))

    buttons = tk.Frame(box, bg=BG)
    buttons.grid(row=9, column=0, columnspan=2, sticky="we", padx=14, pady=(10, 14))

    def save(event=None):
        if event is None or event.widget is not note:
            _save_edit(box, record, material.get(), rigs.get(), amount.get(), density.get(),
                       location.get(), terrain.get(), _noted(note))

    widgets.button(buttons, "Cancel", box.destroy).pack(side="right")
    saving = widgets.button(buttons, "Save", save)
    widgets.main_button(saving)
    saving.pack(side="left", fill="x", expand=True, padx=(0, BUTTON_GAP))
    box.bind("<Return>", save)
    box.bind("<Escape>", lambda event: box.destroy())

    widgets.centre_over(box, _window)
    box.grab_set()
    box.wait_window()


def _save_edit(box, record, material, rigs, amount, density, location, terrain, note):
    """Write what was changed in the Edit dialog `box`, then _draw: a field left alone keeps what
    came to the row meanwhile. An unparsable Rigs or Location keeps the old value."""
    fields = {
        "commodity": material or record.get("commodity"),
        "rigs": _int_or(rigs, record.get("rigs")),
        "amount": amount or None,
        "density": density or None,
        "terrain": terrain or None,
        "note": note,
        "location_index": _int_or(location, record.get("location_index")),
    }
    _write_edit(box, record, fields)


def _write_edit(box, record, fields):
    """`fields` that differ from `record` written to it (cards.edited), the status line told,
    then _draw. `box`: the Edit dialog, closed on success. Amount Depleted on a bookmark regrow()
    lifted logs a look (yields.recheck)."""
    fields = {name: value for name, value in fields.items() if value != record.get(name)}
    if not fields:
        box.destroy()
        return
    looks = len(record.get("rechecks") or [])
    try:
        saved = cards.edited(record, fields)
        spotcard.save(saved, id=record["id"])
    except Exception as err:        # any raise: the dialog says Not saved, the row is unchanged
        logger.exception("scan: could not save the edit")
        messagebox.showwarning("Edit bookmark", f"Not saved: {err}", parent=box)
        return
    box.destroy()
    _state["selected"] = _key(saved)
    what = ", ".join(f"{name.replace('_index', '')} {value or 'cleared'}"
                     for name, value in fields.items())
    if fields.get("amount") == "Depleted":
        what = ("marked depleted" if len(saved.get("rechecks") or []) == looks
                else f"still depleted, look again in {yields.days_to_lift(saved):.0f} d")
    elif "amount" in fields and cards.depleted(record):
        what = "is active again"
    _state["status"] = f"{_loc(saved.get('location_index'))}, {saved['commodity']}: {what}."
    _draw()


def _delete_bookmark(record):
    """Ask, then cards.delete() the bookmark; its arrow is stopped first. A `server_id` (team or
    uploaded own) goes on team.hide(): team.apply() would else write that deposit back as a team one."""
    what = f"{_loc(record.get('location_index'))}, {record.get('commodity') or 'no material'}"
    shared = isinstance(record.get("server_id"), int)
    question = f"Delete {what}, on {record.get('planet_name')}?" + os.linesep * 2 + (
        "It stays on the team server for your teammates." if shared else "This cannot be undone.")
    if not messagebox.askyesno("Delete bookmark", question, default="no", parent=_window):
        return

    if overlay.guiding(record):
        overlay.stop()
    shown = _shown_ids(record) if record.get("team") else set()
    if not cards.delete(record):
        messagebox.showwarning("Delete bookmark", "Not deleted. Restart EDMC and try again; "
                               "the EDMC log says why.", parent=_window)
        _draw()
        return

    _state["status"] = f"{what}: deleted."
    if shared and not _hide(record["server_id"]):
        _state["status"] += " A team download may bring it back."
    if record.get("team") and _shown_ids(record) - shown:
        _state["status"] += " Your own bookmark of this spot shows again."
    if _state["selected"] == _key(record):
        _state["selected"] = None
    _draw()


def _shown_ids(record):
    """Ids cards.for_system() lists in `record`'s system: a cards.passive() own one is left out."""
    return {shown["id"] for shown in cards.for_system(record.get("system"))}


def _hide(server_id):
    """team.hide(server_id); False, logged, when the meta row cannot be written."""
    try:
        team.hide(server_id)
    except (sqlite3.Error, OSError) as err:
        logger.warning(f"scan: could not hide deposit {server_id}: {err}")
        return False

    return True


def _int_or(text, fallback):
    """'4' -> 4, '' -> None, anything else -> `fallback`."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return fallback



def _share_bookmark(record):
    """The bookmark as a RhinoData code on the clipboard.

    Remembered (share.remember), so pasting it into the import box here adds no copy.
    """
    if _window is None:
        return
    code = share.encode(record)
    share.remember(code)
    clipboard.copy(_window, code)

    left_out = ""
    if record.get("terrain") == share.UNSHARED_TERRAIN:
        left_out = f". Tell them it is {TERRAIN_WORDS[share.UNSHARED_TERRAIN]}: not in the code"
    _say(f"Copied a RhinoData code for {_short(record.get('commodity'))} - "
         f"paste it into the import box under the bookmarks of another RhinoData{left_out}")


def _share_map(body, group):
    """Redraw the map picture these bookmarks lie on, save and open it; the saved PNG if the redraw fails."""
    maps = teammaps.maps(body, system_address=_system_address())
    picture = _drawn_now(body, group, maps) or _picture(body, group, maps)
    if picture:
        _open_card(picture)
        return
    _say("No saved map holds this location yet.")


def _drawn_now(body, group, maps):
    """The map under these bookmarks drawn from its points and saved: its path, or None."""
    data = next((data for record in group
                 for data in [_map_data(body, record, maps)] if data), None)
    if data is None:
        return None
    name, stored = data
    try:
        cover = coverage.Coverage.from_dict(body, stored, name)
        if cover is None:
            return None
        # The shown register, not the live one; `is None`: a Register with no bodies is falsy (__len__).
        register = _shown_register(_scan[0]) if _scan else None
        system = register.system if register is not None else None
        sheet = _scan[1] if _scan else None
        records = [r for r in (cards.for_system(system) if system else ())
                   if r.get("planet_name") == body]
        marks, golden = _map_marks(cover, records, sheet)
        title, legend = minimap.picture_text(cover, system)
        ground = register.ground(system, body) if register is not None else None
        image = coverage.picture(cover.mask, marks, title, legend, cover.border_m, golden,
                                 ground, body)
    except Exception:       # PIL and coverage: any raise must not cost Share map
        logger.exception(f"scan: could not draw {name} on {body}")
        return None
    saved = coverstore.save_png(body, name, image)
    logger.info(f"scan: drew {name} on {body} on the press - "
                f"{'saved' if saved else 'not saved'}")
    return saved


def _map_data(body, record, maps):
    """(name, stored map) the bookmark lies on, or None."""
    lat, lon = record.get("latitude"), record.get("longitude")
    if lat is None or lon is None:
        return None
    try:
        name = coverage.map_at(maps, body, float(lat), float(lon))
    except (TypeError, ValueError):
        return None
    return (name, dict(maps)[name]) if name else None


def _map_marks(cover, records, sheet):
    """(marks, golden groups) of the `records` that `cover` reaches, as coverage.picture takes them.

    marks: (x m east, y m north, code, depleted, Cr/t, rigs). Only those it reaches:
    golden_groups' 4-rig fallback depends on every spot it is given.
    """
    codes = sheet.codes() if sheet is not None else {}
    values = sheet.values() if sheet is not None else {}
    marks = []
    for record in records:
        lat, lon = record.get("latitude"), record.get("longitude")
        if (not isinstance(lat, (int, float)) or not isinstance(lon, (int, float))
                or not cover.reaches(lat, lon)):
            continue
        material = (record.get("commodity") or "").lower()
        marks.append((*cover.xy(lat, lon), codes.get(material),
                      cards.depleted(record), values.get(material, 0),
                      record.get("rigs")))
    spots = [(x, y, rigs, value or 0) for x, y, _, spent, value, rigs in marks if not spent]
    golden = coverage.golden_best(coverage.golden_groups(spots), spots)
    return marks, golden


def refresh_rail():
    """Only the rail, for a Spansh answer; _draw when the picked body is not the one shown."""
    if _window is None or not _window.winfo_exists() or _scan is None:
        return
    rail, shown = _panes.get("rail"), _panes.get("body")
    live, sheet, focus = _scan[:3]
    register = _shown_register(live)
    listed = _bodies(register, sheet, focus)
    body = _current(listed, focus)
    if (rail is None or not rail.winfo_exists() or shown is None or body is None
            or body["name"] != shown["name"]):
        _draw()
        return
    with widgets.still(_window, _restore_scroll):
        _draw_rail(register, listed, body)


def refresh_mined():
    """Mined, card tons and spent labels set in place from one cards.for_system read.

    _draw when a label is missing, e.g. a card whose first ton just came.
    """
    if _window is None or not _window.winfo_exists() or not _scan:
        return
    system = _shown_register(_scan[0]).system
    found = {_key(r): r for r in (cards.for_system(system) if system else ())}
    if any(key not in found for key in _mined):
        _draw()
        return
    for key, label in _mined.items():
        mined = yields.short(found[key])
        label.config(text=f"{mined or '-':>{MINED_W}} ", fg=GOOD if mined else DIM)
    if _card_tons:
        key, label = _card_tons["key"], _card_tons["label"]
        collected = yields.describe(found[key]) if key in found else ""
        if label is None and collected:
            _draw()
        elif label is not None:
            label.config(text=collected)
    for key, label, word in _spent_labels:
        if key in found and label.winfo_exists():
            label.config(text=_left_cell(found[key]) if word == "depleted"
                         else _spent(found[key], word))


def refresh():
    """_draw if the window exists, without raising it; clears a stale 'Arrow on' status line.

    Called by main after a save, and by the overlay when it takes itself down.
    """
    if _window is None or not _window.winfo_exists():
        return
    if not overlay.guiding() and _state["status"].startswith("Arrow on "):
        _state["status"] = ""
    _draw()


# ---------------------------------------------------------------- the reading


def _system_address():
    """The SystemAddress of the register's system, or None - what keeps a body's
    maps apart from those of a body with the same name elsewhere."""
    if not _scan:
        return None
    return _shown_register(_scan[0]).system_address


def _by_location(records, body, more=()):
    """[(location, [bookmark, ...]), ...]: marked good, unmarked, unnumbered, marked bad;
    each by location. `more`: location numbers listed with no bookmark (seen only)."""
    groups = {}
    for record in records:
        groups.setdefault(record.get("location_index"), []).append(record)
    for index in more:
        groups.setdefault(index, [])
    return sorted(((index, _clustered(group)) for index, group in groups.items()),
                  key=lambda item: (-_spot_mark(body, item[0]), item[0] is None, item[0] or 0))


def _seen_rows(system, body, focus):
    """{location: (materials, note)} of `body` to list under its locations: seen.shown() against
    every bookmark of the body at that location, `focus` only; locations with none left out."""
    if body is None:
        return {}
    rows = {}
    for index, entry in seen.for_system(system).get(body["name"], {}).items():
        marked = [r for r in body["marks"] if r.get("location_index") == index]
        names = seen.shown(entry, marked, focus)
        if names:
            rows[index] = (names, entry["note"])
    return rows


def _add_location(body, index=None):
    """RhinoData's + Location (`index` None) and a loc line's + Seen (body and location locked):
    rs_ui/seenbox over the window; a save lands on the status line and redraws."""
    register = _shown_register(_scan[0])

    def saved(text):
        _state["status"] = text
        if index is not None:
            _state["opened"].add((body, index))
        _draw()

    status = spotmark.read_status()
    seenbox.show(_window, register.system, register.bodies(), body=body,
                 location=index if index is not None else spotmark.location_index(status),
                 sheet=_scan[1], here=spotmark.body_here(status), locked=index is not None,
                 on_saved=saved)


def _spot_mark(body, index):
    """cards.GOOD_SPOT, BAD_SPOT or UNMARKED of location `index` of `body` in the shown system."""
    if index is None or not _scan:
        return cards.UNMARKED
    return _spots.get(cards.spot_key(_shown_register(_scan[0]).system, body, index),
                      cards.UNMARKED)


def _spot_button(row, body, index, mark, lit):
    """Thumb up (GOOD_SPOT) / down (BAD_SPOT): GOLD / ALERT when lit, FG unlit; the lit one unmarks.

    Unnumbered (index None): disabled, no key to keep the mark under.
    """
    colour, word, effect = {cards.GOOD_SPOT: (GOLD, "good", "listed first"),
                            cards.BAD_SPOT: (ALERT, "bad", "listed last")}[mark]
    button = widgets.button(row, "", (lambda: _set_spot_mark(body, index, mark))
                            if index is not None else None, active=colour)
    button.config(icon=thumb.clear(colour if lit else FG, mark == cards.BAD_SPOT),
                  padx=uiscale.px(7), look="picked" if lit else "plain",
                  rim=colour if lit else widgets.EDGE)
    widgets.tooltip(button, "Set a loc number in Edit to mark it" if index is None
                    else f"Unmark {word}" if lit else f"Mark {word}: {effect}")
    return button


def _best_rigs(records):
    """Most rigs among `records` not depleted, if medal.MIN_RIGS or more; else None."""
    best = max((r.get("rigs") for r in records
                if isinstance(r.get("rigs"), int) and not cards.depleted(r)), default=None)
    return best if medal.colour(best) else None


def _medal(parent, rigs, background):
    """medal.image() as a PhotoImage, once per (rigs, background): Tk drops an unreferenced image."""
    key = (rigs, background)
    if key not in _medals:
        out = io.BytesIO()
        medal.image(rigs, background).save(out, format="PNG")
        _medals[key] = tk.PhotoImage(master=parent, data=out.getvalue())
    return _medals[key]


def _icon(parent, name, colour, background):
    """icons.image() as a PhotoImage, 16 px at UI scale 100 %, built once per (name, colour, background, px).
    None when icons/<name>.png is missing or unreadable: logged, the row keeps a text button."""
    px = uiscale.px(ICON_PX)
    key = (name, colour, background, px)
    if key not in _icons:
        try:
            out = io.BytesIO()
            icons.image(name, colour, px, background).save(out, format="PNG")
            _icons[key] = tk.PhotoImage(master=parent, data=out.getvalue())
        except Exception:       # PIL / file: any raise must not cost the bookmark list
            logger.exception(f"scan: could not load icon {name}")
            _icons[key] = None
    return _icons[key]


def _icon_button(row, bg, command, tip, fallback):
    """Borderless button for an icon, drawn by _icon_show(); a tk.Button, so widgets.clickable skips it.
    `tip()` gives the tooltip text at hover; `fallback` text when the icon does not load."""
    button = tk.Button(row, command=command, bg=bg, activebackground=bg, relief="flat",
                       borderwidth=0, cursor="hand2")
    button.bind("<Return>", lambda _: (button.invoke(), "break")[1])
    widgets.edge(button, bg)
    button.fallback = fallback
    widgets.tooltip(button, tip)
    return button


def _icon_show(button, name, colour, bg):
    """`button` as icon `name` in `colour` on `bg`; _light() redraws it from `button.icon` on a relit row."""
    button.icon = (name, colour)
    image = _icon(button, name, colour, bg)
    look = {"image": image} if image else {"image": "", "text": button.fallback, "fg": FG, "font": ("Segoe UI", 8)}
    button.config(bg=bg, activebackground=bg, **look)
    widgets.edge(button, bg)


def _terrain_of(record):
    """`terrain` of `record`, None when unset or not in cards.TERRAINS."""
    terrain = record.get("terrain")
    return terrain if terrain in cards.TERRAINS else None


def terrain_colour(terrain):
    """Icon colour: DIM not set, ALERT too rough to land, else ACCENT."""
    return DIM if terrain is None else palette.ALERT if terrain == "rough" else ACCENT


def _terrain_after(record):
    """The cards.TERRAINS value a click sets."""
    return cards.TERRAINS[(cards.TERRAINS.index(_terrain_of(record)) + 1) % len(cards.TERRAINS)]


def _terrain_button(row, record, bg):
    """Terrain icon in terrain_colour(), '?' when not set; a click steps cards.TERRAINS."""
    button = _icon_button(row, bg, lambda: _step_terrain(button, record), lambda: _terrain_tip(record), "T")
    _terrain_show(button, record, bg)
    return button


def _terrain_show(button, record, bg):
    terrain = _terrain_of(record)
    _icon_show(button, f"terrain-{terrain or 'none'}", terrain_colour(terrain), bg)


def _terrain_tip(record):
    now = TERRAIN_WORDS.get(_terrain_of(record), "terrain not set")
    return f"{now.capitalize()} - click: {TERRAIN_WORDS.get(_terrain_after(record), 'not set')}"


def _step_terrain(button, record):
    following = _terrain_after(record)
    _save_fields(record, {"terrain": following}, f"terrain {TERRAIN_WORDS.get(following, 'not set')}",
                 button, _terrain_show)


def _edit_button(row, record, bg):
    """Pencil icon in FG_SOFT; a click opens _edit_bookmark()."""
    button = _icon_button(row, bg, lambda: _edit_bookmark(record),
                          lambda: "Edit this bookmark", "E")
    _icon_show(button, "pencil", FG_SOFT, bg)
    return button


def _delete_button(row, record, bg):
    """Trash icon in FG_SOFT; a click runs _delete_bookmark()."""
    button = _icon_button(row, bg, lambda: _delete_bookmark(record),
                          lambda: "Delete this bookmark", "X")
    _icon_show(button, "trash", FG_SOFT, bg)
    return button


def _note_button(row, record, bg):
    """Note icon: GOLD with a note, MUTED without; a click opens _edit_note()."""
    button = _icon_button(row, bg, lambda: _edit_note(record, button), lambda: _note_tip(record), "N")
    _note_show(button, record, bg)
    return button


def _note_show(button, record, bg):
    _icon_show(button, "note", GOLD if record.get("note") else DIM, bg)


def _note_tip(record):
    note = record.get("note")
    if not note:
        return "Add a note"
    if len(note) > NOTE_TIP:
        return f"{note[:NOTE_TIP]}..."
    return note


def _save_fields(record, fields, done, button, show):
    """cards.edited(record, fields) written into `record`; show(button, record, bg) redraws the icon,
    _pick_record the row light and the card. _draw when `button` is gone (a _draw since the click)."""
    try:
        saved = cards.edited(record, fields)
        spotcard.save(saved, id=record["id"])
    except Exception as err:        # any raise: the status line says Not saved, the row is unchanged
        logger.exception("scan: could not save the bookmark")
        _say(f"{FAILED}Not saved: {err}")
        return
    record.update(saved)        # with what changed on the row since `record` was read
    _panes["revision"] += 1     # this write is in `record` already: no _draw for it on a fold
    status = f"{_loc(record.get('location_index'))}, {done}."
    if not button.winfo_exists():
        _state["selected"] = _key(record)
        _state["status"] = status
        _draw()
        return
    show(button, record, button.cget("bg"))
    _pick_record(record)
    _say(status)


def _note_box(parent, record, lines):
    """The text box for the note of `record`, `lines` high. Tab leaves it."""
    text = tk.Text(parent, width=44, height=lines, wrap="word", bg=PANEL, fg=FG,
                   insertbackground=FG, relief="flat", highlightthickness=1,
                   highlightbackground=widgets.EDGE, highlightcolor=ACCENT, font=("Segoe UI", 9),
                   padx=6, pady=4)
    text.insert("1.0", record.get("note") or "")
    text.bind("<Tab>", lambda _: (text.tk_focusNext().focus_set(), "break")[1])

    return text


def _noted(text):
    """What a _note_box() holds, at most cards.NOTE_MAX characters; None when empty."""
    return text.get("1.0", "end").strip()[:cards.NOTE_MAX] or None


def _edit_note(record, button):
    """Modal note window: a multi-line text, Save / Cancel, Esc closes. Empty text removes the note.
    `button`: the row's note icon, redrawn after a save."""
    if _window is None:
        return
    box = tk.Toplevel(_window, bg=BG)
    box.title("Note")
    box.transient(_window)
    box.resizable(False, False)
    tk.Label(box, text=f"{_loc(record.get('location_index'))} on {record.get('planet_name') or 'no body'}"
                       f"  ·  {record.get('commodity') or ''}",
             bg=BG, fg=FG, anchor="w", font=("Segoe UI", 11, "bold")).pack(fill="x", padx=14, pady=(14, 6))
    text = _note_box(box, record, 6)
    text.pack(fill="both", padx=14)
    tk.Label(box, text=f"Up to {cards.NOTE_MAX} characters. Empty and Save removes the note.",
             bg=BG, fg=DIM, anchor="w", font=("Segoe UI", 8)).pack(fill="x", padx=14, pady=(4, 0))

    def save():
        note = _noted(text)
        box.destroy()
        _save_fields(record, {"note": note}, "note saved" if note else "note removed", button, _note_show)

    buttons = tk.Frame(box, bg=BG)
    buttons.pack(fill="x", padx=14, pady=(10, 14))
    widgets.button(buttons, "Cancel", box.destroy).pack(side="right")
    saving = widgets.button(buttons, "Save", save)
    widgets.main_button(saving, 4)
    saving.pack(side="right", padx=(0, BUTTON_GAP))
    box.bind("<Escape>", lambda event: box.destroy())
    widgets.centre_over(box, _window)
    text.focus_set()
    box.grab_set()
    box.wait_window()


def _set_spot_mark(body, index, mark):
    """👍 / 👎 pressed; pressed on the mark the location has, unmark. A failed write on the status line."""
    if _spot_mark(body, index) == mark:
        mark = cards.UNMARKED
    key = cards.spot_key(_shown_register(_scan[0]).system, body, index)
    if cards.set_spot_mark(key, mark):
        _state["status"] = f"{_loc(index)} " + {cards.GOOD_SPOT: "marked good.",
                                                cards.BAD_SPOT: "marked bad.",
                                                cards.UNMARKED: "unmarked."}[mark]
    else:
        _state["status"] = f"{FAILED}The mark could not be written - see the EDMC log."
    _draw()


def _clustered(group):
    """One location's bookmarks in coverage.clusters() order, depleted last.

    No coordinates or planet_radius: after the placed ones, most rigs first.
    """
    def rigs(record):
        return int(record.get("rigs") or 0)

    live = [r for r in group if not cards.depleted(r)]
    gone = [r for r in group if cards.depleted(r)]
    radius = next((r["planet_radius"] for r in group if r.get("planet_radius")), None)
    placed = [r for r in live if radius and r.get("latitude") is not None
              and r.get("longitude") is not None]
    loose = sorted((r for r in live if r not in placed), key=lambda r: -rigs(r))
    if not placed:
        return loose + gone
    xy = measure.to_metres([(r["latitude"], r["longitude"]) for r in placed], radius)
    points = [(x, y, rigs(r)) for (x, y), r in zip(xy, placed)]
    ordered = [placed[i] for members in coverage.clusters(points) for i in members]
    return ordered + loose + gone


def _picture(body, group, maps):
    """The saved PNG of the map the first placed bookmark of `group` lies on, or None."""
    for record in group:
        found = _map_data(body, record, maps)
        picture = _newest_picture(body, [found[0]]) if found else None
        if picture:
            return picture
    return None


def _newest_picture(body, names):
    """The newest saved PNG of these maps, or None."""
    paths = [os.path.join(coverstore.folder(body), f"{name}.png") for name in names]
    paths = [path for path in paths if os.path.isfile(path)]
    return max(paths, key=os.path.getmtime) if paths else None


def _nearest(group, status):
    """Distance to the location's nearest bookmark, or '-'."""
    best = None
    for record in group:
        metres = guide.fix(status, record).get("distance_m")
        if metres is not None and (best is None or metres < best):
            best = metres
    return guide.metres(best) if best is not None else "-"



def _coords(record):
    lat, lon = record.get("latitude"), record.get("longitude")
    if lat is None or lon is None:
        return ""
    return f"{float(lat):.6f} / {float(lon):.6f}"


def _about(body):
    """Rocky World [silicate] · 1,284 Ls · 22 locations · major silicate vapour
    geysers."""
    distance = body.get("distance")
    locations = body.get("locations")
    parts = [grounds.label(body["ground"]),
             f"{distance:,.0f} Ls" if distance is not None else "",
             f"{locations} locations" if locations is not None else "unprobed",
             _volcanism(body)]
    return "  ·  ".join(part for part in parts if part)


def _price(credits):
    """208k, 1.2M, or 'no price' - the median a market pays per tonne."""
    if not credits:
        return "(no price)"
    if credits >= 1_000_000:
        return f"({credits / 1_000_000:.1f}M)"
    return f"({round(credits / 1000):,}k)"


def _volcanism(body):
    """What kind of volcanism and how much of it - "major metallic magma"."""
    words = " ".join((body.get("volcanism") or "").lower().split())
    # Journal suffix " volcanism" dropped: "major rocky magma volcanism".
    if words.endswith(" volcanism"):
        words = words[:-len(" volcanism")]
    return words


def _open_card(path):
    """Open the PNG in the system viewer: os.startfile, webbrowser where that is missing."""
    try:
        os.startfile(path)                       # Windows, which is where EDMC runs
    except AttributeError:
        webbrowser.open(pathlib.Path(path).as_uri())
    except OSError as err:
        logger.warning(f"could not open {path}: {err}")


# ------------------------------------------------------------------ the parts


def _remember_scroll(names=None):
    """How far each list (or the `names` ones) had been scrolled, before another takes its place."""
    for name, canvas in list(_canvases.items()):
        if names is not None and name not in names:
            continue
        try:
            if canvas.winfo_exists():
                _scroll[name] = canvas.yview()[0]
        except tk.TclError:                      # destroyed between the two calls
            pass
        del _canvases[name]


def _scrollable(parent, name, bg=BG, padx=(16, 0)):
    """A scrolling frame (canvas + inner frame), returned; `name` keys its scroll position across draws."""
    box = tk.Frame(parent, bg=bg)
    box.pack(side="top", fill="both", expand=True, padx=padx, pady=(4, 0))
    canvas = tk.Canvas(box, bg=bg, highlightthickness=0)
    bar = widgets.scrollbar(box, canvas.yview)
    inner = tk.Frame(canvas, bg=bg)

    inner.bind("<Configure>",
               lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
    # As wide as the list it replaces: at its own width until <Configure>, the rows jump.
    window = canvas.create_window((0, 0), window=inner, anchor="nw", width=_widths.get(name, 0))

    def widen(event):
        _widths[name] = event.width
        canvas.itemconfig(window, width=event.width)
    canvas.bind("<Configure>", widen)
    canvas.configure(yscrollcommand=bar.set)

    canvas.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")

    _canvases[name] = canvas
    widgets.wheel(canvas)
    _unscrolled.append(name)
    return inner


def _restore_scroll():
    """The lists built since the last call where _scroll has them. After the layout, before the
    painting (widgets.still): the <Configure> that sets the scrollregion comes after both."""
    while _unscrolled:
        name = _unscrolled.pop()
        canvas = _canvases.get(name)
        if canvas is not None and canvas.winfo_exists():
            canvas.configure(scrollregion=canvas.bbox("all"))
            canvas.yview_moveto(_scroll.get(name, 0.0))
