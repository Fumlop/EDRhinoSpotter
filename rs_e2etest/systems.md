# E2E: the systems list under the RhinoData totals line

Harness: `rs_e2etest/systems_e2e.py`. One process, a withdrawn Tk root,
`rs_ui.main.journal_entry` fed an FSDJump, a copy of the live db (sqlite3
backup API, read only). Output: `rs_e2etest/out/<harness>/report.txt`; exit 1
on a failure, 2 without a live db.

    python rs_e2etest/systems_e2e.py

Asked 2026-12-15: the search box lists a system only after three letters of
its name, so there is no way to see which systems hold bookmarks. `N bookmarks`
in the totals line folds: unfolded, the rail lists every system with bookmarks
under the material picker, in place of the shown system's heading and bodies;
a row shows that system.

The live db needs bookmarks in 2+ systems and a material that a system other
than the first one opened does not hold. Without them the harness stops on
its own assert. Checks: 23 with two such materials, 21 with one.

## Ways it can fail

- The list is unfolded on open, or still unfolded after the window was closed
  with it open.
- A system is missing, the order is not newest mark first, or a count is not
  the system's bookmarks.
- The bodies stay listed under the systems.
- The click redraws the whole window (middle pane and card flicker).
- The fold is lost on the next redraw (bookmark saved, Spansh answer).
- A row shows the system and leaves the list over its bodies.
- The row of the ship's own system browses it: a "Back to" button to the
  system already shown.
- A search hit picked with the list unfolded leaves it unfolded: of another
  system, or of the one already shown.
- The row of the ship's own system, not browsing, redraws the window or drops
  the picked body.
- The material picker is gone while its filter still dims and counts the rows.
- The last bookmark deleted with the list unfolded: no fold left to click, an
  empty list, no bodies until the window is reopened.
- With a material picked the counts stay whole-db: "8 bm" on a system the
  filter then shows empty.
- A long system name pushes the count out of the rail.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| EDMC | `main.start()` + `main.journal_entry()`; no `main.build()` | the panel's picker widget |
| a mouse click | `<Button-1>` generated on the label or row | hit area, the hand cursor |
| the game | FSDJump with `StarSystem` only | Location / CarrierJump arrival |
| many systems | the live db's own, plus one long name | a list longer than the rail (wheel scroll) |
| a db at rest | the live db hashed before and after | nothing; check 0 is red when EDMC writes the db during the run |

## Checks

1. Open: folded (`▶ N bookmarks`), body rows in the rail; the totals row fits
   the rail.
2. Click: `▼`, every system in `max(id)` order with its bookmark count, counted
   by the harness's own SQL; no body row, no system heading, MATERIAL FILTER
   still there; only the rail was rebuilt.
3. Only the shown system's row is gold. Its row clicked, not browsing: folded,
   no `_draw`, the picked body kept.
4. Unfolded survives `scan.refresh()`.
5. Control: with `_toggle_systems` a no-op the click unfolds nothing.
6. Second click folds it, body rows back.
7. Row of another system: that system shown, list folded, "Back to" offered.
8. Row of the shown system: folds only.
9. Row of the ship's system while browsing: back to live, no "Back to".
10. Search hit with the list unfolded: system shown, list folded. A hit on the
    system already shown: folded too.
11. Window closed while unfolded: folded on the next open.
12. Material picked (up to two materials): only its bookmarks counted, every
    system still listed; the ones without it dimmed and without a count,
    except the shown one, which stays gold.
13. A 69-character system name: listed, its count inside the row.
14. Every bookmark deleted with the list unfolded: folded, body pane back, no
    arrow on the totals row, and a click on it unfolds nothing.
0. Live db unchanged.
