# Deposits Server Example

A small server your team runs to collect RhinoSpotter bookmarks. There is no
global server: each team runs its own. Python 3.13 or 3.14, FastAPI, Uvicorn,
SQLAlchemy, SQLite.

How a bookmark gets there and back:

![Upload: who does what](flow_upload.svg)

![Team download](flow_download.svg)

![Access key and upload token](flow_token.svg)

Plausible: surface material, dates from 2014-12-16 to 24 h ahead of the server clock (UTC), numbers in range,
names up to 64 characters. Dashed boxes: setup and backups. Red: answers that
stop a request or an entry. All three on one page: [flow.html](flow.html).

## Setup

1. In this folder, a virtual environment with the packages:
   - Linux / Raspberry Pi: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
     (Debian 12 / Pi OS refuse a system-wide `pip install`); then use `.venv/bin/python` for the
     commands below. `run_server.sh` finds `.venv` by itself.
   - Windows: `python -m venv .venv`, `.venv\Scripts\pip install -r requirements.txt`
2. Optional: copy `example.env` to `.env` and change what you need (port,
   database path, limits, backups). Without `.env` the defaults apply.
3. Create the database: `python deposits_cli.py init`
4. Add each commander: `python deposits_cli.py add "CMDR Name"` - prints their access key.
5. Start the server: `./run_server.sh` (Linux) or `run_server.bat` (Windows).
   Both read `HOST`, `PORT` and `LIMIT_CONCURRENCY` from `.env`
   (default 127.0.0.1, 9000, 20).
6. Give each commander the server URL and their key. They enter both in
   EDMC > File > Settings > RhinoSpotter.

Host it wherever you like: a VPS, a home PC, a Raspberry Pi. The plugin only
sends to `https://` addresses (plain `http://` only to localhost), so put an
https proxy in front: Caddy, nginx, or for example a
[Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/) (no port
forwarding, works with a dynamic IP, your IP stays hidden, DDoS protection
and TLS included, free with your own domain).

The server itself only has rudimentary limits: 50 deposits and 256 KB per
request (413), 120 requests per minute per key (429), 20 connections at once.
Each is a key in `example.env`.

## Settings

Every admin setting is a key in `example.env`, with its default. The server
reads the environment first, then `.env` beside the server
(`DEPOSITS_ENV=<path>` for another file), then the default. A value that is
not a number where one is needed stops the start with a message naming the key.

## Admin commands

| Command | Does |
|---|---|
| `python deposits_cli.py init` | Creates `ed_deposits.db`. Refuses if it exists; `--force` deletes its data. |
| `python deposits_cli.py add "CMDR Name"` | New commander, prints the key |
| `python deposits_cli.py list` | All commanders, active or disabled, with the first 4 characters of each key |
| `python deposits_cli.py disable "CMDR Name"` | That key is refused from now on |
| `python deposits_cli.py upgrade` | Updates a database from the example before 8.0.0 (see below) |
| `python deposits_cli.py backup` | Copies the database into `backups/` now |

`DEPOSITS_DB` in `.env` sets another database path.

## Upgrading from the example before 8.0.0

Stop the server, run `python deposits_cli.py upgrade`, start it again. The server refuses to start on an
old database until then. It
first copies the database into `backups/`, then adds the new
columns and merges duplicate rows into one per deposit. Existing keys keep
working.

## Keys and upload tokens

The access key from `add` is the commander's registration. The first upload
with it gets an upload token back (valid 6 weeks); the plugin sends that
token from then on. A token never renews itself: after 6 weeks it is
refused once, the plugin sends the access key again and gets a new token -
nothing for the commander to do. A new token ends the old one. `disable` stops both the key and
every token of that commander. Plugins before 8.0.0 keep sending the access
key; that still works.

## Backups

The server copies the database into `backups/` beside it at start and every
24 h, and keeps the newest 14 copies. The copy is consistent while the server
writes (SQLite backup API). To restore: stop the server, copy one file from
`backups/` over `ed_deposits.db`, start the server. Each copy is the whole
database (14 copies = 14 x its size) and holds every access key: keep
`backups/` as private as the database.

**Strongly recommended: copy backups off the machine.** `backups/` sits on the
same disk as the database; a dead disk or a lost Pi takes both. A daily cron
job (Linux, Pi) that makes a copy and moves it elsewhere:

```
# crontab -e   (03:30 every night; adjust the paths)
30 3 * * * cd /home/pi/deposits_server && .venv/bin/python deposits_cli.py backup && rsync -a backups/ backuphost:deposits_backups/
```

On Windows the same with Task Scheduler: `.venv\Scripts\python.exe deposits_cli.py backup`,
then copy `backups\` to another drive or a cloud folder.

## What the server stores

- One row per deposit. An upload on the same body, same material, within
  100 m of a stored deposit updates that row. When both carry a
  `system_address` and they differ, it is another deposit (same-named system).
  A missing `system_address` is filled by the first upload that has one.
- The first commander to upload a deposit is its spotter. Only the spotter's
  uploads change rigs, density and location number; the position never moves.
- Any commander can set the amount and mark a deposit depleted. Any commander
  who mines it again clears the mark: the plugin sends `mined_again_at` (first
  ton 14 days or more after the Depleted mark) and the server takes the mark
  off when that is newer than it. An older Depleted mark sent again is ignored.
- Refused per entry: a material that is not a surface material, a date before
  2014-12-16 or more than 24 h ahead of the server clock (UTC; a time without
  offset counts as UTC), numbers out of range, names over 64 characters
  or with control characters.
- Over 250 fresh new deposits (marked in the last 48 h) from one commander in
  24 h: a batch with a fresh new one is refused whole (429), the plugin tries
  again in 30 min. Older bookmarks (first upload of a commander's backlog) and
  known deposits still go through. 30 min of driving one spot gives under 100.
- A bad entry is skipped and logged; the rest of the batch is stored. The plugin counts it as sent and does not
  send it again until it changes. A database error stores nothing of that batch (500); the plugin retries later.
- Fields and amount/density names the server does not know are ignored.
- Run one Uvicorn worker (the default).

## Team download

Every stored change raises the deposit's `rev` (a counter on the server, not
a clock). Each answer carries the highest `rev`; plugins from 8.0.0 then ask
with `"after": <their last rev>` and get the changed deposits, 200 per
answer, gzip-compressed. Nothing changed: one small request per commander
per 30 min. Teammates' deposits show in the plugin with the spotter's name.

Browse the data with [DB Browser for SQLite](https://sqlitebrowser.org/).

## Endpoints

| | |
|---|---|
| `POST /submit` | `{"access_key": "<key or upload token>", "deposits": [...]}` from the plugin. 200: `{"status": "ok", "new", "changed", "same", "skipped", "rev"}`, plus `upload_token` and `expires` when a new token is due. With `"after": <rev>`: `rev`, `more`, `deposits` (changed after that rev, 200 at most). 400 also for `after` not an integer >= 0. 401: key or token missing, unknown, expired or disabled. 400: no `deposits` list. 413, 429: limits above. |
| `GET /health` | `{"status": "ok"}`, no key needed |

What the plugin sends: [docs/UPLOAD.md](../../docs/UPLOAD.md).

## Contact

Problems: open an issue on the [RhinoSpotter GitHub repo](https://github.com/Fumlop/EDRhinoSpotter),
or find vScourge on Discord. vScourge runs this example for
[FLC Federal United Command](https://discord.com/invite/fuc).
