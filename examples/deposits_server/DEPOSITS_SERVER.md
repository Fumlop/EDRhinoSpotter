# Deposits Server Example

A small server your team runs to collect RhinoSpotter bookmarks. There is no
global server: each team runs its own. Python 3.13, FastAPI, Uvicorn,
SQLAlchemy, SQLite. Tested on Windows 10 and 11.

How a bookmark gets there and back: [flow.html](flow.html) (open in a browser).

## Setup

1. In this folder: `python -m pip install -r requirements.txt`
2. Create the database: `python deposits_cli.py init`
3. Add each commander: `python deposits_cli.py add "CMDR Name"` - prints their access key.
4. Start the server: `run_server.bat` (Windows), `./run_server.sh` (Linux), or
   `uvicorn deposits_server:app --host 127.0.0.1 --port 9000 --limit-concurrency 20`
5. Give each commander the server URL and their key. They enter both in
   EDMC > File > Settings > RhinoSpotter.

Host it wherever you like: a VPS, a home PC, a Raspberry Pi. The plugin only
sends to `https://` addresses (plain `http://` only to localhost), so put an
https proxy in front: Caddy, nginx, or for example a
[Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/) (no port
forwarding, works with a dynamic IP, your IP stays hidden, DDoS protection
and TLS included, free with your own domain).

The server itself only has rudimentary limits: 50 deposits and 256 KB per
request (413), 120 requests per minute per key (429), 20 connections at once
(`--limit-concurrency` in `run_server.bat` / `run_server.sh`).

## Admin commands

| Command | Does |
|---|---|
| `python deposits_cli.py init` | Creates `ed_deposits.db`. Refuses if it exists; `--force` deletes its data. |
| `python deposits_cli.py add "CMDR Name"` | New commander, prints the key |
| `python deposits_cli.py list` | All commanders, active or disabled, with keys |
| `python deposits_cli.py disable "CMDR Name"` | That key is refused from now on |
| `python deposits_cli.py upgrade` | Updates a database from the example before 7.4.0 (see below) |

`DEPOSITS_DB` sets another database path.

## Upgrading from the example before 7.4.0

Stop the server, run `python deposits_cli.py upgrade`, start it again. The server refuses to start on an
old database until then. It
first copies the database to `ed_deposits.db.<time>.bak`, then adds the new
columns and merges duplicate rows into one per deposit. Existing keys keep
working.

## Keys and upload tokens

The access key from `add` is the commander's registration. The first upload
with it gets an upload token back (valid 6 weeks); the plugin sends that
token from then on and gets a new one in the last week; a new token ends
the old one. An expired token is
refused once, then the plugin sends the access key again and gets a new
token - nothing for the commander to do. `disable` stops both the key and
every token of that commander. Plugins before 7.4.0 keep sending the access
key; that still works.

## What the server stores

- One row per deposit. An upload on the same body, same material, within
  100 m of a stored deposit updates that row.
- The first commander to upload a deposit is its spotter. Only the spotter's
  uploads change rigs, density and location number; the position never moves.
- Any commander can set the amount and mark a deposit depleted. An upload
  never clears a depleted mark.
- A bad entry is skipped and logged; the rest of the batch is stored. The plugin counts it as sent and does not
  send it again until it changes. A database error stores nothing of that batch (500); the plugin retries later.
- Fields and amount/density names the server does not know are ignored.
- Run one Uvicorn worker (the default).

## Team download

Every stored change raises the deposit's `rev` (a counter on the server, not
a clock). Each answer carries the highest `rev`; plugins from 7.4.0 then ask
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
