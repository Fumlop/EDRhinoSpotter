# E2E: rigs at most 6 in the plugin (8.2.4)

Harness: `rs_e2etest/rigcap_e2e.py`, a few seconds, no network, no EDMC. LOCALAPPDATA points at
`rs_e2etest/out/rigcap_e2e/`; the db there is built as an 8.2.3 db (schema 2) with bookmarks of
5, 9 and 12 rigs. Output: `report.txt`.

A deposit holds 6 rigs (`deposit.MAX_RIGS`). Up to 8.2.3 the team download kept the higher of local
and server (`rigs = max`), so counts of 7 to 13 sent before team server 2.1.3 stayed on the PC.
8.2.4: the first open caps rows over 6 (schema 3), `write_bookmark` stores at most 6, the team
download compares with the capped value.

## Ways it can fail

- The first open leaves 9 or 12 in the `rigs` column, or caps the column but not `data` (the
  record the UI reads), or touches 5 or None. Check 1.
- The db is not marked schema 3, so the cap runs at every open; or a second open changes rows. Check 2.
- A team deposit with 9 (a server before 2.1.3) makes a bookmark of 9. Check 3.
- The same deposit downloaded again counts as a change each time (9 > 6), so the row is written
  at every download. Check 4.
- A server value under the local one (5 against 6) lowers it: `rigs = max` must stay. Check 5.
- A bookmark saved with 13 (share code, JSON import, any writer) stored as 13. Check 6.
- An own bookmark capped by the first open is not uploaded again, so the server keeps 9 (team
  servers before 2.1.3): its upload checksum must change; bookmarks uploaded before and not capped
  (2-4) must not be sent again. Check 7.

## Not covered

- EDMC around it: the panel and RhinoData show what the db holds; spinboxes already stop at 6.
- A team server sending 9 on a full download after 8.2.4: covered by checks 3-4 (same code path).
