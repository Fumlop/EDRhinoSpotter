# E2E: RhinoData card row spans the middle pane, its map grows with the window

Harness: `rs_e2etest/resize_e2e.py`. One process, a withdrawn Tk root, the
real `scan.show` window over a copy of the live db (Aramo, a body with a
bookmark on a saved map). Output: `out/<harness>/report.txt`. No grabs:
widget widths are what is checked.

Asked 2026-09-27: maximised, the card and its map use the room; the rail
stays as it is; at the default size (`SCREEN_SHARE` of the screen) nothing
changes. 9.1.0: the card is a row at the top of the middle pane, beside the bookmark fields
when they are docked (not in this harness), as wide as the pane.

## Ways it can fail

- At the default size the card row is not the pane's width or the map not MAP_PX (160).
- Smaller than default: the card row narrower than the pane.
- Maximised: the map stays at 160 px.
- The map grows but the picked-bookmark diamond stays at the 160 px position.
- The map picture cache hands back the 160 px picture at the new size.
- The rail changes width.
- Every <Configure> redraws the whole window (a drag rebuilds hundreds of
  labels per pixel): must redraw once the size settles, and only when the
  card width changes.
- Back to the default size: the map goes back to 160.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| dragging the frame | `geometry()` then `update()` | the OS resize loop, a maximise button |
| a person looking | widget widths + a grab | whether the larger map reads better |

## Checks

1. Default size: rail RAIL_WIDTH, card row the pane's width less its padx, map canvas MAP_PX.
2. Width x 1.6: card row still the pane's width, map x 1.6 (+-2 px), rail unchanged.
   The cached PhotoImage (`scan._map_pictures`) is that size too.
3. Diamond on the wide map at the bookmark's scaled position (+-2 px).
4. Ten geometry steps in one burst: one `_draw`, not ten.
   Timing-bound: a step over RESIZE_MS (350 ms) on a loaded machine gives a
   second draw (seen once in a batch run of every harness; 8/8 alone).
5. A height-only change: no `_draw`.
6. Back to default: map 160 again, card row the pane's width.
7. Narrower than default (MIN_WIDTH): card row the pane's width, map MAP_PX.
