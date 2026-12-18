# E2E: own bookmark passive under its team bookmark, same spot 120 m (8.2.5)

Harness: `rs_e2etest/passive_e2e.py`. LOCALAPPDATA = the run folder, never the live db. Part 1: a
built db, real `team.apply` (download), `main._render_card` (Bookmark press, Tk withdrawn),
`yields.TALLY.refined` + `flush` (tons), `cards.delete`, `UploadCore._get_new_bookmarks`. Part 2: a
copy of the live db and the real RhinoData window, its labels read. Exit 2 without a live db.

## Ways it can fail

- Own and team bookmark of one deposit (same body + material within 120 m) both shown: in the
  RhinoData list, on the minimap, in the totals line or in the systems list.
- The limit is not 120 m: 119 m shown twice, or 121 m hidden.
- An own bookmark hidden by: another material, another body, a same-named body of another system
  address, another own bookmark, a team bookmark flagged `deleted_on_server`.
- A team bookmark hidden.
- No `planet_radius` on the own one: the team one's not used. On neither: hidden unmeasured.
- The own one does not come back when the team one is deleted here or flagged by a download.
- A depleted team bookmark lets the own one show as active.
- The own row changed or deleted: by the read, a ton, a Bookmark press or a download.
- A ton or a press on the spot goes to the passive one, or makes a third bookmark.
- A download of the team deposit makes a second team bookmark or writes into the own one.
- The server reports the passive one's deposit deleted or depleted: the team one, next to it, takes the
  flag, the mark or the server id; "Remove bookmarks deleted on server" then deletes the team one.
- A new deposit near the passive one but over 120 m from the team one merged into the passive one: not shown.
- The own one no longer uploaded.
- A press or a download at 110 m makes a second bookmark (100 m up to 8.2.4).
- Real db: the count shown is not all rows minus the passive ones; a system or body drops out of the list.

## Not covered

- The minimap picture and the dots as drawn: the list they are drawn from (`minimap._bookmarks`) is read.
- A real server: `e2e/deposits_server_e2e.py` in the team server repo drives this plugin.
- Two live team deposits 100-120 m apart on a first download: merged into one, as the server does for uploads.
