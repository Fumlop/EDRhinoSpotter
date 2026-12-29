"""The Add location window: body, location, materials seen there, note; Save writes rs_core.seen.

Opened by RhinoData's "+ Location" and a loc line's "+ Seen" (rs_ui/scan.py; body and location
locked). One window at a time.
"""

import sqlite3
import tkinter as tk

from rs_core import grounds, palette, seen, spotmark
from rs_core.logging import logger
from rs_ui import minimap, uiscale, widgets

BG, PANEL, FG, FG_SOFT, DIM, ACCENT = (palette.BG, palette.PANEL, palette.FG, palette.FG_SOFT,
                                       palette.MUTED, palette.ACCENT)
ADD_TEXT = "+ Location"     # RhinoData's button that opens it
COLUMNS = 3                 # chips per row
HINT = "Enter saves, Esc closes."
NO_BODY = "Fly to a body or target one, then press + Location."

_box = None                 # the open window, or None


def is_open():
    return _box is not None and bool(_box.winfo_exists())


def follow(system, body):
    """RhinoData's body click: the open window, unless locked (+ Seen), moves to `body` of the
    same system. Returns True when it did."""
    if not is_open() or _box.follow is None or _box.system != system:
        return False

    return _box.follow(body)


def show(parent, system, bodies, body=None, location=None, sheet=None, here=None, locked=False,
         on_saved=None):
    """The window over `parent`. `bodies`: bodies.Register.bodies() of `system`; `body`, `location`:
    what it starts on; `here`: the Status.json body, tagged "you are here". `locked`: body and
    location fixed ("+ Seen"). `on_saved(text)` after a write. Returns the Toplevel."""
    global _box
    if is_open():
        _box.destroy()
    box = _box = tk.Toplevel(parent, bg=BG)
    box.title("Add location")
    box.resizable(False, False)
    # No transient: Windows raises an owner with its owned window, so a click in the box moved
    # over the game brought RhinoData up over Elite. Topmost alone keeps it above the game.
    prefix = (system or "") + " "
    by_name = {entry["name"]: entry for entry in bodies}
    if body and body not in by_name:
        by_name[body] = {"name": body, "ground": None, "distance": None, "locations": None}
    state = {"body": body, "loaded": set(), "note": ""}
    loc = tk.StringVar(master=box, value=str(location) if location else "")
    note = tk.StringVar(master=box)
    picked = set()
    pad = uiscale.px(14)

    def short(name):
        return name[len(prefix):] if name.startswith(prefix) else name

    # Body header: system, body name, ground line; Change lists the system's bodies.
    head = tk.Frame(box, bg=PANEL, highlightthickness=1, highlightbackground=palette.RULE)
    head.pack(fill="x", padx=pad, pady=(pad, uiscale.px(10)))
    tk.Label(head, text=system or "no system", bg=PANEL, fg=DIM, anchor="w",
             font=("Segoe UI", 9)).pack(fill="x", padx=10, pady=(8, 0))
    title = tk.Frame(head, bg=PANEL)
    title.pack(fill="x", padx=10)
    name_label = tk.Label(title, bg=PANEL, fg=ACCENT, anchor="w", font=("Segoe UI", 16, "bold"))
    name_label.pack(side="left")
    here_label = tk.Label(title, text="you are here", bg=PANEL, fg=palette.GOOD,
                          font=("Segoe UI", 8))
    change = None
    if not locked and by_name:
        # A plain Menubutton's ["menu"] is the menu's path, not the Menu: style_field cannot take it.
        change = tk.Menubutton(title, text="Change", indicatoron=True, padx=6, pady=2, bg=PANEL, fg=FG,
                               activebackground=PANEL, activeforeground=ACCENT, font=("Segoe UI", 9),
                               cursor="hand2", **widgets.BORDER)
        menu = tk.Menu(change, tearoff=False, bg=PANEL, fg=FG, activebackground=BG,
                       activeforeground=ACCENT, borderwidth=1, activeborderwidth=0)
        change["menu"] = menu
        for entry in by_name.values():
            menu.add_command(label=_menu_line(short(entry["name"]), entry),
                             command=lambda name=entry["name"]: pick_body(name))
        change.pack(side="right")
    kind_label = tk.Label(head, bg=PANEL, fg=DIM, anchor="w", font=("Segoe UI", 9))
    kind_label.pack(fill="x", padx=10, pady=(0, 8))

    form = tk.Frame(box, bg=BG)
    form.pack(fill="x", padx=pad)
    tk.Label(form, text="Location", bg=BG, fg=FG_SOFT, anchor="w",
             font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w", padx=(0, 8))
    spin = widgets.whole_number(tk.Spinbox(form, from_=1, to=spotmark.MAX_LOCATION, textvariable=loc,
                                           width=4), spotmark.MAX_LOCATION)
    loc.set(str(location) if location else "")       # Spinbox writes from_ into an empty variable
    widgets.style_field(spin)
    spin.grid(row=0, column=1, sticky="w")
    if locked:
        spin.config(state="disabled")
    tk.Label(form, text="Materials", bg=BG, fg=FG_SOFT, anchor="nw",
             font=("Segoe UI", 9)).grid(row=1, column=0, sticky="nw", padx=(0, 8), pady=(10, 0))
    right = tk.Frame(form, bg=BG)
    right.grid(row=1, column=1, sticky="w", pady=(10, 0))
    ground_line = tk.Label(right, bg=BG, fg=DIM, anchor="w", font=("Segoe UI", 8))
    ground_line.pack(fill="x")
    grid = tk.Frame(right, bg=BG)
    grid.pack(fill="x", pady=(4, 2))
    tk.Label(form, text="Note", bg=BG, fg=FG_SOFT, anchor="w",
             font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w", padx=(0, 8), pady=(10, 0))
    entry = tk.Entry(form, textvariable=note, width=34)
    widgets.style_field(entry)
    entry.grid(row=2, column=1, sticky="we", pady=(10, 0))

    buttons = tk.Frame(box, bg=BG)
    buttons.pack(fill="x", padx=pad, pady=(uiscale.px(12), 0))
    buttons.columnconfigure(0, weight=1)
    save_button = widgets.button(buttons, "Save location", lambda: save())
    widgets.main_button(save_button)
    save_button.grid(row=0, column=0, sticky="we")
    cancel = widgets.button(buttons, "Cancel", lambda: close())
    cancel.config(pady=uiscale.px(6))
    cancel.grid(row=0, column=1, padx=(uiscale.px(10), 0))
    status = tk.Label(box, bg=BG, fg=DIM, anchor="w", font=("Segoe UI", 9))
    status.pack(fill="x", padx=pad, pady=(6, pad))
    box.chips = {}            # material -> its Button; read by the E2E

    def stored():
        """The `seen` entry of the shown body and location, or None."""
        number = _number(loc.get())
        if not state["body"] or number is None:
            return None
        return seen.for_system(system).get(state["body"], {}).get(number)

    def load():
        """Ticks and note from what is stored at the shown body and location. Nothing stored there:
        ticks and note made by hand stay, those loaded from another location go."""
        entry_now = stored()
        if entry_now or (picked == state["loaded"] and note.get() == state["note"]):
            picked.clear()
            picked.update(entry_now["materials"] if entry_now else ())
            note.set((entry_now or {}).get("note") or "")
            # Only on a load: kept hand ticks counted as loaded were cleared by the next digit.
            state["loaded"], state["note"] = set(picked), note.get()
        draw_chips()

    def pick_body(name):
        state["body"] = name
        draw_head()
        load()

    def follow_body(name):
        if name not in by_name or name == state["body"]:
            return False

        pick_body(name)
        return True

    box.system, box.follow = system, None if locked else follow_body

    def draw_head():
        name = state["body"]
        known = by_name.get(name) or {}
        name_label.config(text=short(name) if name else "no body")
        if name and name == here:
            here_label.pack(side="left", padx=(8, 0))
        else:
            here_label.pack_forget()
        kind_label.config(text=_about(known) if name else NO_BODY,
                          fg=DIM if name else palette.WARN)

    def draw_chips():
        for child in grid.winfo_children():
            child.destroy()
        box.chips.clear()
        ground = (by_name.get(state["body"]) or {}).get("ground")
        rated = _rated(sheet, ground)
        # A-Z (spotmark.MATERIALS order); a ticked one off the ground stays, so Save keeps it.
        shown = [name for name in spotmark.MATERIALS
                 if not rated or name in rated or name in picked]
        ground_line.config(text=f"Found on {grounds.label(ground)}, A-Z" if rated
                           else "All materials, A-Z")
        values = sheet.values() if sheet is not None else {}
        for at, name in enumerate(shown):
            price = values.get(name.lower())
            chip = widgets.Button(grid, text=f"{name}  {_short_price(price)}" if price else name,
                                  padx=uiscale.px(6), pady=uiscale.px(2),
                                  command=lambda name=name: toggle(name))
            chip.grid(row=at // COLUMNS, column=at % COLUMNS, sticky="we", padx=(0, 4), pady=2)
            box.chips[name] = chip
            paint(name)
        say()
        if box.winfo_ismapped():
            _on_screen(box)     # Change from 6 chips (icy) to 37 adds 11 rows: Save off screen

    def paint(name):
        on = name in picked
        text = palette.BG if on else FG_SOFT
        box.chips[name].config(look="filled" if on else "plain", rim=ACCENT if on else widgets.EDGE,
                               fg=text, activeforeground=text)

    def toggle(name):
        picked.symmetric_difference_update({name})
        paint(name)
        say()

    def say(text=None, colour=DIM):
        if text is None:
            count = len(picked)
            if count:
                text = f"{count} material{'' if count == 1 else 's'}. {HINT}"
            elif stored():
                text = f"No material ticked: Save removes this location. {HINT}"
            else:
                text = f"Pick at least 1 material. {HINT}"
        status.config(text=text, fg=colour)

    def save(*_):
        number = _number(loc.get())
        if not state["body"]:
            say(NO_BODY, palette.WARN)
            return
        if number is None:
            say(f"Set the location: 1 to {spotmark.MAX_LOCATION}.", palette.WARN)
            return
        if not picked and not stored():
            say(f"Pick at least 1 material. {HINT}", palette.WARN)
            return
        try:
            kept = seen.put(system, state["body"], number, picked, note.get())
        except (sqlite3.Error, OSError, ValueError) as err:
            logger.warning(f"seen not saved: {err}")
            say(f"Not saved: {err}", palette.ALERT)
            return
        where = f"{short(state['body'])} loc {number}"
        text = (f"{where}: {', '.join(kept)} seen" if kept else f"{where}: seen materials removed")
        close()
        if on_saved is not None:
            on_saved(text)

    def close(*_):
        global _box
        if box.winfo_exists():
            box.destroy()
        _box = None

    loc.trace_add("write", lambda *_: load())
    draw_head()
    load()
    box.bind("<Return>", save)
    box.bind("<Escape>", close)
    box.protocol("WM_DELETE_WINDOW", close)
    box.attributes("-topmost", True)
    widgets.centre_over(box, parent.winfo_toplevel())
    _on_screen(box)
    box.lift()
    box.focus_force()
    (entry if locked else spin).focus_set()
    return box


def _on_screen(box):
    """Move `box` up / left into the work area of its monitor (taskbar excluded), title bar and
    frame counted: 37 chips make it about 650 px tall, centred on a low EDMC window Save went
    below the screen. Off Windows: the Tk screen."""
    box.update_idletasks()
    x, y = box.winfo_x(), box.winfo_y()
    frame = box.winfo_rootx() - x
    width = box.winfo_width() + 2 * frame
    height = box.winfo_height() + (box.winfo_rooty() - y) + frame
    left, top, right, bottom = (minimap._monitor_rect(x, y, width, height, work=True)
                                or (0, 0, box.winfo_screenwidth(), box.winfo_screenheight()))
    x = max(left, min(x, right - width))
    y = max(top, min(y, bottom - height))
    box.geometry(f"+{x}+{y}")


def _rated(sheet, ground):
    """Materials with a mining_sheet.json pct above 0 on `ground`; an empty set for no sheet, an
    unscanned body or a ground without rows: the window then shows all 37."""
    if sheet is None or not ground:
        return set()

    return {name for name in spotmark.MATERIALS if sheet.rate(ground, name)}


def _number(text):
    """The typed location as 1..MAX_LOCATION, or None."""
    try:
        number = int(str(text).strip())
    except ValueError:
        return None
    return number if 1 <= number <= spotmark.MAX_LOCATION else None


def _about(body):
    """'Rocky World [silicate] · 1,284 Ls · 22 locations', the parts that are known."""
    distance, locations = body.get("distance"), body.get("locations")
    parts = [grounds.label(body.get("ground")) if body.get("ground") else "",
             f"{distance:,.0f} Ls" if distance is not None else "",
             f"{locations} locations" if locations is not None else ""]
    return "  ·  ".join(part for part in parts if part) or "not scanned"


def _menu_line(short_name, body):
    """'3 b   Rocky World [silicate]   412 Ls' for the Change menu."""
    distance = body.get("distance")
    return "   ".join(part for part in (
        short_name, grounds.label(body.get("ground")) if body.get("ground") else "",
        f"{distance:,.0f} Ls" if distance is not None else "") if part)


def _short_price(credits):
    """208k, 1.1M: the median Cr per tonne."""
    if credits >= 1_000_000:
        return f"{credits / 1_000_000:.1f}M"
    return f"{round(credits / 1000):,}k"
