# E2E: RhinoData and the overlays under EDMC's UI scale (#41)

Harness: `rs_e2etest/uiscale_e2e.py`. One child process per case, since
`scan` reads its px constants at import. Each child sets Tk scaling the way
EDMC does at start (`default * ui_scale / 100`) and puts a stand-in `theme`
module (`default_ui_scale`, `startup_ui_scale`) in `sys.modules` before the
plugin loads. LOCALAPPDATA is per case, the live db copied in read only.
The real RhinoData window opens on Aramo AB 1 a, loc 11. Output:
`report.txt`, `case-*.json` (sizes, clipped labels, font line heights).

Asked 2026-12-11 (issue #41): at a higher EDMC UI scale, RhinoData text is
cut with no sign of it, and minimap rows overlap.

EDMC mechanism (EDMarketConnector.py, read 2026-12-11, part from a summary):
`theme.default_ui_scale = tk scaling` at start, then Tk scaling is set to
`default * ui_scale / 100`; `theme.startup_ui_scale = ui_scale`. A change
needs a restart.

## Ways it can fail

- RhinoData text cut at 100 % (regression).
- Text cut at 150 %: rail, middle or card px sizes not scaled.
- Rail and card not grown with the scale.
- Window larger than the screen at 200 %.
- Overlay fonts (minimap, rig radar, guide arrow) grow with the scale, and
  minimap text rows overlap.
- Minimap hotkey line taller than its `_layout` band.
- Windows at 125 or 150 %: RhinoData text cut, overlay type grown out of its rows.
- `theme` missing (standalone): crash instead of factor 1.

## What the harness replaces, and what that hides

| Replaced | By | Failures it cannot see |
|---|---|---|
| EDMC start | Tk scaling set by hand, stand-in `theme` | EDMC changing how it applies `ui_scale` |
| the eye | req vs actual size of every mapped Label/Button | text cut inside a Canvas, overlap of two widgets |
| the reporter's 4K screen | this machine's screen | sizes on other screen widths |
| Windows DPI | Tk's scaling before EDMC touches it: 125 and 150 % | a monitor with another scaling than the first |

Accepted limit: at 200 % on a screen under ~2460 px wide, the middle list is
cut; the window is then as wide as the screen.

## Checks

1. 100 %: no clipped label in rail, middle, card.
2. 150 % with factor 1 (the code before #41): clipped labels found.
3. 150 %: none. 200 %: none, or the window is the screen's width.
4. 200 %: rail and card 2x their 100 % px, +-2.
5. Overlay fonts: line height the same at 100 % and 200 %, +-1 px (Tk keeps
   sizes in points on Windows). Control: a point font grows.
6. Minimap hotkey line fits its band at 200 %. The real minimap drawn as in
   the issue screenshot (centre set 4.2 km east, three-digit km²) at 180 px,
   1080p and 2160p: 5 hotkey texts, no text boxes overlapping, none past the
   edge, at 100 % and 200 %. Control, 150 % with point fonts (the code before
   #41): a hotkey dropped or text overlapping.
8. No `theme` module: factor 1.0, rail 280 px, nothing clipped.
7. 200 % window fits the screen.
