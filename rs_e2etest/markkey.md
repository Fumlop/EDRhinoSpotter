# E2E: Bookmark hotkey and Location from the ship's target

Harness: `rs_e2etest/markkey_e2e.py`. One process, LOCALAPPDATA at
`out/<harness>/`, the real `main.start` + `main.build` panel on a withdrawn Tk
root, the real `_poll_landed` reading Status.json files written to a scratch
journal folder, real `main.journal_entry` calls, the real `hotkey` callback table.
Output: `report.txt`.

Asked 2026-12-04:
- Ctrl+Alt+X (`rhinospotter_hotkey_bookmark`): a small Bookmark window with the panel's
  fields over the game; Enter saves and closes, Esc closes. Asked the same day: a popup, so
  Rigs and Density can be set without alt-tab.
- Location stays empty on a new spot: the commander drops the SRV from a hover,
  no `Touchdown`, so no `NearestDestination`; `LaunchSRV` has no index and the
  SRV's Status.json has no `Destination`. Fix: under 2 km (`PREFILL_M`) with a
  location targeted, Status.json `Destination` fills Loc; the target is kept
  (`_target`) for `LaunchSRV` and for Bookmark.

## Ways it can fail

- Target above 2 km fills Loc (orbital cruise picks a target 200 km up).
- Target under 2 km does not fill Loc, or fills it every poll and overwrites a typed number.
- Target on another body fills Loc, or `LaunchSRV` there takes this body's number.
- Liftoff clears Loc but the still-set Destination refills it at once; `LaunchSRV` there then leaves it empty.
- A target from the last spot used at the next untargeted one (`_target` kept past `DockSRV`).
- `LaunchSRV` with no bookmark nearby and the target known: Loc empty.
- A bookmark within 10 km still wins over the target on `LaunchSRV`.
- Popup not opened, opened twice on a second press, or off the game window.
- Popup fields not bound to the panel's variables (a value typed there not saved).
- Enter with no material: a bookmark saved, the popup closes, or no reason shown in it.
- Enter with no location: the modal location dialog opens on top of the popup.
- Enter with a target: saved without its number.
- Saved: popup stays open; Esc or Cancel: popup stays open, or no Cancel button.
- Update button turned back into Bookmark by a hotkey save while an update is out.
- First digit typed in the popup lost (no focus); a refusal left on the panel after Esc.
- Hotkey not in the callback table, or not on the Settings tab, or default not Ctrl+Alt+X.
- Ctrl+Alt+X already held by another program on this machine.
- Button Bookmark with no location: the dialog no longer opens (regression).

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| the game | Status.json files, journal dicts | whether the real game keeps `Destination` set under 2 km in a glide; Status.json timing |
| key press | calling `hotkey._callbacks[MARK]` | RegisterHotKey delivery (hotkey_e2e covers it; refuses while EDMC runs) |
| EDMC config | a dict on `minimap.config` | persistence |
| `myNotebook` | tkinter widgets | styling |
| the eye | `minimap._notice`, `main._status` text | the hint line drawn on the map |

## Checks

1. Target loc 9 on BODY at 5,000 m: Loc empty; `_target` = (BODY, 9).
2. Same at 1,500 m: Loc 9.
3. Typed 7, next poll at 1,500 m: Loc stays 7.
4. Liftoff (PlayerControlled): Loc empty, `_target` None; same target still set at 1,500 m: Loc stays empty (a landing starts empty); `LaunchSRV`: Loc 9 from the target; `DockSRV`: `_target` None; new target 11 at 1,500 m: Loc 11.
5. Target loc 12 on OTHER at 1,500 m: `_target` OTHER; then `LaunchSRV` on BODY with Loc empty: Loc stays empty.
6. Target loc 9 on BODY, Loc cleared, SRV Status.json (no Destination), `LaunchSRV`: Loc 9.
7. A bookmark at loc 4 within 10 km, Loc cleared, `LaunchSRV`: Loc 4 (bookmark wins).
8. Hotkey: one Toplevel titled Bookmark, centred on the stubbed game rect (1920x1080) within 40 px (frame and title bar not in reqheight); second press: still one.
9. Popup's Location / Rigs spinboxes and Density menu use `_loc` / `_rigs` / `_density`.
10. Enter, no material: no row; popup open; its status line says "pick a material". Location spinbox had the focus on open.
11. Rigs 3, Density Low typed in the popup, material set, Loc empty, `_target` None, Enter: one row, location 0, rigs 3, density Low; popup closed; no location dialog; `minimap._notice` names loc 0 and Edit.
12. Popup again, `_target` (BODY, 9), Loc empty; the Bookmark button's grid row is below the Terrain row (9.1.1 put it beside Location); Bookmark button: row with location 9; popup closed.
13. Popup again, Esc: closed, nothing saved. Again, Cancel button: closed, nothing saved. A refusal then Esc: the panel's status line is empty.
17. Update out (`_show_update`), hotkey bookmark at loc 3: saved; after `_report` and `_restore_card_button` the button still reads Update and runs `_install_update`.
14. `hotkey.ACTIONS` has MARK, "Bookmark", Ctrl+Alt+X, `rhinospotter_hotkey_bookmark`; `hotkey._callbacks` has MARK after `main.build`; Settings tab has a "Bookmark" label.
15. `RegisterHotKey(Ctrl+Alt+X)` from this process succeeds (no other program holds it); released after. With EDMC running and the key held: reported as SKIP (EDMC on this branch holds it), not PASS.
16. Button path, Loc empty, no target: `_ask_location` is called (stubbed to Cancel), nothing saved.
