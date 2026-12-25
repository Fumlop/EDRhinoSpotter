"""Tk widget helpers in the RhinoData colours, shared by scan.py and main.py."""

import contextlib
import io
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image

from rs_core import palette, shade, system
from rs_ui import uiscale

BG = palette.BG
PANEL = palette.PANEL
FG = palette.FG
DIM = palette.MUTED
ACCENT = palette.ACCENT
RULE = palette.RULE
EDGE = palette.EDGE
LIT = palette.LIT

TOOLTIP_MS = 250


class Button(tk.Button):
    """A tk.Button with a shaded face (rs_core/shade.py) as its image, the border in it: brighter
    under the pointer, an FG border while the keyboard is on it. Own colours in every EDMC theme.

    Beside tk's options: `look` of shade.face(), `rim` its border colour, `icon` an RGBA picture
    left of the text or alone, `padx` / `pady` px round the text, `least` its smallest width, px.
    `state` is kept here, not in Tk: Tk draws a pattern over a disabled button with an image.
    """
    chip = True                 # restyle() leaves it alone
    OWN = ("look", "rim", "icon", "padx", "pady", "least", "text", "state", "fg", "cursor",
           "activeforeground", "command")
    ICON_GAP = 5                # px between icon and text

    def __init__(self, parent, **options):
        self._own = {"look": "plain", "rim": EDGE, "icon": None, "padx": uiscale.px(10),
                     "pady": uiscale.px(4), "least": 0, "text": "", "state": "normal", "fg": FG,
                     "cursor": "hand2", "activeforeground": FG, "command": ""}
        self._over = self._keyboard = False
        self._drawn = self._size = None
        super().__init__(parent, relief="flat", borderwidth=0, highlightthickness=0, padx=0, pady=0,
                         compound="center", bg=BG, activebackground=BG, font=("Segoe UI", 9),
                         command=self._press)
        for event, name, value in (("<Enter>", "_over", True), ("<Leave>", "_over", False),
                                   ("<FocusIn>", "_keyboard", True),
                                   ("<FocusOut>", "_keyboard", False)):
            self.bind(event, lambda _, name=name, value=value: self._mark(name, value))
        self.bind("<Configure>", lambda event: self._paint((event.width, event.height)))
        self.bind("<Return>", lambda _: (self.invoke(), "break")[1])
        self.config(**options)

    def configure(self, cnf=None, **options):
        if isinstance(cnf, str) or not (cnf or options):
            return super().configure(cnf)

        options = {**(cnf or {}), **options}
        if "foreground" in options:             # EDMC's theme writes either name
            options["fg"] = options.pop("foreground")
        own = {name: options.pop(name) for name in self.OWN if name in options}
        if options:
            super().configure(**options)
        self._own.update(own)
        if own.keys() - {"command"} or "font" in options:
            self._fit()

        return None

    config = configure

    def cget(self, key):
        key = "fg" if key == "foreground" else key
        return self._own[key] if key in self.OWN else super().cget(key)

    __getitem__ = cget

    def _press(self):
        command = self._own["command"]
        return command() if callable(command) and self._own["state"] != "disabled" else None

    def _mark(self, name, value):
        setattr(self, name, value)
        self._paint()

    def _fit(self):
        """The natural size: room for icon and text. A wider cell only stretches the face."""
        own, font = self._own, tkfont.Font(root=self, font=super().cget("font"))
        text, icon = str(own["text"]), own["icon"]
        # Tk centres the text on the face: spaces in front of it keep the icon's place.
        space = max(1, font.measure(" "))
        ahead = round((icon.width + self.ICON_GAP) / space) if icon and text else 0
        self._block = ahead * space + font.measure(text) if text else (icon.width if icon else 0)
        wide = max(own["least"], self._block + 2 * own["padx"])
        tall = max(font.metrics("linespace"), icon.height if icon else 0) + 2 * own["pady"]

        off = own["state"] == "disabled"
        super().configure(text=" " * ahead + text, width=wide, height=tall,
                          fg=DIM if off else own["fg"], takefocus=0 if off else 1,
                          activeforeground=DIM if off else own["activeforeground"],
                          cursor="arrow" if off else own["cursor"])
        was = self._size or (wide, tall)
        self._size = (max(wide, was[0]), max(tall, was[1]))
        self._drawn = None
        self._paint()

    def _paint(self, size=None):
        self._size = size or self._size
        width, height = self._size
        if width < 4 or height < 4:
            return

        own, icon = self._own, self._own["icon"]
        off = own["state"] == "disabled"
        look = "off" if off else own["look"]
        # Keyboard: an FG border, BG on a filled face (FG on ACCENT is 1.5:1); the fill stays.
        focus = BG if look == "filled" else FG
        rim = focus if self._keyboard else RULE if off else own["rim"]
        fill = own["rim"] if look == "filled" else None
        at = (width - self._block) // 2 if icon and own["text"] else None
        drawn = (width, height, rim, look, self._over and not off, icon and id(icon), at, fill)
        if drawn == self._drawn:
            return

        self._drawn = drawn
        self._face = photo(self, shade.face, width, height, rim, look, drawn[4], icon, at, fill)
        super().configure(image=self._face)


