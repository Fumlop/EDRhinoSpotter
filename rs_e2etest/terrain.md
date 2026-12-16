# E2E: Terrain on the Bookmark form, and "too rough to land"

Harness: `rs_e2etest/terrain_e2e.py`. One process, LOCALAPPDATA at
`out/<harness>/`, an empty db, the real `main.start` + `main.build` panel on a
withdrawn Tk root, the real Ctrl+Alt+X window (`main.mark_key`), the real
RhinoData window. Output: `report.txt`, `form.png`, `row.png` (PrintWindow of
the plugin's own windows, no screen grab).

    python rs_e2etest/terrain_e2e.py

Asked 2026-12-16: terrain cannot be picked in the Ctrl+Alt+X window, and there
is no mark for ground nobody wants to land on.

## Ways it can fail

- No Terrain row in the Ctrl+Alt+X window or the panel, or an icon missing (text button) (1).
- A click picks nothing, picks two, or the words beside it do not follow (2).
- A click on the picked one does not clear it (3).
- The window changes its size when the words change, or the words are cut (3).
- The picked button looks like the others, or has a light edge (Tk shifts a picked image 2 px) (2).
- A refused Bookmark (no material) loses the pick (4).
- Enter saves without the terrain, or with another one (5).
- The pick stays for the next spot: a good spot saved as too rough to land (6).
- Bookmark pressed again on the same spot without a pick wipes its terrain; with a pick does not change it (7).
- A closed Bookmark window leaves something behind that raises on the next pick (8).
- Hide leaves the Terrain row standing (9).
- RhinoData row: the click never reaches "too rough to land", does not save it, icon not red, card without the words (10).
- Share bookmark of such a spot: 8.2.2 refuses the whole code (11). Control: the same code with the terrain left in is refused by 8.2.2.
- The one who shares it is not told that the terrain is left out (11).
- The upload and other plugins (`rs_api`) do not see it (12).

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| the game | Status.json files, journal dicts | focus on the real game window |
| key press | calling `hotkey._callbacks[MARK]` | RegisterHotKey delivery (hotkey_e2e) |
| a mouse click | `<Enter>`, `<Button-1>`, `<ButtonRelease-1>` generated on the button | hit area on screen |
| EDMC | a dict as config, no `theme` | EDMC's dark and transparent theme on the panel copy |
| the team server | nothing: the uploaded record is read | a server up to 2.1.1 stores the new terrain as not set (2.1.2: its `e2e/terrain_e2e.py`) |
| 8.2.2 | its `rs_core/share.py` from the git tag, `decode()` run on the codes | the rest of 8.2.2 |
