# rigradar_e2e.py

Mouse press tracker (`rs_ui/press.py`) and rig radar (`rs_ui/rigradar.py`)
through `main.start` / `main.build`: the real press thread, `_on_ui`, Status.json
read from a scratch journal folder, the CSV, the radar window over a stand-in
Elite window (title `Elite - Dangerous (CLIENT)`). Refuses to run while the real
game is open: it takes the foreground back and sits under the click-through radar.

    python rs_e2etest/rigradar_e2e.py

Writes `rs_e2etest/out/<harness>/report.txt`, `presses.csv` (copy) and
`radar-*.png` grabs; exit 1 on a failure. `LOCALAPPDATA` points at the run
folder and `RHINOSPOTTER_DEBUG` is set before rs_core loads; the db starts empty.

Real input: `mouse_event` presses and releases the buttons with the cursor on
the stand-in (top left, clear of the radar) or, for check 8, on the harness
window; focus moves by the same clicks; the cursor is put back after. GetAsyncKeyState and everything after it
are the shipped code. Moves the mouse for about 60 s (estimate: 40 s before 6.4.4 + 16.5 s of longer holds; not timed).

## Ways it can fail

| # | Check | Fails when |
|---|-------|-----------|
| 1 | 0.3 s right press in the SRV -> CSV row, rig 0, no radar | every click is a rig |
| 1b | 1.0 s right press -> CSV row, rig 0, no radar, nothing learned | 0.5-2.0 s counted as a rig |
| 2 | 2.3 s right press -> rig 1, `ms` 2300 +-80, radar visible, right learned | threshold, thread, `_on_ui` or window broken |
| 2 | text `Too close: drive 80 m on`, no border | distance from the wrong point |
| 2 | hide line `To hide: double click right mouse` | the close gesture is not on screen |
| 2 | scope drawn, rim ALERT; teal (green over blue, twice the red) on the 80 m round the rig, not on the rest | taken area missing or everywhere |
| 2 | over a third of the scope in the see-through key | a ground picture or a dark plate covers the game |
| 3 | SRV 50 m north -> `drive 30 m on`; 90 m -> `OK here`, rim GOOD, less teal | projection or poll broken |
| 4 | x centred on the game rect, y = top + max(24, 4%) or half the room over the compass, the smaller; its bottom at 24 % of the height or above, from 900 px game height (beside the guide arrow: `radarkeys_e2e.py`) | radar over the compass |
| 5 | second long press -> two rigs, more teal than with one, text from the nearest | rig replaced, not added |
| 6 | 2.3 s left press after right was learned -> row button left, rig 0 | a long hold on the scan button places a rig |
| 7 | Elite not in front -> radar hidden; back in front -> shown | radar over the desktop |
| 8 | long press with Elite not in front -> no CSV row, rigs unchanged | clicks in other windows logged or counted as rigs |
| 9 | LaunchSRV `testbuggy` -> long press rig 0, rhino 0 | rigs from another SRV |
| 10 | radar ex-style has WS_EX_TRANSPARENT | radar eats game clicks |
| 11 | out of the SRV -> radar closed, rigs forgotten, press not logged | radar stays after docking |
| 12 | `main.stop()` -> press thread ended | thread left running at EDMC exit |
| 13 | no Tk callback exceptions during the run | an `after` callback raised and was swallowed |
| 14 | Settings `Rig radar` off: saved, open radar closed, long press neither logged nor a rig; on again: rig placed | toggle not wired |
| 15 | new session (`_rig_button` reset to None, as at EDMC start): long left press -> rig, left learned, hide line names left; long right -> rig 0 | players with deploy on the left button get no radar |
| 16 | double click on the other button, or two rig-button taps 1.0 s apart -> radar stays; double click on the rig button -> closed, rigs forgotten | radar cannot be put away, or closes on scans |
| 17 | `press.DEBUG` False (RHINOSPOTTER_DEBUG unset, as in a release): long press -> no CSV row, rig placed | a release writes trace files |
| 18 | Settings `Rig button` Mouse 2: saved `right`, long left -> rig 0, long right -> rig, hide line names right, `_rig_button` stays left, double click right closes; First long press: saved `""`, 2.1 s left -> rig | config ignored, or it overwrites the learned button |
| 0 | CSV under the run folder, live `trace\` untouched | harness writes live data |

## Not covered

- How long a rig deploy is held: one measured, right button, 3052 ms
  (`presses-20261013.csv`); scans 30-187 ms. `SCAN_PRESS_S` 0.5 s, `RIG_PRESS_S` 2.0 s.
- Check 15 resets `_rig_button` by hand: a real EDMC restart is a new import.
- GetAsyncKeyState while Elite holds raw input: only the game can show it.
- The look over a real game frame; grabs are over the stand-in window.
