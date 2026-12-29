# radarkeys_e2e.py - rig radar placement, window-mode game rect, minimap key rows

Run from the plugin folder: `python rs_e2etest/radarkeys_e2e.py`.
LOCALAPPDATA at `rs_e2etest/out/<harness>/`, `RHINOSPOTTER_DEBUG` cleared.
Output: `report.txt`.

R1-R3 run on a fixed 1920 x 1080 game rect. W1, W2 need the stand-in: with Elite
running they fail with "Elite is running: close it, rerun".

Drives the real `rs_ui/rigradar.py`, `rs_ui/overlay.py`, `rs_ui/hotkey.py` and
`rs_ui/minimap.py` with Status.json written into the run folder.
Split out of `rigtrace_e2e.py` when the rig planner was removed (9.4.0).

## Ways it can fail end to end

| # | Failure | Check |
|---|---|---|
| K1 | Rig planner keys still in Settings | no "Plan rigs" / "Next rig"; Ctrl+Alt+R, Ctrl+Alt+P not defaults |
| K2 | Rig planner chat commands left | no `!rs trace`, `!rs placed` |
| F8 | Guide arrow shows no distance | bookmark 500 m north: "500 m" on the arrow |
| R1 | Rig ground drawn over the text under the scope | scope bbox ends above the text |
| R2 | Text under the scope cut | placed with a button: status line and hide line, both inside the window |
| R3 | Radar covers the guide arrow or drifts off it | radar 0 to 2 x `rigradar.GAP` px right of the arrow, tops within 40 px |
| R4 | Radar off the compass without an arrow | 1440, 1080, 900 px game: centred, bottom at 24 % or above |
| W1 | Window mode counts the title bar as game | game rect = client area |
| W2 | Minimised game counts as no game | rect = the stand-in's own GetWindowRect |
| M1 | Minimap does not name the keys | 1080 px window: X D Z B M L, "Add location" beside "Zoom", no "Plan rigs" |
| M2 | Key dropped on a small map | 720 px window (180 px map): same |
| M3 | Hotkey pairs overlap | 1080 px window: every pair 1 px apart or more |
| M4 | Pairs overlap on a small map | 720 px window: same |
| M5 | A remapped long combo overlaps | 720 px window, bookmark set to Ctrl+Alt+Shift+F10: all 6 whole, none crossed, all inside the canvas |

Not covered: arrow pixels, RegisterHotKey on EDMC's hotkey thread, exclusive
fullscreen.

R3, R4 (8.5.0): the rig radar sits beside the guide arrow while one is up, or on the compass
(24 % of the game height, read off one 1440 px screenshot) with none.

W1, W2 (8.5.0): Elite in window mode counts its title bar as game, so radar, arrow and map sit
about 37 px too high; a minimised game counts as no game.
