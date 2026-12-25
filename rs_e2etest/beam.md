# E2E: the rig beam, the greyed button, the note in Edit, the narrow window

Harness: `rs_e2etest/beam_e2e.py`. One process, LOCALAPPDATA at `out/<harness>/`, made-up bookmarks,
the real `main.start` + `main.build` panel, the real RhinoData and Edit windows. Output: `report.txt`
and the beam's pictures as `beam-*.png`.

## Ways it can fail

- A press on bar 4 sets 3 or 5 (the bars widen, the count is read from x).
- A drag along the bars stops at the first one, or runs past 6 or below 1.
- A press on the lit bar does not clear, or a drag that ends there clears.
- The keyboard cannot reach the beam, or arrows, digits, Delete do nothing, or go below 0 or past 6.
- 7, 8, 9 or a letter set something.
- A press on the copy in RhinoData changes EDMC's beam (9.1.0: the copy has its own variables).
- Colour alone says the medal: no word beside it.
- The text beside it changes the window's width from count to count.
- A greyed Bookmark still runs on a click, on Return or on `invoke()`; or stays dead once it is on again.
- A greyed button cannot be read against its face (below 3:1).
- A picked chip (filled in ACCENT or ALERT, issue #74) cannot be read: its BG word below 4.5:1.
- A long location line, the note in Edit: Enter in the note saves the window instead of a new line.
- A note changed in Edit is not saved; an empty one is not removed; one over 200 characters is kept whole.
- The panel above the list runs out of a narrow pane (9.1.0: the narrow order at every width, beside the card).

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| mouse and keyboard | `event_generate` on the widgets | another window taking the click; the focus after an alt-tab |
| the game | no Status.json; the card button's state set by hand | covered by `scanpanel_e2e.py` 4 |
| the eye | the pictures' pixels, sizes and texts | whether it looks good |
