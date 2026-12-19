# E2E: folding in RhinoData moves only what folds

Harness: `rs_e2etest/fold_e2e.py`, hidden desktop: `py -3.13 rs_e2etest/headless.py fold`.
The real `scan.show` window, clicks as `<Button-1>` on the fold lines, made-up system of 2 bodies,
4 locations, 36 bookmarks, LOCALAPPDATA at `out/<harness>/`. Output: `report.txt`.

Reported 2026-12-19: folding a location feels weird, everything is drawn again, and slow.
Measured before: 150-360 ms a fold with 18 bookmarks, the fields, tabs and all rows built anew.

## Ways it can fail

1. A fold builds more than its own rows: fields, tabs, heading, other rows, rail or card are new.
2. After folds the window looks unlike a fresh draw of the same state: arrow, summary, order, gaps.
3. Folded rows still take room, or the lines below do not move up.
4. The card jumps to another bookmark although its own location was not folded.
5. The card's location folded: card stays on a hidden bookmark, or does not come back.
6. No lit row, two lit rows, or the lit row is not the card's.
7. "Fold all" / "Open all" says or does the wrong one.
8. Up and Down stop on folded rows, or do not scroll the row into sight.
9. A redraw (bookmark saved) loses the folds; a ton mined while folded shows the old tons on unfold,
   on a location unfolded before or never.
10. The same in the rail: a ground's click rebuilds the search box or the list, two grounds open.
11. Still slow: a fold near the time of a full draw.
12. A bookmark written between two folds without a redraw (team download) is missing. Or every fold
    draws all because of the terrain button pressed before.
13. The distances stay those of the last full draw.
14. A press on Share map or a thumb folds the location; one on the arrow or the summary does not.
15. A body without bookmarks raises.

## Not covered

- What the eye sees between two frames: widgets kept is the stand-in for "no flicker".
- The real mouse; 5,000 bookmarks in other systems.
