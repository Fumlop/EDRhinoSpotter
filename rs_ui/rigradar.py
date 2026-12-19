"""Rig radar: the rigs placed on this body around the SRV, on a round scope.

Opened by `placed()` (press.released; a journal event can call it the same way).
Drawn by rs_core/rigscope.py: the ground within rigplan.SPACING_M (80 m) of a rig in a teal mesh,
the game behind it and everywhere else; edge and bezel ALERT while the SRV is inside, GOOD outside
of all.
At the top middle over the Rhino's compass, beside the guide arrow while that is up (_spot).
Click-through, hidden while Elite is not in front; Status.json read every POLL_MS.
Closes and forgets the rigs when the SRV fix ends (docked, on foot, ship) or
the body changes.
"""

import base64
import io
import math
import tkinter as tk

from rs_core import coverage, measure, palette, rigplan, rigscope, spotmark
from rs_core.logging import logger
from rs_ui import framed, overlay, uiscale

SIZE, SMALLEST = 220, 150        # the scope, px: 250 m of ground
SHARE = 0.153            # of the game's height is the scope, between them: 220 px at 1440
BAND = 30                # text line under it, px
HINT = 20                # hide line under BAND, px
BORDER = 4               # px
GAP = 8                  # px beside the arrow window
COMPASS = 0.24           # of the game's height: where the compass in the Rhino begins
POLL_MS = 250
ALPHA = 0.85             # as minimap.MAP_ALPHA
WINDOW_KEY = "rhinospotter_rigradar_window_xy"   # position as a normal window (rs_ui.framed)
FONT = ("Segoe UI", 11, "bold")
HINT_FONT = ("Segoe UI", 9)

_window = None
_canvas = None
_after = None
_body = None
_radius = None
_photo = None            # the scope on the canvas: Tk drops an unreferenced image
_outside = palette.BG    # where nothing is drawn: overlay.KEY where the window can be see-through
_rigs = []               # [(lat, lon)] placed on _body, oldest first
_shown = False
_text = ""               # the line under the map, last drawn
_clear = False           # far enough from every rig, last drawn
_button = None           # minimap.RIG_BUTTONS value: the rig button, named in the hide line
MOUSE = {"left": "left mouse", "right": "right mouse", "middle": "middle mouse",
         "x1": "mouse 4", "x2": "mouse 5"}


def placed(root, body, lat, lon, radius, button=None):
    """A rig down at lat, lon on body, radar opened. button: hide line, None for none."""
    global _body, _radius, _button
    if body != _body:
        _rigs.clear()
    _body, _radius, _button = body, radius, button
    _rigs.append((lat, lon))
    _open(root)
    if _after is not None:
        _window.after_cancel(_after)             # one poll chain, not one per rig
    _tick()


def close():
    """Window gone, rigs forgotten."""
    global _window, _canvas, _after, _body, _shown
    if _window is not None:
        if _after is not None:
            try:
                _window.after_cancel(_after)
            except tk.TclError:
                pass
        try:
            _window.destroy()
        except tk.TclError:
            pass
    _window = _canvas = _after = _body = None
    _shown = False
    _rigs.clear()


def _open(root):
    global _window, _canvas, _outside
    if _window is not None:
        return
    windowed = framed.on()
    _window = tk.Toplevel(root)
    _outside = palette.BG
    if windowed:
        _window.withdraw()
        framed.make(_window, "RhinoSpotter rig radar", WINDOW_KEY, close)
    else:
        _window.overrideredirect(True)
        _window.attributes("-topmost", True)
        try:
            _window.attributes("-alpha", ALPHA)
            _window.attributes("-transparentcolor", overlay.KEY)
            _outside = overlay.KEY
        except tk.TclError:      # not Windows: the scope on a dark square
            pass
    _window.configure(bg=_outside)
    _canvas = tk.Canvas(_window, width=SIZE + 2 * BORDER, height=_height(SIZE),
                        bg=_outside, highlightthickness=0)
    _canvas.pack()
    _window.update_idletasks()
    if not windowed:
        overlay._click_through(_window)
    _window.withdraw()                           # _show() maps it, without activating


def reopen():
    """framed.on() changed in Settings: an open radar built again with its rigs."""
    global _window, _after, _shown
    if _window is None:
        return
    root = _window.master
    if _after is not None:
        _window.after_cancel(_after)
    _window.destroy()
    _window = _after = None
    _shown = False
    _open(root)
    _tick()


