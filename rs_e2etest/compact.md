# E2E: compact EDMC panel (issue #34)

Harness: `rs_e2etest/compact_e2e.py`. One process, LOCALAPPDATA at
`out/<harness>/`, the real `main.build` panel on a withdrawn Tk root, the real
`main.open_scan` RhinoData window, Status.json in a scratch journal folder.
Output: `report.txt` with check results and the panel's requested heights, px.

Asked 2026-12-04 (issue #34): the EDMC panel takes too much height.
- Setting `rhinospotter_panel_fields`, on by default: Location, Rigs, Material,
  Amount, Density and Bookmark in the EDMC panel. RhinoData button stays.
  Set by a Hide / Show button on the version line, not on the Settings tab (asked the same day).
- Hint, status and upload text: one line under the buttons, status > upload > hint,
  off the grid while empty.

## Ways it can fail

- Setting never touched: fields hidden (the default is on).
- Setting off: a field, a label or Bookmark stays; or RhinoData, version or landable count go.
- Setting off with `rhinospotter_scan_panel` off: Bookmark nowhere on screen.
- Setting off with an update out: the Update button is hidden while the line says "press Update".
- Hide / Show button shown while `rhinospotter_scan_panel` is off, where it does nothing.
- Button text out of step with the fields; pressing it does not write the key.
- Button in the RhinoData copy, or a leftover row on the Settings tab.
- Setting back on: fields return in another order, Bookmark right of RhinoData.
- Setting off: panel height unchanged (widgets hidden but rows keep their size).
- Hidden Bookmark stops following the ground, so the RhinoData copy's mirror goes stale.
- RhinoData copy loses its fields when the EDMC panel hides them.
- Empty line still takes a row (the gap of the 7.0.0 panel).
- Two lines shown at once; wrong priority; hint shown in place of an error.
- A note expiring wipes a status written after it; or never expires.
- Upload text shown while uploads are off.
- RhinoData copy shows another line than the EDMC panel.
- Settings tab: no row in the plugin, or the row in standalone; OK does not write the key.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| EDMC | `main.start` + `main.build` on a bare root | EDMC's theme over the panel; EDMC's own rows below |
| EDMC config | a dict `Config` on `minimap.config` | persistence of the key |
| `myNotebook` | tkinter widgets | notebook styling of the row |
| upload worker | a stub `_upload_core` with `enabled` | real upload texts and timing |
| the eye | `grid_info()` and `winfo_reqheight()` | colours and layout as seen; no screen grab |

## Checks

1. Key unset: `panel_fields()` True; all 13 field widgets gridded.
2. Empty line: status and hint labels off the grid; panel height recorded.
3. Hint only: hint label gridded with the hint text, status off.
4. Upload on + text: status label shows it, hint off. Status set: status wins. Status cleared: upload. Upload cleared: hint.
5. Upload text while uploads off: not shown.
6. `_note` with NOTE_MS 200 ms: clears itself; a status written after it survives.
7. Setting off + `prefs_changed`: 13 widgets off the grid; RhinoData, version, count gridded; RhinoData padx 0; height smaller than check 2.
8. Hidden Bookmark: on the ground its state still goes normal.
9. RhinoData open while hidden: the copy has all fields gridded and the same line text.
10. `rhinospotter_scan_panel` off or on: the EDMC fields follow `rhinospotter_panel_fields` alone (9.1.0), so they stay hidden.
11. Setting on again: fields back, all 13 at their check-1 grid row/column/span, Bookmark column 0 / RhinoData column 1, padx (8, 0); height equals check 3.
12. Hide / Show button: row 0, reads Hide; pressed: key False, 10 fields off, reads Show, Update button stays, height = check 7; pressed again: key True, all back, reads Hide; scan panel off or on: the button stays and the fields as before (9.1.0); none in the RhinoData copy; no fields row on the Settings tab.
13. Setting off, `_show_update`: Bookmark button gridded reading Update, other 10 off, RhinoData padx (8, 0); still gridded after `prefs_changed`.
