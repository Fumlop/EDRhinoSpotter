# E2E: standalone (standalone.py, rs_standalone/, rs_core/instance.py)

Harness: `rs_e2etest/standalone_e2e.py`. Part A runs the real `standalone.py`
app in the harness process: real Tk root drawn as the RhinoData window (`rs_ui.scan.host`) with the
panel from `rs_ui.main.build` docked on its Bookmarks tab,
real `rs_standalone.journal` tailing a fake Saved Games folder, real
`main._poll_landed` reading the fake Status.json, real database under the run
folder. Part B starts `standalone.py` and the EDMC hooks in `load.py` as child
processes for the lock. Output: `rs_e2etest/out/<harness>/report.txt`.

`LOCALAPPDATA` = `<run>/localappdata`, `USERPROFILE` = `<run>/profile`, so the
journal folder is the default path under the run folder. Real journals are
read from the user's Saved Games folder and copied; nothing is written there.

## Isolation: what the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| the game writing the journal | the harness appending lines to a copied journal, and creating a new `Journal.*.log` for rotation | the game holding the file open with a share mode that blocks reads (EDMC reads the same way, so unlikely); a line flushed in two writes across a poll (covered only by the half-line check); ctime ordering on a file restored from backup |
| the game writing Status.json | the harness rewriting it whole with `os.replace` | a read landing mid-write (spotmark handles it; rs_tests/test_spotmark covers the parse, not the timing) |
| the game running | `Shutdown` absent from the newest journal | the process check EDMC does: a crashed game without `Shutdown` gets a `StartUp` here and none in EDMC |
| EDMC's config.toml | `standalone.json` | nothing on the standalone side; EDMC's own type coercion is not exercised |
| a physical hotkey press | none: registration checked by probing `RegisterHotKey` from the harness; dispatch covered by hotkey_e2e | the standalone Tk loop receiving a press from the hotkey thread (same `main._on_ui` path hotkey_e2e drives) |
| the Elite window | none | minimap and guide arrow placement over the game; the minimap is checked through its state and the saved map row, not on screen (minimap_e2e covers the window) |
| the user clicking OK in Settings | the harness invoking the OK button | keyboard focus and window stacking of the Settings Toplevel |
| a second instance started by the user | a child `python standalone.py` | a double-click launch through `pythonw` (no stderr; the messagebox is the only message) |
| EDMC loading the plugin | a child process calling `load.plugin_start3` and `load.plugin_app` on a bare Tk root | EDMC's own plugin loader, its `nb.Frame` type check on `plugin_prefs`, EDMC's log handler |

## Ways the real thing can fail that no check here sees

- Two data folders: the lock is per `%LOCALAPPDATA%\RhinoSpotter`; an EDMC
  run under another Windows user is not seen, and does not share the data.
- A live EDMC with a plugin older than this branch takes no lock: standalone
  and that plugin can run together on the same db.
- `pythonw standalone.py` refused: the messagebox is the only trace besides
  the log file; no console.
- The journal folder moved in EDMC Settings: standalone does not read EDMC's
  `journaldir`; it has its own Journal folder row in its Settings.
- Journal files larger than memory: catch-up reads the newest file line by
  line on the Tk thread at start; a 50 MB file blocks the window for that read.
- The dock is unmapped and mapped again on every redraw: a redraw while
  typing in Location or with a dropdown open takes the keyboard focus away.
  The harness checks the dock is packed after redraws, not typing across one.
- Spansh and the update check hit the network; the harness runs with the
  update check off (as standalone does) and does not honk.

## Ways the merge with main (6.1.0) can break it

- The config stand-in lacks a method main now calls: `get_list`
  (`minimap.seed_materials` at start, `materials_shown`) or `delete` (Settings OK
  with no material ticked) -> a crash at start or on OK.
- `database.adopt_legacy()` after the lock: the lock file creates the data
  folder, the legacy copy is then skipped (Linux).
- Check 10's `rhinospotter_low_value` switch is gone (5.8.0 picker).
- Trimmed journal state drops a field a consumer reads: `StartUp` must still
  carry StarSystem, SystemAddress, Body, BodyID (bodies.ID_EVENTS); cmdr and
  system still delivered.

## Journal folder setting

- Browse picks a folder, OK stores it as `journaldir` in standalone.json and
  the tail moves to that folder's newest journal without a restart; Status.json
  is read from it too (`paths.journal_dir`).
- Cancel leaves `journaldir` and the tail as they were.
- Default clears `journaldir`: the known Saved Games folder again.
- A folder with no Journal.*.log: stored, and the row says so.

## Follow commander setting

