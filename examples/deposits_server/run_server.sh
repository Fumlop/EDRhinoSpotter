#!/bin/sh
# Change the port to match the config.yml used by cloudflared.
cd "$(dirname "$0")"
exec uvicorn deposits_server:app --host 127.0.0.1 --port 9000 --limit-concurrency 20
