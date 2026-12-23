# E2E: the mouse wheel over a RhinoData list shorter than its pane

Harness: `rs_e2etest/wheel_e2e.py`. One process, a withdrawn Tk root, a fresh db,
`rs_ui.main.journal_entry` fed an FSDJump and Scans, two made-up systems (2 and 60 bodies).
Output: `rs_e2etest/out/<harness>/report.txt`.

Reported 2026-12-23 (screenshots): a wheel turn over the left list, with fewer bodies than the
pane holds, slid the list down to the pane's bottom edge, a blank gap above it. Tk's canvas lets
a scrollregion smaller than the window move inside it.

## Ways it can fail

- Wheel-up on a short list moves the rows down (the report).
- Wheel-down on a short list moves them up.
- The guard stops a long list from scrolling too.
- The wheel never reaches the canvas, so a short list "stays put" for the wrong reason.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| the mouse | `<Enter>` on the canvas, `<MouseWheel>` generated on the root (bind_all) | the pointer leaving between notches |
| the game | FSDJump + Scans | none here |

## Checks

1. Short rail (2 bodies): yview (0, 1); 5 notches up and 5 down leave the rows at 0 px.
2. Control: an unguarded `yview_scroll` on the same rail slides it below 0 px.
3. Long rail (60 bodies, Open all): 3 notches down scroll it (the wheel reaches the canvas);
   10 up bring it back to 0 px.
