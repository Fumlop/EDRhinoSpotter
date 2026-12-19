# E2E: rigs at most 6 in the plugin (8.2.4)

Harness: `rs_e2etest/rigcap_e2e.py`, a few seconds, no network, no EDMC. LOCALAPPDATA points at
`rs_e2etest/out/rigcap_e2e/`; the db there is built as an 8.2.3 db (schema 2) with team bookmarks
of 9 and 12 rigs and an own one of 5. Output: `report.txt`.

A deposit holds 6 rigs (`deposit.MAX_RIGS`). Up to 8.2.3 the team download kept the higher of
local and server (`rigs = max`), so counts of 7 to 13 sent before team server 2.1.3 stayed on the PC.
8.2.4: no database migration. The team download sets a bookmark over 6 to 6 when its deposit comes
again (team server 2.1.3 gave the 64 capped deposits new revs); `write_bookmark` stores at most 6.

## Ways it can fail

- Opening an 8.2.3 db changes it (schema bump, rows rewritten) or leaves a transaction open, so the
  caller's `BEGIN` (migrate.run) raises. Check 1.
- The capped deposit downloaded again (6 from server 2.1.3) leaves the local 9 or 12. Check 2.
- A new team deposit with 9 (a server before 2.1.3) makes a bookmark of 9. Check 3.
- The same 9 downloaded again counts as a change each time, so the row is written at every
  download. Check 4.
- A server value under the local one (5 against 6) lowers it: `rigs = max` must stay. Check 5.
- A bookmark saved with 13 (share code, import, any writer) stored as 13. Check 6.
- A team bookmark lowered to 6 is uploaded (the server ignores a teammate's rigs; the team
  checksum has no rigs). Check 7.

## Not covered

- A plugin that already took the 64 capped revs with 8.2.3 (download_rev past them): its 9 stays
  until "Load team bookmarks again" (full download). Accepted, no migration.
- EDMC around it: the panel and RhinoData show what the db holds; spinboxes already stop at 6.
