"""Minimap, guide arrow and rig radar as normal windows: title bar, opaque, not click-through, not topmost.

For VR: tools that bring desktop windows into the headset (Desktop+) do not list
the overlays (#69). Settings switch KEY, off by default. The windows stay up with
Elite not in front, and sit where they were left.

No Python event bindings on these windows: ShowWindow through ctypes runs <Unmap> and
<Configure> handlers inside the call, without the GIL, and the process dies
("Fatal Python error: PyEval_RestoreThread", framed_e2e.py). remember() on each tick instead.
"""

import tkinter as tk

from rs_core import system

try:
    from config import config
except ImportError:      # running outside EDMC
    config = None

KEY = "rhinospotter_windowed"
EDGE_PX = 100            # of a window at a stored position, at least this much on a monitor
SW_SHOWNOACTIVATE = 4


def on():
    return config.get_bool(KEY, default=False) if config is not None else False


def make(window, title, key, close):
    """The withdrawn Toplevel `window` as a normal window of fixed size, at the position stored under
    `key` ("x,y", screen px). `close`: its X."""
    from rs_ui import minimap, overlay       # both import this module
    window.title(title)
    window.resizable(False, False)
    window.protocol("WM_DELETE_WINDOW", close)
    where = overlay.position(key)
    if where:
        screen = minimap._monitor_rect(*where, EDGE_PX, EDGE_PX)
        if screen:                           # a monitor unplugged since
            where = minimap.free_xy(screen, EDGE_PX, EDGE_PX, where)
        window.geometry(f"+{where[0]}+{where[1]}")


def remember(window, key):
    """Store where the window is under `key`, when it moved. Not while minimised or hidden."""
    from rs_ui import overlay
    where = (window.winfo_x(), window.winfo_y())
    if config is not None and window.state() == "normal" and where != overlay.position(key):
        config.set(key, f"{where[0]},{where[1]}")


def show(window):
    """Shown without activating: Tk's deiconify takes the foreground from the game."""
    if not system.WINDOWS:
        window.deiconify()
        return
    import ctypes
    try:
        ctypes.windll.user32.ShowWindow(int(window.wm_frame(), 16), SW_SHOWNOACTIVATE)
    except (tk.TclError, OSError):
        window.deiconify()