- Only the 50 newest journals are looked through, for the menu and for the tail: a
  commander further back is not offered, and a stored one is followed again at their next login.
- The commanders are read on a thread: names join the menu as they are found, last
  played first, with "Reading the journals..." at its end until all are read. The first
  build showed nothing until the last one was read: an empty menu for seconds on a cold
  disk. The harness holds one read back; a menu already open when a name is found is not
  seen here (Windows shows the names the next time it is opened).
- Status.json carries no commander: with two games running, the minimap and the arrow
  can follow the other one. Not checked, not solved.
- Picking a commander whose last journal ends in Shutdown sends no StartUp: the window
  keeps the system it showed until they log in.

## Checks

1. Start: lock file holds "RhinoSpotter standalone"; log file under `log\`.
2. Catch-up: nothing dispatched from the existing lines; one synthesised
   `StartUp`; `main._system` and the register name the file's last system; cmdr from the file.
3. Appended `Scan` of a landable body: the register holds it; the docked panel has no
   version label, landable count or RhinoData button (`main.build(docked=True)`);
   the body row reaches the db after the 2 s debounce.
4. A half line is not dispatched until its newline arrives.
5. Rotation: a new journal with Fileheader, LoadGame, Location in another
   system -> `main._system` moves; lines left in the old file are dispatched first.
6. Status.json on the ground -> Bookmark enabled within 2 s; docked -> disabled.
7. Bookmark press with a material -> a bookmark row in the db.
8. LaunchSRV (mev_rhino) + Status.json in the SRV -> minimap in the SRV and
   painting; SRV docked -> the map row in the db.
9. Hotkeys: the four combos held while standalone runs, free after stop
   (skipped per combo when another process already held it before the run).
10a. Dock: the panel and its message line are packed inside the middle pane on the
    Bookmarks tab, with and without bodies, Settings a button at the foot of the rail;
    gone on the Mapped tab; the same widget objects after a redraw (not rebuilt).
10. Settings: window opens with the minimap tab widgets; picking materials
    (`minimap._picked`) and OK writes `rhinospotter_materials` to
    standalone.json and the Material menu offers exactly those; none picked and
    OK deletes the key (`config.delete`) without a raise.
10b. A redraw waiting (`after_idle(open_scan)`, as Settings OK leaves) while the window draws:
    drawn after it, no raise. Up to 9.4.0: "bad window path name" from `scan._show_card`.
11. Stop: lock released, db backup written.
12. Lock, standalone first: a second `standalone.py` exits 1 with the holder in
    its message and a visible dialog.
13. Lock, standalone killed: a new one starts (the OS dropped the lock).
14. Lock, plugin first: `load.plugin_start3` holds it; `standalone.py` refuses naming the plugin.
15. Lock, standalone first: `load.plugin_start3` + `plugin_app` in a child
    show the refusal in the panel, take no hotkeys, write nothing.
17. Journal folder: Browse (askdirectory stood in) to a second folder and OK:
    `journaldir` stored, the next appended line there is delivered, Status.json
    read from there, no journal_entry raise in the log; Cancel changes nothing; Default clears it.
19. Follow commander, two commanders in one folder: with one read held back the menu
    lists what is found and says it is reading; then Any (default) and both; Cancel stores
    nothing; a pick and OK store `rhinospotter_commander`, tail that commander's journal
    though the other's is newer, and show the hold of their ship; another session of the other
    one is not followed; a new journal is followed only once it names the picked one; part 02
    and 03 of their session (`Continued`, then a `Fileheader` part 2/3 naming nobody) are
    followed, part 02 of the other one's is not; a tail started on part 03 (as Settings OK
    does) has the commander of part 01 as `cmdr` and `minimap._hold_cmdr`; a folder without
    them says so in Settings, and after OK the main window's status line says `WAITING`
    until they log in there, also with no bodies (as at a fresh start, `main._register`
    swapped for an empty one); Any deletes the key. Part B: a fresh process follows the
    stored commander. Before the merge fixes: part 02 passed over, the status line empty.
20. Started after the login: the ship's hold (Loadout, Cargo Vessel Ship) and the Rhino's load from
    the lines before the start; a journal without a ship Cargo keeps the saved hold of the same
    ship; another ship's is unread. Up to 9.4.0 those lines were skipped: 0 t free on an empty 1088 t.
18. StartUp after the trim carries StarSystem, SystemAddress, Body, BodyID.
16. Live data untouched: no `standalone.json` or `db\instance.lock` in the live folder, no
    `E2E Rotated System` row in the live db (size/mtime reported only: a running EDMC writes it).
