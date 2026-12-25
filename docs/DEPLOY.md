# Deploying to production

The platform is a Python (FastAPI) application with a PostgreSQL database. **Hostinger web hosting (Shared / Cloud / Business) cannot run it**: those plans run static sites, PHP and Node.js only. It needs a host that runs containers or Python processes: a Hostinger VPS (Docker template) or any other VPS / container service.

## What is in the repository
| File | Purpose |
|---|---|
| `Dockerfile` | Non-root image with a health check |
| `docker-compose.prod.yml` | Caddy (automatic HTTPS) → app → PostgreSQL, secrets from `.env` |
| `deploy/Caddyfile` | TLS, gzip, HSTS, upload size limit |
| `scripts/db_init.sh` | Creates the restricted `gb_app` database role (row-level security applies to it) |
| `.env.production.example` | Settings to fill in |
| `.github/workflows/ci.yml` | Tests on SQLite and PostgreSQL (restricted role), migration round trip + drift check, Docker build |

## One-time setup on a VPS
1. Create a VPS (Ubuntu 24.04 with Docker). Point a DNS `A` record for your domain at its IP.
2. `git clone https://github.com/37OMKAR/GREEN_BULDING_CERTIFICATION && cd GREEN_BULDING_CERTIFICATION`
3. `cp .env.production.example .env` and fill it in. Generate each secret with `openssl rand -base64 36`, including `BOOTSTRAP_TOKEN`: in production the first administrator cannot be created without it.
4. `docker compose -f docker-compose.prod.yml up -d --build`
5. Create the first administrator (once): `curl -X POST https://YOUR_DOMAIN/bootstrap -H 'content-type: application/json' -H 'X-Bootstrap-Token: <BOOTSTRAP_TOKEN from .env>' -d '{"name":"Your organisation","type":"platform","admin_password":"<strong password>"}'`, sign in as `admin@platform`, enable two-factor authentication under Security, then create users from the Admin tab.

## Go-live checklist
Do these on the real server, in order.

1. Server has Docker, ports 80 and 443 open, and memory for ClamAV (about 1.5 GB) on top of the app and database. The domain's `A` record points at it.
2. `.env` filled in with fresh secrets and your `DOMAIN`; `chmod 600 .env`. Keep `SCAN_REQUIRED=1`.
3. `docker compose -f docker-compose.prod.yml up -d --build`, then `docker compose -f docker-compose.prod.yml ps`: db, app and clamav healthy.
4. On the new, empty install only, from any machine: `BOOTSTRAP_TOKEN=... python scripts/smoke_test.py https://YOUR_DOMAIN --full --expect-scanner`. It leaves test users and records behind, so afterwards run `docker compose -f docker-compose.prod.yml down -v` (this deletes all data) and `up -d` again. On a system with real data, run it without `--full`.
5. Create the first administrator (step 5 above), turn on two-factor sign-in, then remove `BOOTSTRAP_TOKEN` from `.env` and run `up -d`.
6. Set up e-mail and send a test (Admin, E-mail). Add the document-signing certificate if certificates must be signed.
7. Schedule a nightly database dump and a copy of the uploaded files, both kept off the server:
   `docker compose -f docker-compose.prod.yml exec -T db pg_dump -U gb -Fc gb > gb-$(date +%F).dump`
   `docker compose -f docker-compose.prod.yml exec -T app tar -czf - -C /data uploads > uploads-$(date +%F).tar.gz`
8. Rehearse a restore before real users: `docker compose -f docker-compose.prod.yml cp scripts/backup_restore_check.sh db:/tmp/check.sh`, then `docker compose -f docker-compose.prod.yml exec -T -e PGUSER=gb db bash /tmp/check.sh gb`.
9. Watch `https://YOUR_DOMAIN/healthz` with an uptime monitor.

Not covered by the software and still open: independent security testing, legal review of privacy and terms, framework validation by the rating bodies, and Bhuvan approval if land cover is switched on.

## Updating
`git pull && docker compose -f docker-compose.prod.yml up -d --build`. Migrations run automatically at start (`alembic upgrade head`).

## What the app enforces in production
With `APP_ENV=production` (set by the compose file) the app refuses to start if `APP_SECRET` is shorter than 32 characters, `ALLOW_DEV_HEADER=1`, `PUBLIC_BASE_URL` is not https, or `DATABASE_URL` is not PostgreSQL. API docs pages are switched off. Two workers run the scheduler; a database lease makes each job run once.

