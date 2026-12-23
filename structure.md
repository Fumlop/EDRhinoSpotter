# RhinoSpotter - Project Structure

## Overview

An EDMC plugin for Elite Dangerous surface mining. Two things it does: render
the patch you are standing on as a PNG card, and tell you which bodies in this
system are worth landing on.

The split that matters: **nothing in `rs_core` imports tkinter, and nothing in
`rs_ui` does real work.** That is what lets `rs_tests` run the logic under a
bare interpreter, with no EDMC, no display and no game.

## Directory Structure

```
RhinoSpotter/
├── load.py              EDMC lifecycle hooks, and nothing else
├── rs_core/             everything that is not a widget
├── rs_ui/               everything that is
├── rs_tests/            pytest suite
├── rs_e2etest/          end-to-end harnesses
├── mining_sheet.json    the mining sheet, frozen when the plugin was packaged
├── cards/               rendered cards (gitignored)
├── data/                screenshots and sidecars (gitignored)
├── docs/                screenshots for the README and INSTALL
├── INSTALL.md
├── pytest.ini
├── README.md
├── CHANGELOG.md
└── structure.md         this file
```

## Entry point

- **[load.py](load.py)** - the EDMC contract. `plugin_start3`, `plugin_app`,
  `journal_entry`, each forwarding to `rs_ui.main`. Kept this thin on purpose:
  EDMC reloads this file, and a file that only forwards cannot break in a way
  that needs EDMC restarted to diagnose.

## Core (`rs_core/`)

No tkinter anywhere in here.

- **[spotmark.py](rs_core/spotmark.py)** - Status.json -> one marked spot.
  Status.json is live-only: position and the targeted mining location vanish
  the moment you fly off, so it is read once, at the press.
  `location_index()`, `read_status()`, `mark()`, `on_surface()`, `MATERIALS`.
  `nearest_index()` reads the same location out of a `Touchdown` or `Liftoff`
  instead, which is where it survives the moment Status.json forgets it.
- **[spotcard.py](rs_core/spotcard.py)** - one spot -> a bookmark row. Looks
  nothing up. `save()` inserts (a repeat mark is a second bookmark, not a
  replacement) or, with `id`, replaces one; `CARDS_ROOT` is where 4.1 kept
  bookmarks and old card PNGs; `_font()` for the map picture's text.
- **[database.py](rs_core/database.py)** - the one SQLite file,
  `%LOCALAPPDATA%\RhinoSpotter\db\rhinospotter.db` (Linux:
  `$XDG_DATA_HOME/RhinoSpotter`, old `~/RhinoSpotter` copied once by
  `adopt_legacy()`). `connect()` is a
  connection per piece of work, committed or rolled back and closed - three
  threads write, none share one. Tables `bodies`, `bookmarks`, `maps`, `seen`: the
  columns a lookup needs plus the whole record as JSON (maps: gzipped).
  `PRAGMA user_version` is the schema version. `revision()` moves on every
  bookmark change. `backup()` at plugin_stop keeps the newest two copies.
- **[seen.py](rs_core/seen.py)** - materials seen at a mining location
  without a bookmark: table `seen`, one row per (system, body, location), the
  materials as JSON, a note (local only) and `seen_by` (a teammate owner, NULL
  own; schema 5). `put()` replaces a location's set ([] deletes, the row becomes
  own), `for_system()`, `shown()` drops those bookmarked there. Team sync:
  `own_sets()` for upload.py, `apply()` writes a download, a location's set
  replaced as a whole.
