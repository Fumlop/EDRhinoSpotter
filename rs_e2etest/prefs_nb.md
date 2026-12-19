# prefs_nb_e2e.py - the Settings tab in EDMC's real myNotebook

`py -3.13 rs_e2etest/headless.py prefs_nb`, about 2 s, or `prefs_nb_e2e.py [library.zip]` on the screen.
Default library.zip: `C:/Program Files (x86)/EDMarketConnector/library.zip`; its `myNotebook.pyc` is
loaded with `marshal` (needs the same Python minor as EDMC, 3.13), `l10n` stubbed, EDMC's `config` a
dict. Builds `minimap.prefs()` with the Team page, as `main.prefs()` does. Data folder: the run's own.

The other harnesses stub myNotebook as plain tk, which has no grid child in `nb.Frame`: they cannot see
a widget packed into one (8.1.1: TclError, EDMC dropped the tab).

## Ways it can fail, each checked

| # | Fails when |
|---|---|
| 1 | a widget is packed into an `nb.Frame`: TclError, the tab is gone |
| 2 | a section is missing from the list or out of order |
| 3 | the tab is taller than 330 px or wider than 600 px at 100 % (8.2: 978 px tall, the window had to be pulled larger) |
| 4 | two widgets of a page share a grid cell |
| 5 | the list does not answer the arrow keys, another page stays up, or the tab changes size from page to page |
| 6 | Tab reaches a control of a page that is not shown |
| 7 | the Access Key is readable when Settings opens, or Show / Hide does not switch it |
| 8 | Position: a dragged map not shown as such, a corner or "where I dragged it" not stored on OK |
| 9 | Back to the defaults misses a key, or writes before OK |
| 10 | the materials count stays after Choose... |
| 11 | "Delete migrated JSON" offered with no old files, or missing with some |

## Not covered

- EDMC's own Settings window round the tab, its theme, its OK button (`prefs_changed()` is called).
- A later EDMC whose `myNotebook` changes, or a library.zip of another Python minor: `marshal.loads`
  raises, the run stops with a traceback.
- The team buttons' commands: `team_e2e.py` clicks them. Move it...: `minimap_e2e.py`.
- Linux.
