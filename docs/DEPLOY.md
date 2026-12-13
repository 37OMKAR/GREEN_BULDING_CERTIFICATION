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
3. `cp .env.production.example .env` and fill it in. Generate each secret with `openssl rand -base64 36`.
4. `docker compose -f docker-compose.prod.yml up -d --build`
5. Create the first administrator (once): `curl -X POST https://YOUR_DOMAIN/bootstrap -H 'content-type: application/json' -d '{"name":"Your organisation","type":"platform","admin_password":"<strong password>"}'`, sign in as `admin@platform`, enable two-factor authentication under Security, then create users from the Admin tab.

## Updating
`git pull && docker compose -f docker-compose.prod.yml up -d --build`. Migrations run automatically at start (`alembic upgrade head`).

## What the app enforces in production
With `APP_ENV=production` (set by the compose file) the app refuses to start if `APP_SECRET` is shorter than 32 characters, `ALLOW_DEV_HEADER=1`, `PUBLIC_BASE_URL` is not https, or `DATABASE_URL` is not PostgreSQL. API docs pages are switched off. Two workers run the scheduler; a database lease makes each job run once.

## Digital signatures on certificates
Certificate PDFs are signed (PAdES) with a key you provide. Buy an organisation document-signing certificate from a recognised CA (in India, a licensed Certifying Authority) so Adobe Reader shows the signature as trusted. Copy the PEM key and certificate (and the CA chain) into `./secrets/` on the server (permissions 600, never in git), set `SIGNING_KEY_FILE=/run/signing/key.pem`, `SIGNING_CERT_FILE=/run/signing/cert.pem` (+ `SIGNING_CHAIN_FILE`, `SIGNING_KEY_PASSPHRASE`) and, ideally, `SIGNING_TSA_URL` (an RFC 3161 time-stamp server your CA offers). Set `SIGNING_REQUIRED=1` so the app refuses to start, and refuses to hand out unsigned PDFs, if signing breaks. Admin → *Digital signature* shows the certificate, expiry and a signing self-test. For testing only, `python scripts/make_signing_cert.py ./secrets` makes a self-signed pair. Anyone can check a PDF at Certificates → *Check a certificate PDF* (`POST /verify-pdf`). When you renew the certificate, put the old certificate in `SIGNING_TRUST_FILE` so earlier PDFs keep verifying here. Keys sit in files on the server; an HSM / PKCS#11 token is not supported yet.

## Before real users
- Configure e-mail (`SMTP_*`) and send a test from Admin → E-mail.
- Back up the `pgdata` and `uploads` volumes (for example nightly `pg_dump` plus a copy of `uploads`) and test a restore.
- Replace the invented SAMPLE framework with authorised framework content.
- Decide on malware scanning and object storage for uploads (not built yet), and on retention rules.
