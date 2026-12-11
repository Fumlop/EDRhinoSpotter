# E2E: rig button choice and map/panel block (#43)

Harness: `rs_e2etest/rigbutton_e2e.py`. One process, LOCALAPPDATA at
`out/<timestamp>/`, Status.json written to a run folder (`paths.journal_dir`),
real `main.start`/`main.build` with the press thread, real button and key
presses by `mouse_event` / `keybd_event` into a Tk stand-in titled like the
game. Output: `report.txt`, `presses.csv`. No grabs.

Asked 2026-12-11 (issue #43): the rig radar opened from a long press in the
galaxy map. The mouse listener stays the default; Settings "Rig button" offers
any mouse button 1-5, Space, A-Z, 0-9 with the same long press. Double click
or double tap on the rig button still closes the radar, maps or not.

GuiFocus values read from the live game 2026-12-11 (docked): 0 nothing open,
1 panel, 6 galaxy map, 7 system map. Not read in the SRV: assumed the same.

## Ways it can fail

- A long press with the galaxy map (6) or system map (7) open places a rig.
- A press that starts in a map and ends after it closed (GuiFocus 6 down,
  0 up) places a rig; or one that starts with nothing open and ends in a map.
- A long press with a panel open (1) places a rig.
- A blocked press teaches the rig button (`press._rig_button`).
- The block stops a press with nothing open (GuiFocus 0, or no GuiFocus key).
- Double click to close no longer works with a map open.
- A Settings choice other than left/right: not stored, not polled, or polled
  only after a restart (the poll thread re-reads it every `CHOICE_S` 1 s).
- Keyboard key chosen: a long press on it places no rig; a long left/right
  press still places one; double tap does not close.
- Mouse 4 chosen: XBUTTON1 not read.
- Hide line names a mouse button for a key ("double click space mouse").
- A RIG_BUTTONS value with no virtual key in `press.VKS` (KeyError on the
  poll thread, presses stop).
- Keys other than the chosen one read or logged (keystrokes in the CSV).
- Stored value from an older or edited config not in RIG_BUTTONS: crash
  instead of "First long press".

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| the game | Status.json written by the harness | GuiFocus values in the SRV, write timing of the real file |
| Elite's window | a Tk stand-in titled like the game | the game swallowing key or button state |
| EDMC config | a dict stand-in | EDMC's own settings storage |
| a player's hand | mouse_event / keybd_event | a controller or joystick binding (GetAsyncKeyState cannot read them) |

## Checks

1. Every RIG_BUTTONS value except "" is a key of `press.VKS`.
2. GuiFocus 6 down and up, 2.3 s right: no rig, nothing learned.
3. GuiFocus 6 down, 0 up: no rig. GuiFocus 0 down, 7 up: no rig.
4. GuiFocus 1: no rig.
5. Status.json without GuiFocus, 2.3 s right: rig, right learned (control).
6. GuiFocus 6, double click right: radar closed.
7. Settings "Space": stored "space"; within 1.5 s polled; 2.3 s Space: rig;
   hide line "To hide: double tap Space"; 2.3 s right: no rig; double tap
   Space: closed. GuiFocus 6, 2.3 s Space: no rig.
8. Settings "Mouse 4": stored "x1"; 2.3 s XBUTTON1: rig; hide line
   "To hide: double click mouse 4".
9. Settings "Key G": 2.3 s G: rig. CSV rows hold only rig-button and
   left/right presses: no G row while Space was chosen, no Space row while G.
10. Stored "foo": `rig_button()` None; long right press learns as before.
