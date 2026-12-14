# E2E: upload checksums keyed by bookmark id

Harness: `rs_e2etest/upload_key_e2e.py`. Output: `rs_e2etest/out/<timestamp>/report.txt`.

## Bug

`upload_data.json` version 2 keyed checksums by `system, body (lat, lon)`. Two
bookmarks at one spot (own #386 Tritium and team #817 Thortveitite,
`Hyades Sector ON-R b5-4, 5 a (67.554092, 19.136801)`) shared a key; one
checksum per key, so one of them was "new" every `NEW_BOOKMARKS_CHECK_INTERVAL`
(1800 s): EDMC log `Uploading 1 bookmarks...` every 30 min with the game off.

## Run

Needs: a live db with two bookmarks on one legacy key (check 0) and a version 2
`upload_data.json` in `%LOCALAPPDATA%\RhinoSpotter`; once the plugin with the fix ran on
the live folder, the file is version 3 and checks 0-2 prove nothing. The code before the
fix is `git show c0f7aaf:rs_core/upload.py` (8.1.2).

Copies the live db and `upload_data.json` (version 2) into the run folder with
sqlite's backup API (read only on the live side), sets `LOCALAPPDATA` there,
and sends to a loopback recorder answering 200.

| # | Check | Fails when |
|---|---|---|
| 0 | the copied data has a legacy key shared by 2+ bookmarks | the live data no longer has the collision: the bug is not reproduced, checks 1 and 3 prove nothing |
| 1 | `rs_core/upload.py` at c0f7aaf (git show) on the same copy: one bookmark new in each of 3 rounds (the pair alternates: 386, 817, 386) | the harness does not reproduce the bug |
| 2 | this branch, round 1: the same set as c0f7aaf's round 1, no more | the migration drops matching checksums: a full re-upload of every bookmark |
| 3 | this branch, rounds 2 and 3: nothing new | the bug |
| 4 | saved file: `version` 3, keys = every bookmark id as a string | keys not ids, file not saved after the migration |
| 5 | a fresh `UploadCore()` from the saved file: nothing new | the in-memory dict differs from the file |
| 6 | `download_rev` of the version 2 file loaded (before a send: the stub URL is another owner) | a full team download after the update |
| 7 | the migration line in the log | the migration not run |
| 8 | `reload_team()` with the worker stopped on the version 2 file: file stays version 2, coordinate keys kept, rev 0; the next check migrates the same as round 1 | `_save_upload_data` writing version 3 with an empty id map: a full re-upload |
| 9 | a bookmark row deleted in the copy: its id gone from `upload_data.json` after the next check and save, nothing new | checksums of deleted bookmarks piling up |

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| the upload worker thread and its 1800 s wait | `_get_new_bookmarks` + `_send_batch` called in rounds | the worker loop itself; covered by `upload_e2e.py` |
| the team server | a loopback recorder, 200 `{"status": "ok"}` | the server's answer to a re-sent team bookmark; no `rev`, so no download in between |
| EDMC `config` | a stub with URL and key | none for the key logic |

## Ways it can still fail

- A bookmark row deleted and imported again gets a new id: sent once more (the
  coordinate key survived that). Rare: `cards` delete, team `unhide`/removal.
