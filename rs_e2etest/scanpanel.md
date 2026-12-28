# E2E: the panel above the RhinoData bookmark list (plugin)

Harness: `rs_e2etest/scanpanel_e2e.py`. One process, LOCALAPPDATA at
`out/<harness>/`, the real `main.build` panel on a withdrawn Tk root, the real
`main.open_scan` RhinoData window, a Status.json in the SRV on a body written to
a scratch journal folder, the real `main.make_card` press. Output: `report.txt`
with the widget tree of the copy.

Asked 2026-09-27: the plugin's RhinoData window shows the panel above the table
like the standalone does, so the Bookmark window's hotkey (Ctrl+Alt+D) is enough
without going to EDMC. Behind a setting, `rhinospotter_scan_panel`, on by default (asked the same day).

## Ways it can fail

- Setting never touched: no copy (the default is on).
- Setting off: a copy appears anyway.
- Setting on: no copy, or it is built but not packed, or packed somewhere other than above the list.
- The copy shares EDMC's variables (9.1.0: it has its own): a pick in RhinoData changes what
  EDMC's Bookmark or the hotkey would save; or its Bookmark saves EDMC's values, not its own.
- The copy's Bookmark saves nothing, or is enabled off the ground / disabled on it.
- Editing (9.1.0 to 9.1.2, reverted in 9.2.0): a pick fills the copy, or a click, Enter or the
  beam in the copy writes into the picked bookmark; the copy's Bookmark with another bookmark
  picked changes that one instead of adding a second; the row has no pencil, or it is not left of
  the trash, or it does not open Edit; Edit's Empty does not mark that bookmark depleted.
- Delete (9.2.1): no trash on the row, or not the last widget; No deletes; Yes leaves the row,
  the card or the bookmark; a deleted team bookmark comes back with the next download (no hide list entry); an own bookmark
  on the same spot shows again without a word on the status line.
- Status line, landable count, hint or Update state differ between the two panels.
- Window closed with Esc and opened again: TclError on the dead copy, or no copy.
- Setting switched off with the window open: the copy stays.
- Copy shown on the Mapped tab.
- Copy carries the RhinoData button, version label or landable count, or EDMC's panel loses them.
- Settings refill (materials picked) leaves the copy's Material menu stale.
- Standalone: the setting row shows, or a second panel is built next to the docked one.
- Every draw builds a new copy (widgets pile up).

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| EDMC | `main.start` + `main.build` on a bare root | EDMC's theme over the EDMC panel; the real Settings OK path |
| EDMC config | a dict `Config` on `minimap.config` | persistence of `rhinospotter_scan_panel` |
| `myNotebook` | tkinter widgets (`minimap.nb`) | EDMC's notebook styling of the row |
| the game | Status.json files | Status.json timing |
| mainloop | `root.update()` pumps; `main._report` called on the Tk thread after the save | the worker's `_on_ui` bounce (drops without a mainloop) |
| the confirm window | `scan.messagebox.askyesno` returns a scripted answer | the native dialog showing (its `default="no"` is checked) |
| the eye | widget tree in report.txt | colours and layout as seen; no screen grab taken |

## Checks

1. Setting unset: `minimap.panel_in_scan()` is True. Setting off: open_scan builds no copy, `scan._dock` None.
2. Setting on, open_scan again: the copy is a child of the RhinoData window, mapped, above the list, at its natural width (narrower than the pane), without the RhinoData button, version label or landable count (EDMC's panel keeps them).
3. Copy's Location spinbox typed 7, Rigs 4, Density picked High: the copy's own variables read them, `main._loc` / `_rigs` / `_density` do not; EDMC's Amount set Low does not show in the copy.
4. Status.json on the ground: after a poll the copy's Bookmark is normal; off the ground: disabled.
5. Material picked through the copy's menu, copy's Bookmark invoked: one bookmark saved with the copy's location 7, rigs 4, amount High, density High; EDMC's variables then hold those values.
5a. The copy set to 9, 5 first; the bookmark (7, 4) picked: the copy keeps 9, 5, the material, EDMC's variables unchanged. Empty clicked (ButtonRelease), Location 3 and Enter, Rigs 2 on the beam: the bookmark's amount, depleted_at, location, rigs and updated_at unchanged; the copy reads Depleted, 3, 2. The pencil is right of every mapped widget but the trash; invoked, the modal Edit window opens (grab), Empty and Save there: amount Depleted, depleted_at set, loc 7 and rigs 4 kept, the status line says marked depleted, the copy's fields untouched.
5b. The other material picked in the copy, Amount High clicked (ButtonRelease), the SRV 262 m north (past `cards.SAME_SPOT_M`), Bookmark invoked with the first bookmark picked: two bookmarks; the first keeps loc 7, rigs 4, its material, Depleted; the new one has loc 3, rigs 2, the other material, High; the copy still reads 3, 2, the other material.
5c. The new bookmark picked (`_pick_record`, as the SRV poll does after a save), Low clicked, Rigs 6 on the beam, Location 5 and Enter: the new bookmark keeps 3, 2, High and its updated_at; the copy reads 5, 6, Low. On 9.1.2 the picked bookmark took each of these (the player's report: every new bookmark changed the previous one).
5d. Delete (9.2.1), `messagebox.askyesno` replaced by a recorder: the trash is the last mapped widget of the new bookmark's row; No: asked once (loc 3, the body, "cannot be undone", `default` "no"), 2 bookmarks kept; Yes: only the first left, `_state["selected"]` None, the row gone from `scan._rows`, the status line says deleted. An own copy of the first bookmark inserted, then the first made a team one (`team` true, `server_id` 4242 in `data`): only the team one listed (the copy is `cards.passive`). It deleted: the own copy listed, `team.hidden()` == {4242}, the question names the team server, the status line says the own bookmark shows again.
6. `_set_status` and the hint show the same text in both panels; EDMC's landable count still set with no copy of it.
7. `_show_update`: the copy's button reads Update, fg WARN.
8. Ten redraws: one copy, same widget.
9. Window destroyed, open_scan: a new copy in the new window, no exception.
10. Mapped tab drawn: the copy is not mapped.
11. Materials refill (`_fill_menu`): the copy's Material menu has the same entries as the EDMC one.
12. Setting off with the window open, open_scan: the copy destroyed, `scan._dock` None.
13. Settings tab: the row is there in the plugin, absent with `scan.host` set (standalone). With `scan.host` set and the setting on, the pre-draw dock fetch keeps the host's dock and builds no copy.