## Digital signatures on certificates
Certificate PDFs are signed (PAdES) with a key you provide. Buy an organisation document-signing certificate from a recognised CA (in India, a licensed Certifying Authority) so Adobe Reader shows the signature as trusted. Copy the PEM key and certificate (and the CA chain) into `./secrets/` on the server (permissions 600, never in git), set `SIGNING_KEY_FILE=/run/signing/key.pem`, `SIGNING_CERT_FILE=/run/signing/cert.pem` (+ `SIGNING_CHAIN_FILE`, `SIGNING_KEY_PASSPHRASE`) and, ideally, `SIGNING_TSA_URL` (an RFC 3161 time-stamp server your CA offers). Set `SIGNING_REQUIRED=1` so the app refuses to start, and refuses to hand out unsigned PDFs, if signing breaks. Admin → *Digital signature* shows the certificate, expiry and a signing self-test. For testing only, `python scripts/make_signing_cert.py ./secrets` makes a self-signed pair. Anyone can check a PDF at Certificates → *Check a certificate PDF* (`POST /verify-pdf`). When you renew the certificate, put the old certificate in `SIGNING_TRUST_FILE` so earlier PDFs keep verifying here. Keys sit in files on the server; an HSM / PKCS#11 token is not supported yet.

## File storage and virus scanning
Uploaded files go to the `uploads` volume by default. To use a bucket instead set `STORAGE_BACKEND=s3`, `S3_BUCKET`, `S3_REGION` and (for non-AWS stores such as Cloudflare R2, MinIO or Backblaze) `S3_ENDPOINT_URL`, with `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` for a key that can only read, write and delete in that bucket. Objects are encrypted at rest (`S3_SSE`). Turn on bucket versioning and a lifecycle rule on the bucket side, and move existing files once with `python scripts/migrate_storage.py` (add `--dry-run` first).

Scanning: the compose file runs ClamAV (`clamav` service, about 1.5 GB of memory; allow three minutes on first start while it downloads signatures). Set `SCAN_REQUIRED=1` so production refuses to start without it. If ClamAV is down, uploads are refused until it is back (set `SCAN_FAIL_OPEN=1` to accept them as 'unscanned' and have the daily re-scan catch up). Flagged files are blocked and listed under Admin → *File storage and virus scanning*.

## Before real users
- Configure e-mail (`SMTP_*`) and send a test from Admin → E-mail.
- Back up the `pgdata` and `uploads` volumes (for example nightly `pg_dump` plus a copy of `uploads`) and test a restore.
- Replace the invented SAMPLE framework with authorised framework content.
- Decide whether uploads use the volume or a bucket, and review the retention periods (Admin → Data retention).

Optional map basemap: set `MAP_TILE_URL` (e.g. `https://tiles.example/{z}/{x}/{y}.png`) and `MAP_ATTRIBUTION`; leave unset for the plain offline map.

## Optional assistant
Set `ASSISTANT_ENABLED=1` and `ANTHROPIC_API_KEY` (as a secret, never in a committed file) to switch on the question box on the Improve tab. `ASSISTANT_MODEL` chooses the model. Building facts (no names of people) are sent to the provider with each question; get your organisation's approval before enabling it. Each question is audit-logged.


## MQTT / BACnet feeds
Run `scripts/mqtt_bridge.py` next to your broker (`pip install paho-mqtt httpx`). Set `PLATFORM_URL`, `INGEST_KEY` (a per-building key from the Meters tab), `MQTT_HOST` (and optionally `MQTT_PORT`, `MQTT_USER`, `MQTT_PASSWORD`, `MQTT_TLS=1`, `MQTT_TOPIC`, `BATCH_SIZE`, `BATCH_SECONDS`).
Publish `gb/<meter name>` with a number, or JSON `{"value": 12.5, "ts": "2026-03-01T10:00:00Z"}`, or a list of those. Readings must be zero or more; the meter must exist in that building.
BACnet devices are read by a BACnet-to-MQTT gateway (for example a vendor gateway or Node-RED) that publishes each point's present value to the broker; the platform does not speak BACnet itself, and this path has not been tested against real BACnet hardware.


## Weather normalisation
Off by default. Set `WEATHER_ENABLED=1` to let the platform request daily temperatures from the free Open-Meteo archive (`WEATHER_BASE` to change the endpoint, `HDD_BASE_C`/`CDD_BASE_C` for degree-day base temperatures, default 18/24). Only the building's coordinates rounded to ~100 m and a date range are sent; no names or other data. The server's network policy must allow `archive-api.open-meteo.com`.
