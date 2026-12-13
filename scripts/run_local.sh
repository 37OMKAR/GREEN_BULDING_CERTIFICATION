#!/bin/sh
# Start the platform on your own computer with a throwaway SQLite database.   Usage: sh scripts/run_local.sh
# Then open http://127.0.0.1:8000/ui . The first run creates the administrator below.
set -e
cd "$(dirname "$0")/.."
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
export DATABASE_URL="sqlite:///./local.db" SCHEDULER=1
(sleep 3; curl -s -X POST http://127.0.0.1:8000/bootstrap -H 'content-type: application/json' -d '{"name":"Local Platform","type":"platform","admin_password":"Local-admin-pass-1"}' >/dev/null || true) &
echo "Sign in at http://127.0.0.1:8000/ui as admin@platform / Local-admin-pass-1"
exec uvicorn app.main:app --port 8000
