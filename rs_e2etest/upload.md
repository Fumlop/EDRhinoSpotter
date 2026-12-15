# E2E: bookmark upload (PR #29), blocker fixes

Harness: `rs_e2etest/upload_e2e.py`. One process, LOCALAPPDATA at
`out/<harness>/`, db seeded from a copy of the live one, a local HTTP
server on 127.0.0.1 as the team server, EDMC's `config` stood in by a dict.
Output: `report.txt`. No grabs. Needs the live db at
`%LOCALAPPDATA%/RhinoSpotter/db/rhinospotter.db` (copied, never written) and tkinter.

## Ways it can fail

- Import raises without LOCALAPPDATA (Linux): `pathlib.Path(None)`.
- Upload data written outside the RhinoSpotter data folder.
- Worker running while uploads are off or URL / access key are empty.
- Nothing uploaded once enabled; or a POST while disabled.
- Commander name sent while "Include CMDR name" was never set.
- The same bookmarks sent again on the next check.
- `stop()` blocks EDMC's shutdown through the retry waits (3 x 5 s) with the
  server down.
- `_on_ui` raises when `_upload_core` is None (it called
  `_upload_core.upload_bookmarks()` unconditionally).
- `_on_ui`, called from the hotkey, press and Spansh threads, runs the
  upload check and a Tk label update on that thread.
- Access key sent over plain http; the full URL (token in path or query)
  written to the log.
- Panel upload line only built when uploads were on at EDMC start: turned
  on in Settings, nothing shows until a restart.
- A broken `upload_data.json` (valid JSON but not an object, unreadable)
  raises in `UploadCore()`, which `main.start()` builds with uploads off too:
  the plugin does not start.
- A 401, non-https URL or missing URL retried 3 times 5 s apart: the answer
  cannot change within a check.
- URL pasted with a leading space: refused as not https.
- A bookmark with no system raises TypeError in the key on every check:
  nothing uploads, the panel stays blank.
- Settings OK waits for the next check (up to 5 min) before the first upload.
- Everything in one POST: no progress to show.
- One failed round (3 attempts) stops uploads until EDMC restarts.
- Hostile server: a 307 re-sends the key elsewhere; a huge answer fills
  memory; a download with a `..` or control-character name writes cards
  outside their folder; a token valid for decades.
- Team download (8.0.0): a server without `rev` in its answer gets empty
  download POSTs or `after` fields, or a download state is stored for it.
- Upload token (8.0.0): a server without tokens gets no access key; a stored
  token sent to another URL or after the Access Key changed; an expired token
  sent (a 401 round trip each batch) or a naive `expires` raising TypeError;
  a corrupt token entry in `upload_data.json` stopping uploads; a 401 to the
  token leaving the batch unsent.
- Panel line shows an HTTP code or "Attempt 1/3" instead of what to do.
- Settings tab shows "Include CMDR name" ticked with nothing stored (UI
  default True, core default False): OK stores True.

## Checks

1. Subprocess without LOCALAPPDATA, XDG_DATA_HOME set: import ok, path under
   `$XDG_DATA_HOME/RhinoSpotter`.
2. `UPLOAD_DATA_FILEPATH` under `out/<ts>/RhinoSpotter`.
3. Disabled 2 s: no POST, no worker thread, < 50 ms CPU.
4. Enabled: one POST per 50, together every own bookmark `rs_api.bookmarks()` returns (a teammate's only when mined again or marked depleted here, 8.2.2),
   access key sent, CMDR names as stored, `upload_data.json` written.
5. Next check: no second POST.
6. Fresh data, CMDR name off: commander `anonymous`.
7. Server down: `stop()` returns within 1.5 s while in a retry wait; panel
   line says to check the URL in Settings.
8. `rs_ui.main._on_ui` with `_upload_core` None: no raise.
9. `_on_ui` from a worker thread: the upload core is not called.
10. Settings tab built with nothing stored: CMDR name ticked; OK stores True.
11. `http://` URL to a non-loopback host: refused before any request, status
    says to fix it in Settings; the URL path is not in `upload.log`.
12. Server answers 401: panel line says to check the access key in Settings,
    without the HTTP code.
13. Server answers 401: one POST, no retry within the check; then accepts:
    the next check uploads.
14. Panel upload line (a Label gridded and removed as `_panel` does; `_panel`
    needs `build()` state): hidden while off, shown with the text once
    `_upload_core.enabled` is set, hidden again when turned off.
15. `upload_data.json` holding `{oops`, `[]`, or a list of checksums:
    `UploadCore()` builds with empty checksums.
16. URL saved with spaces / a newline around it: uploaded.
17. One bookmark's `system` column NULL and `system` removed from its `data`
    JSON in the test db (`planet_name` is NOT NULL): `rs_api` returns it with system None; every bookmark still uploaded.
18. Uploads on, no access key: no worker thread, panel line says set it; key
    set and `update(True)`: worker runs; URL cleared: worker stops; uploads
    off: no worker, no line.
19. Settings OK with uploads on, URL set, key empty: one warning naming the
    access key; both set: none.
20. Interval 60 s, worker asleep after its first upload; one bookmark's rigs
    changed, `update(True)` (Settings OK): that one bookmark posted within 3 s.
21. Server answering in 0.1 s: one POST per 50 bookmarks, `progress` sampled
    rising with the right total, None when done.
22. Panel bar (a ttk.Progressbar as `_panel` grids it): shown at 150 of 379,
    hidden once `progress` is None.
23. Server at `/token` answers 200 with `upload_token` / `expires`: first POST
    sends the key, token stored; next round sends the token; Access Key
    changed: new key sent; expires `2000-01-01T00:00:00` (no offset): key sent
    first; token `5` in the file: key sent; token refused (401): same batch
    resent with the key; URL changed: key sent. Check 4: a server without
    tokens gets the key on every POST and nothing is stored; a server without
    `rev` gets no empty POST, no `after`, no download state.

## Not covered

- The settings tab on screen (built hidden), the panel status line.
- A real server behind Cloudflare (502 path), https.
24. `/redirect` (307): one POST, "server error", nothing marked sent;
    `/huge` (3 MB): same; `/evil` download: `..` system and a U+202E body
    refused, the valid one imported with commander `@Team` (spotter had a
    newline). Check 23: `expires` 2099 stored as now + 60 days.
25. system_address (8.0.0): every posted bookmark carries `system_address`,
    equal to rs_api's; an upload_data.json with pre-8.0.0 checksums (without
    system_address) re-sends every bookmark once, the next round none;
    `rs_api.bookmarks(system_address=X)` returns exactly the bookmarks of X.
26. Mined again (8.0.0): a ton 20 d after the Depleted mark (yields.add)
    takes the mark off; rs_api `mined_again_at` is set and the upload sends
    it with depleted false. A team download with `mined_again_at` older than
    the local mark leaves it depleted; a newer one takes the mark off.
