#!/bin/sh
# HOST, PORT, LIMIT_CONCURRENCY: environment, else .env, else 127.0.0.1:9000, 20.
cd "$(dirname "$0")"
[ -f .env ] && { set -a; . ./.env; set +a; }
[ -x .venv/bin/uvicorn ] && PATH="$PWD/.venv/bin:$PATH"
exec uvicorn deposits_server:app --host "${HOST:-127.0.0.1}" --port "${PORT:-9000}" --limit-concurrency "${LIMIT_CONCURRENCY:-20}"
