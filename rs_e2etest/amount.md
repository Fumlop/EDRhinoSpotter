# E2E: the panel's Amount starts at High

Harness: `rs_e2etest/amount_e2e.py`. One process, LOCALAPPDATA at
`out/<harness>/`, the real `main.build` panel on a withdrawn Tk root, a
Status.json on the ground written to a scratch journal folder
(`paths.journal_dir` pointed there), the real `main.make_card` press.
Output: `report.txt`.

Asked 2026-09-27: a deposit is always High when first found, so Amount starts
at High instead of `-` (not read). `-` stays in the menu.

## Ways it can fail

- Amount still starts at `-`.
- The bookmark saved from an untouched panel has no amount, or not "High".
- `-` gone from the menu: a deposit not read can no longer be saved without one.
- Picking `-` still saves "High".
- Picked chip (#74) not filled, its word unreadable on the fill (below 4.5:1), the fill not
  following a new pick, or the terrain icon the fill's own colour (invisible on it).
- Keyboard on a filled chip paints the whole face FG: the chip's colour gone while focused.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| EDMC | `main.start` + `main.build` on a bare root | EDMC's theme over the panel |
| the game | a Status.json on the ground | Status.json timing |
| the card worker thread | waited for through the db (5 s) | nothing: the real thread runs |

## Checks

1. After `main.build`, the Amount box reads "High".
2. Bookmark pressed with only a material picked: the row's amount is "High".
3. One Amount chip each for Low, Med, High, Empty; High is the filled one.
3b. Issue #74, a picked chip filled in its colour: the picked word in BG, the rest FG_SOFT; the
    word 4.5:1 or more on every pixel of the drawn face's middle line, High (blue) and Empty
    (red); picking Empty moves the fill; picked Rough shows its BG icon, cleared its own again.
    Keyboard on picked Empty: the fill still ALERT, the border BG.
4. Amount set to `-`, pressed again 300 m away: the row's amount is None.
