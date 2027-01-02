# E2E: Bookmark Material menu filtered to the ground under the ship

Harness: `rs_e2etest/matground_e2e.py`. One process, LOCALAPPDATA at
`out/<harness>/`, an empty db, the real `main.start` + `main.build` panel on a
withdrawn Tk root, the real `_poll_landed` reading Status.json from a scratch
journal folder, real `Scan` lines through `main.journal_entry`, the real
Ctrl+Alt+X window (`main.mark_key`), the real RhinoData window (`main.open_scan`)
with its bookmark fields (`main._docked`). Output: `report.txt`; control runs in
`out/matground_control/`.

    python rs_e2etest/matground_e2e.py

Asked 2027-01-02: the Bookmark Material list offers only the picked materials
that can be on the current planet; the pick on the settings tab stays, the
filter comes on top.

Picked (`rhinospotter_materials`): 10 from the user's screenshot. Expected lists
are written by hand from `mining_sheet.json`, not computed by the code under test:
icy 4 (Deuterium, Helium-3, Low Temp Diamonds, Tritium), metal-rich 5 (Diamond,
Gold, Iridium, Osmium, Platinum).

## Ways it can fail

- In space the menu is filtered or empty (1, 8).
- Landed on a scanned body: the menu still offers materials not found on its ground (2, 5).
- The RhinoData material picker is filtered too; it lists every body (3, read from the window).
- RhinoData's copy of the bookmark fields keeps the unfiltered list (3b).
- The Ctrl+Alt+X window builds its menu from the unfiltered list (4).
- The menu is not refilled when the ship moves to another body (5).
- A material picked on one body is dropped from the box or the menu on the next (6).
- A body with no `Scan` line (ground unknown) gets an empty menu (7).
- None of the picked materials on the ground: an empty menu instead of the whole pick (9).
- An unpicked material in the box (`_prefill_material` while mining) that is found on the ground
  counts as a match: the menu shrinks to that one instead of the whole pick (10).

Controls, reports in `out/matground_control/`: `rs_ui/main.py` at 9.5.0 fails 2, 3b, 4, 5, 6
(`report-9.5.0.txt`); `found` counted over `_materials()` (held included) fails 10 with
`['Gold']` (`report-held-counted.txt`).

## What the harness replaces, and what that hides

- `minimap.config` is a dict-backed stand-in: EDMC's config storage is not run.
- The RhinoData window is moved off screen (-4000, -4000); nothing is clicked in it.
- The menus are read through `entrycget`; no drop-down is opened on screen.
- Check 10 puts Gold in the box with `_material.set`, not through `_prefill_material` (MiningRefined).
- The ground comes from `Scan` lines only; Spansh and the cached system feed the same
  `bodies.Register.ground`, not driven here.