- **[teammaps.py](rs_core/teammaps.py)** - teammates' driven ground (team
  server 2.6.0 maps): table `team_maps`, one row per (system, body, commander);
  own sets (`mine`) keep only `first_rev` (schema 6). `apply()` writes a
  download page; `maps()` is coverstore.maps with the team's points as "team"
  and an owner's centre and border, plus "team map N" for ground no own map
  reaches (radius from an own map, a bookmark, or Spansh's on table bodies); the minimap and
  RhinoData read maps through it. `own_sets()` builds the upload: own points that paint
  ground no earlier teammate set (lower `first_rev`) did, claims at locations
  no teammate owns.
- **[migrate.py](rs_core/migrate.py)** - the JSON files of 4.1 into the
  database, once. `db\migrate.done` is written after the import and makes
  every later start return before listing a folder. Old files are never
  touched; an unreadable one is logged and listed in migrate.done; a row
  already in the database wins over its file.
- **[grounds.py](rs_core/grounds.py)** - what a body is, and what that kind of
  body holds. `classify()` turns a journal Scan into one of ten grounds;
  `Sheet` reads `mining_sheet.json`. `Sheet.worth()` drops everything under
  `HIGH_VALUE_MIN` (50,000 Cr a tonne, measured on `values()`). The classifier mirrors the CASE in
  the classifier the sheet was measured with, so a body lands in the bucket its percentages
  were measured on.
- **[spansh.py](rs_core/spansh.py)** - on the honk (FSSDiscoveryScan), with a
  RhinoSpotter User-Agent, the system's landable bodies. `should_ask` keeps it
  polite: once a session per system; not for an undiscovered system
  (`undiscovered`: arrival star WasDiscovered false); not for ANSWER_DAYS after
  it answered (`recently_answered`, kept in `meta`); not for PAUSE_S after a
  failed request (`paused`). EDMC hands plugins only new journal lines, so a
  restart replays no honks. `known_count` - stars and planets, as the honk's
  BodyCount counts them (checked on six systems) - lets the hint say how
  complete Spansh is. The bodies come
  from `spansh.co.uk/api/dump/<SystemAddress>`, mapped to the journal's words
  (`... world` -> `... body`, `Major Rocky Magma` -> `major rocky magma
  volcanism`, gravity g -> m/s²) and marked `source: spansh`. Off the UI
  thread; offline is None and one warning a session. Checked against 24
  journal-scanned r Velorum bodies: identical ground, class, volcanism, gravity.
- **[bodies.py](rs_core/bodies.py)** - `Register`, the landable bodies of the
  system you are in. Fed one journal event at a time, returns True when the
  list changed. Reads `Scan` for the ground, and `FSSBodySignals` /
  `SAASignalsFound` for how many mining locations a body carries - the FSS
  already knows, no probes needed. Counts are kept beside the bodies because a
  signal can arrive before its scan, and the system name is taken from any
  line EDMC hands over rather than only from a jump. One system at a time:
  arriving asks
  `on_arrive` what is already known and starts from that, every change goes
  straight to `on_change`, and what came off disk is never written back.
- **[store.py](rs_core/store.py)** - a system's bodies in the database, a row
  per body. EDMC replays the journal file it is watching and nothing older, so
  a system honked last week is otherwise gone. A save replaces the system in
  one transaction: EDMC can be closed at any moment, and half a system that
  still reads is worse than none.
  `Debounced` is what the panel hands the register instead of `save`: a honk
  is one change per body and all of them rewrite the same system, so the first
  starts a two-second timer and the last change per system (per map for the
  minimap) before it fires is what gets written. The timer is not restarted by the changes after it - a sweep longer
  than the delay is written as it goes rather than held until it ends - and
  `flush()` at plugin_stop means a normal shutdown loses nothing.
- **[coverstore.py](rs_core/coverstore.py)** - the minimap's maps under
  a row per map in the database, keyed by body and name, so a save never
  merges. The points that painted new ground, and the center once one is set,
  lat/lon to six decimals, gzipped: an hour's drive is about 2.4 KB. A row
  that will not parse is skipped and logged. `coverage\<Body>\map N.png` is
  written by Share map in RhinoData, never read back; `next_name()` counts those too, so no picture is
  overwritten.
- **[replay.py](rs_core/replay.py)** - recent journals through the same
  Register the live plugin uses, and a score for what they found. Every
  landable body is worth the best rate its ground has ever shown and the
  system is worth the sum, because the question is not "is there something
  here" but "is there enough here". `--rebuild` writes every system and
  `--testmode` the winner, each merged over the cache (journal fields win,
  Spansh's `locations` kept); a system whose cache cannot be read is left as
  it was, printed as FAILED, and the exit code is 1. `--testmode`: see below.
- **[update.py](rs_core/update.py)** - the version number, and whether there
  is a newer release. `VERSION` here is the one source; the changelog repeats
  it as its top heading and a test fails if the two drift. Releases are tagged
  on GitHub, and the update check compares against the newest tag there - read
  from the releases/latest redirect, not the API, once at start. Also
  puts a release in place, if there is one. The zipball is extracted to a temp folder inside the
  plugin and copied in a second pass, so a truncated download cannot leave
  half a plugin behind. `KEEP` names what an update may not overwrite. The
  mining sheet is not in it: a release carries the current one, which is why
  it moved from `ground_rules.json` to `mining_sheet.json` in 4.1.4 - older
  updaters kept the old name.
- **[trail.py](rs_core/trail.py)** - the last 5 km driven in the Rhino as a line on the
  minimap: orange since the last bookmark, white before it, fading out. In memory only.
- **[coverage.py](rs_core/coverage.py)** - the minimap's painting. Every
  Status.json fix in the SRV stamps a 2 km disc onto a 400 x 400 mask, 50 m
  a pixel, anchored at the first droppoint and reaching 10 km either way.
  `recenter()` moves the anchor to where the player pressed the hotkey and
  repaints the mask from the saved points. `follow()` decides when a launch is
  the same map (same body, inside the mask) and moves the droppoint, and when
  it is a new map. The latest droppoint is saved as "drop" (`dropped`: a real
  one, not the origin of an older file); `over()` finds a map for the ship
  without painting. A disc that paints nothing new does not move `version`, and
  the drawn layer is only rebuilt when `version` or the ring centre changes -
  a tick is a crop of that layer and
  a cached chevron. Longitude is wrapped, so a body across the 180th meridian
  is one map. Painted means driven within range: nothing the game writes says
  a scan happened.
- **[arrow.py](rs_core/arrow.py)** - the guide arrow, as a picture. Two faces
  either side of a fold, drawn with PIL at four times the size and resized
  down, which is where the smooth edge comes from - the Tk canvas has no
  anti-aliasing and a shaded triangle drawn there reads as a broken shape
  rather than as depth. One frame per five degrees, rendered the first time
  that angle comes up and kept: 3.8 ms for a new angle, 0.34 ms for one
  already seen.
- **[names.py](rs_core/names.py)** - the one filename rule. The cards folder,
  the card itself and the system cache all need a name Windows will take, and
  they used to have three copies of the loop that makes one.
- **[cards.py](rs_core/cards.py)** - which bodies in a system have been
  marked, read from the bookmark rows; each record carries its row as `id`.
  An old card's PNG is kept on the record as `path` when it is still there.
  `ordered()` is the order a body's bookmarks are read in: most rigs first,
  uncounted ones last; `delete()` removes one, row and any old PNG at once;
  `set_depleted()` writes or removes `depleted_at` in the bookmark.
- **[deposit.py](rs_core/deposit.py)** - rig positions, HUD Amount and HUD
  Density into a range of tons left: 275-300 t a position at Low Density,
  370-400 t at Medium, the span of both at High or unread. The two measured
  deposits behind those are in the docstring. The panel's Density and Amount
  pickers write into the bookmark; the bookmarks list shows the range.
- **[share.py](rs_core/share.py)** - a bookmark as `RhinoData:<code>`:
  URL-safe base64 of zlib'd JSON of `FIELDS` (no commander, dates, tons).
  `decode()` checks types, ranges and the material name, and inflates to 16 KB
  at most. Codes shared here are kept as SHA-256 digests in `meta`
  (`shared:<digest>`), and so are imported ones; `take()` skips those and
  anything `cards.nearby` finds, and saves the rest with `commander`
  `@Import-Shared` (`IMPORTED_BY`). the import box in the RhinoData middle pane
  (scan._import_strip, under the bookmarks) calls it on the pasted text.
- **[cargo.py](rs_core/cargo.py)** - tons in the Rhino and the ship's hold from the journal
  (`Cargo` Vessel SRV/Ship, `CargoTransfer`, `Loadout` CargoCapacity); `RHINO_T` 72 t. The minimap
  keeps one `Hold` and saves used,capacity to `rhinospotter_ship_hold`: a login in the SRV writes
  no ship `Cargo` until DockSRV. No tkinter.
- **[yields.py](rs_core/yields.py)** - tons refined at a bookmark. One
  `MiningRefined` is 1 t, placed by the Status.json reading at that moment -
  the event carries no position. `ATTRIBUTE_M` is a 175 m radius,
  `cards.SAME_SPOT_M` (120 m, the patch) plus 55 m for chunks collected off it;
  only a bookmark whose `commodity` is the material refined takes the ton;
  by-products are counted in `Tally.byproduct` and logged at shutdown. `Tally` holds deltas per row, not records, and `store.Debounced`
  writes every `FLUSH_S` (30 s) by re-reading the row and adding into its open
  cycle, so an Edit made meanwhile is not overwritten; `TALLY` is the one
  instance and `cards.set_depleted` flushes it before closing a cycle. A cycle
  runs from the first ton to the Depleted mark, or expires `REGEN_DAYS` (14)
  after its first ton, and keeps the rigs, Density and Amount it opened at.
  `current()` is the open cycle under 14 d old - the Mined column. `regrow()`
  takes Depleted marks `RETURN_DAYS` (40) old off, or `RECHECK_DAYS` (7) after a
  later recheck, keeping the date in `regrown` (main: at
  start and on each jump). `measured()` is the cycles that opened at Amount
  High and ended depleted - what the deposit held; anything else bounds it
  from below. `REGEN_DAYS` (14) and `RETURN_DAYS` (40) follow Rhino Field
  Guide v0.7 9.3 (first returns ~11-39 d); the card says "may be Low
  (unlikely)" between them.
  `python -m rs_core.yields` prints t/rig per Density band against
  `deposit.TONS_PER_RIG`; it never edits it.
- **[measure.py](rs_core/measure.py)** - area and rig count for a border
  driven in the SRV. Shoelace for the area, ray casting for what is inside,
  and a 76 m grid for the rigs. Flat earth on purpose: a spot is a few hundred
  metres across on a body a thousand kilometres in radius, and that error is
  smaller than the error of having driven the border by eye. `closure()` is
  what says whether a reading is worth anything - a border that does not close
  still gets a plausible-looking area. Nothing calls it: the code works and is
  tested and has no caller until there is a decision about where it belongs.
  Kept because the minimap wants the same projection.
- **[guide.py](rs_core/guide.py)** - one Status.json and one bookmark into one
  arrow: `bearing()`, `distance()`, and `fix()` which says what the overlay
  can draw. Great circle, not the flat earth measure.py uses - a patch is
  metres across and flat is right for that, but guiding starts in orbital
  cruise. Every case that is not an arrow is its own state, because "wrong
  body" and "too high for coordinates" look identical from the cockpit and
  want opposite actions.
- **[palette.py](rs_core/palette.py)** - the colours, once. Hex for tkinter,
  RGB tuples for PIL, one conversion function between them so the window and
  the cards cannot drift apart. They used to be two schemes and looked like
  two tools.
- **[logging.py](rs_core/logging.py)** - one logger, named so EDMC picks it up.
- **[instance.py](rs_core/instance.py)** - one RhinoSpotter per data folder.
  `main.start` takes `%LOCALAPPDATA%\RhinoSpotter\db\instance.lock` (msvcrt
  byte lock at 1 MiB, released by Windows when the process dies) before
  anything else; the file text names the holder. An older plugin still exiting
  is waited for up to `main.LOCK_WAIT_S`; any other holder refuses at once.
  Refused, the plugin shows the holder in its panel and Settings tab and does
  nothing else. The standalone (`standalone.py`) takes the same lock and
  draws RhinoData into its own root through `scan.host()`.
- **[system.py](rs_core/system.py)** - what it runs on, read once: `WINDOWS`,
  `LINUX`, `FLATPAK`, `SESSION` (wayland/x11). `main.start` logs `describe()`.
  `overlay.win32()` and `hotkey.available()` read it.

## UI (`rs_ui/`)

Everything in here imports tkinter.

- **[main.py](rs_ui/main.py)** - the panel EDMC draws, and the handful of
  variables that only make sense while a window is open. Both buttons live
  here. Create Card doubles as the update button: it reads "Update" when a
  release is out, then "Restart EDMC" once it is in. A third button would
  widen the panel on the one day it matters, and a permanent one every day. The bookmark write and the update check run off the UI thread and come
  back through `_frame.after`, because Tk is not thread-safe and a widget
  written from a worker fails minutes later somewhere unrelated.
  `_panel()` builds the widgets; `_dock_panel()` builds a second copy (no
  version, landable count or RhinoData button) above RhinoData's Bookmarks list while
  `rhinospotter_scan_panel` is on (default), on variables of its own that its Bookmark
  copies into build()'s (`_dock_card`); `_mirror()` keeps button, status and hint alike.
- **[hotkey.py](rs_ui/hotkey.py)** - Ctrl+Alt+Z, Ctrl+Alt+B, Ctrl+Alt+M and
  Ctrl+Alt+D, registered with RegisterHotKey on a thread with its own message
  loop, since the game holds the focus while you drive. A press is bounced to
  Tk and sets the map's center or border, steps its size, or opens the
  RhinoData window. A combination already held elsewhere is a logged warning;
  the others still register. Ctrl+Alt+R / Ctrl+Alt+P call tracelog.py (plan rigs,
  next rig); Ctrl+Alt+X opens main.mark_key, the Bookmark window. Off Windows no RegisterHotKey: `chat()` fires the
  same callbacks from the journal's SendText `!rs center|border|zoom|data|trace|placed|bookmark`, and
  `label()` names the chat command.
- **[rhino.py](rs_ui/rhino.py)** - the easter egg. `docs/running.png` placed
  over the window and moved across it, flattened onto the window's background
  first because Tk composites a half-transparent edge against something else.
  One at a time, every failure swallowed: this must not be able to break a
  mining tool.
- **[overlay.py](rs_ui/overlay.py)** - the arrow over the game. A borderless
  always-on-top window keyed to a colour it then makes a hole of, so only what
  is drawn shows, and click-through on top of that - a shape over the cockpit
  that eats a click will eat the wrong one. Parked at the top middle of the
  Elite window and re-placed every tick, because the game gets moved, and told
  it is topmost again on every one of those, because a game going fullscreen
  takes the top of the Z-order with it. Hidden while Elite is not the
  foreground window (`game_focused`, shared with the minimap), shown again with
  SW_SHOWNOACTIVATE so coming back does not take the game's focus; a message's
  ten seconds start again after an alt-tab, and run out with no game at all.
  Foreground is matched on the title prefix `Elite - Dangerous`, as EDMC does. Polls Status.json twice a second; guiding
  outlives the scan window, which is why it hangs off the root and not off the
  window that started it. It draws `rs_core.arrow`'s frames through PNG bytes
  rather than PIL's ImageTk, which is the one part of PIL that EDMC's build
  cannot be relied on to carry. A window it cannot build is logged and
  skipped - the bookmark list works without an arrow over the game.
  Off Windows there is no game window to find: top middle of the screen, or
  where it was dragged (`rhinospotter_arrow_xy`, clamped to the screen),
  right-click resets.
- **[pages.py](rs_ui/pages.py)** - the Settings tab's layout: the list at the left, a page of rows each
- **[framed.py](rs_ui/framed.py)** - minimap, arrow and rig radar as normal windows
  (`rhinospotter_windowed`, default off, #69), for VR tools that do not list the overlays: title bar,
  opaque, not topmost, not click-through, shown with SW_SHOWNOACTIVATE, up with Elite not in front.
  Each module builds its window by `framed.on()` and has a `reopen()` / `_rebuild()` for the switch in
  Settings. Positions under their own `..._window_xy` keys, stored on the ticks: no Python event
  bindings on these windows, ctypes ShowWindow would run them without the GIL.
- **[press.py](rs_ui/press.py)** - left/right mouse press lengths, GetAsyncKeyState
  polled every 20 ms on a daemon thread, handed to Tk through `main._on_ui`. In
  the SRV with Elite in front every press is a row in `trace\presses-<date>.csv`, only with
  `RHINOSPOTTER_DEBUG` set;
  nothing at all with `rhinospotter_rig_radar` off (Settings, default on). A press of
  `RIG_PRESS_S` (2.0 s) in the Rhino with Elite in
  front calls `rigradar.placed()`; the rig button is `rhinospotter_rig_button`
  (`left` / `right`, Settings) when set, else the first such press sets `_rig_button`
  for the EDMC session; a long press on the other button is not a rig. Two presses under
  `SCAN_PRESS_S` (0.5 s) on it within `DOUBLE_S` (0.4 s) call `rigradar.close()`;
  0.5 to 2.0 s is neither.
- **[rigradar.py](rs_ui/rigradar.py)** - 250 m across, north up, the SRV in the
  middle (picture: `rs_core/rigscope.py`), the `rigplan.SPACING_M` (80 m) round each rig placed on the
  body in teal, the rim ALERT or GOOD; "Next rig: OK here" once clear of every rig. At the top middle
  over the compass, beside the guide arrow while that is up, smaller in a small game window,
  click-through, hidden while Elite is not in front; closes and forgets the
  rigs when the SRV fix ends or the body changes. `placed()` is the one way in,
  for a journal event as well.
- **[seenbox.py](rs_ui/seenbox.py)** - the Add location window of
  RhinoData's "+ Location" and a loc line's "+ Seen" (body and location
  locked): body header with Change, Location, material chips A-Z (all 37), note. Changing body or location loads what is
  stored there; ticks made by hand stay when nothing is. Save: `seen.put()`.
- **[clipboard.py](rs_ui/clipboard.py)** - text onto the clipboard with
  Win32 `SetClipboardData`: Tk's clipboard text is gone once EDMC exits.
- **[scan.py](rs_ui/scan.py)** - the RhinoData window: three panes side by
  side, at 60% of the screen. The rail's head counts the whole database
  (`_totals`: systems with bookmarks, bookmarks, bodies, maps), read on every
  draw. Its `N bookmarks` folds (`_state["systems"]`): unfolded, the rail lists
  the systems with bookmarks under the material picker and AMOUNT FILTER (`_amount_keeps`,
  `_state["amount"]`, filters `shown` with the material), in place of the shown
  system's heading and bodies; a row shows that system (`_pick_system`).
  The rail lists every landable body with its
  distance, locations and bookmark count; the middle holds the picked body's
  bookmarks folded into their mining locations, or its maps
  (`coverage.mapped_locations`) under the Mapped tab; the card on the right is
  the picked bookmark and every button that acts on it. Nothing navigates away,
  so there is no Back. A pick keeps the frames, the panel, the status line and
  the import box (`_frames`), and the rail unless it would say something else
  (`_rail_says`); heading, list and card are built anew (`_swap`), painted once
  (`widgets.still`). The scroll positions are carried across by name. Read-only apart from the card's
  buttons: nothing is saved from the list, so pressing the button twice costs
  nothing. Given a material it lists only the ground that has ever carried it,
  and that material leads every group whatever its rate - the question has
  changed from "what is here" to "where is the jadeite", and a ground that
  answers at 4% still answers. A fold, of a location or a ground, shows and
  hides rows in place (`_sections`, `_grounds`). The rail's grounds fold (`_state["grounds"]`, a
  set): a header click opens one and folds the rest, Open all opens every one; on open the ground
  of the picked body; with a material, grounds sorted
  by its sheet rate, highest first, no row last.
- **[minimap.py](rs_ui/minimap.py)** - the minimap window and its settings
  tab. In the Rhino (not the ship view) the row under the map is the cargo row (`_load_row`, `cargo.Hold`,
  `LOAD_GROW` px higher) and the distance sits in the header. No timer of its own: `main._poll_landed` hands it the Status.json it
  already read, and nothing raises back into that poll. Shown while the InSRV
  flag is set; with `rhinospotter_minimap_ship` (default on) also in the
  ship under `SHIP_CEILING_M` (radar range) over a map with a centre or a
  drop (`_over_map`, never painted, dashed `SCAN_RADIUS_M` ring around the
  ship); hidden otherwise and while the game is
  minimised - and while it is not in front, unless the setting keeps it up
  through an alt-tab -
  sized from the game window's height and parked in the corner picked under
  EDMC Settings (`rhinospotter_minimap_enabled`, `rhinospotter_minimap_keep`,
  `rhinospotter_minimap_corner`). The tab it draws is the whole plugin's, not
  the map's: `rhinospotter_materials` and `materials_shown()` (the Choose...
  dialog; `rhinospotter_low_value` only seeds its default) are a materials
  setting that lives here because this is the file with the tab in it.
  RhinoData's gear opens the same dialog with `on_ok`: saved at once
  (`save_materials`), not on Settings OK.
  Built once, hidden, and made click-through and no-activate before it is
  first shown; then shown, moved and hidden with Win32 calls that do not take
  the foreground, because it comes up mid-game on its own. A draw that raises
  keeps it down until the next launch. Saves through `coverstore`: new ground
  goes to a two-second `store.Debounced`, flushed when the map changes, when
  the SRV docks and at plugin_stop. The settings tab counts the saved maps and opens their folder.
  Bookmarks on the body are drawn as dots, read again when `database.revision()`
  moves - it is bumped on every committed bookmark write, and nothing else
  changes one, so nothing else re-reads.

## Tests (`rs_tests/`)

`pytest` from the plugin folder. No network, no game, no display.

- **conftest.py** - puts the plugin folder on `sys.path`, and builds Scan
  events carrying only the fields the code reads. The `sheet` fixture is a
  small hand-written table, never the shipped `mining_sheet.json` - that file
  is regenerated from live data and its numbers move.
- **test_grounds.py** - every bucket against real PlanetClass strings, and a
  Sheet whose file is missing or broken.
- **test_bodies.py** - tracking, arrival, ordering. Includes the two that are
  easy to get wrong: `Location` on game start must not empty the list, and a
  later detailed scan must replace what the honk recorded.
- **test_spotmark.py** - Status.json parsing, including a read landing
  mid-write.
- **test_bodies.py** also covers arriving: a known system arrives filled, new
  scans add to it rather than replace it, and what came off disk is not
  written straight back.
- **test_measure.py** - a square of known size, an L to prove the shape is
  the shape and not its bounding box, and a parked SRV adding nothing.
- **test_guide.py** - the four compass corners, a degree of latitude against
  the number measure.py uses for the same thing, a heading turned into a left
  turn rather than a bearing, and every state a reading can end in.
- **test_arrow.py** - that an angle lands on the nearest frame and wraps, that
  the frame is the key colour everywhere the arrow is not, that the two faces
  are two colours, and that no colour shaded down can land on the key colour
  and punch a hole through its own arrow.
- **test_coverage.py** - one stamp is one disc, a drive is a strip, driving
  back over it moves nothing, the mask edge clips without counting as new
  ground, the 180th meridian, when a launch keeps the map and moves the
  droppoint and when it is a new map, centring and its round trip, a ship hop painting nothing, the
  window-height clamp, north up, and the layer kept until new ground is
  painted. Saved maps: the points repaint the same mask, a launch within reach
  carries the last saved map on (nearest on a tie), one out of reach starts a new one.
- **test_coverstore.py** - gzipped round trip, a broken or other-version row
  skipped, `map N` numbering past rows and pictures, and the settings-tab count.
- **test_database.py** - the schema on a new file, a block that raises writes
  nothing, bookmark columns, an import source taken once, and the backup: the
  copy holds the data, two kept, a failed copy pushes none out.
- **test_names.py** - every character Windows refuses, spaces kept, and the
  fallback for a name with nothing left in it.
- **test_palette.py** - that the window draws from the one palette, and
  that a colour which is not six hex digits raises rather than silently
  becoming black.
- **test_spansh.py** - the mapping to the journal's words; the request (User-Agent,
  404 as an answer, every failure pausing); the politeness rules (honk only,
  once a session, 30-day answer mark across restarts, pause, undiscovered);
  `add_known`: fills gaps only, a scan or the commander's own count replaces
  Spansh's, an answer for a system already left is dropped; and whose count it
  is surviving a reload.
