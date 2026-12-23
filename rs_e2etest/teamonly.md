# E2E: a teammate's map on a body without bookmark, seen or scan (issue 85)

Harness: `rs_e2etest/teamonly_e2e.py`. One process, a withdrawn Tk root, a fresh db,
`rs_ui.main.journal_entry` fed an FSDJump and Scans, a made-up system with three bodies.
Output: `rs_e2etest/out/<harness>/report.txt`.

Asked 2026-12-23: a received team map is listed in the rail even on a body RhinoData knows
nothing else about; it is drawn when Spansh's answer to the honk gave the body a radius. No
extra Spansh request, no journal Scan radius, no protocol change.

## Ways it can fail

- The rail reads bookmarks and seen materials only: a team-map-only body is missing.
- A team-map-only body listed under a material filter (a map carries no material).
- Spansh's radius stored in km, so the team map is drawn 1000x too small.
- A body the journal scanned before the answer gets no radius: add_known skips held bodies.
- A journal Scan after the answer rewrites the body without the radius: drawn once, then gone.
- The radius kept in the register but not written to table `bodies`: lost on a restart.
- A body with no radius from anywhere drawn with a made-up one.
- A body with only the own set (`mine`) listed as if a teammate had mapped it.
- The radius sits in the register for the debounce delay (2 s) before the db gets it: a draw
  right after the honk's answer finds none.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| the team server download | `teammaps.apply` with three sets | the upload worker's paging |
| Spansh | `spansh.to_bodies` on a made-up dump, `main._add_spansh` | `fetch`, the honk trigger, the 30-d gate |
| the minimap | `teammaps.maps` | the drawing itself |
| Status.json | `{}` | none here |
| `store.Debounced` delay after the rescan (7) | `main._writes.flush()` | none: `_add_spansh` flushes itself, check 6 reads the db with no flush in the harness |

## Checks

0. Three teammates' sets and one own (`mine`) set written; 3 counted.
1. Before Spansh's answer: no team map on any body (9.0.0 and 9.0.1 alike).
2. Rail lists the Spansh-only and the nothing body under ground None, not the own-set-only body
   (fails on 9.0.0).
3. Material filter Platinum: both not listed.
4. `to_bodies`: radius km * 1000 = m.
5. After `_add_spansh`: the Spansh-only body carries it; the scanned body gets it filled in, its
   journal gravity kept.
6. One team map on each, at that radius (fails on 9.0.0); the nothing body: none.
7. A journal Scan after the answer keeps the radius, in the register and in table `bodies`;
   still drawn.
