# upload_body_id_e2e.py - body_id in the upload POST (8.1.1) and in the checksum (8.1.2)

`LOCALAPPDATA=<scratch> py -3.13 rs_e2etest/upload_body_id_e2e.py`, no window, about 1 s.
`<scratch>/RhinoSpotter/db/rhinospotter.db` is a copy of the live db (448 bookmarks, all with
`body_id`). A loopback `http.server` records the POST body; the real `rs_core.upload.UploadCore`
sends the first 3 bookmarks of `_get_new_bookmarks()` with `_send_to_server()`. EDMC's `config`
stood in by the URL and an access key. Prints one line per check; exit 1 on a FAIL.

Against 8.1.0 (worktree of commit 2d722d8, same script): check 2 FAILs, body_id None on all 3.
Against 8.1.1 (worktree of tag v8.1.1, same script): check 3 FAILs, 0 of 448 sent again.

## Ways it can fail, each checked

- POST not sent or not all 3 deposits in it (1).
- `body_id` missing or None in the POST although the bookmark has it (2).
- 8.1.2 on an 8.1.1 `upload_data.json` (checksums made with v8.1.1's `BOOKMARK_CHECKSUM_FIELDS`,
  read from the git tag): an own bookmark not sent once more, so the team server never gets its
  body_id (3).
- After that upload a bookmark sent again on every check (4).

## Not covered

- A real team server storing it: server repo `e2e/deposits_server_e2e.py` 22b (team server 1.5.0).
- Bookmarks without `body_id` (none in the live db): sent as `"body_id": null`.
- https, upload token, the download: `deposits_server_e2e.py` in the server repo.