def main_button(button, pady=6, **options):
    """The one button of a form that saves: the bright face. `pady` px at UI scale 100 %."""
    button.config(look="main", rim=ACCENT, fg="#ffffff", font=("Segoe UI", 9, "bold"),
                  pady=uiscale.px(pady), **options)


_photos = {}             # (picture function, its arguments) -> PhotoImage
PHOTOS_MOST = 400


def photo(parent, draw, *args):
    """draw(*args) as a PhotoImage, kept: through PNG, EDMC's build has no ImageTk. A widget keeps
    its own reference: Tk drops an unreferenced image."""
    key = (str(parent.tk), draw.__module__, draw.__name__,
           *(id(arg) if isinstance(arg, Image.Image) else arg for arg in args))
    if key not in _photos:
        if len(_photos) >= PHOTOS_MOST:
            _photos.clear()
        out = io.BytesIO()
        draw(*args).save(out, format="PNG", compress_level=1)
        # The arguments are kept too: the id() of a picture that is gone can come back.
        _photos[key] = (tk.PhotoImage(master=parent, data=out.getvalue()), args)
    return _photos[key][0]


def button(parent, text, command=None, active=FG):
    """The one button style. No command: disabled. `active`: its text under the pointer.
    Return presses it, as Space does."""
    return Button(parent, text=text, command=command, activeforeground=active,
                  cursor="hand2" if command else "arrow", state="normal" if command else "disabled")


# The focus ring as the border: tk draws a solid border in black, 1.2:1 on BG.
BORDER = {"relief": "flat", "borderwidth": 0, "highlightthickness": 1,
          "highlightbackground": EDGE, "highlightcolor": FG}


def edge(button, colour=EDGE):
    """A 1 px border in `colour` round a plain tk.Button, FG while the keyboard is on it.

    Windows draws a button's ring only as the default ring, in highlightcolor whatever the
    focus (tkWinButton.c): default="active", the colour changed on focus. Elsewhere BORDER does it.
    """
    if isinstance(button, Button):
        button.config(rim=colour)
        return
    button.config(**dict(BORDER, highlightbackground=colour))
    if not system.WINDOWS:
        return
    if not hasattr(button, "edge"):
        button.bind("<FocusIn>", lambda _: button.config(highlightcolor=FG), add="+")
        button.bind("<FocusOut>", lambda _: button.config(highlightcolor=button.edge), add="+")
    button.edge = colour
    focused = str(button.tk.call("focus")) == str(button)
    button.config(default="active", highlightcolor=FG if focused else colour)


CHIP_GAP = uiscale.px(8)        # px between two chips