- **test_journal.py** - the standalone's `--commander`: the commander's newest
  journal, not the folder's; a new file counted once it names one, a half line
  not read; another commander's session in between not followed.
- **test_store.py** - round trip, system names Explorer refuses, a database
  or row that cannot be read, and the debounce: a
  burst is one write, the last change per key is the one written and two keys are both written, flush takes the
  pending write with it, and a burst longer than the delay still reaches disk.
## End to end (`rs_e2etest/`)

`python rs_e2etest/<name>_e2e.py` from the plugin folder. Each runs the real
modules on real windows, files, journals or releases, with `LOCALAPPDATA`
pointed at `rs_e2etest/out/<timestamp>/` before `rs_core` is imported, and
writes `report.txt` there; exit 1 on a failure. Each has a `.md` beside it
listing what it stands in for and what that hides, and a `coverage-*.md`
mapping the unit tests it replaced.

- **minimap_e2e.py** - placing from Settings, drag, lock, stored position,
  corner, topmost and its 5 s re-send, re-show, Scarab/Rhino, the settings tab.
- **hotkey_e2e.py** - the real RegisterHotKey path, a combo taken by another
  process, restart and stop.
- **update_e2e.py** - the real GitHub release installed into a copy of the
  plugin; corrupt, foreign and unreachable downloads refused.
