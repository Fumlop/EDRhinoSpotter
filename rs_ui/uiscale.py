"""EDMC's UI scale (Settings > Appearance, config `ui_scale` %), as applied at EDMC start (#41).

EDMC sets Tk scaling to theme.default_ui_scale * ui_scale / 100 once at start, before
plugins load; a change needs a restart. Point-sized fonts grow with it, pixel sizes do not.
"""

try:
    from theme import theme
except ImportError:      # running outside EDMC
    theme = None


def factor():
    """theme.startup_ui_scale / 100; 1.0 outside EDMC or before EDMC set it."""
    scale = getattr(theme, "startup_ui_scale", None)
    return scale / 100.0 if scale else 1.0


def px(n):
    """`n` px at 100 % UI scale, at the running scale. Read at import: plugins load after EDMC scales."""
    return int(round(n * factor()))


def fixed(font, widget):
    """(family, points, *style) as a pixel font of its 100 % size: overlays over the game do not grow.

    px per point at 100 %: theme.default_ui_scale, else Tk scaling / factor().
    """
    family, size, *style = font
    per_point = getattr(theme, "default_ui_scale", None) or float(widget.tk.call("tk", "scaling")) / factor()
    return (family, -max(1, round(size * per_point)), *style)
