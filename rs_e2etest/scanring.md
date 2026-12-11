# E2E: scanner range ring round the Rhino (#42)

Harness: `rs_e2etest/scanring_e2e.py`. One process, LOCALAPPDATA at
`out/<timestamp>/`, the real `minimap.update` fed Status.json dicts, a
stand-in game window as in ship_e2e. `coverage.render` is wrapped (called
through, not replaced) to keep each picture; pixels are also read back from
the Tk image `minimap._photo`. Output: `report.txt`, `srv_on.png`,
`srv_off.png`, `ship_on.png`, `srv_on_zoom2.png`.

Asked 2026-12-11 (issue #42): the scanner range shown on the minimap in the
Rhino, not only in the ship. Dotted, 1 px, MUTED, thinner than the 2 px ship
ring. Settings switch, off by default.

## Ways it can fail

- Drawn with the switch off (the default), or with nothing stored.
- Not drawn with the switch on.
- Drawn in the ship: the ship keeps its 2 px FG dashed ring, no MUTED dots.
- Wrong radius: not SCAN_RADIUS_M (2000 m) at the map's scale, or not
  following the zoom step.
- Wider than 1 px, or solid instead of dotted.
- Not in the picture Tk shows (`_photo`), only in the PIL image.
- Settings OK does not store `rhinospotter_minimap_scanring`.
- Switched on in Settings, the map not redrawn until the SRV moves a pixel
  (the drawn-state tuple does not hold the switch; `prefs_changed` clears it).
- Checkbox missing from the Settings tab, or its text without the radius.
- Standalone (`config` None): drawn without being asked for.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| the game | Status.json dicts | real SRV Flags combinations |
| Elite's window | a Tk stand-in titled like the game | the game's own z-order |
| EDMC config | a dict stand-in | EDMC's own settings storage |
| the eye | pixel colour reads on 4 radial lines | contrast on a real game screen |

## Checks

1. Nothing stored: `scan_ring()` False. SRV drives 3 fixes: no MUTED pixel on
   the 4 radial lines (0, 90, 180, 270 deg + 1 deg) at r +- 3 px.
2. Settings: the checkbox with "Scanner range ring, 2 km" exists; set on,
   `prefs_changed`: stored True.
3. Next fix at the same spot (no move): redrawn, MUTED on all 4 lines.
4. Exactly 1 MUTED pixel on each radial line (1 px). Dotted: 1440 samples on the ring, share on a dot 0.25-0.65 (solid ~1.0).
5. Ring radius = 2000 m * side / (2 * view_m(zoom)) +- 1 px, at zoom step 0
   and step 1 (step 1: larger side, larger ring).
6. The Tk image `_photo` has MUTED at the same pixels.
7. Ship over the map (ship view on, ring on): no MUTED on the 4 lines; FG on
   at least 2 of them (the ship ring still drawn).
8. Switch off through Settings: MUTED gone on the next fix.
9. `config` None: `scan_ring()` False.
