# E2E: team server (github.com/Fumlop/EDRhinoSpotterTeamServer), plugin 8.0.0

Harness: `rs_e2etest/deposits_server_e2e.py`, run with the plugin's Python.
Server side: a checkout in `rs_e2etest/teamserver` (gitignored; `TEAMSERVER_DIR` for another) with its venv (`.venv`,
`pip install -r requirements.txt`), real `uvicorn` on 127.0.0.1, real
`deposits_cli.py`, `DEPOSITS_DB` in the run folder. Client side: the real
`rs_core.upload.UploadCore` on a copy of the live db (LOCALAPPDATA = run
folder), EDMC's `config` stood in by a dict. Old schema: the pre-8.0.0 example
(`git show 13fa24c:examples/deposits_server/*`) run as shipped.
Output: `rs_e2etest/out/<timestamp>/report.txt`, `server.log`, `upload.log`.

## Ways it can fail

- `init` on an existing db drops the team's data (old `create_tables.py` did).
- `upgrade` on the old db: columns not added, the server then 500s on every
  submit; data lost without a backup; duplicates left; rows without `rev`.
- The old commander key stops working after the upgrade.
- Same deposit uploaded again (edit, resend, a teammate): a second row.
- A teammate's upload moves the spotter's position, rigs or density, or takes
  over "spotted by".
- A teammate's depleted mark not stored; a later "not depleted" upload clears it.
- `rev` not raised on a change, raised on an unchanged resend, or two rows
  with one `rev` under concurrent posts.
- One bad entry (bad date, missing field, wrong type) 400s or 500s the whole
  batch of 50; the plugin then resends the good 49 forever.
- A disabled key still accepted; an unknown key not 401 (the plugin's
  "check Access Key" line depends on 401).
- A db error leaves a half-written batch (no rollback); a module-level ORM
  cache hands out objects of a closed session on the next request.
- Upload token: not stored by the plugin, never used, renewed by itself (a stolen one
  would never expire), an expired one leaves the plugin stuck on 401, a disabled
  commander's token still accepted; token rows piling up per request; an old plugin (access key only) refused.
- Download: pages lost or stopped early, a teammate's deposit duplicated next
  to an own bookmark, downloads sent back as uploads, depleted not reaching the
  spotter's PC, deposits without radius dropped, a replaced server db (rev
  reset) never downloading again, a commander without bookmarks never asking.
- Plausibility: non-surface materials or impossible dates stored; one key
  filling the db; no backup, or backups piling up without end.
- Hostile input: an inf radius breaking every download, chunked framing past
  the body limit, names that are folder steps or carry control characters,
  integers that overflow SQLite, the API docs open, keys printed by `list`.
- Unknown keys in an entry (`heading`, `terrain`, `system_address`) refused.
- `/health` missing or needing a key.
- A flood from one key, huge batches or bodies exhaust the server (no limits).
- Live db or live upload data touched.

## Isolation: what is replaced, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| Cloudflare tunnel, https | http on 127.0.0.1 (the plugin allows http only to loopback) | TLS, tunnel timeouts, Cloudflare 502/524 |
| EDMC config | a dict with `get_str` / `get_bool` / `set` | EDMC type coercion |
| two commanders on two PCs | one process, a new `UploadCore` per commander on the same bookmark copy, `upload_data.json` deleted between | commanders whose bookmarks differ by a few m for one deposit; clock skew |
| vScourge's live `ed_deposits.db` | a db written by the old example code with duplicates posted through the old `/submit` | rows his private importer wrote; a schema he changed by hand |
| several uvicorn workers | one worker | `WRITE_LOCK` is per process: two workers can hand out one `rev` twice |

## Checks

1. Old example: `create_tables.py`, `add_new_commander.py`, old server,
   one bookmark posted 3 times plus one other: 4 rows (the bug).
2. The new server on the old db exits and names `deposits_cli.py upgrade`.
   `deposits_cli.py upgrade`: backup in `backups/` holding the 4 old rows, `planet_radius` and `rev` added,
   2 rows left, every row a distinct `rev`; the old key accepted by the new server;
   a second `upgrade` changes no `rev`.
3. `init` on that db refuses (exit != 0, rows still there); `init --force` on
   a new path creates the lookups.
4. CLI `add` Alice, Bob, Carol prints 64-hex keys; `disable` Carol; `list`
   shows it.
5. `/health` 200 without a key.
6. Alice's plugin uploads the live bookmark copy in batches of 50: panel
   status "N bookmarks uploaded"; every bookmark has a row on the same body +
   material within 100 m; no two rows of one body + material within 100 m;
   every row spotted by Alice; revs distinct.
7. Alice resends everything (upload_data.json deleted): row count and
   max(rev) unchanged.
8. Bob uploads the same bookmarks: row count unchanged, spotter still Alice.
9. Bob marks X depleted, changes Y's rigs and density and moves it 50 m,
   uploads: X depleted with a new rev; Y's rigs, density, position and rev
   unchanged; no new row.
10. Alice (spotter) uploads Y: rigs and density stored, position kept, new rev;
    Z's amount-only change stored, new rev; X as not depleted stays depleted;
    max rev + 2 exactly.
