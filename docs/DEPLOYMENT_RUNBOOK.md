# Deployment runbook

See `docs/DEPLOY.md` for the Docker Compose / Caddy / PostgreSQL / ClamAV procedure. **Not deployed anywhere.** The application needs a Linux VPS or Docker host (shared hosting cannot run it). Required before go-live: hosting, DNS, SMTP, CA-issued signing certificate, secrets in the environment (never committed), first-administrator creation, framework load with `scripts/load_frameworks.py --publish`, restricted DB role verification, backup schedule and a restore test.


## Go-live checklist (settings that exist in the code; nothing here has been run on a real server)

1. Host: a Linux VPS or Docker host. Copy `.env.production.example` to `.env`; fill every value; never commit it.
2. Required by `APP_ENV=production` (the app refuses to start otherwise): `APP_SECRET` of 32+ random characters, `PUBLIC_BASE_URL` starting with `https://`, `DATABASE_URL` pointing to PostgreSQL as the restricted role, `ALLOW_DEV_HEADER` not 1; and, when set, ClamAV for `SCAN_REQUIRED=1`, a loadable certificate for `SIGNING_REQUIRED=1`, `S3_BUCKET` for the S3 backend.
3. Set `BOOTSTRAP_TOKEN` before first start, create the first administrator with the `X-Bootstrap-Token` header, then rotate or unset it.
4. Keep `TRUST_PROXY=1` only behind the bundled Caddy; Caddy caps request bodies at 30 MB and the app at `MAX_BODY_BYTES` (20 MiB default).
5. Leave `RATE_LIMIT_PER_MIN` at its production default (600) or lower it; the login lockout is separate and database-backed.
6. Run migrations as the owner role (`MIGRATION_DATABASE_URL`), the app as `gb_app`; confirm with `scripts/role_check.py` that row-level security applies.
7. Load frameworks with `scripts/load_frameworks.py --publish`; frameworks marked `under_validation` are shown with that status and need the administrator's decision before use for real applications.
8. Configure SMTP, the CA-issued signing certificate and a backup schedule (`docs/BACKUP_AND_RESTORE.md`); do a restore test before real data is entered.
9. Check `/healthz`, `/admin/scheduler` and the storage and scanner status pages after start.
