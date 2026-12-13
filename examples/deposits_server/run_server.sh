#!/bin/sh
# Change the port to match the config.yml used by cloudflared.
cd "$(dirname "$0")"
[ -x .venv/bin/uvicorn ] && PATH="$PWD/.venv/bin:$PATH"
exec uvicorn deposits_server:app --host 127.0.0.1 --port 9000 --limit-concurrency 20
