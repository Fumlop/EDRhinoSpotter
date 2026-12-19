# E2E: the driving trail on the minimap

Harness: `rs_e2etest/trail_e2e.py`, hidden desktop: `py -3.13 rs_e2etest/headless.py trail`.
The real `minimap.update` fed Status.json dicts, the real `minimap.bookmarked`, a stand-in game
window. Colours are read from the picture Tk shows (`minimap._photo`). LOCALAPPDATA at
`out/<harness>/`, empty db, made-up body. Output: `report.txt` and a PNG per check.

Asked 2026-12-19: a thin line of the last 5 km driven in the Rhino, fading out, in a new colour
after each bookmark (variant C): orange since the last bookmark, white before it.

## Ways it can fail

1. No line behind the Rhino, or not up to it.
2. Line longer than 5 km, or cut before it; counted as the crow flies instead of as driven.
3. Not fading: the old end as strong as the new one.
4. Colour: white before any bookmark, or orange before the last one, or a bookmark changes nothing
   until the Rhino moves on.
5. A line through ground flown over: the Rhino docked and launched elsewhere, or another body.
6. Drawn in the ship.
7. Lost or shifted by Set center, by the next map 10 km on, or off its ground after a zoom.
8. Over the bookmark dots or the Rhino marker instead of under them.
9. Wrong across the 180th meridian.
10. Slows EDMC: a draw much longer than without a trail.
11. Standing still adds to it (Status.json drifts by 1 m) or redraws.
12. The saved map carries the trail.

## Not covered

- The shared picture: `coverage.picture` is drawn from the mask and never gets the trail.
- Launched again within 250 m of where the Rhino was docked: the trail goes on, as built.
- The last 50 m before a bookmark stay orange: no point was kept there yet.
- The real game: its Status.json rate while driving, legibility over a real scene.
- A pause of EDMC during which the Rhino drives more than 250 m: the trail starts new, as built.
