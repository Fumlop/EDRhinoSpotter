# Changelog

## 9.6.0

**Changed**

- Bookmark Material menu (panel, RhinoData's copy, Ctrl+Alt+X window): only the picked materials with a `mining_sheet.json` pct above 0 on the ground of the body under the ship (`spotmark.body_here`; ground from a `Scan` line, Spansh or the cached system, `bodies.Register.ground`). The material in the box stays offered. In space, on a body of unknown ground, or when none of the picked materials is found on that ground (a held material that is not picked does not count), the whole pick is offered as before. Refilled by the 1 s Status.json poll when the ground changes (`main._track_ground`). The RhinoData material picker and the Edit dialog are not filtered.

**Tests**

- `matground_e2e.py` 11/11. Controls in `out/matground_control/`: with `rs_ui/main.py` at 9.5.0 5 FAIL; with a held, unpicked material counted as a match, check 10 fails (menu `['Gold']`). `markkey_e2e.py` 37/37, `terrain_e2e.py` 21/21, `gear_e2e.py`, `scanpanel_e2e.py` 60/60, `standalone_e2e.py` 104/104, `letters_e2e.py` pass (one earlier run lost keyboard focus), pytest 511.

## 9.5.0

**Added**

- Standalone: Settings, Follow commander (PR #97, Agoknee). A menu of the commanders in the 50 newest journals; "Any (newest journal)" is the default and works as before. With one picked, another commander logged in for a while (a carrier jump) is not followed. Kept as `rhinospotter_commander` in `standalone.json`. The commanders are read on a thread; the journal folder is listed with `os.scandir` (a poll over 4064 journals 0.02 s, was 0.25 s).
- Follow commander, after the review: part 02+ of a long session (`Continued`, then a `Fileheader` with `part` 2 and no `Commander`) counts as the commander of its part 01; without it the tail stayed on part 01. A tail started on part 02+ takes that commander as `cmdr`, so the ship hold and bookmarks are theirs. While the picked commander has no journal in the folder, the RhinoData status line says "Waiting for <commander> to log in. To follow someone else: Settings, Follow commander." (`scan.waiting`), also before any body is listed.

**Fixed**

- Minimap cargo row: the ship's hold is saved per commander, key `rhinospotter_ship_holds` (PR #96, Agoknee). One saved hold served every commander: after a login in the SRV the row showed another commander's ship and added transfers to it (77 t in a 16 t hold). The old `rhinospotter_ship_hold` is not carried over: a commander who logs in while in the SRV sees no ship side until the next DockSRV.
- RhinoData: a redraw asked for while the window draws waits until it is built (PR #96). An `open_scan()` run by `_show_card`'s idle tasks destroyed the card being measured ("bad window path name", the rest of `journal_entry` skipped).
- Standalone: the ship's hold is read from the journal lines before the start (PR #96). Started after the login it showed the last saved hold (0 t free on an empty 1088 t).

**Tests**

- `standalone_e2e.py` 104/104: 10b (redraw during a draw, 2 builds), 19 (Follow commander, with parts 02/03, the other commander's part 02, a start on part 03, the waiting line with and without bodies), 20 (hold from the lines before the start). With the part-02 start and the empty-state line reverted, those 2 checks fail (102/104). `fold_e2e.py` 43/43, `railfold_e2e.py` 19/19, pytest 511. `resize_e2e.py` 7/8: check 4 (one `_draw` per resize burst) gives 3 draws on 9.4.0 as well.

## 9.4.0

**Removed**

- Rig planner: Ctrl+Alt+R (drive the border, rigs planned 80 m apart) and Ctrl+Alt+P (next rig) are gone, with `!rs trace` / `!rs placed`. The rig radar stays as it was. `rs_core/rigplan.py`, `rs_ui/tracelog.py` deleted; `SPACING_M` (80 m) moved to `rs_core/rigscope.py`. The guide overlay drops the rig-only `hold`, `arrive_m` and `caption` target keys.

**Changed**

- Minimap key rows: Ctrl+Alt+L Add location takes the place of Plan rigs beside Zoom. README minimap pictures re-rendered.

**Tests**

- `rigtrace_e2e.py` split: the planner checks deleted with the planner; rig radar layout (R1-R4), window mode (W1, W2) and key rows (M1-M5, now X D Z B M L) kept in `radarkeys_e2e.py` (premise `radarkeys.md`), plus K1/K2: no planner key in Settings or chat, and F8: the guide arrow's distance text. 16/16. `hotkey_e2e.py` 100/100 (check 1 now expects Ctrl+Alt+R / P off the defaults), `rigradar_e2e.py` 56/56, `framed_e2e.py` 33/33, pytest 511.

## 9.3.0

**Changed**

- Add location window: only the materials found on the body's kind of ground get a chip (6 on an Icy World, 19 on a Metal-Rich World, 25 on a Rocky World, of 37), A-Z, from the mining sheet. A material already stored at that location keeps its chip, ticked. A body not scanned, or a ground the sheet has no figures for, still shows all 37. The window follows the body you target, as before.
- Mining sheet refreshed (2026-12-29): EDIntel + Rhino Atlas + RhinoSpotter seen materials; more locations per ground (Rocky World 320 to 561).

**Fixed**

- Add location window: after Change to a body with more chips, the taller window is moved up again, so Save stays on the screen.

**Tests**

- `seen_e2e.py` (premise `seen.md`) 68/68: the chips are the ground's materials, Platinum in and Water out on Metal-Rich (3a, 3b); Change to another body gives its set and keeps a hand tick off the new ground (4c-4e); no chip for an off-ground material (6); a stored off-ground material shown ticked (7b); all 37 with no body and on an unscanned body (9a2, 12c2); Save inside the screen after Change at the screen bottom (9e2, fails without the fix); 0a expects schema 6. pytest 511.
- `installer_e2e.py` 18/18 on RhinoSpotter-9.3.0-Setup.exe. The first two runs of the new build failed check 4 (Scan in the db within 15 s, startup 21 s against 12 s); a third passed unchanged. From source, Scan to db: 2.8 s on 9.3.0, 2.4 to 3.0 s on 9.2.1.

## 9.2.1

**Added**

- RhinoData: a trash icon at the end of every bookmark row deletes the bookmark, after a Yes in the confirm window (No is the default). Gone since 9.1.0. A team bookmark or an uploaded own one is not downloaded again; it stays on the team server for your teammates. When your own bookmark of the same spot shows again in its place, the status line says so.

**Tests**

- `scanpanel_e2e.py` 5d (60/60): the trash is the row's last widget, after the pencil; the confirm window's default is No; No keeps both bookmarks; Yes deletes that one, the card and the row drop it, the status line says deleted; a team bookmark with server_id 4242 deleted goes on the hide list (`team_hidden`), its question names the team server; an own copy on the same spot, passive before, is listed after it and the status line says so.
- Row 24 px wider (`ROW_PX` 172 px): resize 8/8, compact 45/45, switch 74/74, note 44/44, fold 43/43, standalone 70/70, pytest 511.

## 9.2.0

**Fixed**

- RhinoData: the fields above the list no longer edit the picked bookmark (9.1.0 to 9.1.2). With the fields set for the next bookmark, every click went into the one picked, usually the one just made, so each new bookmark changed the previous one. The fields now only describe the next bookmark, as in the EDMC panel and the hotkey window.
- Minimap, cargo row: "Ship: dock once" is gone. Until the ship's hold was read from the journal, the row shows the Rhino's load alone.

**Changed**

- RhinoData: a pencil icon at the end of every bookmark row opens the Edit window; `Edit` on the card is always there. `Empty` and the other fields of a bookmark are changed there.

**Tests**

- `scanpanel_e2e.py` 5a: with a bookmark picked, Empty and typed fields in the copy change nothing; the row's pencil opens Edit, which saves only that bookmark; the copy's Bookmark then makes a second bookmark and the first keeps its values. On 9.1.2: the first bookmark took the copy's values.
- `cargo_e2e.py` 5c: unread hold, no ship text, no ship bar.

## 9.1.2

**Fixed**

- Bookmark hotkey window: the `Bookmark` button is back under the fields, where it was before 9.1.1; 9.1.1 had moved it beside Location as in the RhinoData panel.

## 9.1.1

**Changed**

- RhinoData: the fields above the list are laid out as in the standalone, six rows with `Bookmark` beside Location; the panel ends with the Terrain row. The card row beside it ends level with that: the details and, under them, `Guide me there` and `Share bookmark` at the Terrain chips' height, the location map at the right end. Without a body the fields keep that width instead of spreading across the pane.

## 9.1.0

**Changed**

- RhinoData: the bookmark fields above the list edit the picked bookmark. A pick fills Location, Material, Rigs, Amount, Density and Terrain with its values; a click on a chip saves at once, a typed Location or Rigs on Enter (the panel's line says what changed). `Empty` (in red) marks it depleted, `Empty` again sets it active. These fields are the window's own: the EDMC panel and the hotkey keep what you set for the next bookmark, and `Bookmark` in the window makes a new one where the SRV stands with the window's values. The Edit window (F2) stays.
- RhinoData: the picked bookmark's card is a row beside those fields, under the heading: the location map, the details, and under them `Guide me there` and `Share bookmark` (and `Edit` when the fields are switched off). The list gets the full height under it. The readout box and the buttons `Edit`, `Mark depleted`, `Copy coords` and `Delete` are gone (depleted: `Empty`); a bookmark can no longer be deleted in the window. Map and details end level with the `Bookmark` button; on a narrow window the map shrinks and the details stack.
- RhinoData heading: the body's type, distance, locations and volcanism stand beside its name; the rates line one size larger. The status line names the Bookmark hotkey.
- EDMC panel: Hide / Show no longer depends on the RhinoData fields setting.
- Standalone: the fields above the list are the same editor, `Settings` is a button at the foot of the left list.

**Added**

- RhinoData, left: `RIGS` filter beside `AMOUNT`: All, 4 or more, 5 or more, 6 or more. A bookmark without a rig count shows under All only.
- RhinoData, bookmark table: `Cr/t`, the material's median price from mining_sheet.json, and `Worth`, tons left times that price (`≈ 355-1,040 M`). Worth is left out with Brg, Dist and Mined on a narrow window; `-` for a depleted or unpriced bookmark and without a rig count.

## 9.0.1

**Added**

- RhinoData, left list: `Open all` button above the body groups; pressed, every group unfolds and it reads `Fold all`. With all open, a click on a body folds nothing. Issue #84.

**Fixed**

- RhinoData, left list: a teammate's map on a body with no bookmark, seen materials or scan is listed now, under the other bodies. Not under a material filter. Issue #85.
- Team maps on a body with no own map and no bookmark are drawn when Spansh knows the body: its radius comes with the honk's Spansh answer, no extra request. A system Spansh answered for in the last 30 days gets it on the first honk after that. Issue #85.
- RhinoData: the mouse wheel over a list shorter than its pane slid the list down to the pane's bottom edge. It stays put now.

**Tests**

- `teamonly_e2e.py` (new, premise `teamonly.md`) 12/12: fresh db, made-up system, three received sets and an own one; rail lists the two bodies the register lacks, not the own-set-only one, not under Platinum; Spansh radius km -> m, filled in on a scanned body, kept over a rescan and in table `bodies`; one team map at that radius, with no flush in the harness (`_add_spansh` writes at once). On 9.0.0: 4/12.
- `railfold_e2e.py` 19/19: 8 also the bookmark sum; 9 jumps with every ground open; 12-16 Open all, kept over a redraw, a body click picks it and folds none, a header click folds only its ground, Fold all. On 9.0.0: no button, exception.
- `wheel_e2e.py` (new, premise `wheel.md`) 5/5: a 2-body rail stays at 0 px over 5 notches up and down; control: unguarded it slides to -243 px; a 60-body rail still scrolls. On 9.0.0 wheel-up slides it to -260 px.
- `fold_e2e.py` 43/43, `switch_e2e.py` 74/74, `missingbody_e2e.py` 10/10, `scan_arrive_e2e.py` 16/16: the open rail grounds are a set now (`_state["grounds"]`). pytest 511.
- `teammaps_e2e.py` 26/30, the same 4 failing on 9.0.0 (7, 8, 9, 11): the team server checkout is 3.0.1, whose map set rules (admin-only delete) the harness predates.

## 9.0.0

**Added**

- Team maps: with Team upload on, the ground you drove goes to your team with the 30-min check, and your teammates' comes down, painted into your minimap and RhinoData maps as one ground. A body you have no map on shows a teammate's ground as "team map N" (on a body with a team bookmark: its planet radius places it); driving there saves your own "map N". The first commander to share a centre at a location owns it: the others' maps there take that centre and border. Points a teammate covered before you stay on your PC and are not sent; only new ground goes up. Needs team server 2.6.0; with an older one nothing changes. Panel: `N maps uploaded`, `N team maps received`.
- Database schema 6: table `team_maps`, added on the first start.
- The data sharing notice lists the map drive points, centre and border. The pictures are not sent.

**Fixed**

- RhinoData, material filter: a planet clicked in the left list opens every location with the material, also those with only seen materials. Was: a seen-only location stayed folded, so the material was not in sight. Without a filter a click opens nothing, as before.
- Add location: materials ticked before the location was typed were cleared by its second digit (tick Platinum, type 12: gone) when nothing was saved at either number. They stay now.

**Tests**

- `teammaps_e2e.py` (new, premise `teammaps.md`) 30/30: a local team server 2.6.0 on a fresh db and 2.5.2 from its tag; A on a copy of the live db (104 maps, 48 bodies: 50 sets in 2 POSTs of 45 + 5) plus made-up maps, B with made-up maps; real upload worker rounds: own points only, nothing sent again unchanged, B paints A's ground and gets a team map on a body without one, B's covered points left out, the owner's centre taken, a raced claim skipped then given up, a set covered whole not sent (never `[]`), a set deleted on the server brings B's back, a restored db deletes nothing, driving onto team ground saves `map 1`, URL change and Reload team download every set again; driving over team ground keeps the own points (14, failed before its fix); Ctrl+Alt+Z on a teammate's frame brings the own border back (15, failed before its fix); server 2.5.2: nothing sent.
- `seen_sync_e2e.py` 14/14: the Lightsail copy is upgraded to the checkout's db first; A's `upload_data.json` without seen and map state (as before 8.7.3); schema 6; check 10's burst scaled over SEEN_PER_DAY. pytest 511.
- `seen_e2e.py` 62/62: 5c location 0 refused; 5d loc typed '1' then '12' keeps the ticks (fails on 8.7.3); 14f a click under the Platinum filter unfolds loc 7 (seen only) and 12 (fails on 8.7.3); 14g under All nothing unfolds. `fold_e2e.py` 43/43, `switch_e2e.py` 74/74, `prebuild_e2e.py` 17/17.

## 8.7.3

**Added**

- Seen materials go to your team: with Team upload on, what you note in the Add location window goes up with the 30-min check and your teammates' come down, shown under the location in RhinoData. The note stays on your PC. The first commander to share a location owns it; another's set there is replaced by the owner's (team server 2.5.2). A wrong set: tell your server admin. Panel: `N seen locations uploaded`, `N team seen locations received`.
- Database schema 5: `seen.seen_by` (the owner's name, empty for your own), added on the first start.
- The data sharing notice lists seen materials. Shown when upload is turned on: who has it on already starts sending them with 8.7.3.

**Fixed**

- RhinoData, material filter: the planet you had open stays in the left list no more when it does not carry the material. It drops out, nothing is picked until you click one ("Pick a body on the left"); back to All and it is open again. A planet with only seen materials is listed when one of them is the material.

**Changed**

- RhinoData opens faster: it is built off screen when you arrive in a system (jump, carrier jump, or EDMC started with the game running), and Open only shows it. First open of a 67-bookmark system: 843 ms before, about 300 ms now (lab/opentime/phases.py, 2026-12-21). It is drawn again on Open only when something changed since (a new bookmark, the filter, the planet you are on). Closed, the next Open builds it from nothing again until the next jump; a settings change drops the hidden one the same way. The hidden build holds the EDMC window (not the game) for about 0.5 s right after arrival.
- Bromellite is gone from every list (Material, filter, Materials > Choose..., Add location): no planetary mining location carries it, it is a ring material. 37 materials.

**Tests**

- `seen_sync_e2e.py` (new, premise `seen_sync.md`) 14/14: a local team server 2.5.2 on a copy of the Lightsail db (2026-12-22), commander A on a copy of the live db (118 seen locations) and `upload_data.json`, B on the oldest db backup (schema 2); real upload worker rounds: upload, download, the owner rule (B's set skipped, the owner's comes back), A's change brings the whole set, the note stays local, `[]`, a freed location, a 429 then the retry, a lost db deletes nothing. `seen_e2e.py` 58/58 (0a: schema 5), `rigcap_e2e.py` 8/8, pytest 511.
- `prebuild_e2e.py` (new) 17/17: hidden after FSDJump and StartUp, not mapped, not topmost; Open with no draw, same texts as a cold open; drawn again for a new bookmark, the filter, the planet under the ship; a second jump redraws it hidden; an open window is not raised; none in the standalone host; a body of the old system left picked under a filter does not empty the next open (11); a settings change drops the hidden build (12). On 8.7.2 code: 5/11 and an exception; 11 and 12 fail without their fix.
- `seen_e2e.py` 14c-14e: the filter drops the open planet, picks none, lists a seen-only planet, All brings it back (14c and 14d fail on 8.7.2); 3a: 37 chips, no Bromellite.

## 8.7.2

Everything since 8.6.0 (8.7.0 and 8.7.1 were withdrawn).

**Added**

- Note what a mining location carries without prospecting it: the Add location window. The body in large type ("you are here" when you are on it), Change lists the system's landable bodies; the location number; all 38 materials as chips A-Z with their Cr/t; an optional note. Enter saves, Esc closes. No coordinates, map or bookmark. Kept on your PC only, never uploaded.
- RhinoData: "+ Location" above the list (left of Fold all) opens it on the body shown; "+ Seen" on every location line opens it on that body and location with what is seen there ticked; untick all and Save removes them. A body clicked in the left list moves an open Add location window to that body (a + Seen window stays).
- RhinoData lists the seen materials as one row under the location's bookmarks; a location with nothing else reads "0 deposits · N seen". A material bookmarked at the same location drops out of the row. The material filter finds a location by its seen materials. A body neither scanned nor bookmarked is listed once it has seen materials.
- Hotkey **Ctrl+Alt+L**: the Add location window over the game, on the planet of the mining location you target (Status.json Destination.Body), else the body you are at (also docked or in orbit), else the last targeted one; the location targeted now, else Loc. Another key in Settings, Keys; off Windows `!rs location` in chat.
- Database table `seen` (schema 4; 3 was stamped on dev dbs by the unreleased 8.2.4 rigs cap and is skipped), one row per system, body and location; made on the first start after the update.

**Changed**

- The Add location window stays on its own over the game: a click in it does not bring RhinoData up over Elite. It is moved up into the screen when EDMC sits low, so Save stays in sight.
- No button for it in the EDMC panel: the panel keeps its 8.6.0 width.
- RhinoData: Fold all / Open all counts locations with only seen materials too.
- A taken Ctrl+Alt+L (another program holds it) shows the usual one-time note; the other keys keep working.

**Tests**

- `seen_e2e.py` (premise `seen.md`) 55/55: a db stamped 3 without table `seen` upgraded; the panel head without "+ Location" and no wider than the fields with "22 landable"; the window from RhinoData and from Ctrl+Alt+L: body, "you are here", targeted planet (Destination.Body) ahead of the near one, a target in another system ignored, docked, no body, location, all 38 chips A-Z, Change, refusals, Save, reload and replace, Esc; EDMC at the screen bottom (Save inside the work area; fails without the fix); a rail click moves the window, not a + Seen one (fails without it); the RhinoData rows, a body without bookmarks, an unscanned body, + Seen, untick to remove, the material filter; nothing in `rs_api.bookmarks()`. `fold_e2e.py` 43/43 (4 buttons on a loc line), `header_e2e.py` PASS, `compact_e2e.py` 45/45, `rigcap_e2e.py` 8/8, `hotkey_e2e.py` 112/112 (every key of hotkey.ACTIONS registered, Ctrl+Alt+L included), `markkey_e2e.py` 36/36, `prefs_nb_e2e.py` 17/17, pytest 513. 9f fails on the 8.7.1 body pick (window on the near planet).

## 8.6.0

**Added**

- Minimap, in the Rhino: a cargo row under the map. "Rhino 12/72 t" over an orange bar, "Ship 1065 t free" over the hold's bar: the same width for every ship, the fill is the hold used, the Rhino's load hatched after it. Yellow when the Rhino is full, "Ship only N t free" when its load does not fit. Read from the journal (`Cargo`, `CargoTransfer`, `Loadout` CargoCapacity); the hold is kept in config for a login in the SRV, "Ship: dock once" until it was read, and unread again after a ship swap. Droppoint moves into the header and km² onto the map's corner; the window is one row (10 px at 1080p) higher. Not in the ship view, not in another SRV.
- RhinoData: AMOUNT FILTER under MATERIAL FILTER: All, Hot (Amount High, Medium), Cold (Low, not read), Depleted. The list, the rail counts and "Bookmarks N of M" follow it; the maps keep every dot. A bookmark it hides is not picked by standing at it. With every bookmark of a body hidden the card says to set the filters to All.

**Changed**

- RhinoData: no description line under MATERIAL FILTER; Hot and Cold are explained in the AMOUNT FILTER tooltip.

**Tests**

- `cargo_e2e.py` (premise `cargo.md`): the real 171 t journal replayed, the hold saved and read back, a ship swap, the row at 3 map sizes, bar widths and fills, WARN, the ship view and another SRV. `hotcold_e2e.py` (premise `hotcold.md`): each pick through the dropdown's menu, with the material filter, every bookmark hidden, the SRV at a hidden bookmark, the tooltip.

## 8.5.3

**Added**

- RhinoData: a team bookmark on ground you have not driven gets the card map too: the body's ground, the bookmarks within 10 km and the gold circles, centred on it, nothing driven. Was: no map. Needs the body's radius on one of its bookmarks.

**Changed**

- Amount, Density and Terrain: the picked chip is filled in its colour, blue, red for Empty and Rough, the word and icon dark on it (#74). Was: only its border in the colour. In the panel, RhinoData and the Edit window.
- Map pictures in `coverage\<Body>\` are written only by Share map. Was: also each time the SRV went back into the ship, 99 files and 15 MB on one install. Open the picture on the Mapped tab opens one once Share map has saved it.

**Tests**

- `diamond_e2e.py` (premise `diamond.md`): the team bookmark's card map, its diamond, a second dot 600 m east, no driven ground. `cluster_e2e.py`: the check on the ship-return picture removed. `beam_e2e.py`: the dark word on a filled chip, 4.5:1 or more in blue and red. `amount_e2e.py`: High reads filled.

## 8.5.2

8.5.1 was a prerelease only; its changes are in here.

**Fixed**

- RhinoData: picking a body, a bookmark in another location, a tab, a map or a system replaces only what changes, painted once. The panel, the fields and the list at the left stay. With 18 bookmarks: another body 370 -> 100 ms, with its locations unfolded 730 -> 310 ms; a bookmark in another location 140 -> 60 ms; another system 400 -> 240 ms.
- RhinoData: the list of another body starts at its top. Was: where the last one had been scrolled.
- RhinoData: folding or unfolding a location, Fold all and the grounds at the left move only their own rows. Was: fields, tabs, every row and often the card drawn again, 150-360 ms a click with 18 bookmarks; now 35-130 ms, the first unfold of a location up to 270 ms. After a change of the bookmarks (tons mined, team download) the next fold draws all once, so nothing old is shown.
- RhinoData: with nothing picked by hand, unfolding a location further up no longer changes the card.

**Tests**

- `fold_e2e.py` (premise `fold.md`) and `switch_e2e.py` (premise `switch.md`): the window after a fold or a switch equals one built from nothing, widget by widget.

## 8.5.0

Contains the pre-release 8.3.0-beta.1, which is offered this version.

**Added**

- Settings: map, guide arrow and rig radar as normal windows, off by default, for VR tools like Desktop+ that cannot show the overlays (#69). Title bar, solid background, not click-through, not on top; they stay up with Elite not in front and remember their place. The map closes when the SRV is docked and opens at the next launch. Its X closes it until the SRV is launched or docked or Settings is closed with OK, painting carries on; the arrow's X stops the guide.
- Minimap: a thin line of the last 5 km you drove in the Rhino, fading out at its old end. Orange since your last bookmark, white before it. Not saved, not on shared maps.
- Rigs is a beam of six numbered bars in the medal's colour, the count and the medal in words beside it: click, drag, arrow keys or 1 to 6; the same bar again clears. In the panel, the Bookmark and the Edit window.
- Edit window: the note. Enter in it starts a new line, Enter anywhere else saves.
- Material list: a box that finds a material by name, and the median Cr/t beside each.
- README: section Rig radar; every picture new.
- README: section VR, RhinoSpotter in the headset with Desktop+: add the window itself, Use Strict Window Matching, hotkey by tag.

**Changed**

- Minimap, card map and Share map on a body with a known ground: the driven area is teal, light at its edge, with the craters faintly in it. Without a known ground as before.
- Bookmarks on the map: a thin ring in the medal's colour from 4 rigs on. Depleted ones are grey, the letters too.
- Letters on the map by price: of the materials with the same first letter the dearest has one letter, the next two, all others three (Periclase P, Platinum PL, Palladium PAL). Helium H and Helium-3 H3 stay.
- Shortcuts under the minimap: two a row, 150 % of the old size, each key with its word, "Hold Ctrl + Alt, then press" once above them; RhinoData is now among them. The next useful key is gold: Set center until there is one, then Bookmark. A remapped key shows what it needs beyond Ctrl + Alt.
- Windows display scaling: the text of the minimap, guide arrow and rig radar no longer grows out of its rows. RhinoData's columns and the panel grow with Windows' scaling as their text does. Was: cut text at 125 % and more.
- Rig radar: a round scope, the game shows through it. Within 80 m of a placed rig it is half see-through teal, so drive out of the teal; red rim too close, green rim far enough, the metres at the line to the nearest rig. Text "Too close: drive 30 m on". Was: bands on a 10 m raster.
- Buttons are shaded, with more room between them; a picked one is lit from inside. Amount, Density and Terrain are buttons in one click each, same order in the panel, the Bookmark and the Edit window.
- RhinoData: the card starts with the way, tons left and rigs, then Guide me there and the other buttons, then the map. Rigs as bars in each row, guide arrow at its end.
- Panel above the bookmark list: in a narrow window the fields move below each other. Was: cut off.
- EDMC panel narrower: the title reads "Version 8.5.0" and no longer pushes the fields to the right, the buttons read Empty (was Depleted) and Rough (was Too rough). With the fields hidden RhinoData sits at the left.
- Material above the bookmark list: 17 characters wide, longer names end in "…". Was: the drop-down mark over the text.
- Messages start with a sign: done, failed, or what to do next. Failed ones are red.
- "bookmarks uploaded" and "team bookmarks received" leave the panel after 1 minute. Failed ones stay until the next try.
- Guide arrow: dark edge round its text; HERE says how many rigs to put down.
- Settings: a list at the left (Map, Rig radar, Keys, RhinoData, Team, VR) and one short page each, 290 px high. Was: one list, 980 px. Position is one choice, the Access Key shows as dots, Keys has Back to the defaults, "Delete migrated JSON" is there only while old files are.
- Rig radar: at the top of the game over the compass, beside the guide arrow while that is up. Was: under the arrow, over the compass. Smaller in a game under 1440 px high.
- Location is filled in too when the game or EDMC starts with you already on the ground, from the nearest bookmark within 3 km. Was: only on landing or with the Rhino's launch.
- Elite in window mode: map, guide arrow and rig radar start below its title bar. Was: on the title bar, about 37 px too high.
- Tooltips after 250 ms (was 500). RhinoData redraws 350 ms after a resize (was 150): one draw per drag, was up to 3.

**Fixed**

- Edit window: Save writes only what was changed in it. A material, rig count, amount or density that came to the bookmark while the window was open is kept.

**Tests**

- `framed_e2e.py` 33/33 (premise `framed.md`). By hand: Desktop+ 3.7 on SteamVR's null headset lists all three windows, turns, resizes and toggles the map alone, and brings map and arrow back after they were closed. Not tested in a headset.
- Driving trail: `trail_e2e.py` 26/26 (premise `trail.md`), pytest 513/513 on the final code. The others ran before the trail was added:
- 53 of 55 windowless harnesses and 9 that need the screen exit 0, `layer_e2e.py` on 92 saved maps without a pixel of difference. `upload_key_e2e.py` needs an upload_data.json of 8.1.x, `data_e2e.py` ends on a missing file; both fail on the code before the new look too.
- Not run: installer, standalone_update, linux, x11.
- `layer_e2e.py`: stand-in for the texture call takes the body argument. Was: `TypeError`.

## 8.2.6

**Fixed**

- RhinoData: the Note and Edit windows stay open, with what was typed, when the window redraws (a Bookmark press, the first ton on a bookmark, a jump, a Spansh answer). Was: closed, the text lost. Standalone: the Settings window as well.
- Save in the Note window keeps what changed on the bookmark while it was open (material, rigs, terrain, depleted mark). Was: only the tons were kept. The Edit window still saves the five fields it shows; terrain and note are kept.

**Tests**

- `rs_e2etest/dialog_redraw_e2e.py` 29/29 (premise `dialog_redraw.md`); 8.2.5: closes on every redraw.

## 8.2.5

**Changed**

- Your bookmark and a team bookmark of the same deposit (same body + material within 120 m): only the team's is shown and counted, and it gets the tons and the updates. Yours stays in the database with its tons and is back when the team's is deleted or flagged deleted on the server. Before, both were shown, e.g. after the team server's `dedupe` kept a teammate's deposit and deleted yours.
- Same spot is 120 m (was 100 m), as the team server since 2.0.0: a spot marked 100 to 120 m from a teammate's no longer gets a second bookmark.

**Fixed**

- Team download: a deleted deposit within 120 m of a team bookmark of another deposit flagged that one as deleted on server.

**Tests**

- `rs_e2etest/passive_e2e.py` 33/33 (premise `passive.md`). `totals_e2e.py` 11/11 and `systems_e2e.py` 25/25 no longer expect passive bookmarks in the counts.
- `rs_e2etest/headless.py`: runs harnesses one after the other on a hidden desktop, nothing on the screen.
- Failing on 8.2.4 as well, unchanged: `data_e2e.py`, `cluster_e2e.py`, `yield_e2e.py`.

## 8.2.4

**Changed**

- Mining sheet (the % per ground): EDIntel screening of 2026-12-17 plus the Rhino Atlas, observed data only, 1131 -> 1651 locations. Team bookmarks are left out: they hold only what was mined. The Atlas's 15 commodities count over all locations of a ground, every other material over the EDIntel ones. The combined magma ground (cached bodies without a planet class) is in the file, no longer joined by the plugin from the split rows.

**Fixed**

- Rigs: a bookmark holds 6 at most. A team download sets a bookmark with 7 to 13 to 6 when its deposit comes again (team server 2.1.3 sent the 64 it capped once more); up to 8.2.3 it kept the higher of yours and the server's. A server before 2.1.3 that still sends more is stored as 6, and so is any bookmark saved with more (share code, import). No database change. Already took that download with 8.2.3: Settings, Reload team bookmarks.

**Tests**

- `rs_e2etest/rigcap_e2e.py` 8/8 (premise `rigcap.md`). `radius_flagged_e2e.py` PASS (rigs 7 and 8 in its presses now 6), `team_upload_e2e.py` 10/10, `terrain_e2e.py` 23/23, `share_e2e.py` PASS. `team_e2e.py` (real clicks) moved from 8 to 6 rigs, not run.
- Failing on 8.2.3 as well, unchanged: `upload_e2e.py` 65/66 (prefs stub has no `nb.Frame`), `upload_key_e2e.py` checks 7-8, `upload_body_id_e2e.py` check 4 (28 sent again).

## 8.2.3

**Added**

- RhinoData: click `N bookmarks` under the search box for a list of every system with bookmarks, most recently marked first; a click on a system shows it. With a material picked, only its bookmarks are counted. By dazmagar, #62.
- Terrain on the Bookmark form (Ctrl+Alt+X window, EDMC panel, RhinoData): flat ground, hills or too rough to land; a second click clears it. It goes back to not set after each bookmark. Bookmark pressed again on a saved spot changes its terrain only when one is picked.
- Terrain `too rough to land` (`rough`, red icon), also in the click cycle of the RhinoData rows. Share bookmark leaves it out: 8.2.2 and older refuse a code with a terrain they do not know; the status line says so. Team server up to 2.1.0 stores it as not set.

**Fixed**

- Plan rigs: the line over the arrow was cut on both sides ("of 5: place it here, or Ctrl+Alt+P"). Now "Place rig 2/5, skip: Ctrl+Alt+P".
- Ctrl+Alt+X window: Cancel was white.

**Tests**

- `rs_e2etest/terrain_e2e.py` 23/23 (premise `terrain.md`).

## 8.2.2

**Changed**

- Minimap in the ship, under 2 km: without a saved map, but with a bookmark within 10 km, an empty map shows all bookmarks, with distance and direction to the nearest active one (a depleted one when there is no other). Before: nothing, so a teammate's bookmark on ground you never drove had no map. Nothing is painted or saved; the first drive in the Rhino starts the map at the droppoint, as before.

**Fixed**

- Upload: a teammate's bookmark is sent only when you mined there after a Depleted mark, or marked it depleted yourself. Before, every mark the plugin took off after 40 days was uploaded too (13 at one start); the server ignored it, the next full download set the mark again, and so on at each start. Team server 2.0.0 takes marks off after 40 days itself. An Amount edited on a teammate's bookmark stays on your PC.

**Tests**

- `rs_e2etest/team_upload_e2e.py` 10/10 (premise `team_upload.md`); on 8.2.1 5 of the first 9 pass.
- `rs_e2etest/upload_e2e.py`: teammates' bookmarks are no longer expected in the upload.
- `rs_e2etest/ship_e2e.py` checks 14-20 (premise `ship.md`), 42/42.

## 8.2.1

**Fixed**

- Team download: a deposit without `planet_radius` is matched within 100 m through the radius of a bookmark on the same body (8.2.0: only the same lat/lon to 4 decimals, so a teammate's upload from a bookmark without radius became a second bookmark). A missing `planet_radius` on a bookmark is filled from the download.
- Bookmarks deleted on the team server (shown dimmed) get no tons: a ton refined there counts on the nearest other bookmark of the material, or none. The Bookmark press on that spot updates the nearest other bookmark within 100 m, or makes a new one; the dimmed one stays as it is until Settings > Remove bookmarks deleted on server.

**Tests**

- `rs_e2etest/radius_flagged_e2e.py` 15/15 (premise `radius_flagged.md`); on 8.2.0 8 of them fail.

## 8.2.0

**Added**

- Standalone: the installed exe checks for a release at start; Bookmark turns into Update. Update downloads `Standalone_RhinoSpotter-X.Y.Z-Setup.exe` from the release to `%TEMP%`, runs it `/SILENT /restart=1` and closes; Setup installs and starts RhinoSpotter again (`RhinoSpotter.iss` `RestartAfterUpdate`). A failed download leaves the app running with Retry update. From source (`python standalone.py`): no check.

**Fixed**

- Upload: one bookmark uploaded every 30 min with nothing changed. Checksums were keyed by system, body, latitude, longitude; two bookmarks at one spot (different material) shared the key and one checksum. Now keyed by bookmark id (`upload_data.json` version 3); version 1-2 checksums are moved to the id where they match, so only the bookmark that never matched is sent once. `download_rev` kept. Checksums of deleted bookmarks are dropped at the next check (saved with the next POST).

**Tests**

- `rs_e2etest/upload_key_e2e.py` 14/14 on a copy of the live db: 8.1.2's `upload.py` sends one bookmark in each of 3 rounds (#386, #817, #386); 8.2.0 sends #386 once, then nothing; Reload team bookmarks with uploads off keeps the version 2 file; a deleted bookmark leaves the file.
- `rs_e2etest/upload_e2e.py` check 20 changes an own bookmark (the newest row was a team one; rigs is not in the team checksum, it passed only through the bug); checks 5 and 25 pass again. `upload_body_id_e2e.py` check 1 starts from empty checksums.
- `rs_e2etest/standalone_update_e2e.py` 24/24: the built 8.2.0 Setup.exe installed, Update clicked with real mouse events; an HTML download gives Retry update and the app stays; the Setup.exe download closes the app (exit 0), Setup replaces `_internal` and starts it again.

## 8.1.2

**Added**

- `body_id` in the upload checksum: after the update every own bookmark is uploaded once more, so the team server (1.5.0 keys bodies by it) gets it for bookmarks uploaded before 8.1.1. The server matches them to the stored deposits: no duplicates.
- Team download: `body_id` (team server 1.5.0) taken into team bookmarks and filled on known ones that have none, as `system_address`; matching then uses the game's IDs (`cards.same_body`).

**Fixed**

- `SyntaxWarning: invalid escape sequence '\W'` from `rs_core/spotcard.py` (docstring with `C:\Windows`).
- docs/UPLOAD.md: the team server URL ends in `/submit` (without it: 404).

**Tests**

- `rs_e2etest/upload_body_id_e2e.py` 4/4: an 8.1.1 `upload_data.json` (checksums from the v8.1.1 tag) makes 8.1.2 send all 448 own bookmarks once, then none. Team server repo `e2e/deposits_server_e2e.py` check 27: body_id from the download on the team copy.

## 8.1.1

**Added**

- Upload and rs_api bookmarks carry `body_id` (journal `BodyID`). Not in the upload checksum: no re-upload after the update, only new or changed bookmarks send it. Servers ignore unknown fields; the team server does not store it yet. Share codes (`rs_core/share.py`) carried it already.

**Fixed**

- Settings tab RhinoSpotter missing in EDMC 6.1.2: the two team buttons used `pack` inside an `nb.Frame`, which grids a child of its own; Tk raised TclError and EDMC dropped the tab (log: `plug.Plugin.get_prefs: Failed for Plugin "RhinoSpotter"`). Buttons now use `grid`. E2E `rs_e2etest/prefs_nb_e2e.py` builds the rows in EDMC's real `myNotebook.Frame` from `library.zip`.

## 8.1.0

**Added**

- Team bookmarks show who: the card says `spotted by <commander>` on a bookmark from the team download, and `depleted by <name>` while its Depleted mark is on (team server 1.2.0 sends `depleted_by`). #52
- Terrain goes into the upload and its checksum; every bookmark is uploaded once more after the update. The spotter's terrain comes down in the download and replaces the local one on team bookmarks. #52
- Deposits the team server's admin deleted (`"features": ["deleted"]`, team server 1.2.0): the bookmark stays, flagged; it moves to the end of its location, dimmed, the location line says `N deleted on server`, the card says `deleted on the team server - remove in Settings`. Settings button "Remove bookmarks deleted on server" asks with the count, then deletes them. #51
- Hide list: a deleted bookmark with a server id is not downloaded again (db `meta` row `team_hidden`). Settings button "Reload team bookmarks" empties it and downloads from rev 0. #51
- rs_api bookmark keys: `terrain`, `team`, `server_id`, `depleted_by`, `deleted_on_server` (docs/API.md).
- Limit: team bookmarks downloaded by 8.0.0 are not marked as team (8.0.0 kept no mark); they get the server id but no "spotted by", no deleted flag and no hide-list entry. Delete them and press "Reload team bookmarks" to get them back as team bookmarks.

**Changed**

- A team bookmark is uploaded only when its amount or Depleted mark changes here; edits of rigs, density, terrain or note stay local (the server takes those from the spotter only). Was: any edit uploaded it.
- `upload_data.json` version 2: the first check after the update downloads every team deposit once (from rev 0) to fill `server_id`, `terrain` and `depleted_by`.
- Data sharing notice names terrain.
- E2E: `rs_e2etest/team_e2e.py` (window, card, Settings); team server repo `e2e/deposits_server_e2e.py` check 27 (download, upload, hide list, reload).

## 8.0.0

**Added**

- Hotkeys: a combo RegisterHotKey refuses (error 1409, held by another program or by a second RhinoSpotter key) is told once in a popup: action, combo, who holds it, and "File > Settings > RhinoSpotter > Hotkeys". The panel line says `<action> key <combo> taken - change it in Settings` while it stays taken and no status, upload or honk/FSS line is shown. Shown combos are kept in the EDMC config key `rhinospotter_hotkey_warned`; a combo that registers again is dropped from it and warns again when taken later. Was: one log line. Report: Ctrl+Alt+M dead after switching accounts on one PC.

**Fixed**

- Example deposits server (`examples/deposits_server`): one row per deposit (same body + material within 100 m, great-circle over `planet_radius`; without a radius the same lat/lon to 4 decimals). Was: a new row on every upload, edit and resend. The first uploader is the spotter: only the spotter's uploads change rigs, density, location number; the position stays the first upload's. Any commander sets amount and a depleted mark; no upload clears it. `rev` raised on insert and change only (for the download). A bad entry (bad date, missing field, wrong type) is skipped and logged, the rest of the batch stored; was: 400 or 500 for the whole batch. One session per request with rollback; the module-level ORM cache is gone. Disabled keys get 401. Unknown fields and unknown amount/density names are ignored.
- Example server admin: `deposits_cli.py` `init` (refuses an existing db, `--force`), `upgrade` (backup, new columns, merges duplicates of a pre-8.0.0 db), `add`, `list`, `disable`; replaces `create_tables.py` (dropped all data on a second run) and `add_new_commander.py`. The server refuses to start on a pre-8.0.0 db until `upgrade` ran. `GET /health`, `requirements.txt`, short English DEPOSITS_SERVER.md. E2E `rs_e2etest/deposits_server_e2e.py` 47/47.
- Example server flood limits: over 50 entries or 256 KB per request 413, over 120 requests per minute per key 429, key checked before the write lock, `--limit-concurrency 20` in `run_server.bat` and the new `run_server.sh`. Volume attacks are left to the https proxy in front. E2E 52/52.
- Upload token: a server may answer a 200 with `upload_token` and `expires`; the plugin then sends that token instead of the Access Key until it expires, keeps it in `upload_data.json` with an id of the URL and key it belongs to, and on a 401 to the token resends once with the Access Key. Servers without tokens get the Access Key as before. Example server: `upload_token` table, tokens valid 42 days and never renewed by themselves (a stolen one expires), a new token deletes the commander's older ones, the access key still accepted (plugins before 8.0.0), `disable` stops key and tokens.
- Team download: a server whose answer carries `rev` sends teammates' deposits back; after its uploads each check asks with `after` = the last `rev` and pages until `more` is false. New deposits become bookmarks with the spotter as commander; known ones (same body + material within 100 m) take depleted (never cleared), amount (unless depleted) and max rigs. Downloads are not uploaded back until edited. Panel: `N team bookmarks received`. Servers without `rev` get no extra request. Example server: `after` / `rev` / `more` / `deposits` in the `/submit` answer, 200 per page, gzip. With nothing to upload and no `rev` seen yet, one empty POST per EDMC start asks. E2E server 77/77 (Erin's PC: 448 down in 3 pages, her depleted mark reaches Alice's bookmark; Frank with no bookmarks gets all), upload 59/59.
- `system_address` (journal SystemAddress): in every upload and in the upload checksum (each bookmark is sent once more after the update), `rs_api.bookmarks(system_address=...)`, team download fills it. Example server stores it (`upgrade` adds the column), keeps two same-named systems apart, fills it later, sends it in the download. E2E upload 66/66, server 96/96.
- Example server on Linux / Pi: setup in a venv (Debian 12 / Pi OS refuse a system-wide pip), `run_server.sh` and `run_server.bat` use `.venv` and run from any folder, db (`init`) and `backups/` owner-only (600 / 700).
- Depleted cleared by mining: a ton 14 d+ after the Depleted mark (already taking it off locally) is now recorded as `mined_again_at` (rs_api, upload, checksum); the example server clears depleted for everyone when it is newer than the mark, from any commander, and ignores an older mark sent again; team download takes the local mark off the same way. E2E upload 69/69, server 99/99.
- Example server settings: every admin setting (db path, host, port, connections, limits, page size, token days, backups) is a key in `example.env`; read from the environment, else `.env`, else the default; a bad value stops the start naming the key. `run_server.sh` / `.bat` take HOST, PORT, LIMIT_CONCURRENCY from `.env`. E2E server 101/101.
- Packaging: `examples/` (team server) is no longer in the plugin zip or the updater's download; the server ships as its own release zip `RhinoSpotter_deposits_server-X.Y.Z.zip` (edmc.md, step 5).
- Example server install: `install.sh` (Linux) / `install.bat` (Windows) check Python 3.13+, make `.venv`, copy `example.env` to `.env`, create or upgrade the database; a second run keeps `.env`, db and keys. install.bat run twice in a copy: init, then 'Database up to date'.
- Team server moved to its own repository, github.com/Fumlop/EDRhinoSpotterTeamServer (history kept, release 1.0.0 there); `examples/deposits_server` keeps a README pointing to it. Server E2E runs against a checkout in `rs_e2etest/teamserver`: 102/102.
- Review (simplicity, performance, security): `upload_data.json` holds one owner id for token and rev; upload tokens never renew themselves, the Access Key gets a new one after 42 days; team download writes one page in one transaction (page 2.0 s -> 50 ms); server loads download relations in 7 queries instead of 262, caches lookups per request, skips the write lock for empty polls, `upgrade` adds the `rev` index. Plugin: no redirects (a 307 would re-send the key), answers over 2 MB dropped, token `expires` cut to 60 days, names with control characters or `.`/`..` refused in share codes and downloads. Server: new access keys 256 bit (64 hex; 32-hex keys stay valid), backup into `backups/` at start and every 24 h, newest 14 kept, `deposits_cli.py backup`; non-surface materials and dates before 2014-12-16 or more than 24 h ahead (UTC; no offset = UTC) skipped; a batch with a fresh new deposit (marked within 48 h) over 250 per commander in 24 h 429, older bookmarks not limited; inf/out-of-range numbers and bad names skipped per entry, `Transfer-Encoding` refused, API docs off, keys not printed by `list`. E2E server 102/102 with a seeded fuzz of 210 requests (no 500), upload 63/63.
- Upload panel line on 429 or 503: `Upload server busy - tries again in 30 min`. Was: `Upload server error - Contact owner`.

## 7.3.2

**Fixed**

- RhinoData card: a bookmark with a note pushed Share bookmark, Mark depleted, Copy coords and Delete off the bottom at the default window size (691 px). The buttons are packed first, at the bottom of the card: a card taller than the pane now clips text, never the buttons.
- RhinoData card: the terrain word on the readings line was cut ("Medium amount  ·  Medium density  ·  hills", 42 characters).

**Changed**

- RhinoData card: terrain and note on one line under the readings ("flat ground  ·  <note>"), cut with "..." to the card width; the full note on hover and in the note window. Was: terrain on the readings line, a NOTE field with the whole note.

## 7.3.1

**Added**

- RhinoData bookmark rows: terrain icon and note icon after Est. left, 16 px at 100 % UI scale, tooltip on each, no column header (issue #45). Terrain: a click cycles not set (?, MUTED) / flat ground / hills (ACCENT), stored as `terrain` in the bookmark JSON. Note: a click opens a note window, up to 200 characters, empty + Save removes it; GOLD while a note is saved, stored as `note`. The card shows the terrain word on the readings line and a NOTE section. No db schema change.
- Share bookmark carries `terrain`; the note stays local. 7.3.0 imports such a code and drops the terrain.
- Icons: 256 px grey masks in `icons/`, rendered in Blender by `rs_tests/make_icons.py`, tinted at run time (`rs_core/icons.py`); bundled by the standalone installer.

**Changed**

- RhinoData: a terrain or note click redraws that icon, its row light and the card; Fold / Open all redraw the middle pane, the card only when its bookmark folds away; a failed Share map sets the status line. Was: the whole window rebuilt each time, rail and card map included.
- Est. left cells drop the word "left" (the header has it): column 15 characters, frees the row width for the two icons. At 100 % default size 9 px left over, 0 cut labels.

## 7.3.0

**Added**

- Minimap in the Rhino: dotted scanner range ring, 2 km round the SRV, 1 px, 72 dots of 2 deg (issue #42). Off by default; Settings > RhinoSpotter "Scanner range ring, 2 km, round the Rhino" (`rhinospotter_minimap_scanring`). The ship keeps its 2 px dashed ring.
- Rig radar: Settings "Rig button" offers Mouse 3-5, Space, Key A-Z and 0-9 next to Mouse 1/2 (issue #43); a 2 s hold on it places a rig, a double tap closes the radar. Windows only, as before.

**Changed**

- RhinoData: the 7 pt text to 8 pt: rail headings, the rates note, the card's section titles, the fold arrows. Est. left: "≈" in the column's first character on every row, the range right-aligned after it. The bookmark list's scrollbar in the window's colours: MUTED thumb on BG, ACCENT under the pointer; was the light grey Windows one.

**Fixed**

- Rig radar: a long press with the galaxy map, system map or a panel open (Status.json `GuiFocus` not 0 at press or release) no longer places a rig (issue #43).
- EDMC UI scale (`ui_scale`) over 100 % (issue #41): RhinoData's rail, card, minimum size, start size and the Edit dialog grow with it, so the larger text is not cut; the card map stays 240 px. At 150 %: 37 cut labels before, 0 after. At 200 % on a screen under ~2460 px wide the bookmark list is still cut; the window is then as wide as the screen. Minimap, rig radar and guide arrow text keep their 100 % pixel size; the minimap rows no longer overlap.

## 7.2.0

**Added**

- Ctrl+Alt+X (`rhinospotter_hotkey_bookmark`, Settings > Hotkeys > Bookmark): a Bookmark window with Location, Rigs, Material, Amount and Density over the game, centred on it. Enter or Bookmark saves and closes, Esc or Cancel closes; a refusal stays in the window. No location: saved as loc 0, no dialog. Focus goes back to the game.
- Location fills itself from the ship's target: a mining location targeted under 2 km (Status.json `Destination`, `Altitude`) fills Loc once per target; kept after the SRV drop, where Status.json has no `Destination`, for `LaunchSRV` and Bookmark. Was empty on a new spot when the SRV was dropped from a hover (no `Touchdown`). A bookmark within 10 km still wins.

**Changed**

- Minimap: hotkeys in pairs under the map - center | border, zoom | bookmark, then plan rigs; one space between key and word.
- Rigs goes to 6, was 7: a seventh rig does not place in game. A saved bookmark with 7 keeps it.
- Location and Rigs boxes (panel, Bookmark window, RhinoData, Edit, the location dialog) take digits only, up to 50 and 6; a letter or `.` is refused as it is typed.

## 7.1.0

**Added**

- EDMC panel: Hide / Show button on the version line (issue #34). Hide takes away Location, Rigs, Material, Amount, Density and Bookmark; RhinoData, the landable count and one text line stay; 169 px -> 85 px tall without EDMC's theme. Remembered across restarts (`rhinospotter_panel_fields`, shown by default). The Update button stays while an update is out. No button while "Show this panel above the RhinoData bookmark list" is off, so Bookmark stays on screen.

**Changed**

- EDMC panel: hint, status and upload text share one line under the buttons, status first, then upload, then hint. Empty: no row; it used to keep 2 empty rows.

## 7.0.0

**Added**

- Minimap ground: 6 textures a ground family, 30 in all. A body gets one by CRC-32 of its name, the same on every restart, on the live map and on the saved and shared picture. Rocky: 3 cratered, 3 fractured; icy: snowfield at 65% snow (3), 70%, 80%, 90%; metallic: 6 smelt; rocky ice: snow 40-70%, at least 30% rock showing; high metal content: ore 25/30/40% and 3 with metal-rich flow lines on 40/50/60%.
- A variant file missing (hand-unzip over an older install) falls back to `texture/<family>.jpg`; a missing family file is plain ground as before.
- RhinoData: rig medal on spots with 4+ rigs - 4 bronze, 5 silver, 6 and 7 gold, the count inside. On the body row between name and distance (the most rigs of its bookmarks), on the location line, and the Rigs column of the bookmark row in the same colour. Depleted bookmarks do not count.

**Changed**

- RhinoData body list: the "N loc" count is gone from the body row; the bookmark count stays.
- `texture/` 2.3 MB -> 15.1 MB. Made by `lab/blender_textures/seeds.py` from EDIntel's `hifi.py`; `<family>.jpg` is unchanged and is variant 1.

## 6.8.1

**Fixed**

- EDMC dark / transparent theme: Location and Rigs boxes in the RhinoData field colours; on Linux they were light text on white (issue #28). Back to Tk's colours on the default theme after Settings OK.

## 6.8.0

**Added**

- Bookmark upload to a team server (PR #29, vScourge), off by default: Settings > RhinoSpotter, server URL (https) and access key. New or changed bookmarks every 30 min and at Settings OK, 50 per request, progress bar on the panel. CMDR name sent unless unticked. [docs/UPLOAD.md](docs/UPLOAD.md).

**Fixed**

- Update check: reads the releases/latest redirect instead of the 145 KB tag page, which ran past the 10 s timeout. Runs once at EDMC start.
- RhinoData: docking the panel raised TclError `unknown option "-bg"` on the upload progress bar.
- Plugin folder not named RhinoSpotter (git clone: EDRhinoSpotter): every log line raised `--- Logging error --- osthreadid`. The logger takes the folder name.

## 6.7.0

**Added**

- Minimap in the ship: a dashed 2 km ring around the ship, the area an SRV dropped there scans (issue #27).

**Changed**

- Minimap in the ship (under 2 km over a saved map) is on by default; a setting already saved is kept.
- Minimap codes: Helium H, Helium-3 H3, Haematite HT, fixed. Were assigned by price rank (Helium-3 was HE, Haematite HA).

## 6.6.5

**Added**

- Plan rigs, out of lab: Ctrl+Alt+R in the SRV, drive the deposit border once; the lap closes within 10 m of the start after 60 m. Rigs planned on an 80 m hex grid inside it (`rs_core/rigplan.py`), the arrow guides to rig 1. Keys in Settings as "Plan rigs (drive the border)" and "Next rig"; Linux `!rs trace` / `!rs placed`. Was behind `RHINOSPOTTER_DEBUG`.
- A rig placed in the game (2 s press in the Rhino, the rig radar's press) within 40 m of the spot moves the arrow to the next rig. Ctrl+Alt+P skips one. Caption: "rig 1 of 4: place it here, or Ctrl+Alt+P to skip".
- Minimap: "Ctrl+Alt+R  plan rigs" right of the zoom row; dropped on a 180 px map (720 px window), where it does not fit.

**Changed**

- Rig radar: the 76-80 m rings stop at the map square; they ran over the text under it and the border.
- Trace CSV and summary (`trace/trace-<ts>.csv` / `.txt`) only with `RHINOSPOTTER_DEBUG`; the log names the lap, not the path.

## 6.6.0

**Fixed**

- RhinoData: a body that holds bookmarks but is missing from the system's body data is listed, under "unknown", after the known grounds. Was left out: the search said "5 bm", the rail "0 bookmarks" (issue #23).
- A ton refined at a bookmark 14 d or more after its Depleted mark takes the mark off (date kept in `regrown`) and opens a new cycle. The next Mark depleted is a new depletion, was restored as "still depleted". Under 14 d the tons still go into the closed cycle.

**Added**

- `rs_api.bookmarks()`: `updated_at`, the last Edit or re-mark on the card; `None` when never edited (issue #25).

**Changed**

- Depleted marks come off after 40 days, were 14. From day 14 the card reads "20 d: may be Low (unlikely), back at 40 d". A recheck still lifts 7 days after the look, never before day 40. Rhino Field Guide v0.7 9.3: first returns seen ~11-39 d. Cycle expiry and leftover tons stay at 14 d (`REGEN_DAYS`); the lift is `yields.RETURN_DAYS`.
- Tons left: `deposit.TONS_BASE` 110-175 t a rig position, was 125-175 (High 110-175, Medium 220-350, Low 330-525). Three guide v0.7 mine-outs added to the six own ones.
- Tons left: `deposit.SHARE_LEFT` Medium 26.7-68.0 %, was 26.7-66.5; Low 0-35.6 %, was 0-34.2. Transitions from guide v0.7 (Dunn Iridium, zrice03 Thortveitite) added.

## 6.5.2

**Changed**

- RhinoData location line: the thumbs are 16 px icons drawn by the plugin, were the 👍 / 👎 emoji. The whole icon turns gold when marked good, red when marked bad. Same on Linux, which needed an emoji font before. As tall as Share map.

## 6.5.1

**Changed**

- RhinoData location line: Mark good / Mark bad are 👍 / 👎 buttons, 25 px each, were 76 / 68 px. Gold when marked good, red when marked bad, normal text colour when not. The tooltip says what a press does.
- RhinoData location line: 👍 / 👎 sit at the right edge, after Share map, at the same place on every line. Were left of the distance and moved with its width.
- A location without a number: the greyed-out thumbs say "Set a loc number in Edit to mark it".

## 6.5.0

**Added**

- RhinoData location line: Mark good and Mark bad, left of the distance and Share map. Good: gold header, listed first. Bad: grey header, listed last. The rest by location number. Pressed again: Unmark. Kept in the database `meta` table as `spot:<system>|<body>|<location_index>` = `1` / `-1`; unmarked has no row.

## 6.4.9

**Changed**

- RhinoData list, card and maps, minimap: a bookmark at Amount Depleted counts as depleted everywhere (grey ring, Set active, sorted last), with or without a Mark depleted date. Was the list only.
- Code: `rs_ui/scan.py` 2,491 -> 2,019 lines. Widget helpers moved to `rs_ui/widgets.py`, one map-marks builder for the card map and Share map, docstrings cut to the comment rules.

**Fixed**

- RhinoData Share map: draws the bookmarks and ground of the system on screen. Was a map with no bookmarks when a searched system was shown, or when the live system had no bodies listed yet.

## 6.4.8

**Changed**

- Bookmark card: Mark depleted on a bookmark the 14 d regen took off Depleted, with no ton refined there since, keeps the first depletion date and reads "still depleted at 15 d, look again in 7 d". The mark comes off again 7 d after that look. Was a new depletion dated that day (issue 21). Tons refined since the regen: a new depletion, as before.
- Bookmark data: each such look is kept in `rechecks` (timestamps).
- Bookmark card: Set active on a bookmark at Amount Depleted also sets Amount to unread (`-`).

**Fixed**

- Minimap and card map: a new bookmark saved with Amount Depleted is a grey ring, and its card offers Set active. Was a pale dot and Mark depleted. Bookmarks already saved this way under 14 d old are dated by their marked time on start.

## 6.4.7

**Changed**

- EDMC log: the home folder in paths and tracebacks is written as `~` (`~\AppData\Local\RhinoSpotter\...`), was `C:\Users\<account>\...`.
- EDMC log: `minimap: down, Elite not in front` no longer names the window in front. Was its title, e.g. a browser tab.

## 6.4.6

**Fixed**

- RhinoData bookmark list: a location line names its 3 most valuable materials (Cr/t), each once. Was one name per bookmark: 6 Iridium bookmarks read "Iridium, Iridium, ...".

## 6.4.5

**Changed**

- Rig radar: each rig is a band from 76 m (closest two rigs deploy) to 80 m, red while you are inside it, green once you are clear of every rig. Was a dashed red / thick green 80 m ring.

## 6.4.4

**Added**

- RhinoData: a gear beside MATERIAL FILTER opens the materials selection (same as Settings, Materials in the lists: Select...). OK saves at once and refills the panel Material dropdown and the RhinoData filter.

**Changed**

- Rig radar: a mouse button held 2 s or longer in the Rhino counts as a rig placed and teaches the rig button, was 0.5 s. A scan click is shorter than 0.5 s; 0.5 to 2 s is neither.

## 6.4.3

**Changed**

- A bookmark imported from a `RhinoData:` code is saved with commander `@Import-Shared`, was empty.

## 6.4.2

**Changed**

- Ctrl+Alt+R (trace the deposit border) and Ctrl+Alt+P (rig placed) only with `RHINOSPOTTER_DEBUG` set: they write trace files.
- Rig radar: a mouse button held 0.5 s or longer in the Rhino counts as a rig placed, was 1 s; a scan click is shorter than 0.5 s.

**Added**

- Settings: Rig button - First long press (default), Mouse 1 (left) or Mouse 2 (right). Set, it is used instead of the button learned from the first long press.

## 6.4.1

**Changed**

- Mouse presses go to `trace\presses-<date>.csv` only with `RHINOSPOTTER_DEBUG` set; a normal install writes no trace files.

## 6.4.0

**Added (experimental)**

- Rig radar: hold a mouse button 1 s or longer in the Rhino and a rig counts as placed; the first button held that long is the rig button until EDMC restarts. A radar under the guide arrow shows an 80 m ring round each rig on a 10 m grid and says how far to drive; the rings turn thick green when the next rig can go down. A double click on the rig button closes it; the line under the radar names the button.
- Every mouse press in the SRV with Elite in front goes to `trace\presses-<date>.csv`, to measure how long a rig press really is.
- Settings: Rig radar on/off, default on. Off: no presses logged, no radar.

## 6.3.5

**Added**

- RhinoData: under the search box, bookmarks, bodies and maps over all systems; the systems with bookmarks counted in its title.

## 6.3.4

**Changed**

- Minimap: the SRV marker is orange; it was the same pale blue as the bookmark dots (#8).
- Mining sheet: 1,131 locations (was 1,074).

## 6.3.3

**Added (experimental)**

- Ctrl+Alt+R: drive the deposit border; closes itself back at the start.
- Rig spots 80 m apart inside the border, arrow to each.
- Ctrl+Alt+P: rig placed, arrow to the next.

**Changed**

- Shared bookmarks: no import from the clipboard. Paste the RhinoData line into the import box under the bookmarks in RhinoData, press Import (or Enter).

## 6.3.2

**Changed**

- Est. left: 125-175 t a rig x Density (High x1, Medium x2, Low x3).
- Mining sheet: 1,074 locations (was 1,005).

## 6.3.1

**Fixed**

- No location warning: RhinoData colours (yellow on grey was unreadable), one line.

## 6.3.0 (tagged, not released)

**Changed**

- Panel and Edit: Location is a spinbox 0-50, like Rigs.
- Bookmark with Location empty and no location targeted: a warning asks for the number (Cancel saves nothing). Left at 0, the bookmark is saved at loc 0: it never ties a map and is fixed later with Edit.

## 6.2.0

**Changed**

- Map grid in dim yellow: the old grey did not show on the driven area.
- Panel: Amount starts at High (a deposit is High when first found); `-` is still in the menu.
- RhinoData: a depleted bookmark shows what it gave - `depleted (612 t)` in the list, `worked out (612 t)` on the card.

**Added**

- RhinoData: the panel (Location, Rigs, Material, Amount, Density, Bookmark) above the bookmark list, so the RhinoData hotkey is enough to bookmark (Settings, on by default). Same values as the EDMC panel; no version, landable count or RhinoData button in the copy.
- One RhinoSpotter per data folder: the plugin takes a lock at start and stays off, naming the holder, while the standalone runs on the same data (waits up to 5 s for an EDMC still closing).

## 6.1.0

**Added**

- Minimap in the ship (Settings, off by default): under 2 km above ground (radar range), over a map with a centre or a droppoint, it stays up with the ship on it. The grid sits on the centre, else the drop. The latest droppoint is saved with the map again; older maps without one show once a centre is set or the Rhino drops there. Nothing is painted from the ship. #16

**Changed**

- Map bookmarks: a pale dot, a hollow grey ring once depleted (was green/red, hard for red-green blind). The letter beside it is white and no longer touches the dot.
- Share map: the credits label over a golden circle is gone; the circle stays.
- RhinoData: made wider than it opens, the card pane and its map grow with it; the body list keeps its width.

**Fixed**

- Tons refined after Mark depleted (leftover fragments) opened a new cycle, so Mined showed "1 t". They now count into the depleted cycle.

## 6.0.0

**Added**

- Linux: hotkeys work while Elite has the focus (X11/XWayland). Chat commands stay as fallback. #12
- Log says what it runs on (Windows / Linux, Wayland/X11, Flatpak).

**Changed**

- RhinoData: body types in the left list fold, one open at a time. On open it is the type of the body you are at (in space: the picked one); click a type to open it and close the others.
- A body found by Spansh in a closed type only raises that type's count; the list does not open it.
- RhinoData: with a material picked, the type with the highest % of it is on top, and each type shows its %.

## 5.8.0

**Added**

- Settings: pick which materials the lists show (Materials in the lists > Select...). #10
- Linux: chat commands `!rs center`, `!rs border`, `!rs zoom`, `!rs data` instead of hotkeys. #12

**Fixed**

- Linux: guide arrow no longer sits between two monitors; drag it, right-click resets. #11
- Linux: bookmarks survive a restart in Flatpak EDMC. #9
- Linux: "open folder" works.

## 5.7.12

**Fixed**

- The update check ran every hour and turned the Bookmark button into Update
  mid-session; a press meant to bookmark updated the plugin instead, and the
  bookmark was not saved. The check now runs once, when EDMC starts.

## 5.7.11

**Fixed**

- The guide arrow stayed up after HERE, and the card kept "Stop the arrow",
  while Elite was not the window in front (RhinoData open, say): `overlay._tick`
  returned before the HERE clock. Arrival and the 10 s clock now run with the
  game in the background; only the drawing waits for focus.

**Changed**

- README: a Features list at the end.

## 5.7.10

**Changed**

- Bookmark on a spot that already has a bookmark within 100 m
  (`cards.SAME_SPOT_M`) updates it whatever its material: the material is
  taken too (`cards.nearby(any_material=True)`). Changing the material and
  pressing again gave a second bookmark at 0 m. Position, marked_at, location
  and counted tons stay; the status line says "Monazite -> Alexandrite".
  A shared code still merges only with the same material.

## 5.7.9

**Fixed**

- A bookmark filed under a mistyped Location number stayed folded away when
  you came back to it. RhinoData now also unfolds, on open, every location
  with a bookmark within 5 km (`scan.UNFOLD_M`) of the Status.json position,
  whatever number it carries. Live system only, needs a position; bringing
  the window to the front does not unfold, so a hand fold stays.

## 5.7.8

**Fixed**

- A Spansh answer after the honk brought RhinoData to the front and took the
  focus from the game (`main._add_spansh` went through `scan.show`). Now only
  the rail is rebuilt in place (`scan.refresh_rail`); a full redraw only when
  the picked body changes with it. Nothing opens when the window is closed.
- Docs pictures re-rendered.

## 5.7.7

**Added**

- RhinoData's Mined column and the card's tons line update 5 s
  (`main.QUIET_S`) after the last ton counted into a bookmark; by-products
  and unplaced tons do not restart the wait. Set in place (3 ms measured),
  not a redraw.

**Fixed**

- Picking a bookmark rebuilt the whole window and flickered: now two rows are
  relit and the card pane rebuilt (35 ms against 176-212 ms for the window).

## 5.7.6

**Added**

- The map above a bookmark's card marks the picked bookmark with a blue diamond,
  drawn on a Tk canvas over the cached picture: a pick costs no re-render.

**Changed**

- RhinoData opens with every location folded but the one you are at: the
  panel's Location, and the location of a bookmark within 175 m of the SRV.
  Was every location unfolded. `scan._state["opened"]` replaces `"collapsed"`.

## 5.7.5

**Added**

- Material menus (panel, RhinoData filter, Edit dialog): with the menu open, a
  letter highlights the first material starting with it (Enter picks it), or
  picks it when only one does. Windows menu mnemonics (`scan.letter_jump`); the
  panel's "select material" takes none.

**Changed**

- Ctrl+Alt+B before Ctrl+Alt+Z keeps the point (`border_at`, saved with the map)
  instead of refusing: nothing is clipped, the hint says "border kept - set
  center", and Ctrl+Alt+Z turns it into the border measured from the centre.

## 5.7.4

**Added**

- Settings: Golden circle radius, 500-2500 m in 250 m steps (`rhinospotter_golden_m`),
  default 1250. Applied at start and on OK, to the gold circles and to RhinoData's order.

**Changed**

- RhinoData lists a location's bookmarks in clusters: the one with the most rigs,
  then every one within the golden radius of it by rigs, repeated on the rest;
  worked out last. Was marking order.
- Golden groups are those clusters (`coverage.clusters`): 5+ rigs, or 4+ when no
  cluster on the map reaches 5. The circle sits on the spot with the most rigs.
  Was any point within 1.5 km; groups overlapped and counted spots twice.
- Default golden radius 1.5 -> 1.25 km: at 1.5 km the ship dropped out of sight.
- The picked body in the RhinoData rail: name bold in gold, the accent bar gone.

**Fixed**

- The map above a bookmark's card and the dock picture fed every bookmark on the
  body to the golden groups, not only the ones the map reaches: another location's
  5-rig cluster kept this map's circles off it. Now as Share map.

## 5.7.3

**Added**

- RhinoData marks the bookmark the SRV is at (SRV only): within 175 m
  (`yields.ATTRIBUTE_M`) its row gets a ◉, its location unfolds and the card
  shows it, so Mark depleted is one click. Checked when the window opens and
  when it comes to the front (`<Activate>`); redrawn only when that bookmark
  changed, and a bookmark picked by hand in the meantime stays picked.
- A Depleted mark 14 days old (`yields.REGEN_DAYS`, assumed) comes off on its
  own, at start and on every jump; an Amount of Depleted (also one read off
  the HUD at marking) becomes unread. The mark's date is kept in `regrown`,
  and the log names each bookmark it took off.

**Changed**

- An open cycle ends as `expired` 14 days after its first ton if nobody
  marked the deposit depleted; the next ton opens a new cycle. Expired cycles
  never count as a measurement.
- Mined column: the tons of the current cycle. The card keeps what the
  deposit held - min-max over measured cycles, or at least the largest cycle.
- `rs_tests/make_docs_images.py` refuses a grab when another program's window
  covers it.
- Minimap: a disc of new ground redraws only the layer around it, not the
  whole 20 x 20 km layer. Median per disc 93 -> 19 ms at 640 px, 53 -> 11 ms
  at 480, 8 -> 2 ms at 180. Pixel-identical to a full redraw and to 5.7.2
  (`rs_e2etest/layer_e2e.py`, 26 saved maps).
- README shorter, one screenshot a feature; `docs/API.md` technical only.

## 5.7.2

**Fixed**

- Share bookmark and Copy coords set the status line in place instead of
  redrawing the whole RhinoData window: the window flickered on every press.
- The clipboard import retries on the next 1 s poll when another program has
  the clipboard open; that change was skipped for good before.

## 5.7.1

**Added**

- Card: **Share bookmark** in place of Share map (Share map stays on the
  location line). Puts `RhinoData:<code>` on the clipboard; a running
  RhinoSpotter that finds a code on its clipboard imports it. Not imported:
  codes shared or imported before by this install (SHA-256 digests in `meta`)
  and bookmarks already here (same material within 100 m). No commander, dates
  or tons in the code. The clipboard text is read only when Windows'
  clipboard sequence number moves.
- Bookmark table: Brg and Dist columns - bearing and distance from the centre
  of the saved map the bookmark lies on, set with Ctrl+Alt+Z. `-` with no map
  there or no centre set.

**Changed**

- Tons count only into a bookmark of the material refined, within 175 m.
  By-products are no longer written to the bookmark; they are counted and
  logged at shutdown as `t by-product not counted`. Cycles written by 5.6.9
  keep their by-product tons in Mined.
- Bookmark table: Material column 22 -> 17 characters, and Edit is packed
  before the labels, so a narrow pane clips Est. left instead of the button.
- Bookmark table header in Consolas 9, as the rows: at 8 it drifted left of
  the columns it names.
- The four card buttons under Guide me there are one width (2 x 2 grid).
- Copy coords and Share bookmark write the clipboard through Win32: Tk's
  clipboard text was gone once EDMC closed.
- `mining_sheet.json`: 1005 locations (was 992; 13 more rock 80%+ metallic
  magma) and the prices of 2026-09-24.
- Docs pictures re-rendered.

**Fixed**

- A list's scroll restore is scheduled on the Tk root, not its canvas. Two
  redraws back to back raised `TypeError: <lambda>() missing ... 'event'`.

## 5.6.9

**Added**

- Tons collected at a bookmark, from `MiningRefined`: 1 event = 1 t, to the
  nearest bookmark within 175 m on that body, material match before distance.
  By-products under their own name. Tons with no bookmark in range, or no
  Status.json reading, are counted and logged at shutdown.
- Cycles: first ton to the Depleted mark, holding the rigs, Density and Amount
  at the open. One opened at Amount High and closed depleted is the deposit's
  capacity; two give its min-max. A depleted spot mined again opens a new one.
- Bookmark table: Mined column - the best measured cycle, or ≥ the tons so far.
- Card: tons collected, capacity, and days since the Depleted mark against
  `yields.REGEN_DAYS` = 14, assumed, not measured.
- `python -m rs_core.yields`: t/rig per Density band against
  `deposit.TONS_PER_RIG`. Prints, never writes.

**Changed**

- The location map's picture cache keys on the bookmark fields it draws, not
  `database.revision()`: a yield write every 30 s threw the 70-160 ms repaint
  away.
- `spotcard.save` keeps dict and list values instead of `str()`-ing them. An
  Edit or a re-mark turned `yield` into a string every later read raised on.
- `cards.edited` / `cards.updated` re-read `yield` off the row; Amount Depleted
  set there closes the cycle, as the Depleted button does.

## 5.6.8

**Fixed**

- An open RhinoData window did not show a bookmark just made until it was clicked. It redraws after every saved or updated bookmark, without coming to the front.

## 5.6.7

**Changed**

- Golden circles are at most 1.5 km in radius. The 2.5 km limit picked the members but not the circle, which sits on their centroid and was drawn up to 3.4 km (HIP 44291 4 a). A group whose circle would exceed 1.5 km is dropped; a smaller one inside it can still show.

## 5.6.6

**Fixed**

- An open RhinoData window kept showing the system it was opened in after a jump. It redraws on FSDJump, CarrierJump and Location now, without coming to the front; a system picked in the search box stays shown.

## 5.6.5

**Fixed**

- The map on the Bookmarks page circled every golden group; it shows the best 3 by Cr/h now, as Share map and the minimap do.

## 5.6.4

**Fixed**

- A moved Saved Games folder was not found: Status.json and the journals were looked for under `%USERPROFILE%\Saved Games`. The path was fixed at import, ~1.4 s before EDMC's monitor starts. Now looked up once a start, in order: the folder EDMC watches, the one typed in EDMC's settings, EDMC's default (the Saved Games known folder), then `%USERPROFILE%`. Kept once EDMC's monitor answers.

## 5.6.3

**Fixed**

- `replay.py --rebuild` replaced each cached body with the journal's, dropping Spansh's location counts; it merges now, journal fields over the cache.
- `replay.py --testmode` replaced the whole system, dropping cached bodies the journals did not name; merged the same way.
- `replay.py` with the database locked read an empty cache and saved over it, wiping the system, then printed "rebuilt N" and exited 0. The system is left as it was, printed as FAILED, exit code 1.
- `rs_api.revision()` did not move when a depleted mark was taken off or a bookmark edited unless it was the newest row. It is a CRC over every row now: 0.6 ms at 62 bookmarks, 11 ms at 5,062.

**Changed**

- UI and flow tests are end to end in `rs_e2etest/` (minimap, hotkeys, update, migrate/replay/API); the unit tests they replaced are gone.

## 5.6.2

**Changed**

- Minimap and guide arrow re-send `HWND_TOPMOST` at most every 5 s while standing still; at once on a move, a re-show or after a failed send. The arrow's Tk `-topmost` + `lift()` every 500 ms is gone. Mitigation until exclusive fullscreen is tested against a window raised over it every tick.

## 5.6.1

**Fixed**

- Minimap fell behind Elite after another window (e.g. a shared map picture) took the front, and stayed there. `SetWindowPos(HWND_TOPMOST)` was sent untyped and refused with error 1400 on every tick since it was written; it is typed now, and the lift that ordered the map against Elite's window - putting it behind - is gone. Same fix for the guide arrow.

## 5.6.0

**Changed**

- **Place the map** shows the map with Settings open, in the SRV or not. Drag it anywhere, any monitor; double-click or Esc locks it.
- Free move: position saved as screen pixels, clamped to the nearest monitor. No longer follows the game window. Free move off: game-window corner as before.

## 5.5.1

**Added**

- **The ground under the map is lit.** One heightfield a ground family, shaded by a sun at 315 degrees, 34 degrees up: craters with rims and ejecta apron, fracture networks, snow lying on the flat and in the hollows with blue ice in the wind scours, ore veins on the metal grounds. Made in EDIntel's `lab/radar_backgrounds/hifi.py` with numpy and scipy; what ships is a picture, so the plugin still loads it with PIL alone.
- **The saved map picture is drawn on that ground too**, where it was a plain dark field before.
- **The picture carries the three best golden groups, priced.** Every group of bookmarks within 2.5 km whose rigs add up to five was circled; now the best three by credits an hour are, each labelled with what a trip takes out - 11 t a rig position at that spot's median price. The hour is 300 s a spot (12 pieces, one every 25 s, the rigs at a spot running together) plus the drive round its members at 25 km/h.

**Changed**

- **Share map** draws the picture again on every press. It opened the saved PNG before, so a location marked or worked out since kept the picture it was saved with.
- Textures ship as JPEG at quality 90, no chroma subsampling: 2.3 MB against 15.1 as PNG, within 3 of 255 a pixel at the size the map draws them, and 19 ms to decode against 80. The PNG set from before is deleted at startup once the JPEG is in place - the in-plugin update replaces the whole folder anyway, this is for an install unzipped by hand.
- The settings tab lays its rows out by counter, and a test builds it. Two widgets went into the same row when one was inserted by hand.
- 5.5.0 was withdrawn minutes after it went up; this is that release with the textures at a tenth of the size and the Ground switch dropped.

## 5.4.0

**Added**

- **Search a system** in RhinoData. A box at the top of the rail, over the system name, listing the systems you hold bookmarks in - three letters before it answers, three matches at most, most recently marked first. Picking one shows that system's bodies and bookmarks, read from the body cache, so it works with the ship parked anywhere. A green **Back to \<system\>** under the name returns to the one you are in. Bookmark is untouched by it: marking always lands in the system the journal says you are in, never the one being looked at.

**Fixed**

- **Share map** on a location whose map had no picture did nothing visible. The PNG is written when the SRV goes back in the ship, so a drive that ended any other way left the points in the database and nothing to open - and the only sign was a line at the foot of the middle pane. The picture is now drawn from those points on the press, saved, and opened.
- **The minimap blinked once a second when the game was over it.** Getting back above a borderless Elite was two calls, out of HWND_NOTOPMOST and back in, and between them the map is not topmost - so the game was composited over it for that frame. It is one `SetWindowPos` against the game's own window now, which also fixes it not sticking: re-entering the topmost band does not put you at the front of it, ordering against a named window does.
- That lift logged at INFO on every tick - 2,010 lines in one day. It is debug, and only when the state changes.

## 5.3.1

**Fixed**

- The panel's **Material** box and RhinoData's material filter were one control. Picking a material to bookmark refiltered the window, and mining anything on the ground refiltered it again through the prefill - the window jumped to gold because a by-product was refined. They are two variables now: the box names the next bookmark, the picker under the system name narrows the window, and neither touches the other.
- **All** is gone from the panel's Material box. It was only ever the way back out of the filter; a bookmark cannot be named "All", and pressing Bookmark with it selected was refused anyway. The RhinoData picker still carries it.

**Changed**

- `mining_sheet.json` refreshed: 992 mining locations, up from 928. Scorpii Sector MC-V a2-3 8 a, an icy body, added 19 of them. No material crossed the 50,000 Cr/t line, so the default dropdown is the same 18.

## 5.3.0

**Added**

- **Edit** at the end of a deposit row opens the bookmark for correction: material, rigs, amount, density and location. Coordinates, heading and the time it was marked are readings taken at the press and stay as they were; the dialog shows the coordinates but does not offer them. Closes #4.

**Changed**

- Standing on a deposit and pressing Bookmark again now updates the rig count as well as Amount and Density. Rigs is the field guessed at the first mark - you set 4 and the deposit turns out to hold 3 - and until now a re-mark could not correct it. Each field is only taken when set, so an empty Rigs box or a picker left at "-" still wipes nothing.
- Comments and docstrings converted to a technical register in `grounds`, `palette`, `names`, `atomic`, `logging`, `paths`, `deposit`, `spotcard`, `guide` and `cards`. The rule is in `CLAUDE.md`; the remaining modules follow.

## 5.2.1

**Changed**

- The settings switch reads **Show materials under 50,000 Cr/t**. It was "Offer the low value ones too - under 50k Cr a tonne at their best ground", which described the idea rather than the control.

## 5.2.0

**Added**

- **Offer the low value ones too**, on the settings tab. Off by default: the Material dropdown, the picker in RhinoData and the rates line under a body carry only materials worth 50k Cr a tonne or more at their best ground - 18 of them. On, all 38. The switch never touches a bookmark that already names a cheap material, its card, or its code on the minimap; it decides what can be picked, not what was.
- Picking a bookmark draws the saved map it lies on over its card, above the buttons: the ground driven around it with every bookmark of the body on it, no title and no legend. Of the maps that reach the bookmark it is the one whose centre is nearest - the same tie the Mapped tab counts with. A bookmark on no saved map leaves the card as it was.

**Fixed**

- Bromellite had no price and so no code on the minimap: its dots were the only unlabelled ones. No mining location read so far has carried it, so the sheet has no rows to take a median from; its galaxy-wide average sell price, 33,396 Cr, stands in until one does. That puts it in the low value half.
- Palladium was missing from the Material dropdown. It pays 53k and could not be bookmarked at all. The list is now every material the mining sheet prices plus bromellite, which is minable and has no rows yet, instead of a short list kept by hand beside it.

**Changed**

- Deuterium, jadeite, magnesite, olivine, osmium and quartz pyroxenite were in the dropdown and are under 50k, so they are hidden until the new switch is on - unless you already have a bookmark naming one, or are mining it right now. Both stay pickable whatever they pay: a second mark is matched to the first on the material's name, so a name the dropdown cannot produce is a bookmark that can never be refreshed, only duplicated.
- Long names are shortened where a column cannot hold them: Methanol Monohydrate Crystals reads Monohydrate. Low Temp Diamonds now abbreviates to LTD as it always said it would - the short-name table knew two older spellings of it and not the one in use.
- A ground whose every material is under the line says so, instead of "nothing measured on this ground yet", which was a measured ground calling itself unmeasured.

## 5.1.1

**Added**

- `rs_api.bookmarks()` carries `planet_radius`, asked for by ED Hotspots Finder: with it a reader can measure the distance between two marks the way this plugin does, in metres over the sphere, instead of in degrees. `None` on bookmarks made before the plugin recorded it - about a third of an older commander's marks.

**Changed**

- The Rigs box stops at 10. It went to 12, which is not a number anyone can enter in the game; 6 is the standard deposit and 7 is rare.

## 5.1.0

**Added**

- **Free move** for the minimap: Settings -> Place the map takes the mouse for a moment, you drag it where you want it, then double-click or press Esc. The position is kept as an offset from the game window, so moving or resizing Elite takes the map with it, and it is pulled back inside if the window shrinks. The corner setting still rules when Free move is off. A hover handle was the obvious design and cannot work: the window is click-through, so the mouse passes through it to the game and it never feels a hover.
- `rs_api.py`, a read-only interface for other tools: `bookmarks()`, `bodies()`, `revision()`, `version()`. Works inside EDMC and from a separate program, imports neither EDMC nor Pillow, and opens the database `mode=ro` so a reader cannot lock the plugin out, change anything or create a database by reading too early. `rs_api.SCHEMA` is 1: keys are added, never removed. See docs/API.md. Two projects were reading the plugin's storage directly and broke when it moved from JSON files to a database; this is the part that does not move.
- The settings tab has a picture in the README.

**Fixed**

- The journal folder is EDMC's answer, not a path spelled out here. `monitor.currentdir` first, then the `journaldir` setting, then the Windows default. A moved journal folder, a second install or a synced profile used to read as "not flying".

## 5.0.1

**Fixed**

- The minimap went behind the game on the way back from an alt-tab and stayed there. The map and a borderless game are both topmost, the last window raised wins that group, and asking for HWND_TOPMOST while already topmost does not reorder inside it. The map now checks every tick whether Elite sits above it and drops out of topmost and back in when it does.

**Changed**

- The plugin logs at info rather than warning. The nine info lines are once-per-event - the map going down and coming back with the reason, a guide starting and closing, a migration - and "the map vanished and I do not know why" used to need RHINOSPOTTER_DEBUG=1 and a restart to answer, by which time the state that hid it was gone.

## 5.0.0

**Changed**

- RhinoData is one window with three panes instead of three pages with a Back button: the bodies of the system on the left, the bookmarks of the picked body in the middle, the picked bookmark on a card to the right. Nothing navigates away, so there is no Back anywhere.
- The window opens at 60% of the screen and keeps that size; it no longer measures its content and resizes on every step.
- Bookmarks fold into their mining locations. A location line says how many deposits it holds, which materials, how many are worked out, how far the nearest one is, and carries its Share map. Fold all / Open all sits over the table.
- The card holds what the row used to: coordinates, heading, distance, the HUD reading, the tons-left estimate, what the material is worth on that ground, and the buttons - Guide, Share map, Mark depleted, Copy coords, Delete. Copy coords is new.
- The card follows what is open: the picked bookmark while its location is unfolded, otherwise the first deposit of the first open location, otherwise nothing.
- Bookmarks and Mapped are tabs on the body, not separate pages. Every map row is selectable on its own, including maps tied to no location.
- The rail carries each body's distance in Ls, its location count and its bookmark count; the material filter drives all three.
- The materials line under a body is green for a material that body already has a bookmark for. A picked material leads the line whatever its rate.
- Long material names are shortened where a column or a sentence cannot hold them: Low Temperature Diamonds to LTD, Periclase Dunite to P. Dunite.
- The bookmark rows lost their Distance column - the location line carries the nearest, and Guide answers the rest.

**Fixed**

- The wheel scrolls whichever list the pointer is over, and puts back whatever EDMC had bound to it.
- A click no longer sends either list back to the top.
- The material filter no longer changes what counts as mapped: a map is driven ground, not a material.
- Stop the arrow is reachable from the body heading whenever an arrow is up, whatever the card is showing.
- The window gives up being topmost as soon as the game is clicked back into. It used to stay in front until it was closed: the FocusOut that was meant to release it lands on whatever button inside the window had the focus, not on the window.

## 4.7.2

**Changed**

- Only the Rhino paints and shows the minimap; the Scarab and Scorpion paint nothing. The SRV type comes from LaunchSRV and is kept in EDMC's config for a login inside the SRV; with none known the SRV counts as the Rhino.
- Minimap switched off in Settings: not shown and nothing recorded. Switching it on is a new launch: a map within reach carries on, otherwise a new one starts.

## 4.7.1

**Fixed**

- Settings tab missing since 4.6.0: the hotkey rows mixed pack and grid inside EDMC's frame, Tk refused, and EDMC dropped the whole tab.

## 4.7.0

**Added**

- Minimap ground textures by body type: icy, rocky ice (half ice, half rock), rocky (rock 80%+), high metal content (35% metal on rock), metal-rich. Bodies with no known ground keep the plain background.
- Textures ship as PNGs in `texture/`; loaded once per body and zoom (75-89 ms), redraws stay at 14-15 ms.

## 4.6.2

**Changed**

- Minimap: the SRV marker keeps its 1x size at every zoom; zooming grows the ground, not the marker.
- Minimap: the hotkey rows (set center, set border, zoom) a step smaller than the rest of the text.

## 4.6.1

**Fixed**

- Guide arrow came up top left instead of top middle of Elite when Guide was pressed with the game behind; placed through Win32 now, as the minimap is.
- RhinoData button or hotkey on an open window brings it to the front, restoring it when minimised; before, it only redrew in place.

## 4.6.0

**Added**

- Ctrl+Alt+M 4x step: the 2x window showing 6 km across instead of 12.
- Hotkeys configurable in Settings: modifier set plus key for each of the four; the minimap rows show the keys in use.
- Saved map picture circles golden groups in gold: 5+ rigs, none depleted, all within 2.5 km (2/2/1/1, 2/2/2, 2/3/1, 3/3, 2/1/1/1, 1x6).

**Fixed**

- Just-made bookmarks expired on the wrong clock since 4.5.0: unpriced ones vanished at once, others never expired.

**Changed**

- Hotkey row reads "Ctrl+Alt+M  zoom".
- Zoomed in, painted ground is drawn at 2x detail and scaled up; layer rebuild 56-105 ms instead of 205-369 ms.

## 4.5.2

**Fixed**

- Location prefilled only from a bookmark within 3 km (was 10 km); neighbouring locations no longer pull.
- Location cleared on takeoff; kept when the ship is sent away from the SRV.

## 4.5.1

**Fixed**

- Ctrl+Alt+M scales the map only; frame, header and hotkey rows keep their 1x size.
- `mining_sheet.json` regenerated from 928 mining locations (was 867, 2026-09-14).

## 4.5.0

**Added**

- Center set with Ctrl+Alt+Z shown as a blue dot, smaller than a bookmark.
- Lines between bookmarks: solid to the nearest of the same material, dotted to the nearest of the next material down in price.
- Each line carries its length, beside its middle.
- Ctrl+Alt+M toggles 1x / 2x map size, remembered across restarts, capped at 640 px.
- Lines and distances only at 2x.

**Changed**

- Only bookmarks on the map are joined up.
- Fonts are cached.

## 4.4.3

**Changed**

- Density has its own row under Amount.
- README pictures and text updated to 4.4.x.

## 4.4.2

**Added**

- Tritium in the material list.
- Setting: keep the minimap up when alt-tabbed out.

## 4.4.1

**Changed**

- Tons-left range counts Density: Low 275-300 t, Medium 370-400 t per rig position.

## 4.4.0

**Added**

- Ctrl+Alt+D opens RhinoData over the game; Escape closes it.
- Distance to each bookmark from where you stand.
- Column headings on every table.
- Material price beside its rate on the body list.
- Every body row opens that body's page.

**Changed**

- RhinoScan renamed RhinoData.
- Picking a material redraws the window in place.
- One material filter for the whole plugin.
- Volcanism column shows the kind, e.g. "major metallic magma".
- Bookmarks and Mapped are buttons.

## 4.3.7

**Changed**

- Landing note names the matched bookmark and clears after 8 s.
- README panel screenshot updated.

## 4.3.6

**Added**

- Hint shows Spansh completeness, e.g. "Spansh 31/40 bodies - FSS for the rest".

**Fixed**

- Minimap map write no longer runs on the UI thread.
- "Spansh unreachable" clears after the one-hour pause.

## 4.3.5

**Added**

- Bodies from Spansh are tagged `spansh` until your own scan replaces them.

**Changed**

- Spansh not asked again for 30 days after it answered.
- A non-system answer from Spansh counts as a failure.
- Mining no longer overrides a material picked by hand.

**Fixed**

- Your own mining location count survives a restart.

## 4.3.4

**Fixed**

- Saved map picture showed gravity in m/s² labelled "g".

## 4.3.3

**Changed**

- Spansh not asked for undiscovered systems, for 30 days after an empty answer, or for 1 h after a failure.
- Hint "New system - FSS planets" in undiscovered systems.

## 4.3.2

**Changed**

- Shorter hints under the buttons.

## 4.3.1

**Changed**

- Spansh asked on honk, once per session per system; requests send a User-Agent.
- Hint line follows the honk.

## 4.3.0

**Added**

- Landable bodies from Spansh; your own scans and counts take precedence.
- Mining a material picks it in the dropdown.

**Fixed**

- Two writes within two seconds no longer drop the first.
- EDMC closing waits for a write in progress.
- A briefly locked database no longer hides the bookmark dots.
- A lost `migrate.done` is rebuilt instead of re-importing JSON.

## 4.2.2

**Fixed**

- With a material picked, bookmark counts and lists show only that material.

**Changed**

- README shortened.

## 4.2.1

**Fixed**

- Picking a material no longer moves the RhinoScan window.

## 4.2.0

**Changed**

- Bookmarks, bodies and map points in one SQLite file, `%LOCALAPPDATA%\RhinoSpotter\db\rhinospotter.db`.
- First start imports the old JSON and writes `db\migrate.done`.
- EDMC closing backs up the database; newest two copies kept.
- Settings: "Delete migrated JSON".
- Records keep SystemAddress and BodyID.
- Panel "bookmarks" link removed.

## 4.1.13

**Changed**

- Landing within 10 km of a bookmark sets Location from that bookmark.
- Dropping the SRV from a hover fills Location.

## 4.1.12

**Changed**

- Drive rings counted out from the center: 3.75 km, then every 1.75 km.

## 4.1.11

**Fixed**

- The once-a-second poll no longer stops for good on one error.

## 4.1.10

**Changed**

- Amount before Density, as on the HUD.

## 4.1.9

**Added**

- On or over a body, RhinoScan opens on that body's bookmarks.
- Three best-paying materials for the body's ground under the bookmark count.
- Material filter beside the body name.

## 4.1.8

**Changed**

- Tons-left range by rig positions: 275-300 t each, times the Amount share.
- Same material within 100 m updates the existing bookmark.
- Bookmarks save the planet radius.

## 4.1.7

**Added**

- Density and Amount pickers; bookmarks show a tons-left range.

**Fixed**

- Mining sheet no longer counts one body's reads twice.

## 4.1.6

**Changed**

- RhinoScan opens wide enough for every row.
- Picked material leads its ground's line in bold.
- Mapped page note moved above the list.

## 4.1.5

**Added**

- "Mapped N/M" per body, with a page listing mapped locations and their maps.

## 4.1.4

**Changed**

- Metallic and rocky magma are separate grounds.
- Mining sheet is `mining_sheet.json`, replaced on every update.

## 4.1.3

**Changed**

- Rocky grounds named composition first, e.g. `rock 80%+ [magma]`; old names still read.

## 4.1.2

**Changed**

- Rocky body with silicate magma is its own ground.
- Mining sheet refreshed with prices for cheap materials.

## 4.1.1

**Changed**

- Bookmark dots green when active, red when depleted.

## 4.1.0

**Added**

- Bookmarks can be marked depleted; saved as `depleted_at`.

## 4.0.2

**Changed**

- Status line names the Update button when a release is out.

## 4.0.1

**Fixed**

- Update button could not be pressed when EDMC started off the ground.
- Update check runs hourly.

**Changed**

- Update check no longer uses the GitHub API.
- A failed check is logged once per session.

## 4.0.0

**Added**

- Ctrl+Alt+B sets the location border; needs a center.
- With a border, drive rings run from the center out to it.

**Changed**

- Setting a border deletes painted ground outside it.
- README shows the minimap three ways.

## 3.7.0

**Added**

- Ctrl+Alt+Z sets the map center.

**Removed**

- Droppoints as map marks and in saved maps.

## 3.6.1

**Changed**

- Droppoint rings at 3 and 5 km (were 2 and 4).

## 3.6.0

**Removed**

- Bookmark card PNG and the Card button.

**Changed**

- Only warnings and errors go to EDMC's log; `RHINOSPOTTER_DEBUG=1` for everything.
- README shows a shared map picture.

## 3.5.2

**Changed**

- Bookmarks grouped by location, Share map per location.

## 3.5.1

**Changed**

- Saved map picture without droppoints and rings.
- Share map opens the last map picture of the body.

## 3.5.0

**Changed**

- Minimap 85% opaque.
- Rings at 2 and 4 km around the latest droppoint.
- Saved `map N.png` has a title and a legend.

## 3.4.0

**Changed**

- Guide stops 10 s after HERE.

## 3.3.0

**Added**

- Material codes on bookmark dots: T, TH, TI, TR by value.

**Changed**

- Droppoints unnumbered and smaller.
- Debug lines only with `RHINOSPOTTER_DEBUG`.

**Fixed**

- Minimap could stay hidden after RhinoScan and Guide.

## 3.2.0

**Added**

- Bookmarks on the minimap and the saved map.

**Changed**

- Minimap and guide arrow hide while Elite is not in front.

## 3.1.0

**Added**

- Minimap saved per body in `coverage\<Body>\map N.json.gz`; a launch within 10 km continues it.
- `map N.png` saved on docking.
- Settings show saved map count and size.

**Changed**

- Minimap reach 10 km, 12 km across, 1 km grid.

## 3.0.0

**Added**

- Minimap over the game in the SRV, painting a 2 km scan disc per fix.
- Map size 22% of game window height, 180-480 px.
- Settings tab: minimap on/off and corner.

**Changed**

- RhinoScan's top three materials by pay per location, not likelihood.

## 2.10.0

**Changed**

- Guide arrow drawn as a shaded shape.
- Overlay stays topmost and centers when the Elite window is not found.
- Scan window measures fonts once.
- Honk written once every two seconds.

**Removed**

- Unused measuring wiring and dead code.

## 2.9.1

**Changed**

- "completed" shows on the Bookmark button for 5 s.

**Fixed**

- Pending restore cancelled at shutdown.

## 2.9.0

**Changed**

- Bookmark only enabled on the ground (100 m or less).
- Ground table carries all 37 materials.

**Fixed**

- Landed poll cancelled at shutdown.

## 2.8.2

**Fixed**

- Scan window footer no longer flips between one and two lines.
- README screenshots regenerated.

## 2.8.1

**Changed**

- Guide error message shows for 10 s; a working guide survives taking off.

## 2.8.0

**Added**

- Delete button on every bookmark, with confirmation.
- Landing fills Location from `Touchdown`.

**Fixed**

- A guide state with no arrow closes the overlay after 6 s.
- Retargeting Guide no longer doubles the poll.

## 2.7.0

**Added**

- Bookmark list inside the scan window, with Back.
- Guide: arrow over the game pointing to the bookmark.
- Card opens the bookmark PNG.

**Removed**

- HTML bookmarks page.

## 2.6.1

**Changed**

- Bookmarks page sorted by rig count.

## 2.6.0

**Added**

- Bookmarks open as an HTML page.

## 2.5.0

**Changed**

- Create Card renamed Bookmark.
- MeasureSpot button removed.

## 2.4.1

**Changed**

- Open-border warning removed from the panel; logged instead.

## 2.4.0

**Added**

- Measurement closure shown; summary logged.

## 2.3.2

**Changed**

- Panel explains how to measure.

## 2.3.1

**Fixed**

- Small patches measured as zero rigs.

## 2.3.0

**Added**

- MeasureSpot: drive a patch border, get area and rig count.

## 2.2.1

**Fixed**

- Replaying two visits to one system merges them.

**Added**

- `--rebuild` fills the cache from all journals.

## 2.2.0

**Changed**

- Screenshot conversion moved to the RhinoAnalysis plugin.

## 2.1.1

**Added**

- GPL-3.0 licence.
- `VERSION` readable from `load.py`.

## 2.1.0

**Added**

- Card count per body, opening the newest card.
- JSON sidecar per card.
- Material picker in the scan window.

**Changed**

- MiningCard renamed Create Card.

## 2.0.2

**Changed**

- System known from the first journal line EDMC hands over.
- Material filter for RhinoScan.
- Material dropdown restyled.
- Landable count moved to the top row.

**Fixed**

- No traceback from worker threads at shutdown.

## 2.0.1

**Changed**

- Card shows coordinates instead of altitude.

## 2.0.0

**Added**

- RhinoScan: landable bodies of the system by ground type, with material rates.
- Mining location counts from the journal, cached per system.
- Test mode: `python -m rs_core.replay`.
- Update button.
- 164 tests.

**Changed**

- Code split into `rs_core`, `rs_ui`, `rs_tests`.
- One palette for cards and windows.
- Panel layout: Location and Rigs on one row.

## 1.1.0

**Changed**

- Marking a location twice keeps both cards.

## 1.0.0

- MiningCard. Screenshot conversion with sidecars.
