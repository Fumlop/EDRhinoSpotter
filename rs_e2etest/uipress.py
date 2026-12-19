"""The panel's controls as a harness works them: real events on the real widgets, no pointer moved."""

import tkinter as tk

from rs_core import shade
from rs_ui import uiscale


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def chip(parent, text):
    """The choice button `text` under `parent`, or None."""
    return next((w for w in walk(parent) if isinstance(w, tk.Button)
                 and str(w.cget("text")) == text and hasattr(w, "lit")), None)


def chips(parent, *texts):
    """The frame of the choice buttons that read exactly `texts`, or None."""
    return next((w for w in walk(parent) if hasattr(w, "buttons")
                 and tuple(str(b.cget("text")) for b in w.buttons.values()) == texts), None)


def rays(parent):
    """The rig beam's picture under `parent`, or None."""
    return next((w.rays for w in walk(parent) if hasattr(w, "rays")), None)


def bar_x(rigs):
    """The middle of bar `rigs`, px from the picture's left edge."""
    middle = shade.BEAM_PAD + (rigs - 0.5) * shade.BEAM_STEP - shade.BEAM_GAP / 2
    return round(middle * uiscale.factor())


def rig(beam, rigs, to=None):
    """Press bar `rigs` of the beam, drag to bar `to`, let go."""
    beam.event_generate("<ButtonPress-1>", x=bar_x(rigs), y=10)
    if to is not None:
        beam.event_generate("<B1-Motion>", x=bar_x(to), y=10)
    beam.event_generate("<ButtonRelease-1>", x=bar_x(to or rigs), y=10)
