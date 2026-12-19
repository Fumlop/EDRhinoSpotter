# note_e2e.py - what it covers and what it hides

`python rs_e2etest/note_e2e.py`, screen clear, mouse and keyboard hands off ~40 s.
LOCALAPPDATA pointed at `out/<harness>/`, seeded with a copy of the live db.
Real RhinoData window (`scan.show`, withdrawn root) at +0+0 on Aramo AB 1 a loc 11,
the first bookmark there picked. Clicks are `mouse_event` at the button's centre,
typing is `keybd_event`; every click point is probed for a foreign window first
(`rs_uicheck/run.py` `foreign_windows`). Icon colour is read from a screen grab:
nearest of MUTED / ACCENT / GOLD by hue (r, g, b over their sum) to the brightest 3 % of the
button's pixels; RGB distance misread a shaded ACCENT as MUTED (run 20261211-183316).
Precondition: the live db holds a bookmark on Aramo AB 1 a loc 11; a terrain or
note it already has is cleared in the copy first. Writes `report.txt`, `rows.png`.

## Ways it can fail, each checked

- Icons not drawn, or lit with nothing set: start state both MUTED (1).
- Terrain click does not save, saves the wrong step, or the icon does not follow:
  5 clicks, db `terrain` flat, hills, rough, None, flat, icon ACCENT/ACCENT/ALERT/MUTED/ACCENT (2).
- Card or status line not told: card readings line has "flat ground", status
  line "terrain flat ground" (2).
- Note window does not open, typed text not saved, icon not GOLD, card without
  line "flat ground  ·  <note>", card buttons inside the window (3). Esc saves (4).
  Over-long note stored whole: 600+ chars -> NOTE_MAX, one card line ending '...',
  card buttons inside the window (5).
- An emptied note stays: Ctrl+A, Delete to empty, Save -> no note, icon MUTED,
  card line back to "flat ground" (6).
- Edit dialog save or Mark depleted wipes terrain/note: both kept, rigs saved (7).
- Share: terrain missing from the code, the note leaking into it, 7.3.0 refusing
  the new code (its `share.py` from tag v7.3.0, `decode()` run on it), an unknown
  terrain accepted (8).
- Row layout: Est. left still ends in "left", "≈" not in one column, a cell cut
  at the default size, icons not between Est. left and Edit (9).
- State not read back: window closed and reopened, icons ACCENT and GOLD (10).
- An icon click rebuilding the window: rail and middle pane widgets the same after 5 clicks (2).
- Fold rebuilding rail or card: folding loc 7 keeps rail and card; folding the picked
  location moves the card, rail kept; unfolding puts the card back; status line there (11).
  `scan._fold` called directly, not by a click on the fold arrow.
  The card's refresh_mined labels survive a fold (11).
- A journal event redrawing the window while the note window is open: the window
  stays, real keys still land in it after the RhinoData hotkey, Esc closes it, note unchanged,
  no Tk exception (12). More: `dialog_redraw.md`.
- A Tk callback raising anywhere in the run.

## Not covered

- Tooltip text: not read (Toplevel shown after 250 ms of hover; the harness does not hover).
- UI scale 150/200 %: `rs_uicheck/run.py` and `lab/measure_row.py` cover the row width there.
- Minimum window width: Est. left is hidden there, as on main before this change.
- Importing a shared code into a second db (`share.take`): decode only.
- Icon load failure (`icons/*.png` missing): the "T" / "N" text button fallback is not driven.
- Edit dialog by clicks: check 7 calls `scan._save_edit` directly.
- Precondition beside the live bookmark: git tag `v7.3.0` in the repo (check 8 reads its `share.py`).
