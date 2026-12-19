"""Colour constants for the tkinter windows and the PIL-rendered cards.

Values are hex strings for tkinter; rgb() converts to tuples for PIL. rgb() is
the only conversion point.

No tkinter or PIL imports, so both sides can import this. Tests in
rs_tests/test_palette.py.
"""

# Window background, and the panel drawn on it.
BG = "#0f1419"
PANEL = "#151c24"

# Text: primary, secondary, tertiary.
FG = "#e8f2ff"
FG_SOFT = "#b8d4f0"
MUTED = "#7c95b8"

# 1 px rules and widget borders.
RULE = "#2a3744"

# Borders of buttons and fields: 3.3:1 on BG, 3.0:1 on PANEL.
EDGE = "#4f6a86"

# A picked chip, the picked row.
LIT = "#1e2f40"

# Emphasis: material names, body types, heading rules.
ACCENT = "#87ceeb"

# Status colours. GOOD also draws bookmark coordinates.
GOOD = "#69db7c"
WARN = "#ffd43b"
ALERT = "#ff8080"

# Bookmark groups from coverage.golden_groups.
GOLD = "#f5c542"

# Rig-count medal (rs_core/medal.py): 4 rigs, 5 rigs; 6+ is GOLD.
BRONZE = "#cd7f32"
SILVER = "#c4ccd6"

# The ring of a depleted bookmark.
SPENT = "#8a96a3"

# The SRV marker on the minimap. Orange: FG_SOFT is the bookmarks, GOLD and WARN
# the groups and mask edge.
SRV = "#ff7a1a"


def rgb(colour):
    """'#87ceeb' -> (135, 206, 235). Raises ValueError on anything else.

    The only hex-to-RGB conversion in the plugin.
    """
    value = colour.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"not a six-digit hex colour: {colour!r}")
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))
