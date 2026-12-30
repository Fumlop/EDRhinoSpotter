# E2E: the cargo row on the minimap (Rhino load, ship hold free)

Harness: `rs_e2etest/cargo_e2e.py`. One process, LOCALAPPDATA at `out/<harness>/`. The real 171 t
session `Journal.2026-09-21T211951.01.log` (copied from the journal folder, as `yield_e2e.py`) fed
through `load.journal_entry`: its Cargo, CargoTransfer, Loadout, LaunchSRV and DockSRV lines. Then
the real `minimap._show_map` in its normal-window mode on a made-up map. Output: `report.txt`,
`minimap-*.png`.

Run from the plugin folder: `py -3.13 rs_e2etest/cargo_e2e.py` (needs Pillow and a clear screen
for the 3 grabs, about 10 s). Needs `Journal.2026-09-21T211951.01.log` in the game's journal folder
(`paths.journal_dir()`), as `yield_e2e.py`; it carries a commander name, so it is not committed.

## Ways it can fail

- The Rhino count misses SRV `Cargo` lines: not 56 before the first CargoTransfer, not 0 after it.
- The hold reads a number while it was never read (login in the SRV, no `Cargo` Vessel Ship yet):
  a guess shown as the hold.
- `CargoTransfer` before the first ship `Cargo` makes up a hold.
- DockSRV's `Cargo` Vessel Ship 171 and `Loadout` CargoCapacity 1282 are not taken: free not 1111 t.
- The hold is not saved: the next login in the SRV shows no ship side again although it was read.
- A saved hold is not moved by a later `CargoTransfer` toship (+56 t) / tosrv (-10 t).
- After a ship swap (`Loadout` with another CargoCapacity) the old ship's tons are shown against
  the new hold, instead of unread until its `Cargo` Vessel Ship.
- Two commanders on one PC: one's hold shown for the other, or their transfers added to it
  (one saved hold for all, up to 9.4.0: 77 t in a 16 t hold).
- The row is shown in the ship view, or in another SRV.
- The window does not grow by the row (bars over the shortcuts), or grows outside the Rhino.
- The Droppoint text in the header runs into the body name or "N ↑" at the smallest map.
- km² leaves the map, or is gone.
- The ship bar is wider or narrower for a bigger ship: its width must be the same for 256 t and
  1282 t, only the fill moves. A fill or hatch not in proportion (Rhino 12/72, hold used/capacity,
  the Rhino's load after the fill).
- A full Rhino (72 t) or a load bigger than the free hold is not shown in WARN; the second not
  also in words ("Ship only 12 t free"): colour alone.
- Unread hold (9.2.0): a ship text or ship bar drawn; the Rhino side missing.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| EDMC `config` | a dict with get_str/get_int/get_bool/set | EDMC failing to write the registry |
| the game window | the minimap's normal-window mode (`framed.KEY` on) | placement over the game; click-through |
| Status.json | `_show_map` called with a made-up fix | nothing on the cargo row: it reads only the journal |
| the eye | canvas item texts, colours, bboxes, and the grabs | whether it looks good |

## Not covered

- Fleet carrier transfers (`Direction` "tocarrier"): counted as leaving the hold; unflown.
- Selling or ejecting from the ship while the Rhino is out: the game writes `Cargo` Vessel Ship;
  not in this journal.
