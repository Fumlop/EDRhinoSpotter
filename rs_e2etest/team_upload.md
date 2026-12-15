# E2E: which team bookmarks are uploaded (8.2.2)

Harness: `rs_e2etest/team_upload_e2e.py`. An empty test db (LOCALAPPDATA at `out/<harness>/`), the real
`team.apply`, `yields.regrow`, `yields.TALLY`, `cards.set_depleted` and `UploadCore`, and an HTTP server
on 127.0.0.1 that records each POST. Output: `report.txt`.

## Ways it can fail

- A mark taken off after 40 days on a teammate's bookmark is uploaded (the report of 2026-12-15).
- It comes back: a full download sets the mark again, the next start uploads again.
- Your own bookmark is no longer uploaded when its mark is taken off or it is edited.
- A Depleted mark you set on a teammate's bookmark, or a ton you mine there after a mark, is not uploaded.
- The same bookmark uploaded again in the next round.
- A lost upload_data.json, or another server: every teammate's bookmark uploaded as yours.
- A teammate's Depleted mark (with `depleted_by`) uploaded as yours.

## Checks

1. Own and team bookmark, both depleted 41 d ago, after `regrow()`: only the own one is sent.
2. Full download with the same 41 d old mark, `regrow()` again, 3 times: the teammate's is never sent.
3. Depleted set on a teammate's bookmark: sent once, `depleted` true.
4. A ton mined at a teammate's bookmark depleted 15 d ago: sent once, with `mined_again_at`.
5. Amount edited on a teammate's bookmark: not sent.
6. upload_data.json deleted: own ones and those of 3 and 4 sent, no other teammate's.
7. Access Key changed (another team): no teammate's bookmark is sent.

## Not covered

- Marks of teammates on servers before 1.2.0: no `depleted_by`, so after a lost upload_data.json they
  count as set by you.
- The real team server: its own `e2e/deposits_server_e2e.py`, checks 27 and 32.
