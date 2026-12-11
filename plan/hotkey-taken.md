# 7.3.3: tell the commander when a hotkey is taken

Branch `2026-12-11/7.3.3`. This plan lives on the branch and is deleted when
it is done (CHANGELOG entry instead).

## Problem

Report: two accounts on one PC; after switching accounts Ctrl+Alt+M (zoom)
does nothing, Ctrl+Alt+Z / B still work.

- Zoom state is one EDMC config key for all commanders
  (`rhinospotter_minimap_zoom`, `rs_ui/minimap.py:62`): no per-account state.
- Every key is registered on its own (`rs_ui/hotkey.py:202`). A combo another
  program holds fails with RegisterHotKey error 1409; only that key is dead.
- Today that failure is one `logger.warning` line. The DAU never sees it.
- Assumption (unverified): something started with the second account
  (launcher, overlay, Discord, a second EDMC) holds Ctrl+Alt+M.

Done = a commander whose hotkey is taken gets told once in a popup which key,
which action, and where to change it; the panel says so while it stays taken.

## Design (agreed)

1. `hotkey._listen` collects the combos RegisterHotKey refused:
   `taken()` -> `[(key_id, action name, combo), ...]`, set before `ready.set()`.
   Cleared on `stop()`.
2. `main` after `hotkey.start(...)` (`rs_ui/main.py:234`) and after
   `hotkey.restart()` (Settings, `rs_ui/minimap.py:1163`): read `taken()`.
3. Popup (`messagebox.showwarning`, parent = EDMC main window), once per
   combo:
   `Zoom (Ctrl+Alt+M) is taken by another program, so it does nothing.`
   `Pick another key: File > Settings > RhinoSpotter > Hotkeys.`
   Several taken keys: one popup, one line each.
4. "Once": EDMC config key `rhinospotter_hotkey_warned`, a list of combo
   strings already shown. A combo that registers again is removed from it,
   so it warns again if it is taken later.
5. Panel line while anything is taken, via the existing line priority in
   `_show_line` (`rs_ui/main.py:1187`), as `_hint`-level text so status and
   upload text still win: `Zoom key Ctrl+Alt+M taken - change it in Settings`.
6. Settings tab: the taken row's combo label in the alert colour. (Optional;
   drop if it costs more than a few lines.)
7. Off Windows (X11 grab, chat commands): unchanged, out of scope.

## Steps

1. `rs_ui/hotkey.py`: collect refused combos, `taken()`.
2. `rs_ui/main.py`: popup + warned list + panel line after start / restart.
3. `rs_ui/minimap.py`: call the same check after `hotkey.restart()`
   (or have `restart()` return and `main` own the check).
4. E2E: extend `rs_e2etest/hotkey_e2e.py` (it already holds a combo in a
   child process): child holds Ctrl+Alt+M -> start -> one popup with "Zoom
   (Ctrl+Alt+M)", panel line present; restart with the child still holding
   -> no second popup; child released + Settings moves zoom to Ctrl+Alt+N ->
   panel line gone, warned list empty. Update `rs_e2etest/hotkey.md`.
5. pytest, E2E, test-judge, 3 decision-judge reviews.
6. VERSION 7.3.3, CHANGELOG, README hotkey section one line.
7. Delete this plan, PR.

## Open

- Q1: popup also when the Settings change itself picks a taken combo?
  (Proposed: yes, same path, the warned list is cleared for that combo first.)
- Q2: answer the reporter with the log line to check now, before 7.3.3 ships?
