<div align="center">

# 🌿 GreenBuild
### Green Building Certification Platform

**Applications · Evidence · Assessment · Certificates · Real building performance**

![Python](https://img.shields.io/badge/Python-3.13-0f9d74) ![FastAPI](https://img.shields.io/badge/FastAPI-API-0b7f8f) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-RLS-2563eb) ![Frameworks](https://img.shields.io/badge/frameworks-37-e08e0b) ![Status](https://img.shields.io/badge/status-in%20development-7c3aed)

<img src="docs/screenshots/new_dashboard.png" alt="GreenBuild dashboard" width="900">

</div>

> **Honest status:** this is an actively developed platform, not a certified or production-validated product. It supports frameworks (GRIHA, IGBC, LEED, ECBC) as a *platform-supported framework*; it does **not** hold official certification rights, and the AI never awards points or issues certificates. See `docs/IMPLEMENTATION_STATUS.md` and `docs/REMAINING_GAPS.md`.

## ✨ What it does

| | |
|---|---|
| 🏢 **Certification workflow** | Register buildings, build applications, claim credits, attach evidence, reviewer decisions with reasons, signed certificates with QR verification, recertification |
| 📑 **Evidence intelligence** | Consistency checks (expiry, wrong building, unmapped files); text-layer reader proposes credits that a person must accept or reject |
| 📚 **37 framework definitions** | 10 validated, 27 under validation. Lifecycle: imported → under validation → validated → suspended → superseded |
| ⚡ **Energy and water** | Meters, baselines, performance against baseline, night-flow leak screening, tariffs, utility bills |
| 🌍 **Carbon** | Operational and embodied carbon using only *approved, in-validity, scope-matched* emission factors with full history |
| 🧱 **Materials, waste, net-zero** | EPD coverage, strict diversion from weighed tickets, net-zero readiness with data-quality flags |
| 🌦️ **Climate** | Hazard layers with provenance, site screening, climate-data connectors, 4×4 risk matrix with declared controls |
| 🔒 **Security** | Row-level security, MFA, SSO, PKI-signed certificates, virus-scan hook, retention and export |
| 🏦 **Ecosystem** | Portfolio, green-finance eligibility screen, marketplace |

## 🖼️ Screens

<table>
<tr>
<td><img src="docs/screenshots/new_login.png" width="420" alt="Sign in"><br><sub>Sign in</sub></td>
<td><img src="docs/screenshots/owner-workflow.png" width="420" alt="Workflow"><br><sub>Certification workflow</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/owner-energy-water-performance.png" width="420" alt="Energy and water"><br><sub>Energy and water performance</sub></td>
<td><img src="docs/screenshots/owner-carbon.png" width="420" alt="Carbon"><br><sub>Carbon and emission-factor governance</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/owner-climate.png" width="420" alt="Climate"><br><sub>Climate hazards and risk</sub></td>
<td><img src="docs/screenshots/owner-evidence-checks.png" width="420" alt="Evidence checks"><br><sub>Evidence checks</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/owner-net-zero-materials.png" width="420" alt="Net zero"><br><sub>Net-zero and materials</sub></td>
<td><img src="docs/screenshots/admin-admin.png" width="420" alt="Admin"><br><sub>Administration</sub></td>
</tr>
</table>

All 29 screens: [`docs/screenshots/index.html`](docs/screenshots/index.html).

## 🚀 Quick start

```bash
sh scripts/run_local.sh      # venv + SQLite + admin@platform, then open http://127.0.0.1:8000/ui
python -m pytest -q          # run the tests
```

## 🧪 Verified so far

Last full runs (commit `cfacf11`): **131 passed on PostgreSQL with row-level security, 129 passed (+2 skipped) on SQLite**, CI green. Newer work (climate connector, risk matrix, migrations 0044-0045) has targeted tests; see `docs/EXECUTION_LOG.md` for the latest full-suite numbers.

## 📂 Documentation

`docs/PRD.md` requirements · `docs/BUILD_PLAN.md` tracker · `docs/IMPLEMENTATION_STATUS.md` · `docs/REMAINING_GAPS.md` · `docs/EXECUTION_LOG.md` · `docs/FRAMEWORK_VALIDATION_REPORT.md` · `docs/GIS_DATA_SOURCES.md` · `docs/PRODUCTION_READINESS.md` · `docs/DEPLOY.md`

---

## 🛠️ Technical reference
```bash
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload   # UI at /ui, API docs at /docs
```
First call `POST /bootstrap` to create `admin@platform`; sample framework: `data/sample_framework.json` (invented, not real rating content).

## PostgreSQL
```bash
export DATABASE_URL=postgresql://user:pass@host:5432/gb
alembic upgrade head
uvicorn app.main:app
```
Run the tests against PostgreSQL (the database is wiped!): `TEST_DATABASE_URL=postgresql://user@host/testdb pytest`. The database must use UTF8 encoding.
New schema changes need an Alembic revision: `alembic revision --autogenerate -m "describe change"`.

## Row-level security (PostgreSQL)
Tenant isolation is enforced by the database as well as the app (migration `0007`). Each request sets `app.role`, `app.org_id`, `app.uid`
for its transaction; policies then limit what any query can see or change, even if application code forgets a filter.
- The app **must not** connect as a superuser or a `BYPASSRLS` role (they skip all policies). Run `scripts/db_roles.sql` once as an admin to create the plain `gb_app` role.
- Run migrations as the owner: `MIGRATION_DATABASE_URL=postgresql://owner@host/gb alembic upgrade head`; run the app with `DATABASE_URL=postgresql://gb_app@host/gb`.
- Tests under the restricted role: `TEST_DATABASE_URL=<owner url> TEST_APP_DATABASE_URL=<gb_app url> pytest` (wipes the database).
- SQLite (dev) has no RLS; the app-layer checks still apply there.

## Run it on your own computer
`sh scripts/run_local.sh` creates a virtual environment, installs the requirements, starts the app with a throwaway SQLite database (`local.db`) and creates `admin@platform` / `Local-admin-pass-1`. Open http://127.0.0.1:8000/ui. Run the tests with `python -m pytest -q`. For production see `docs/DEPLOY.md`.

## Authentication settings
`APP_SECRET` (required in production), `MFA_ENC_KEY` (Fernet key for TOTP secrets, optional), `REQUIRE_MFA_ROLES` (comma list, e.g. `admin,assessor`),
`TOKEN_TTL_SECONDS` (3600), `SESSION_MAX_SECONDS` (43200), `LOGIN_MAX_FAILURES` (5), `LOGIN_LOCK_MINUTES` (15), `RATE_LIMIT_PER_MIN` (0 = off, per process),
`MIN_PASSWORD_LENGTH` (10, applied on password change and reset), `TRUST_PROXY=1` behind a reverse proxy.

## E-mail and scheduler settings
- E-mail is off until configured. SMTP: `SMTP_HOST`, `SMTP_PORT` (587; 465 uses implicit TLS), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS=0` to disable STARTTLS. `MAIL_BACKEND=memory` keeps messages in memory (tests). `PUBLIC_BASE_URL` (e.g. `https://app.example.com`) is used in links.
- Every in-app notification is also queued as an e-mail (unless the user switched e-mail off or muted that kind in the Security tab). Delivery retries with back-off (2, 4, 8, 16 minutes) and gives up after 5 tries; admins see and retry failures under Admin, or `GET /admin/outbox`, `POST /admin/outbox/run`, `POST /admin/outbox/{id}/retry`, `POST /admin/email-test`.
- Invite and reset: `POST /users/{id}/invite` (admin; the link is returned instead when no mail is set up), `POST /invite/accept`, `POST /password/forgot`, `POST /password/reset`. Links are single use, hashed in the database, valid 72 h (invite) / 1 h (reset); a reset ends all sessions.
- Scheduler: set `SCHEDULER=1` on the process(es) that should run background jobs (outbox every minute, alerts every 15 min, reminders / SLA / cleanup daily, monthly reports every 6 h, idempotent). Job state lives in the database with a lease, so several workers can run it and each due job runs once. Inspect or force jobs with `GET /admin/scheduler` and `POST /admin/scheduler/run`. Alternatively leave it off and call the `/admin/run-*` endpoints from an external cron.

## Single sign-on

Admin tab → *Single sign-on*: add an OpenID Connect provider (issuer URL, client id/secret, allowed e-mail domains). Register `PUBLIC_BASE_URL/sso/callback` as the redirect URI with the provider. Existing accounts are matched by provider subject, then by verified e-mail; accounts can be created automatically (non-privileged roles only). Admin/assessor/reviewer/authority accounts must opt in via `allow_privileged`. Local two-factor still applies unless the provider is marked `trust_idp_mfa`.

## Data export, retention and erasure

- Admin tab → *Data retention and export*: download an organisation's data (ZIP; the organisation's owner can also call `GET /orgs/{id}/export`), set how long read notifications, resolved alerts and raw meter/sensor samples are kept (all off until enabled; a preview shows what would go), place legal holds that stop purging and erasure for an organisation.
- Every signed-in person can download their own data (Security tab, `GET /me/export`).
- `POST /users/{id}/anonymise` (admin, `confirm: true`) removes a person's identity but keeps the records they took part in. The audit log is append-only and keeps the old address.
- `EXPORT_MAX_FILE_BYTES` caps the files included in an export (default 200 MB).