def chips(parent, variable, choices):
    """One button per choice, one click each; a click on the picked one clears `variable` to "".

    `choices`: (value, text, colour, tip), and as a fifth an RGBA icon, as a sixth that icon for
    the picked chip (drawn on `colour`). The picked chip is filled in `colour`, its text in BG.
    Left / Right move between them. Returns the frame; its `buttons` by value.
    """
    row = tk.Frame(parent)
    row.buttons = {}
    for value, text, colour, tip, *icons in choices:
        button = Button(row, text=text, fg=palette.FG_SOFT, padx=uiscale.px(9), pady=uiscale.px(3),
                        icon=icons[0] if icons else None,
                        command=lambda pick=value: variable.set(
                            "" if variable.get() == pick else pick))
        button.lit = colour
        button.dim = palette.FG_SOFT         # its text when not picked
        button.icons = (icons + [None, None])[:2]
        button.pack(side="left", padx=(0, CHIP_GAP))
        row.buttons[value] = button
        tooltip(button, tip)
    line = list(row.buttons.values())
    line[-1].pack_configure(padx=0)
    for at, button in enumerate(line):
        button.bind("<Left>", lambda _, to=line[at - 1]: (to.focus_set(), "break")[1])
        after = line[(at + 1) % len(line)]
        button.bind("<Right>", lambda _, to=after: (to.focus_set(), "break")[1])

    def show(*_):
        for value, button in row.buttons.items():
            on = variable.get() == value
            plain, picked = button.icons
            text = palette.BG if on else button.dim
            button.config(look="filled" if on else "plain", rim=button.lit if on else EDGE,
                          fg=text, activeforeground=text,
                          icon=picked if on else plain)

    follow(row, variable, show)

    return row


def follow(widget, variable, show):
    """show() now and on each write to `variable`, until `widget` is destroyed."""
    trace = variable.trace_add("write", show)

    def end(event):
        if event.widget is widget:
            variable.trace_remove("write", trace)

    widget.bind("<Destroy>", end, add="+")
    show()


