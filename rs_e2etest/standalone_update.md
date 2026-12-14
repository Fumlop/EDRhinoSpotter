# E2E: standalone in-app update (Setup.exe)

Harness: `rs_e2etest/standalone_update_e2e.py`, run after `python installer/build.py`.
Installs the built `installer/dist/RhinoSpotter-<version>-Setup.exe` into the
run folder, starts the installed `RhinoSpotter.exe` with `RHINOSPOTTER_VERSION=8.0.0`
so the real `releases/latest` tag is newer, and presses Update with a real
mouse click. Output: `rs_e2etest/out/<timestamp>/report.txt`, `install.log`,
`rhinospotter.log`, button crops `update.png`, `retry.png`, `update_again.png`.

Takes about 2 min; the screen must be clear (a real click, and the button is
found by its colour on screen). Needs network for `releases/latest`.

## Chain under test

`update.check_async` -> Bookmark becomes Update (WARN text) -> click ->
`update.run_setup_async`: download, `MZ` check, write to `%TEMP%`, `Popen(Setup /SILENT
/SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /restart=1)` -> `main._report_update`
calls `App.close` -> process exits 0 -> Setup deletes `{app}\_internal`, installs ->
`[Run] Check: RestartAfterUpdate` starts `RhinoSpotter.exe` -> second
`standalone: started` in the test log.

## Checks

| # | Check | Fails when |
|---|---|---|
| 1 | Setup exits 0, exe installed | build missing, iss `[Code]` does not compile |
| 2 | a Button child with WARN pixels within 40 s | no update check in the frozen exe (`sys.frozen` not seen), GitHub unreachable, Bookmark not turned into Update |
| 3 | server answers HTML: button turns ALERT (Retry update), log `is not an exe`, process still running | the `MZ` check missing: an HTML page run as Setup; a failed download closing the app |
| 4 | server answers the exe: old process exits with code 0 within 60 s | `exit_for_setup` not called; app killed by Restart Manager instead of closing (non-zero code) |
| 5 | log `update: Setup for <tag> started` | Popen failed |
| 6 | `_internal\e2e_marker` gone | Setup did not run, or failed on a locked file |
| 7 | second `standalone: started` in the test log within 90 s, a new RhinoSpotter.exe pid | `/restart=1` ignored, `RestartAfterUpdate` false, PyInstaller `_PYI*`/`_MEI*` env breaking the restarted exe |
| 8 | restarted exe shows Update again | the restarted exe lost the env (`LOCALAPPDATA`, `RHINOSPOTTER_VERSION`) or its update check |
| 9 | no Traceback in the log | any exception on the way |
| 10 | uninstall, key removed, live folder untouched, `%TEMP%` Setup copy removed | leftovers |

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| the release asset on GitHub | `RHINOSPOTTER_SETUP_URL` = a local `http.server` serving the built Setup.exe | the real `releases/download/<tag>/Standalone_RhinoSpotter-X.Y.Z-Setup.exe` URL shape and its redirect to objects.githubusercontent.com; an asset missing from a release (404 -> "download failed") |
| an older installed version | the current build with `RHINOSPOTTER_VERSION=8.0.0` | the installed version's updater is the one that runs; a release whose Setup lacks `RestartAfterUpdate` installs without restarting |
| the default install folder | `/DIR=<run folder>` on the first install; the update's Setup reuses it (`UsePreviousAppDir`) | `%LOCALAPPDATA%\Programs\RhinoSpotter` itself |
| a player's live data | `LOCALAPPDATA` = run folder, inherited through Setup by the restarted exe | Setup's `{localappdata}` comes from the shell folder API, not the env: unchanged |
| SmartScreen / Defender | nothing: Python writes the file, no Mark of the Web | an AV scanner holding or quarantining the fresh Setup.exe |

Writes outside the run folder: the HKCU uninstall key for the run, and
`%TEMP%\Standalone_RhinoSpotter-<version>-Setup.exe` (removed at the end).
