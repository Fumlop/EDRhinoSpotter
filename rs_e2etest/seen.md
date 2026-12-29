# E2E: manual location and seen materials (8.7.0 - 8.7.2)

Harness: `rs_e2etest/seen_e2e.py`. One process, LOCALAPPDATA at `out/<harness>/`, a made-up system with
three made-up landable bodies (journal Scan events through `main.journal_entry`), made-up bookmarks, the
real `main.start` + `main.build` panel, `main.open_scan` and the popup `rs_ui/seenbox.py`.
Clicks are `Button.invoke()`; keys are `event_generate`. Output: `report.txt`, `popup-*.png`, `list-*.png`.

Run from the plugin folder: `py -3.13 rs_e2etest/seen_e2e.py` (Pillow, a clear screen for the grabs).
Hands off keyboard and mouse for the run (about 30 s): the popup takes the focus for Enter and Esc,
and a key typed meanwhile lands in it (2026-12-21: a stray "4" made Location "45", the old check 9a).

## Ways it can fail

- Panel (8.7.1): "+ Location" still in the EDMC panel head, or the head wider than the fields with
  the live count text ("22 landable"), so the EDMC window stays wide; Show (fields hidden) not in
  column 2. Checks 1a-1c.
- Ctrl+Alt+L (8.7.2, `main.location_key`): not in hotkey.ACTIONS (Settings, the key thread); the
  window not on the Status.json body near one, nor docked / in orbit (BodyName without Latitude) at a
  landable body; a star's BodyName taken; not the targeted body without one; no body known at all
  and Save writes a row instead of saying what to do. Checks 9, 9a-9d. The key press itself
  (RegisterHotKey) is not sent: `location_key()` is called as the key thread's callback does.
- Popup body: not RhinoData's body, "you are here" missing when near it;
  Change does not list the system's landable bodies, or picking one does not change the header,
  the ground line or the chip order.
- Location: the targeted location not filled in; 0 or empty saved (5b, 5c); a typed loc not loading what is
  already seen there; ticks made before the loc was typed wiped by that typing (check 6a: Platinum
  ticked, then loc 7 typed, both stored); ticks cleared by the second digit of a
  loc typed by hand, nothing stored at the first (9.0.0, check 5d: '1' then '12').
- Targeting (8.7.2): Ctrl+Alt+L near one planet with a mining location on another targeted opens on
  the near one (user, 2026-12-21: saved on the wrong planet); a target in another system taken by
  its BodyID alone. Check 9f.
- Filter (8.7.3): under a material filter the planet picked before stays listed and shown though its
  ground has no row for it (user, 2026-12-21); or another planet jumps in instead of none being
  picked; a planet with only seen materials of that material is not listed; back to All does not
  bring the picked one back. Checks 14c-14e.
- Filter unfold (9.0.0): a body clicked under a filter leaves a seen-only location folded (user,
  2026-12-22: Grandidierite on 1 a, loc 4); under All a click unfolds. Checks 14f, 14g.
- Placement (8.7.2): centred on a low EDMC window, the window (about 650 px tall) runs below the
  screen and Save is out of sight. Check 9e. Change to a body with more chips (9.3.0) grows the
  window past the screen bottom again. Check 9e2.
- Body follow (8.7.2): a body clicked in RhinoData's rail does not move the open window to it, or
  moves a + Seen window (body and location locked). Check 12d; the click is the row's callback
  (`scan._pick_body`), not a mouse event.
- Chips (9.3.0, user 2026-12-29): a material mining_sheet.json rates 0% or not at all on the body's
  ground still shown, not A-Z, an "All 37 materials" link back, or another body's set after Change
  (checks 3a, 3b, 4c, 4d, 6); a stored material off the ground without its chip, so Save drops it
  (7b) or a hand tick lost on Change to a ground without it (4e); no body, or an unscanned body
  (+ Seen on a seen-only body), not given all 37 under "All materials, A-Z" (9a2, 12c2).
  Metal-rich and high-metal rate the same 19, so 4d compares with the Rocky body 1. The expected
  set comes from the same `Sheet.rate`; 3a adds Platinum in, Water out as a check outside it.
- Save with no material: on a new location it must refuse and write nothing; on a location with
  seen materials it must delete that row (checks 5a, 11d, 11e).
- Enter does not save, Esc does not close, Save does not close.
- Storage: schema not 6 after open; a db stamped 3 by the unreleased 8.2.4 (345ad43) not upgraded,
  so `seen` is missing and RhinoData fails "no such table: seen" (seen live 2026-12-21); a second Save on the same loc adds
  a second row instead of replacing; another body's or system's row changed.
- RhinoData: "+ Location" missing left of Fold all, or missing on a body with no bookmarks;
  "+ Seen" missing on a loc line; seen row not under that loc only; a seen-only loc not listed;
  summary without "N seen"; a material bookmarked at the same loc still in the seen row.
- "+ Seen": the popup owned by RhinoData (transient): a click in it, moved over the game, raises
  RhinoData over Elite (seen live 2026-12-21); body or loc not locked; existing seen not ticked; unticking all does not remove the row.
- Material filter: a loc whose only match is a seen material not listed; a seen row listed under
  another material.
- Upload: a seen row reaches `rs_api.bookmarks()` (it must not: local only). The upload reads
  only that (`rs_core/upload.py` `_get_new_bookmarks`, and the checksum loop over `rs_api.bookmarks()`).
- A body neither scanned nor bookmarked: its seen materials saved but never listed.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| mouse | `invoke()` on buttons and menu entries | a button off screen or under another |
| keyboard | `event_generate("<Return>")`, `"<Escape>"` on the popup | focus not in the popup |
| EDMC `config` | a dict | none: nothing of this is in config |
| Status.json | written by the harness | a torn read |
| the eye | widget texts and the grabs | whether it looks good |
| upload | `rs_api.bookmarks()`, what the upload reads | a POST built from another source |

## Not covered

- EDMC's light theme on the panel button.
- Team upload/download: seen rows are local only in 8.7.0.
