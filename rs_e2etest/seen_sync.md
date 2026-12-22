# seen_sync_e2e.py - seen materials up and down through a real team server (8.7.3, server 2.5.2)

`py -3.13 rs_e2etest/seen_sync_e2e.py`, no screen, no network, about 2 min.
Server: the team server repo (`SERVER_DIR`, default `D:\Apps\EDRhinoSpotterTeamServer`, its `.venv`),
uvicorn on a copy of a Lightsail db (`SEEN_SYNC_SERVER_DB`, default the newest
`lab/seen-sync/lightsail-*.db`). Fetch one, read only on the server (from the server repo, Git Bash):

    ssh -i LightsailDefaultKey-eu-west-1.pem ec2-user@<LIGHTSAIL_IP> "sudo runuser -u deposits -- \
      /opt/deposits_server/current/.venv/bin/python -c \"import sqlite3; \
      s=sqlite3.connect('file:/var/lib/deposits_server/ed_deposits.db?mode=ro', uri=True); \
      d=sqlite3.connect('/tmp/rs_copy.db'); s.backup(d)\" && sudo chmod 644 /tmp/rs_copy.db"
    scp -i LightsailDefaultKey-eu-west-1.pem ec2-user@<LIGHTSAIL_IP>:/tmp/rs_copy.db \
      <plugin>/lab/seen-sync/lightsail-<YYYYMMDD>.db
    ssh -i LightsailDefaultKey-eu-west-1.pem ec2-user@<LIGHTSAIL_IP> "sudo rm -f /tmp/rs_copy.db"

The copy is upgraded (`deposits_cli.py upgrade`) to the checkout's db version first.
Commanders: A = `Grumlop` (the live db's own commander, his key from the copy), with a copy of the live
db and of the live `upload_data.json` (deposit checksums kept: an existing user updating; seen
and map revs and checksums taken out, as before 8.7.3);
B = `E2E Bob` (made by `deposits_cli.py add`), with a copy of the oldest db backup (schema 2, no
`seen` table) and no `upload_data.json`.
Each plugin round is a child process (`--child`) with `LOCALAPPDATA` on its own folder, running one
loop of the real `UploadCore` worker thread (`_wake.wait` returns after the first round).
Edits are `rs_core.seen.put` on the copy, as the Add location window's Save does. Counts come
from the copies (118 seen locations on 2026-12-22). SEEN_PER_DAY is A's row count + 100 until
check 10 restarts the server with 100,000.
Writes `report.txt`, `server.log`, one plugin log per round.

## Ways it can fail, each checked

- Schema: the live db not at 6 with `seen_by`, rows lost; the schema 2 backup not given table
  `seen` with `seen_by` at 6 (1).
- A's first round: seen not sent (no `"seen_owner"` feature, wrong order), not every set, rows on
  the server other than the db's materials; bookmarks sent again (checksums kept) (2).
- B's first round: A's sets not downloaded, wrong materials, `seen_by` not `Grumlop`; B's own set
  at one of A's locations kept or stored on the server (3).
- The note leaves A's PC: B's row gets it, or A loses it (3b).
- A's second round: seen sent again with nothing changed; A's own rows touched by the `mine`
  download (4).
- B edits A's location: stored on the server, or B keeps its own set after the round (server wins
  via the full download after `skipped`) (5).
- A drops one material and adds one: B does not follow, or loses A's other materials (6).
- B notes a new location: not on the server as B's; A does not get it with `seen_by` `E2E Bob` (7).
- A unticks all at a location: `[]` not sent, rows not deleted on the server, B keeps the row (8);
  the freed location not taken by the next uploader (8b).
- A's db lost beside the old `upload_data.json`: a `[]` sent for every set uploaded before, deleting
  them on the server (11).
- A refused seen batch (429) marked as sent, so never sent again; not sent once the server takes
  it (10).
- Status line without the seen counts (2, 3, 10).
- A plugin or server exception, or an ERROR other than the 429, in a round log or the server's
  logs (9).

## Replaced, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| EDMC config | dict stub with URL, key, upload on | Settings dialog writing them |
| 30 min check interval | one worker loop per child process | two loops in one process |
| Add location window | `seen.put` | the window's Save (seen_e2e.py) |
| Lightsail | its db copy under the branch's server code | nginx, TLS, the deployed release |

## Not covered

- RhinoData drawing a team seen row (same rows as own; seen_e2e.py draws them).
- A commander deleted on the server: their rows keep the location (manual, by the admin).