- **data_e2e.py** - migrate, replay (`--rebuild`, `--testmode`, a locked db)
  and `rs_api` against copies of the db and the journals.
- **share_e2e.py** - Share bookmark in one install, the Import box in a
  second: no personal fields, no re-import of one's own code, no duplicates,
  mangled codes refused, the four card buttons one width, status lines.
- **yield_e2e.py** - the real journal's 171 MiningRefined lines through
  `load.journal_entry`: attribution, unplaced and unreadable tons, the replay
  skip, Depleted closing a cycle with the pending tons in it, a second cycle,
  and the CLI.
- **scan_arrive_e2e.py** - an open RhinoData window redrawn on FSDJump and on a
  saved bookmark without `scan.show()`; a browsed system kept; no-op controls.
- **totals_e2e.py** - the RhinoData rail's totals against the db's own rows.
- **systems_e2e.py** - the systems list folded under those totals: order and
  counts against the db, the row picks, the material filter, the last
  bookmark deleted.
- **gear_e2e.py** - the gear beside MATERIAL FILTER: placement, tooltip, the
  dialog saving `rhinospotter_materials` and refilling both lists; the
  Settings path of the same dialog.
- **cargo_e2e.py** - the minimap's cargo row: the real 171 t journal replayed through
  `load.journal_entry`, the saved hold, a ship swap, three map sizes, bar widths and fills.
