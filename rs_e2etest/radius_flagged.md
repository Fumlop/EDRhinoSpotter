# E2E: team radius match and bookmarks deleted on server (8.2.1)

Harness: `rs_e2etest/radius_flagged_e2e.py`. Child process with LOCALAPPDATA = the run folder
(empty db, never the live one); real `team.apply` (team download), `main._render_card` (Bookmark
press, Tk withdrawn), `yields.TALLY.refined` + `flush` (tons), `team.remove_deleted`.

## Ways it can fail

- Download of a deposit without `planet_radius`, 40 m from a bookmark of the same body + material
  that has a radius: a second bookmark (8.2.0: only the same lat/lon to 4 decimals matched).
- The body radius taken from a bookmark of another body, or of a same-named body in another system.
- A deposit 150 m away, or of another material, merged into the bookmark.
- No radius anywhere on the body: two deposits 40 m apart merged (no distance to measure).
- A team bookmark without `planet_radius` not filled by a download that has one; a bookmark's own
  radius overwritten by the server's.
- Tons refined at a bookmark flagged `deleted_on_server` booked on it; not booked on the kept
  bookmark 30 m away; booked on the flagged one when it is the only one near.
- Bookmark press on a flagged bookmark's spot: the flagged one updated (rigs, amount, material);
  the kept one 30 m away not updated; with no other bookmark within 120 m: the flagged one changed
  instead of a new bookmark.
- The flagged bookmark no longer matched by the team download (deleted deposit sent again makes
  a new bookmark or clears the flag on the kept one).
- Settings "Remove those deleted on the server" removes the kept one.

## Not covered

- The panel's live spot (`rs_ui/scan.py` `yields.nearest` at 296): same function as the tons,
  not drawn here.
- Real journal events and Status.json: the status dict is passed to `TALLY.refined` directly
  (`yield_e2e.py` covers the journal path).
