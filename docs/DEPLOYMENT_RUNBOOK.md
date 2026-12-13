# Deployment runbook

See `docs/DEPLOY.md` for the Docker Compose / Caddy / PostgreSQL / ClamAV procedure. **Not deployed anywhere.** The application needs a Linux VPS or Docker host (shared hosting cannot run it). Required before go-live: hosting, DNS, SMTP, CA-issued signing certificate, secrets in the environment (never committed), first-administrator creation, framework load with `scripts/load_frameworks.py --publish`, restricted DB role verification, backup schedule and a restore test.