- **hotcold_e2e.py** - AMOUNT FILTER: each pick through its menu, with the material filter,
  every bookmark hidden, the SRV at a hidden bookmark, the tooltip.
- **rigradar_e2e.py** - scripted button state through the real press thread,
  `_on_ui`, Status.json, CSV and radar window; checks run on a driver thread
  because `_on_ui` needs the mainloop.

## Where the data comes from

| What | Source | Refreshed by |
|---|---|---|
| Bodies in this system | journal `Scan` events, via EDMC | the game, live |
| Bodies not scanned yet | Spansh, `spansh.co.uk/api/dump/<SystemAddress>` | the honk, once a session per system |
| Mining locations on a body | journal `FSSBodySignals` / `SAASignalsFound` | the FSS, then a surface scan |
| Systems visited before | `%LOCALAPPDATA%\RhinoSpotter\db\rhinospotter.db` | written on every change |
| What a ground holds | `mining_sheet.json` | shipped with the release |
| What a location holds | nothing - it is in no feed | screenshot and read by eye |
| Tons a bookmark has given | journal `MiningRefined`, 1 t each | every ton, while you are within 175 m of it |
| Where you are, while guiding | `Status.json` | the game, twice a second |

The last row is the whole reason this plugin exists.

## Test mode

    python -m rs_core.replay --days 3 --top 5              rank them
    python -m rs_core.replay --days 3 --testmode           stand in the best

The flag writes the winning system into the cache, so the next EDMC start
arrives in it without anyone flying anywhere. It is the only way to look at
the scan window over a system with four grounds in it rather than whichever
one you happen to be sitting in.

It writes the same cache the plugin writes, and the data is the commander's
own scans, so there is nothing to undo afterwards - the next real jump
replaces what is in the register anyway.
