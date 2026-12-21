# prebuild_e2e: RhinoData built hidden on arrival (8.7.3)

Run from the plugin folder: `py -3.13 rs_e2etest/prebuild_e2e.py`. Writes
`rs_e2etest/out/prebuild_e2e/report.txt`. Exit code 1 on a failure. Hands off keyboard and mouse.

Made-up systems "E2E Prebuildia" and "E2E Laterville"; LOCALAPPDATA and the journal folder point at
the run folder; Config is a dict (no upload key); Spansh off.

Why: the first open of RhinoData took 843 ms on a 67-bookmark system (2026-12-21,
lab/opentime/phases.py), 95% Tk. main._prebuild builds the window withdrawn after FSDJump,
CarrierJump, Location and EDMC's StartUp; Open then only maps it.

## Ways it can fail

| # | Failure | Check |
|---|---------|-------|
| 1 | No hidden window after a jump, or one that shows, takes the focus or goes topmost over the game | 1a-1c |
| 2 | Open after the jump draws again anyway (no gain) | 2a |
| 3 | Open shows something other than a cold open would (wrong body, system, folds) | 2b |
| 4 | A bookmark written after the hidden draw is missing on Open (stale) | 3 |
| 5 | Filter changed while hidden: Open shows the old filter; or the change opens the window | 4a, 4b |
| 6 | Ship on a body at Open: not picked (hidden draw was in space) | 5 |
| 7 | Second jump while hidden: still the old system, or the window shows | 6a, 6b |
| 8 | StartUp (EDMC started with the game running) builds nothing | 7 |
| 9 | Jump with the window open: raised over the game, or a second window | 8 |
| 10 | Close then Open: no window (a dead hidden handle) | 9 |
| 11 | Standalone host (scan.host): a hidden Toplevel next to the host | 10 |
| 12 | A body of the old system left picked, a filter set, a jump: Open picks none (judge, 2026-12-21) | 11 |
| 13 | Settings changed while hidden (dock, UI scale, materials list): Open maps the stale build | 12 |

## Not covered

- The game's own focus: no game runs; "not raised" is checked as not mapped and not topmost.
- Timing: measured in lab/opentime/phases.py, not asserted (machine-dependent).
