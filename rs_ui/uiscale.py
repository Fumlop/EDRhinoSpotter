"""EDMC's UI scale (Settings > Appearance, config `ui_scale` %), as applied at EDMC start (#41).

EDMC sets Tk scaling to theme.default_ui_scale * ui_scale / 100 once at start, before
plugins load; a change needs a restart. default_ui_scale is 96 / 72 at Windows' 100 %, 1.67 at
125 %. Point-sized fonts grow with it, pixel sizes do not.
"""

try:
    from theme import theme
except ImportError:      # running outside EDMC
    theme = None

PX_PER_POINT = 96 / 72


def factor():
    """EDMC's scale as its type has it: theme.startup_ui_scale / 100, times Windows' display
    scaling, which is in theme.default_ui_scale. 1.0 outside EDMC or before EDMC set it."""
    scale = getattr(theme, "startup_ui_scale", None)
    if not scale:
        return 1.0

    windows = max(1.0, (getattr(theme, "default_ui_scale", None) or 0) / PX_PER_POINT)

    return scale / 100.0 * windows


def px(n):
    """`n` px at 100 % UI scale, at the running scale. Read at import: plugins load after EDMC scales."""
    return int(round(n * factor()))


def fixed(font):
    """(family, points, *style) as a pixel font of its size at 96 dpi: the overlays are laid out in
    px of the game, so neither Windows' display scaling nor EDMC's UI scale grows their type."""
    family, size, *style = font

    return (family, -max(1, round(size * PX_PER_POINT)), *style)
