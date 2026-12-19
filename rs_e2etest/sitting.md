# sitting_e2e.py - Location filled in without a landing

`py -3.13 rs_e2etest/headless.py sitting`. One process, LOCALAPPDATA at the run folder (empty db, three
bookmarks written), `main.start` + `main.build`, journal events through `main.journal_entry`, Status.json
written to a scratch journal folder and read by the panel's own 1 s poll.

Report (2026-12-19): "location isnt prefilled even spots are close", the game was started with the Rhino
already standing in the location. Loc was filled on Touchdown and LaunchSRV only.

## Ways it can fail, each checked

1. Game started on the ground 2.1 km from a bookmark of loc 29 (Location event, in the SRV or
   in the landed ship): Loc empty; or with two locations near the farther one.
2. EDMC started later than the game (StartUp event instead): Loc empty.
3. Status.json read before the Location event names the system: looked up once without a system, never again.
   The same while Status.json has the body but no place yet.
4. A number typed before is overwritten.
5. A number deleted by hand comes back a second later.
6. Nearest bookmark over 3 km away: its number is filled in all the same (2.9 and 3.1 km).
7. In flight over the body: filled before landing; or Touchdown does not fill it any more.
8. After Liftoff the number comes back while still low over the same body.
9. The bookmark at 2.1 km has loc 0 (saved without a number): Loc reads 0.

Checks 4 to 9 pass without the change too: they guard what must stay.

## Not covered

- What the game writes to Status.json in the seconds while it loads; the poll reads every second.
