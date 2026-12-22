# teammaps_e2e.py - team maps up and down through a real team server (9.0.0, server 2.6.0)

`py -3.13 rs_e2etest/teammaps_e2e.py`, no screen, no network, about 3 min.
Server: the team server repo (`SERVER_DIR`, default `D:\Apps\EDRhinoSpotterTeamServer`, its `.venv`),
uvicorn from its checkout on a fresh db (`deposits_cli.py add`), and tag `v2.5.2` unpacked by
`git archive` for the old-server check.

Made-up bookmarks as the live db holds them (density and amount left out: the server skips a
deposit whose density is not a string, check 13 reads that).
Commanders: A = `E2E Ada`, B = `E2E Bob`, each a plugin with `LOCALAPPDATA` on its own folder.
A has a copy of the live db (104 maps on 48 bodies on 2026-12-22, read only, `sqlite3.backup`) plus
made-up maps on `E2E Mapvale 2 a` / `2 b`; B has a fresh db with made-up maps there only.
Made-up data: system `E2E Mapvale`, address 9000000001, radius 1,500 km, bookmarks at loc 3 and 4.
Each plugin round is a child process (`--child`) running one loop of the real `UploadCore` worker
(as seen_sync_e2e). Map edits are `coverstore.save` of a `Coverage.to_dict`, as the minimap writes.
Painted ground is read through `teammaps.maps` + `Coverage.from_dict`, as RhinoData and the minimap
read it. Writes `report.txt`, `server.log`, one plugin log per round.

## Ways it can fail, each checked

- Schema: a schema 5 db not given table `team_maps` (6); maps or seen rows lost (1).
- Old server (2.5.2, no `"maps"` feature): map sets sent, a map rev kept, a round failing, the
  status line other than before (2).
- A's first round: a map body not sent, sent twice, or under the wrong system name; points other
  than the own `stamps` of that body's maps; a centre at a location neither the body's bookmarks
  nor its map name; over 50 sets or 200,000 B of JSON in one POST (plugin log); status without
  "maps uploaded" (3).
- A's second round, nothing changed: a set sent again (4).
- B's first round: A's sets not stored in `team_maps`, A's own (`mine`) stored as team; B's map
  on `2 a` not painting A's ground; `2 b` (B has no map there) not shown as a map from A's points
  with A's centre and border, radius from the team bookmarks; status without "team maps
  received" (5).
- B's upload: B's points that A's earlier set (lower `first_rev`) covers sent anyway; B's local
  `stamps` changed by it; B's centre at A's location 3 claimed (6).
- Same location, both claim in one round: the server keeps the first, the second commander's
  plugin claims again next round, or does not take the owner's centre and border (7).
- A drives more on `2 a` (over B's points): the set not sent again, or other sets with it; B does
  not get it; B's set, now covered whole by A's earlier one, sent (as `[]` or at all: only the
  admin deletes a set); B's local `stamps` changed (8).
- A's db without its `2 b` map (restored, no map is deleted by hand): a `[]` sent, the server set
  deleted (9).
- A's `2 a` set deleted on the server: B keeps A's row; B's set not sent whole again, or without
  its now free claim at loc 3 (9).
- Driving onto team-only ground (`coverage.follow` with `saved=teammaps.maps`): the team map not
  picked; the first save named like the team map, not `map N`; team points written into `stamps`
  (10).
- B drives on over A's ground (map read through `teammaps.maps`, as the minimap): the points
  not kept because team ground was painted first; A's centre and border saved as B's; the
  points A covers uploaded (14).
- Ctrl+Alt+Z on a map showing a teammate's frame: the teammate's border kept as the own one,
  own points outside it dropped (15).
- Server URL changed (a key change takes the same path: both make the owner id): old team maps
  kept, map rev and map checksums kept (11).
- Reload team: the next round does not download every set again (12).
- A plugin or server exception, or an ERROR, in a round log or the server's logs (13).

## Replaced, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| EDMC config | dict stub with URL, key, upload on | Settings dialog writing them |
| 30 min check interval | one worker loop per child process | two loops in one process |
| A teammate uploading between B's download and upload | a POST inside B's child (`race:`) | real timing between two PCs |
| The admin deleting A's set | a direct POST of `[]` with A's key (2.6.0 has no admin page for map sets) | the admin page |
| Minimap driving | `coverstore.save` of a made-up `Coverage`; `coverage.follow` in check 10 | the tk minimap's save timing |
| RhinoData drawing | painted pixels of `Coverage.from_dict(teammaps.maps(...))` | the card picture itself |
| Lightsail | the server checkout on a fresh db | nginx, TLS, the deployed release |

## Not covered

- `"maps_after"` to server 2.5.2: gated on `"maps"` in `features` (`_pull`); the old server
  ignores unknown keys, check 2 sees no map rev and no map sets.
- A set the server refuses (`map_counts` `skipped`, e.g. a PC clock over 24 h ahead): logged,
  counted out of "maps uploaded", its checksum kept, sent again when it changes. No run makes
  one: `saved_at` is the PC clock at upload.
- A commander disabled or deleted by the admin keeps their centre on teammates' maps: plugins
  that downloaded the set still show it and claim nothing there (server 2.6.0 sends no change).

- A map already open in the minimap does not take team ground that arrives meanwhile; it does
  at the next load (body change, EDMC restart).
- A body with no own map and no team bookmark (no radius): team ground there is not shown.
