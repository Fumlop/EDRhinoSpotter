# prefs_nb_e2e.py - upload rows in EDMC's real myNotebook.Frame (8.1.1)

`py -3.13 rs_e2etest/prefs_nb_e2e.py [library.zip] [plugin dir]`, no window shown, under 1 s.
Default library.zip: `C:/Program Files (x86)/EDMarketConnector/library.zip`; its `myNotebook.pyc`
is loaded with `marshal` (needs the same Python minor as EDMC, 3.13), `l10n` stubbed, EDMC's
`config` stood in by defaults. Builds `rs_ui.upload.prefs()` inside a real `nb.Frame`.
Prints one PASS/FAIL line; exit 1 on FAIL. The other harnesses stub myNotebook as plain tk,
which has no grid child in `nb.Frame` and cannot catch this bug.

Against 8.1.0 (commit 2d722d8): FAIL with the TclError from the EDMC log
(`cannot use geometry manager pack inside ... managed by grid`). With 8.1.1: PASS, both buttons.
Re-run the 8.1.0 side from a worktree, as plugin dir:
`git worktree add <tmp>/rs-810 2d722d8`, then
`py -3.13 rs_e2etest/prefs_nb_e2e.py "<EDMC>/library.zip" <tmp>/rs-810`.

## Ways it can fail, each checked

- A widget packed into an `nb.Frame` (TclError, EDMC drops the tab): FAIL line, exit 1.
- Buttons missing or renamed (texts != the two expected): FAIL line, exit 1.
- Buttons placed with another geometry manager than grid: FAIL line, exit 1.

## Not covered

- Other plugin_prefs sections (`rs_ui/main.py`, `rs_ui/minimap.py`): only the upload rows are built.
- A later EDMC whose `myNotebook.Frame` changes again, or a library.zip of another Python minor:
  `marshal.loads` raises; the run stops with a traceback, not a FAIL line.
- Layout on screen (spacing, theme colours): no screenshot.
- Button commands: not invoked (they open blocking message boxes); `team_e2e.py` clicks them.
