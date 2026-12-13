# team_e2e.py - team bookmarks in the window and Settings (8.1.0, #51, #52)

`python rs_e2etest/team_e2e.py`, screen clear, mouse and keyboard hands off ~30 s.
LOCALAPPDATA pointed at `out/<timestamp>/`, seeded with a copy of the live db.
Three team bookmarks planted on Aramo AB 1 a loc 11 beside a live bookmark with coordinates:
CMDR Mate's (server id 9101, depleted by CMDR Miner) and two of CMDR Junk deleted on the
server (9102, 9103), 8 rigs each. Real RhinoData window (`scan.show`, withdrawn root) at +0+0;
real clicks (`mouse_event`), every click point probed for a foreign window first. Windows message
boxes are found by title (`FindWindowW`, class #32770), their text read, answered with a real click
on the button (`GetDlgItem` IDYES/IDNO/IDOK: works with a German Windows, Ja/Nein).
Settings rows: `rs_ui.upload.prefs()` in a Toplevel with myNotebook stood in by plain tk widgets
and EDMC's config by a dict. Writes `report.txt`, `card.png` (Mate's card).
Precondition: the live db holds a bookmark with coordinates on Aramo AB 1 a loc 11; without one
the run stops before the window opens and says so (no report).

## Ways it can fail, each checked

- Deleted-on-server rows sorted by rigs like the rest (first), not last in their location (1).
- Deleted-on-server row drawn like a live one; a live team row drawn dimmed; a depleted team row
  not dimmed (1).
- Location line without the count, or counting wrong ("2 deleted on server") (1).
- Card of a team bookmark without "spotted by <commander>", or without "depleted by <name>"
  while depleted; a card line wider than the card (run 20261213-160527: the joined line was cut) (2).
- Own bookmark's card says "spotted by" (3).
- Deleted-on-server card without the line saying what to do; Guide disabled on it (3).
- Card Delete: No deletes or hides; Yes does not put the server id on the hide list (4).
- Settings: buttons not drawn; Remove deletes on No; the question without the count; Remove
  deletes own or live team bookmarks; nothing said with none left; Reload leaves the hide list (5).
- A Tk callback raising anywhere in the run.

## Not covered here

- Download, upload and the server: the team server repo's `e2e/deposits_server_e2e.py` check 27
  drives this plugin against server 1.2.0 (team flag, server id, terrain, depleted_by, deleted flag,
  team checksum marks only, hide list on download, Reload from rev 0, upload_data.json version 1).
- Settings inside EDMC (myNotebook styling, the real Settings window): stood in by plain tk.
- Reload with a running upload worker: `_wake` set, not observed here (the server E2E reloads
  through `UploadCore.reload_team()` and the next round).
- UI scale 150/200 %; the overlay.
