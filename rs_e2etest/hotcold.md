# E2E: AMOUNT FILTER in RhinoData (All / Hot / Cold / Depleted)

Harness: `rs_e2etest/hotcold_e2e.py`. One process, LOCALAPPDATA at `out/<harness>/`, made-up
bookmarks on one made-up body, the real `main.start` + `main.build` panel and `main.open_scan`.
Picks are made through the dropdown's own menu (`menu.invoke`). Output: `report.txt`, `rail-*.png`.

Run from the plugin folder: `py -3.13 rs_e2etest/hotcold_e2e.py` (Pillow, a clear screen for the
grab, about 10 s).

## Ways it can fail

- A bookmark lands in the wrong set: Hot is Amount High or Medium, Cold is Low or unread, Depleted
  is `depleted_at` set or Amount "Depleted" (cards.depleted); a depleted High is not Hot.
- The list follows the pick but the rail counts do not, or the reverse.
- "Bookmarks N of M" does not say that some are hidden.
- Material filter and amount filter do not combine (both must hold).
- Every bookmark of the body hidden: the card says "No bookmarks on this body yet" (wrong) instead
  of what to do.
- The SRV standing at a hidden bookmark still puts it on the card (`_mark_here`).
- The dropdown is missing, not under MATERIAL FILTER, offers other choices, or forgets its pick on
  the next redraw.
- Back to All does not bring every bookmark back.
- A description line under either filter (removed 2026-12-21, the two dropdowns sit together);
  Hot and Cold not explained in the dropdown's tooltip.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| mouse | `menu.invoke(index)` on the OptionMenu's menu | the menu opening off screen |
| EDMC `config` | a dict | none for this filter: it is not saved |
| Status.json | written by the harness (Flags IN_SRV, a position) | a torn read |
| the eye | widget texts, the drawn rows, one grab | whether it looks good |

## Not covered

- The systems list (rail with the systems unfolded) counts every bookmark, whatever the filter.
- The pick is not kept across an EDMC restart, as the material filter.