def _tick():
    global _after
    _after = None
    if _window is None:
        return
    status = spotmark.read_status()
    if status:                                   # {}: read landed mid-write, next tick
        fix = coverage.srv_fix(status)
        if fix is None or fix[0] != _body:
            logger.info(f"rigradar: closed, {'left the SRV' if fix is None else 'other body'}")
            close()
            return
        try:
            if framed.on() or overlay.game_focused():
                _draw(fix)
                _show(True)
            else:
                _show(False)
        except Exception:
            # Raised out of an after() callback the chain would end with the window up.
            logger.exception("rigradar: draw failed, closed")
            close()
            return
    _after = _window.after(POLL_MS, _tick)


def _draw(fix):
    """The scope (rs_core/rigscope.py), and under it the line from the nearest rig."""
    global _text, _clear, _photo
    _, lat, lon, radius, heading = fix
    points = measure.to_metres(_rigs, radius or _radius, origin=(lat, lon))
    nearest = min(math.hypot(x, y) for x, y in points)
    _clear = nearest >= rigplan.SPACING_M
    _text = "Next rig: OK here" if _clear else \
        f"Too close: drive {math.ceil(rigplan.SPACING_M - nearest)} m on"

    side = _side()
    picture = rigscope.picture(points, heading, rigplan.SPACING_M, side, _outside)
    data = io.BytesIO()
    picture.save(data, "PNG", compress_level=1)
    _photo = tk.PhotoImage(master=_canvas, data=base64.b64encode(data.getvalue()))
    c = _canvas
    c.delete("all")
    c.config(height=_height(side))
    top, middle = 2 * BORDER + side, BORDER + SIZE / 2
    c.create_image(middle, BORDER, image=_photo, anchor="n", tags="scope")
    c.create_rectangle(0, top, SIZE + 2 * BORDER - 1, top + BAND + HINT - 1, fill=palette.PANEL,
                       outline=palette.RULE)
    c.create_text(middle, top + BAND / 2 + 1, text=("\u2713 " if _clear else "\u2715 ") + _text,
                  font=uiscale.fixed(FONT), fill=palette.GOOD if _clear else palette.WARN,
                  tags="line")
    if _button:
        c.create_text(middle, top + BAND + HINT / 2 - 2,
                      text=hide_line(_button), font=uiscale.fixed(HINT_FONT),
                      fill=palette.FG_SOFT, tags="hint")
    _place()


def _height(side):
    """The window's height for a scope of `side` px; its width is the text's, always."""
    return side + BAND + HINT + 2 * BORDER


def hide_line(button):
    """'To hide: double click left mouse' for a mouse button, 'To hide: double tap Space' for a key."""
    if button in MOUSE:
        return f"To hide: double click {MOUSE[button]}"
    return f"To hide: double tap {'Space' if button == 'space' else button}"


def _side():
    """The scope's side, px: smaller in a small game window, to stay over the compass."""
    rect = None if framed.on() else overlay._game_rect()
    if not rect:
        return SIZE

    return max(SMALLEST, min(SIZE, int((rect[3] - rect[1]) * SHARE)))


def _spot(left, top, right, bottom, width, height, arrow):
    """(x, y) of the window: top middle, over the Rhino's compass, where the guide arrow goes;
    with the `arrow` up right beside it. As much room over it as between it and the compass."""
    tall = bottom - top
    y = min(max(24, int(tall * 0.04)), (int(tall * COMPASS) - height) // 2)
    middle = (left + right) // 2
    x = middle + overlay.WIDTH // 2 + GAP if arrow else middle - width // 2

    return x, top + max(4, y)


def _place():
    if framed.on():
        framed.remember(_window, WINDOW_KEY)
        return
    width, height = SIZE + 2 * BORDER, _height(_side())
    rect = overlay._game_rect()
    if rect:
        left, top, right, bottom = rect
    else:
        left, top, right, bottom = 0, 0, _window.winfo_screenwidth(), _window.winfo_screenheight()
    x, y = _spot(left, top, right, bottom, width, height, overlay.guiding())
    _window.geometry(f"{width}x{height}+{x}+{y}")
    if overlay.win32():
        try:
            import ctypes
            handle = ctypes.windll.user32.GetParent(_window.winfo_id()) or _window.winfo_id()
            overlay.set_topmost(handle, x, y, width, height)
        except (ImportError, AttributeError, OSError):
            pass


def _show(visible):
    """Show or hide without taking the foreground (SW_SHOWNOACTIVATE / SW_HIDE)."""
    global _shown
    if visible == _shown:
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        handle = user32.GetParent(_window.winfo_id()) or _window.winfo_id()
        user32.ShowWindow(handle, 4 if visible else 0)
    except (ImportError, AttributeError, OSError):
        if visible:
            _window.deiconify()
        else:
            _window.withdraw()
    _shown = visible