11. Carol (disabled): plugin line "Upload refused - check Access Key in Settings".
12. Raw POST of 4 entries: one with a bad date, one missing `latitude`, one with
    `depleted` "yes", one good with unknown keys: 200, skipped 3, the good one
    stored; the server log names each skipped entry and its reason.
13. 2 threads x 20 new deposits posted at once: 40 rows, 40 distinct revs.
14. Live db and live `upload_data.json` untouched.
15. A SQLite trigger aborts the second insert of a 2-entry batch: 500, neither
    row nor body stored; trigger dropped, the first entry again: 200, new 1
    (no stale object from the failed session). Server log: that one traceback.
16. Flood limits: 51 entries -> 413, nothing stored; a 300 KB body -> 413;
    Dave: 121 requests in 60 s -> 120 x 200, the 121st 429 (the 413s are
    refused before the key check and not counted); Alice still 200; an
    unknown key still 401.
17. Upload token (8.0.0): Alice's first plugin upload sends the access key,
    the answer's `upload_token` (64 hex) and `expires` land in
    `upload_data.json`; Bob's upload with his file kept goes in with his token.
    Next upload: token sent, no new one. Server sets it to 3 days left: still
    accepted, not renewed. Expired: 401, the plugin resends with the
    access key in the same round, stored, new token. An old plugin's request
    (access key only): 200 with a token in the answer; 1 token row per
    commander. Bob disabled: the plugin's stored token refused, then his key,
    panel says check the Access Key.
18. Download (8.0.0): Erin's PC (own db with 1 Monazite bookmark, own
    `upload_data.json`): one round uploads hers and pages every surface
    deposit down (200 a page); harness entries in Painite refused and counted
    in the log; spotter as commander; deposits without radius imported.
    Second round: nothing sent back, no download, stored rev = server top.
    Stored rev set to 10^9 (server db replaced): plugin downloads from 0, no
    duplicates. Alice's pull adds only Erin's bookmark.
    Frank (empty db, no bookmarks): one empty POST asks, every surface deposit down. Erin marks one of Alice's
    depleted: server row depleted, spotter Alice; Alice's next round marks her
    own bookmark depleted, no second one. `after` above the top rev: from 0;
    `after` "5": 400; the answer is gzip.
19. Hostile input (8.0.0 review): `planet_radius` 1e999 stored without
    radius, downloads still 200; `..`, a newline name, rigs 100, location
    10^20, a year-1 date: each skipped, batch 200; `after` 2^63: 400;
    Content-Length plus `Transfer-Encoding: chunked`: refused; `/docs` and
    `/openapi.json` 404; `list` prints no full key.
20. Fuzz (seed 20261213): 110 requests with Frank's key, 0-5 entries each,
    1-4 fields per entry deleted or set to junk (huge ints, inf-range floats,
    control/bidi strings, lists, dicts, bad dates), sometimes a junk `after`;
    100 junk bodies (invalid JSON, wrong shapes, random bytes). No 500, the
    server answers `/health`, no new ERROR line in its log.
21. Plausibility (8.0.0): Painite (not a surface material), a 2010 date, a
    2030 depleted date: skipped with the reason. Times without offset are UTC:
    +20 h kept, +30 h skipped; +30 h local written with +14:00 (+16 h UTC) kept. Server start writes a backup
    to `backups/`; `cli backup` x15 keeps the newest 14, each a readable db.
    250 fresh deposits of Frank's in 24 h (inserted by the harness): his next
    fresh new one 429; a new one marked 12 days ago (backlog) 200, new 1, nothing stored, the log names it; a resend of one of his known
    deposits still 200 with new 0. The server's MATERIALS list equals
    rs_core/spotmark.MATERIALS.
22. system_address (8.0.0): same body name and spot with address 111 and
    222 are two deposits; the same upload without an address adds none. An
    address sent later fills a stored row, raises rev and comes down in the
    download. 2^63 stores the entry without an address. The db upgraded in
    step 2 has the column.
23. Mined again (8.0.0): Gina's deposit depleted 12-01; Frank (not the
    spotter) sends depleted false with mined_again_at 12-05: active, the
    download carries it. Gina's old 12-01 mark again: stays active. A new mark
    12-10, then depleted false without mined_again_at or with 12-08: stays
    depleted.
24. Admin settings (8.0.0): a .env (DEPOSITS_ENV) with MAX_BATCH=2,
    `PAGE = 7`, TOKEN_DAYS="3", BACKUPS_KEPT= gives 2 / 3, PAGE=9 from the
    environment wins, empty and missing keys keep their defaults;
    RATE_PER_MIN=lots stops the start with a message naming the key.

Server Python: `DEPOSITS_VPY=<python.exe>` runs the server and CLI with another venv
(3.14: 101/101, out/20261213-135856).
25. Update (team server 1.0.0): a fake release site (local, TEAMSERVER_RELEASES)
    says v9.9.9. A copy of the server started with run_server.bat writes
    server.pid and logs 'update available: v9.9.9'; `deposits_update.py check`
    exits 0. update.bat stops it, copies the 9.9.9 files (VERSION, NEW.txt),
    keeps .env and the db, skips a '..' zip entry, runs install.bat and starts
    it again: /health 200 on the same port, a new pid. No test run calls GitHub.