def beam(parent, variable, count, colour, word):
    """The numbers 1 to `count` as bars that widen like a beam: click, drag along it, the arrow
    keys or a digit. The same bar again, 0 or Delete clears `variable` to "".

    `colour(n)`: of the lit bars; `word(n)`: the text beside it, None for no text. Returns the
    frame; `rays` takes the keyboard.
    """
    row = tk.Frame(parent)
    rays = row.rays = tk.Label(row, bd=0, padx=0, pady=0, highlightthickness=0, cursor="hand2",
                               takefocus=1)
    rays.pack(side="left")
    said = tk.Label(row, anchor="w", font=("Segoe UI", 9), bd=0, padx=0) if word else None
    if said is not None:
        widest = max((word(n) for n in range(count + 1)), key=len)
        said.config(width=len(widest))      # the window keeps its size when the word changes
        said.pack(side="left", padx=(uiscale.px(10), 0))
    now = {"hover": None, "moved": False}
    digits = [str(n) for n in range(count + 1)]
    scale = uiscale.factor()

    def value():
        text = str(variable.get())
        return min(count, int(text)) if text.isdigit() else 0

    def show(*_):
        n = value()
        focus = str(rays.tk.call("focus")) == str(rays)
        rays.face = photo(rays, shade.beam, n, count, colour(n), scale, now["hover"], focus)
        rays.config(image=rays.face)
        if said is not None:
            said.config(text=word(n))

    def under(event):
        return min(count, max(1, int((event.x / scale - shade.BEAM_PAD) // shade.BEAM_STEP) + 1))

    def write(n):
        variable.set(str(n) if n else "")

    def press(event):
        rays.focus_set()
        now["moved"] = under(event) != value()
        write(under(event))

    def drag(event):
        if under(event) != value():
            now["moved"] = True
            write(under(event))

    def release(_event):
        if not now["moved"]:
            write(0)

    def hover(n):
        if now["hover"] != n:
            now["hover"] = n
            show()

    def key(event):
        step = {"Right": value() + 1, "Up": value() + 1, "Left": value() - 1, "Down": value() - 1,
                "Home": 1, "End": count, "Delete": 0, "BackSpace": 0}.get(event.keysym)
        if step is None and event.char in digits:
            step = int(event.char)
        if step is None:
            return None
        write(min(count, max(0, step)))
        return "break"

    for event, run in (("<ButtonPress-1>", press), ("<B1-Motion>", drag),
                       ("<ButtonRelease-1>", release),
                       ("<Motion>", lambda event: hover(under(event))),
                       ("<Leave>", lambda _: hover(None)),
                       ("<FocusIn>", show), ("<FocusOut>", show), ("<Key>", key)):
        rays.bind(event, run)
    follow(row, variable, show)

    return row


def scrollbar(parent, command):
    """Vertical scrollbar in the window's colours: MUTED thumb on BG, ACCENT under the pointer.

    tk.Scrollbar on Windows is native and ignores bg. clam's trough and thumb under a style of
    their own, so EDMC's ttk theme (vista) is not switched. Thickness 12 px at 100 % UI scale.
    """
    from tkinter import ttk
    style = ttk.Style(parent)
    name = "RS.Vertical.TScrollbar"
    try:
        style.element_create("RS.Vertical.Scrollbar.trough", "from", "clam", "Vertical.Scrollbar.trough")
        style.element_create("RS.Vertical.Scrollbar.thumb", "from", "clam", "Vertical.Scrollbar.thumb")
    except tk.TclError:          # "Duplicate element": made by an earlier call in this interpreter
        pass
    style.layout(name, [("RS.Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("RS.Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure(name, troughcolor=BG, background=DIM, bordercolor=BG, lightcolor=DIM,
                    darkcolor=DIM, gripcount=0, arrowsize=uiscale.px(12))
    # "disabled": ttk sets it while everything is in sight; no thumb then.
    style.map(name, background=[("disabled", BG), ("active", ACCENT)], lightcolor=[("disabled", BG)],
              darkcolor=[("disabled", BG)])
    return ttk.Scrollbar(parent, orient="vertical", style=name, command=command)


def style_field(widget):
    """Entry, Spinbox or Menubutton (and its Menu) in the window's colours.

    Tk draws them in the system theme otherwise; Menu entries live on the Menu,
    not the Menubutton.
    """
    widget.config(bg=PANEL, fg=FG, font=("Consolas", 10), **BORDER)
    if isinstance(widget, tk.Menubutton):
        widget.config(anchor="w", padx=6, pady=2, indicatoron=True,
                      activebackground=PANEL, activeforeground=ACCENT)
        widget["menu"].config(bg=PANEL, fg=FG, activebackground=BG,
                              activeforeground=ACCENT, borderwidth=1,
                              activeborderwidth=0, tearoff=False)
        return
    widget.config(insertbackground=FG, disabledbackground=PANEL,
                  readonlybackground=PANEL, selectbackground=RULE,
                  selectforeground=FG)
    if isinstance(widget, tk.Spinbox):
        widget.config(buttonbackground=PANEL)


def whole_number(spin, top):
    """`spin` takes only "" or digits up to `top` (validate="key"); a refused key changes nothing.
    Returns `spin`."""
    def allowed(text):
        return text == "" or (text.isdigit() and int(text) <= top)
    spin.config(validate="key", validatecommand=(spin.register(allowed), "%P"))
    return spin


def restyle(widget):
    """`widget` and its children in the RhinoData colours; a 'System*' foreground becomes FG."""
    for child in widget.winfo_children():
        restyle(child)
    if isinstance(widget, (tk.Entry, tk.Spinbox, tk.Menubutton)):
        style_field(widget)
        return
    if hasattr(widget, "chip"):
        return
    options = widget.keys()
    if "bg" not in options:                         # ttk widgets, e.g. the upload Progressbar
        return
    widget.config(bg=BG)
    if "fg" in options and str(widget.cget("fg")).startswith("System"):
        widget.config(fg=FG)
    if isinstance(widget, tk.Button):
        widget.config(bg=BG, activebackground=LIT, activeforeground=ACCENT,
                      disabledforeground=DIM, pady=2)
        edge(widget)


NO_MATERIALS = "No materials - pick them: File > Settings > RhinoSpotter > RhinoData"


def no_materials_hint(option_menu):
    """A disabled NO_MATERIALS entry at the end of the menu: the materials pick is empty or broken."""
    option_menu["menu"].add_command(label=NO_MATERIALS, state="disabled")


def letter_jump(option_menu, skip=()):
    """First letter of each entry as its Windows menu mnemonic; `skip`: labels left without one.

    With the menu open, a letter highlights the first entry starting with it,
    or picks it when only one does.
    """
    menu = option_menu["menu"]
    last = menu.index("end")
    for i in range(0 if last is None else last + 1):
        label = str(menu.entrycget(i, "label")) if menu.type(i) == "command" else ""
        if label[:1].isalnum() and label not in skip:
            menu.entryconfigure(i, underline=0)


def tooltip(widget, text):
    """`text` in a borderless topmost Toplevel under `widget`, TOOLTIP_MS after <Enter>.
    `text` may be a callable: called at each show.

    Gone on <Leave>, <ButtonPress> and <Destroy>. Topmost: the window it sits on can be.
    """
    tip = {"job": None, "box": None}

    def show():
        tip["job"] = None
        box = tip["box"] = tk.Toplevel(widget)
        box.overrideredirect(True)
        box.attributes("-topmost", True)
        tk.Label(box, text=text() if callable(text) else text, bg=PANEL, fg=FG, relief="solid", borderwidth=1,
                 padx=6, pady=2, font=("Segoe UI", 9)).pack()
        box.geometry(f"+{widget.winfo_rootx()}+{widget.winfo_rooty() + widget.winfo_height() + 2}")

    def enter(_):
        tip["job"] = widget.after(TOOLTIP_MS, show)

    def leave(_):
        if tip["job"] is not None:
            widget.after_cancel(tip["job"])
            tip["job"] = None
        if tip["box"] is not None:
            tip["box"].destroy()
            tip["box"] = None

    widget.bind("<Enter>", enter, add="+")
    for event in ("<Leave>", "<ButtonPress>", "<Destroy>"):
        widget.bind(event, leave, add="+")


def clickable(widget, command, skip_buttons=False):
    """<Button-1> on `widget` and every descendant runs `command`.

    Tk does not pass a click up to the parent. `skip_buttons`: Buttons keep only their own command.
    """
    def press(event):
        command()

    pending = [widget]
    while pending:
        current = pending.pop()
        if skip_buttons and isinstance(current, tk.Button):
            continue
        current.config(cursor="hand2")
        current.bind("<Button-1>", press)
        pending.extend(current.winfo_children())


_held = None             # still(): the window handles hold() took out of painting; None outside


@contextlib.contextmanager
def still(window, then=None):
    """Around replacing widgets in `window`: the panes given to hold() are laid out, then painted
    once. Half the time, and no row seen on its own. `then()` runs between the two. A still()
    inside another is part of it."""
    global _held
    if _held is not None:
        yield
        return

    _held = []
    try:
        yield
        # Also runs a waiting open_scan(): a whole draw inside this one, which is done by now.
        window.update_idletasks()
        if then is not None:
            then()
            window.update_idletasks()
    finally:
        handles, _held = _held, None
        for handle in handles:
            _painting(handle, True)


def hold(pane):
    """No painting of `pane` and what is in it until the still() around this ends. Windows only."""
    if _held is None or not system.WINDOWS or not pane.winfo_viewable():
        return

    handle = pane.winfo_id()
    if handle not in _held:
        _held.append(handle)
        _painting(handle, False)


def _painting(handle, on):
    import ctypes
    from ctypes import wintypes
    user32, window = ctypes.windll.user32, wintypes.HWND(handle)
    user32.SendMessageW(window, 0x000B, int(on), 0)             # WM_SETREDRAW
    if on:                      # RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN
        user32.RedrawWindow(window, None, None, 0x0001 | 0x0004 | 0x0080)


def centre_over(box, parent):
    """Put `box` in the middle of `parent`. update_idletasks first: an unlaid Toplevel reports 1x1."""
    box.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width() - box.winfo_width()) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - box.winfo_height()) // 2
    box.geometry(f"+{max(0, x)}+{max(0, y)}")


def wrap_to_width(event):
    """<Configure>: wraplength follows the label's width; it has no default tied to the pane."""
    if event.width > 80:
        event.widget.config(wraplength=event.width - 8)


def wheel(canvas):
    """The wheel scrolls `canvas` while the pointer is over it.

    bind_all on <Enter>: the rows are frames inside the canvas. The previous
    bind_all (EDMC, other plugins) is put back on <Leave> and <Destroy>.
    """
    def scroll(event):
        # Content shorter than the canvas: yview (0.0, 1.0). Tk would still slide the
        # scrollregion inside the window, the rows end at its bottom edge.
        first, last = canvas.yview()
        if first <= 0.0 and last >= 1.0:
            return
        canvas.yview_scroll(-int(event.delta / 120), "units")

    def enter(event):
        canvas.rs_previous = canvas.bind_all("<MouseWheel>")
        canvas.bind_all("<MouseWheel>", scroll)

    def leave(event):
        canvas.unbind_all("<MouseWheel>")
        if getattr(canvas, "rs_previous", None):
            canvas.bind_all("<MouseWheel>", canvas.rs_previous)
            canvas.rs_previous = None

    canvas.bind("<Enter>", enter, add="+")
    canvas.bind("<Leave>", leave, add="+")
    canvas.bind("<Destroy>", leave, add="+")
