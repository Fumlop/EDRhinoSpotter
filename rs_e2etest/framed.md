# framed_e2e.py - what it covers and what it hides

`py -3.13 rs_e2etest/headless.py framed`. Issue #69: minimap, guide arrow and rig radar as normal
windows for VR tools. Own data folder under `out/<harness>/`. Real `minimap.update`, `overlay.start`,
`rigradar.placed`, real settings page and `prefs_changed`; window styles and places read through Win32.

## Ways it can fail, each checked

- Setting off changes the overlays: styles of all three as before (1).
- Setting on, a window a capture tool skips: no title bar, no title, owned, or one of LAYERED,
  TRANSPARENT, NOACTIVATE, TOPMOST, TOOLWINDOW still set (2).
- The window takes the focus when it comes up, i.e. from the game (2).
- Elite not in front, or its window small or minimised: window gone, not updated, map size changed (3).
- Not capturable while another window covers it: `PrintWindow` picture empty or not updated (4).
- Zoom hotkey: window does not follow the map's size (5).
- Minimised by the user: pops up again on the next tick (5). Hiding or minimising through Win32 kills
  the process when the window has Python event bindings: the harness then ends without a report.
- Moved by the title bar: put back by the next tick; position lost after closing, or overwritten
  by the first tick after opening; a position on a
  monitor that is gone (6).
- Docked: the map window is only hidden. Desktop+ then leaves its last picture up in the headset (11).
  Destroyed, it must come back at the next launch at its place, without the focus, painting kept.
- X on the map: comes back each second, stops the painting, or never comes back (7).
- X on the arrow: the guide keeps running, the card's button is not told. X on the radar: raises (7).
- Setting switched with the windows open: wrong kind stays, target, rigs or painting lost (8).
- Update: a normal install is offered the pre-release, the pre-release not the final version (9).
- A Tk callback raising anywhere in the run (10).

## Not covered

- A headset, the laser pointer and dragging in VR: the player who asked tests the pre-release. Desktop+ 3.7
  on SteamVR's null headset was run by hand in a lab outside this repo, not by this harness.
- The focus of the real foreground window: the hidden desktop has none; `GetActiveWindow` is checked.
- Rig radar opening: needs a mouse or key press with Elite in front (`press.released`), unchanged.
- The "Planning rigs" text (`tracelog`) stays an overlay.
- Linux.
