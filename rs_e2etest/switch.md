# E2E: a switch in RhinoData replaces only what changes

Harness: `rs_e2etest/switch_e2e.py`, hidden desktop: `py -3.13 rs_e2etest/headless.py switch`.
The real `scan.show` window with the panel in it (`main._dock_panel`), clicks as `<Button-1>`.
Made-up: 2 systems, 4 bodies, 3 locations, 23 bookmarks, 2 maps. Output: `out/<harness>/report.txt`.

Reported 2026-12-19: picking another body or location is slow and draws everything again.
Measured before, on 18 bookmarks: body 370-730 ms, bookmark in another location 140 ms, system
740 ms.

## Ways it can fail

1. A switch builds the panel, the status line, the import box or the rail again.
2. The window after a switch looks unlike one built from nothing: body, bookmark, tab, map row,
   system and back, material filter, depleted.
3. The rail is kept although it should say something else: medal of a deposit now depleted, a
   bookmark saved, a body just scanned, the filter, another system.
4. No picked body in the rail, or two; its ground stays folded.
5. Another body's list does not start at the top; a save throws the list back to the top, or it
   is painted there first.
6. Painting stays off: a window that no longer changes, also after an error in the drawing. Or
   the next switch builds on what the error left half done.
7. Painted before the layout is done: the rows jump once more.
8. Old widgets pile up with every switch.
9. The card shows the map of another location, or the one from before a deposit was depleted or
   the map was driven further;
   the kept maps grow without end.
10. The counts above the rail are old after a save, or after another program wrote the database.
11. A code typed in the import box is gone after a switch, or still there after its import.
12. The panel is missing after Mapped and back, or after it was switched off and on in Settings.
13. A system without bodies, and back; Down, Enter or a ton there reach rows that are gone.
14. Up and Down are dead after a switch, or stay with the search box a body was picked out of.
15. Still slow: over 200 ms for another body with its locations folded, over 450 ms with
    12 rows unfolded, over 100 ms for a bookmark in another location.
16. Each switch is right by itself, forty in a row are not.

## Not covered

- What the eye sees between two frames: check 6 and 7 stand in for it.
- Linux: there painting is not held, the rest is the same code.
