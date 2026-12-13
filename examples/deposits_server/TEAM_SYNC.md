# Team server: robust example + download (7.4.0)

Branch: `2026-12-11/deposits-server` (base for vScourge's PRs, see #46).
Done: a team of 2+ commanders sees each other's deposits in RhinoData via the
example server, on defaults, with no duplicate rows and no stuck batches.

## Todo

### A. Example server robustness (examples/deposits_server)
- [x] Restore `rs_uicheck/out/` in .gitignore (5aa9dd0)
- [ ] One row per deposit (body + material within 100 m); first uploader = `spotted_by`; later uploads update shared state only (Q2, Q3a)
- [ ] Store `heading`, `planet_radius`, `updated_at`
- [ ] Per-entry validation: bad entry skipped + logged, rest of the batch of 50 stored
- [ ] Bad date -> skipped entry, not a 500
- [ ] One db session per request, rollback on error; drop module-level ORM cache
- [ ] Refuse keys with `active` = False
- [ ] Server stamps `received_at`; "newest" uses it, not client clocks
- [ ] Remove dead `import_deposits()` block and `print(DB_FILEPATH)`

### B. Example server usability
- [ ] One CLI: `init` (refuses existing db without `--force`), `add NAME` (prints key), `list`, `disable NAME`
- [ ] `GET /health`
- [ ] `requirements.txt`
- [ ] Doc typos (Uvicord, MySQL), link from docs/UPLOAD.md

### C. Download (server)
Load: one cheap request per client per 30 min, empty most of the time.
- [ ] `rev` integer per deposit, raised on every change (insert, update, 40-day reactivation, admin delete)
- [ ] `GET /deposits?after=<rev>`, key-protected: changed deposits + `spotted_by` + current max `rev`; admin deletes as tombstones
- [ ] `POST /submit` with `after=<rev>` returns the same changes in its 200 body: upload + download in one request (old clients ignore the body)
- [ ] First sync paged: 500 deposits per page
- [ ] gzip (FastAPI GZipMiddleware)
- [ ] CLI `delete ID` and `set ID FIELD VALUE` (key fields) for the admin
- [ ] Spotter's uploads may change key fields; others' uploads: key fields ignored
- [ ] Contract in docs/UPLOAD.md
- Estimate, unmeasured: 20 clients = 40 requests/h; 10,000 deposits = about 3 MB JSON, about 0.5 MB gzip, once

### D. Download (plugin)
- [ ] Pull with the existing 30 min upload tick, + random 0-5 min offset per client; store last `rev`
- [ ] Failure: no retry loop, wait for the next tick
- [ ] Import teammates' bookmarks via the `share.take` path, tagged with commander
- [ ] Downloaded deposit matching an own bookmark (100 m): merge shared state, no second bookmark
- [ ] Card: "spotted by CMDR X"; "depleted by CMDR X, <time>"
- [ ] Panel line for download state + failures (DAU rule: says what to do)
- [ ] E2E in rs_e2etest/: local server on 127.0.0.1, two test dbs, upload -> download -> edit -> re-download

### E. Finish
- [ ] 3 decision-judge reviews, test-judge after E2E
- [ ] CHANGELOG 7.4.0, delete this plan

## Principle

Local SQLite belongs to the user: anything can be edited or deleted there, no locks.
The server db belongs to the team: the server alone decides what an upload may
change (3a, 3b, 10); no upload deletes (9).
Key fields (position, material, density, terrain, rigs): changed on the server only by
the spotter's uploads or the admin. Shared state (depleted, amount): any member, under 3a/3b.

## Questions

| # | Question | Answer |
|---|---|---|
| 1 | Who owns a deposit? | Nobody. One record per deposit; the first uploader is shown as "spotted by CMDR X". |
| 2 | Same deposit uploaded by a second commander? | No new record. Match: same body + material within 100 m. It updates the shared state only; "spotted by" stays. |
| 3 | Depleted from a teammate? | Shared state. Newest report wins, by server `received_at`. Card: "depleted by CMDR X, <time>". |
| 3a | Which fields can a later upload update? | `depleted` / `depleted_at` and `amount`: newest `received_at` wins. Everything else (rigs, density, position, material, terrain) stays the spotter's. |
| 3b | Who can take a depleted deposit back to active? | Only an upload with mined tons (`yield` > 0) at that spot after `depleted_at`. A manual "Set active" with 0 t stays local. Marking depleted: manual only ("Mark depleted" / Edit Amount Depleted), never set from tons or by the server. |
| 4 | Team depleted mark expires after days? | Yes, on the server: back to active 40 days after `depleted_at` at the latest; earlier only via 3b (mined tons). Local `regrow()` (rs_core/yields.py) does not upload as "active". |
| 5 | Push from server? | No. EDMC takes no incoming connections; plugin pulls. |
| 6 | Dupes on the server: example dedupes or doc note? | Open - asked vScourge on #46 (a or b). |
| 7 | Teammates' bookmarks editable or read-only? | Locally fully editable (Principle). Uploads of them go through the server rules 3a/3b/10; edits the server does not take stay local. A download does not overwrite local terrain or note. Delete: local only (see 9). |
| 8 | Download on by default once upload is on, or own tick box? | Own tick box "Show team deposits", default on, under the upload settings; only active while upload is on. |
| 9 | Teammate deletes a bookmark: remove it here too? | No. Delete in the plugin is local only; a deleted team deposit goes on a local hide list so the next download does not bring it back. No upload ever deletes on the server. Only the server admin deletes a deposit (CLI `delete ID`); next download removes it on every client. |
| 10 | Notes (#45) and terrain uploaded? | Terrain yes, spotter's field: only uploads from `spotted_by` set or change it on the server, others ignored there (add to upload format, API.md). Locally anyone can change it; a download fills it only while the local value is unset, never overwrites a local choice. Note no: local only, as in Share bookmark. |
| 13 | Server has newer depleted / amount / rigs than the local copy? | Depleted, amount: download overwrites. Rigs: max(local, server) when the bookmark already exists. No conflict tracking. Terrain and note: see 10 / 7. |
| 11 | Plugin work (D) in 7.4.0 or after vScourge's server PRs land? | Open |
| 12 | `anonymous` commander vs key-bound name on the server? | Open - server ignores the sent name today |
