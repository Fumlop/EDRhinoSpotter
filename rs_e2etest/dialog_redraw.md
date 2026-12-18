# dialog_redraw_e2e.py - what it covers and what it hides

`py -3.13 rs_e2etest/headless.py dialog_redraw`. No input, no screen grab. Own empty db under
`out/<harness>/`. Real RhinoData window, real Note and Edit windows; the redraws come through the
plugin's own paths (`main._render_card`, `main._burst_over`, `main.journal_entry`), text goes in
with `Text.insert`, buttons by `invoke()`.

## Ways it can fail, each checked

- The Note window closes when RhinoData redraws, typed text lost: after a Bookmark press (1),
  after the first ton on the card (2), after a jump (3), after a Spansh answer or the RhinoData
  hotkey (4). The hotkey raises RhinoData (`scan._raise`, focus_force): the focus must stay in the note's text.
- The check passes because nothing was redrawn: the pane frame is another one after each.
- The window stays but is unusable: text, cursor, keyboard focus or modal grab lost (1-4).
- Save after a redraw writes nothing, or raises on the row icon that is gone (5).
- Save writes the bookmark as it was when the window opened, over what came meanwhile:
  rigs of the Bookmark press, tons, the depleted mark (5).
- Cancel after a redraw saves something (6).
- Another material set on the bookmark meanwhile: lost by Save, or the row no longer picked (6).
- The Edit dialog closes on a redraw; its Save drops the terrain set meanwhile (7).
- Panes pile up: old ones kept along with the windows (1-4, one pane frame).
- Closing RhinoData leaves the Note window behind or raises (8).
- Standalone (`scan.host`): the Note and the Settings window, children of the root (9).
- A Tk callback raising anywhere in the run (10).

## Not covered

- Real typing and clicks: `note_e2e.py`.
- The bookmark deleted while its Note window is open: Save inserts it again
  (`database.write_bookmark`, as before).
- The same field changed in the Edit dialog and by a Bookmark press meanwhile: the dialog's value is saved.
- `standalone.py`'s own timer: `scan.refresh` is called as it does.
