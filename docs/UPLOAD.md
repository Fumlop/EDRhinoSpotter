# Bookmark upload to a team server

Off by default. Sends your bookmarks to a server your team runs, so the team
sees each other's deposits. RhinoSpotter does not run or provide a server.

## Turn it on

EDMC > File > Settings > RhinoSpotter, **Team** in the list at the left:

1. Tick **Share my bookmarks with my team's server** (checked every 30 min). A notice
   lists what is sent.
2. **Server URL (https)**: the address the server's admin gave you, in full.
   For the [team server](https://github.com/Fumlop/EDRhinoSpotterTeamServer) it ends in
   `/submit`: `https://deposits.example.org/submit`; a server on this PC:
   `http://127.0.0.1:9000/submit`. Without `/submit` the server answers 404.
   `http://` is refused except to localhost / 127.0.0.1 / ::1.
3. **Access Key**: the key the admin gave you. It shows as dots; **Show** makes it readable.
4. **Send my CMDR name**: on by default; off sends `commander` as `anonymous`.
5. OK. The first upload starts at once; the panel shows an upload line and,
   while it runs, a progress bar.

## What the panel line says

| Line | Do |
|---|---|
| `Uploading N of M bookmarks` | nothing; the bar below shows progress |
| `N bookmarks uploaded` | nothing |
| `N team bookmarks received` | nothing; they are on the map and cards, spotter as commander |
| `N bookmarks uploaded, M team bookmarks received` | nothing |
| `Team bookmarks not saved - details in the EDMC log` | send the log to the plugin author |
| `Set the upload server URL and access key in Settings` | enter both; nothing runs until then |
| `Set the upload server URL in Settings` | enter the URL |
| `Set the upload access key in Settings` | enter the key |
| `Upload refused - check Access Key in Settings` | fix the key (server answered 401) |
| `Upload server unreachable - check the URL in Settings` | fix the URL, or the server is down |
| `Upload server URL must start with https:// - fix it in Settings` | fix the URL |
| `Upload server offline - Contact owner` | server answered 502 |
| `Upload server busy - tries again in 30 min` | nothing; server answered 429 or 503 |
| `Upload server error - Contact owner` | any other answer; code in the EDMC log |
| `Upload failed - details in the EDMC log` | send the log to whoever runs the server |

A connect error or timeout is tried 3 times, 5 s apart; any other failure
once. Either way the next check (30 min) tries again.

## What is sent

Every 30 min, the bookmarks that are new or changed since their last
successful upload, as `rs_api.bookmarks()` returns them ([API.md](API.md),
Bookmark keys): system, system_address, body, location, latitude, longitude, heading,
planet_radius, material, rigs, density, amount, depleted, depleted_at,
marked_at, updated_at, commander, id, terrain (8.1.0), body_id (8.1.1). The first check after
turning it on sends all of them. After the update to 8.0.0 every bookmark is sent once more
(`system_address` joined the checksum), after 8.1.0 again (`terrain`), after 8.1.2 again
(`body_id`; the team server matches the same deposit, no duplicates).

"Changed" is a checksum over system, body, material, location, latitude,
longitude, rigs, density, amount, depleted, depleted_at, mined_again_at, marked_at, terrain, body_id, kept in
`%LOCALAPPDATA%\RhinoSpotter\upload_data.json` (Linux:
`$XDG_DATA_HOME/RhinoSpotter`). Delete that file to send everything again.
One checksum per bookmark id (file version 3, 8.2.0; before: per system, body, latitude,
longitude, which two materials at one spot shared). A downgrade below 8.2.0 sends every
bookmark once more and downloads every team deposit again.
A team bookmark (one the download made, `team` true) counts only amount, depleted,
depleted_at and mined_again_at: a Depleted mark set on it goes up, an edit of rigs,
density, terrain or note does not (the server takes those from the spotter only).
`terrain` is `flat`, `hills` or `rough` (8.2.3). Team server 2.1.2 stores any word of 1 to 10 letters a-z,
up to 2.1.1 only `flat` and `hills`, `rough` as not set. The checksum stays: a bookmark sent as `rough`
to an older server goes up again only after an edit. A downloaded terrain the plugin does not know is skipped,
the bookmark is taken.
From 8.2.2 it goes up only when you mined there after a Depleted mark, or set the Depleted mark
yourself. Not when the plugin takes a mark off after 40 days: team server 2.0.0 does that itself.

## Server contract

A server to start from: [EDRhinoSpotterTeamServer](https://github.com/Fumlop/EDRhinoSpotterTeamServer).

One request per 50 bookmarks:

```
POST <Server URL>
Content-Type: application/json

{"access_key": "<Access Key or upload token>", "deposits": [<bookmark>, ...]}
```

Upload token (optional, 8.0.0): a 200 body with `"upload_token"` and
`"expires"` (ISO 8601) gives the plugin a key to send instead of the Access
Key until it expires. It is kept in `upload_data.json` with the URL and Access
Key it belongs to; a change of either drops it. A 401 to a token: the plugin
drops it and resends the same batch once with the Access Key. A server that
sends no token gets the Access Key on every request.

Team download (optional, 8.0.0): a 200 body with `"rev"` (int) tells the
plugin the server has downloads. After its uploads, each check then sends
`{"access_key", "deposits": [], "after": <rev>}` until `"more"` is false
(50 POSTs at most) and stores the last `"rev"` in `upload_data.json`. The
answer's `"deposits"` hold `system`, `system_address`, `body`, `material`, `location`,
`latitude`, `longitude`, `planet_radius`, `rigs`, `density`, `amount`,
`depleted`, `depleted_at`, `marked_at`, `spotted_by`; from team server 1.2.0 also `id`, `terrain`,
`depleted_by` and, because 8.1.0 asks with `"features": ["deleted"]`, deleted deposits with
`"deleted": true`; from team server 1.5.0 also `body_id`. Unknown deposit: new bookmark, `team` true, commander = `spotted_by`
(`@Team` when missing or over 64 characters), `server_id` = `id`. Known one (same body + material within
120 m (100 m up to 8.2.4); a deposit without `planet_radius` is measured with the radius of a bookmark on that body
(8.2.1), with none the same lat/lon to 4 decimals): depleted set; cleared when `mined_again_at` is newer than the local mark; amount taken unless depleted, rigs =
max; `server_id`, `depleted_by` taken; a missing `system_address` or `body_id` (8.1.2) or `planet_radius` (8.2.1) filled; `terrain` replaced on team bookmarks only. A deposit that fails the share-code checks (material, ranges) is skipped
and counted in the log. Downloaded bookmarks are not uploaded back until
a Depleted mark on them changes here.

Own and team bookmark of one deposit (8.2.5; same body + material within 120 m, e.g. after the server's
`dedupe` deleted your deposit and kept a teammate's): yours is passive: not shown, not counted, no tons; a
download writes only its own deposit (same `server_id`) into it. It stays in the database and in `rs_api.bookmarks()`, is uploaded as before, and is back once the team
bookmark is deleted or flagged `deleted_on_server`.

Deleted on the server (8.1.0): a known bookmark gets `deleted_on_server`; it moves to the end of its
location, dimmed, the location line says "N deleted on server", the card says so; Guide still works.
Settings "Remove those deleted on the server" asks with the count, then deletes the flagged team
bookmarks. An unknown deleted deposit makes no bookmark; one near a bookmark with another `server_id`
(a deleted duplicate) changes nothing (8.2.5).

Hide list (8.1.0): deleting a bookmark that has a `server_id` keeps that id (db `meta` row `team_hidden`);
its deposit is not downloaded again. Settings "Load team bookmarks again" empties the list and downloads
from rev 0. After the update to 8.1.0 the plugin downloads from rev 0 once (`upload_data.json` version 2)
to fill `server_id`, `terrain` and `depleted_by` on bookmarks it has. No `"rev"`: no download requests. With nothing to upload and no
`"rev"` seen yet, the plugin sends one empty batch per EDMC start to ask.

| Answer | Plugin |
|---|---|
| 200 | marks the bookmarks sent; keeps `upload_token` / `expires`, downloads when `rev` is there |
| 401 | "check Access Key" |
| 502 | "server offline" |
| 429, 503 | "server busy"; next check in 30 min |
| other | "server error"; code and first 200 chars of the body to the log |

Timeout 20 s. The same bookmark can arrive again after an edit; key it on
`system`, `body`, `latitude`, `longitude` or on `id` + `commander`.
