#!/bin/sh
# Container start: refuse unsafe or broken production settings, then serve. Migrations are not run here: the 'migrate' service does that.
# Tunables (environment): WEB_CONCURRENCY (worker processes), FORWARDED_ALLOW_IPS (address of the reverse proxy whose X-Forwarded-* headers to trust).
set -e
cd "$(dirname "$0")/.."
python -m app.preflight
# exec: uvicorn must be the process that receives 'docker stop', so requests in progress finish before it exits.
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --no-server-header --log-config deploy/logging.json --timeout-graceful-shutdown 25
