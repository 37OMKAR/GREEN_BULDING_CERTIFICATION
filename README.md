<div align="center">

<img src="docs/screenshots/new_login.png" alt="GreenBuild" width="860">

# 🌿 GreenBuild
### The green building certification platform

*Applications · Evidence · Assessment · Signed certificates · Real building performance*

![Python](https://img.shields.io/badge/Python-3.13-0f9d74?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-0b7f8f?logo=fastapi&logoColor=white) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20RLS-2563eb?logo=postgresql&logoColor=white) ![SQLite](https://img.shields.io/badge/SQLite-dev-475569?logo=sqlite&logoColor=white) ![Docker](https://img.shields.io/badge/Docker-ready-0ea5e9?logo=docker&logoColor=white)
![Frameworks](https://img.shields.io/badge/frameworks-37-e08e0b) ![Validated](https://img.shields.io/badge/validated-10-0f9d74) ![Under validation](https://img.shields.io/badge/under%20validation-27-f59e0b) ![Migrations](https://img.shields.io/badge/migrations-45-7c3aed) ![Status](https://img.shields.io/badge/status-in%20development-ef4444)

[Quick start](#-quick-start) · [Features](#-features) · [Screens](#%EF%B8%8F-screens) · [Frameworks](#-frameworks) · [Architecture](#%EF%B8%8F-architecture) · [Security](#-security) · [Docs](#-documentation) · [Roadmap](#%EF%B8%8F-roadmap)

<img src="docs/screenshots/new_dashboard.png" alt="Dashboard" width="900">

</div>

> **⚠️ Honest status.** An actively developed platform, **not** production-validated. Frameworks are *platform-supported*: it holds **no official certification rights**. The AI assistant **never awards points or issues certificates**, and publisher text is not reproduced (names, points, flags and thresholds only). See [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) and [`docs/REMAINING_GAPS.md`](docs/REMAINING_GAPS.md).

## 📊 At a glance

| 37 | 25 | ~350 | 45 | 6 | 29 |
|:--:|:--:|:--:|:--:|:--:|:--:|
| framework definitions | UI modules | API routes | DB migrations | user roles | screens captured |

## 📈 The numbers

<p align="center"><img src="docs/charts/quality_tiles.svg" alt="Quality tiles" width="740"></p>
<p align="center"><img src="docs/charts/frameworks_by_status.svg" alt="Frameworks by family and status" width="740"></p>
<p align="center"><img src="docs/charts/credits_by_family.svg" alt="Credit entries per family" width="740"></p>

<sub>Framework and credit figures are counted from `data/frameworks/*.json`; test figures are from the last full runs (commit `cfacf11`).</sub>

## ✨ Features

### 🏢 Certification workflow
- Register buildings and organisations (with verification), run a **feasibility check** before applying
- Applications move through **Draft → Submitted → Under review → Technical review → Ready for approval → Certificate issued**
- Credit scoring from claimed points; the **authority's awarded points** decide the final rating
- Reviewer decisions (accept / reduce / reject) with a **required reason**; the approver must differ from applicant, assessor and reviewer
- **Certificates** with QR code, public verification page and PKI digital signature; recertification tracking

### 📑 Evidence intelligence
- Upload evidence with **virus-scan hook** and object storage
- **Consistency checks:** expired documents, another building's code in the text, files not mapped to a matching credit
- **Document reader** (text layer): proposes credits; a person must accept or reject. Scanned files are recorded as `needs_ocr` (no OCR engine yet)

### ⚡ Energy, water and carbon
- Meters, readings, BMS/IoT ingestion, tariffs and utility bills
- **Baselines** and performance against baseline; **night-flow leak screening** (indicative)
- **Carbon:** operational and embodied, using only **approved, in-validity, scope-matched emission factors** with provenance (citation, https source, dates) and a full history. Legacy factors stay visible but unusable
- No emission-factor values are shipped: the registry starts empty on purpose

### 🧱 Materials, waste and net-zero
- EPD coverage of material mass, strict waste diversion from weighed tickets, net-zero readiness with per-dimension data-quality notes

### 🌦️ Climate and site
- **Hazard layers** (GeoJSON) with provenance, licence and an approve / retire lifecycle; site screening that reports *no data* instead of *low risk*
- **Climate data connectors** (Open-Meteo, NASA POWER), off by default, storing what was sent and a response hash. Parsers are **not yet verified against the live services**
- **Climate risk matrix (4×4):** likelihood from recorded indicators × human-entered consequence (with rationale); only *done* actions with a declared reduction lower likelihood; overall band = worst hazard, never an average

### 🏦 Ecosystem
- Portfolio and peer benchmarking, green-finance eligibility screen, marketplace, calculators, construction and inspection tools, map and live twin

## 🖼️ Screens
<table>
<tr><td align="center"><img src="docs/screenshots/owner-dashboard.png" width="300" alt="Dashboard"><br><sub><b>Dashboard</b></sub></td><td align="center"><img src="docs/screenshots/owner-workflow.png" width="300" alt="Certification workflow"><br><sub><b>Certification workflow</b></sub></td><td align="center"><img src="docs/screenshots/owner-certificates.png" width="300" alt="Certificates"><br><sub><b>Certificates</b></sub></td></tr>
<tr><td align="center"><img src="docs/screenshots/owner-evidence-checks.png" width="300" alt="Evidence checks"><br><sub><b>Evidence checks</b></sub></td><td align="center"><img src="docs/screenshots/owner-feasibility.png" width="300" alt="Feasibility"><br><sub><b>Feasibility</b></sub></td><td align="center"><img src="docs/screenshots/owner-portfolio.png" width="300" alt="Portfolio"><br><sub><b>Portfolio</b></sub></td></tr>
<tr><td align="center"><img src="docs/screenshots/owner-energy-water-performance.png" width="300" alt="Energy and water"><br><sub><b>Energy and water</b></sub></td><td align="center"><img src="docs/screenshots/owner-meters.png" width="300" alt="Meters"><br><sub><b>Meters</b></sub></td><td align="center"><img src="docs/screenshots/owner-carbon.png" width="300" alt="Carbon"><br><sub><b>Carbon</b></sub></td></tr>
<tr><td align="center"><img src="docs/screenshots/owner-net-zero-materials.png" width="300" alt="Net-zero and materials"><br><sub><b>Net-zero and materials</b></sub></td><td align="center"><img src="docs/screenshots/owner-water-waste.png" width="300" alt="Water and waste"><br><sub><b>Water and waste</b></sub></td><td align="center"><img src="docs/screenshots/owner-air-comfort.png" width="300" alt="Air and comfort"><br><sub><b>Air and comfort</b></sub></td></tr>
<tr><td align="center"><img src="docs/screenshots/owner-climate.png" width="300" alt="Climate"><br><sub><b>Climate</b></sub></td><td align="center"><img src="docs/screenshots/owner-map.png" width="300" alt="Map"><br><sub><b>Map</b></sub></td><td align="center"><img src="docs/screenshots/owner-live-twin.png" width="300" alt="Live twin"><br><sub><b>Live twin</b></sub></td></tr>
<tr><td align="center"><img src="docs/screenshots/owner-calculators.png" width="300" alt="Calculators"><br><sub><b>Calculators</b></sub></td><td align="center"><img src="docs/screenshots/owner-construction.png" width="300" alt="Construction"><br><sub><b>Construction</b></sub></td><td align="center"><img src="docs/screenshots/owner-inspections.png" width="300" alt="Inspections"><br><sub><b>Inspections</b></sub></td></tr>
<tr><td align="center"><img src="docs/screenshots/owner-green-finance.png" width="300" alt="Green finance"><br><sub><b>Green finance</b></sub></td><td align="center"><img src="docs/screenshots/owner-marketplace.png" width="300" alt="Marketplace"><br><sub><b>Marketplace</b></sub></td><td align="center"><img src="docs/screenshots/owner-organisation.png" width="300" alt="Organisation"><br><sub><b>Organisation</b></sub></td></tr>
<tr><td align="center"><img src="docs/screenshots/admin-admin.png" width="300" alt="Admin: frameworks"><br><sub><b>Admin: frameworks</b></sub></td><td align="center"><img src="docs/screenshots/admin-security.png" width="300" alt="Security"><br><sub><b>Security</b></sub></td><td align="center"><img src="docs/screenshots/admin-net-zero-materials.png" width="300" alt="Admin: net-zero"><br><sub><b>Admin: net-zero</b></sub></td></tr>
</table>

Everything in one place: [`docs/screenshots/index.html`](docs/screenshots/index.html) (29 screens captured from the running app with seeded demo data).

## 📚 Frameworks

Loaded as 37 JSON definitions in `data/frameworks/`:

| Family | Included |
|---|---|
| **GRIHA** | v2019 incl. mandatory appraisals |
| **IGBC** | New Building v4 (owner and tenant), Homes, Existing Buildings, Interiors, Data Centres, Logistics, Landscape, Townships, Villages, Resorts, Factory, Net Zero (Energy, Water, Waste) and more |
| **LEED v4.1 BD+C** | New Construction, Core and Shell, Schools, Retail, Hospitality, Data Centers, Warehouses, Healthcare |
| **ECBC** | 2017 |

Lifecycle: `imported → under_validation → validated → suspended → superseded`. Today **10 are validated and 27 are under validation**; the counts are asserted against the data by a test.

## 🏗️ Architecture

```text
Browser (vanilla JS, app/ui.html)
        │  HTTPS / JSON
FastAPI app (app/main.py)  ── role checks ── audit log
        │
 domain modules: scoring · extract · performance · carbonplan · materials · waste
                 netzero · geo · climatedata · riskmodel · resilience · pki · scan
        │
SQLAlchemy 2  ──►  PostgreSQL 16 (row-level security, restricted role)  /  SQLite (dev)
        │
Alembic (45 migrations)         Object storage · SMTP · scheduler
```

**Roles:** owner, consultant, assessor, reviewer, authority, admin.

## 🔒 Security
- **Row-level security** in PostgreSQL, enforced for a non-superuser `gb_app` role, on top of app-level checks
- MFA (TOTP) for staff roles, SSO, password hashing, audit log of state changes
- Digitally signed certificates; signing keys are git-ignored (`./secrets/`), never committed
- Data retention, export and erase requests
- Details: [`docs/SECURITY_REVIEW.md`](docs/SECURITY_REVIEW.md)

## 🚀 Quick start

```bash
sh scripts/run_local.sh      # venv + SQLite + admin@platform, then open http://127.0.0.1:8000/ui
python -m pytest -q          # run the tests
python scripts/seed_demo.py  # optional demo data
```

Open `/ui` for the portal and `/docs` for the interactive API reference. Hosting note: shared hosting cannot run this app; it needs a VPS or Docker ([`docs/DEPLOY.md`](docs/DEPLOY.md)).

## 🧪 Quality

| Check | Result |
|---|---|
| Full suite, PostgreSQL + RLS (commit `cfacf11`) | **131 passed** |
| Full suite, SQLite (commit `cfacf11`) | **129 passed**, 2 skipped |
| CI (3 jobs: sqlite, postgres, docker) | green on `cfacf11` |
| Browser tests (Playwright) | carbon factors, performance page, hazard layers |
| Migrations | upgrade / downgrade / upgrade and `alembic check` clean through 0045 |

Work after `cfacf11` (climate connector, risk matrix) has targeted tests; the latest full-suite numbers are in [`docs/EXECUTION_LOG.md`](docs/EXECUTION_LOG.md).

## 📂 Documentation

| Topic | File |
|---|---|
| Requirements | [`docs/PRD.md`](docs/PRD.md) |
| Progress tracker | [`docs/BUILD_PLAN.md`](docs/BUILD_PLAN.md), [`docs/EXECUTION_LOG.md`](docs/EXECUTION_LOG.md) |
| Status and gaps | [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md), [`docs/REMAINING_GAPS.md`](docs/REMAINING_GAPS.md), [`docs/FEATURE_COVERAGE.md`](docs/FEATURE_COVERAGE.md) |
| Frameworks | [`docs/FRAMEWORK_SOURCE_REGISTER.md`](docs/FRAMEWORK_SOURCE_REGISTER.md), [`docs/FRAMEWORK_VALIDATION_REPORT.md`](docs/FRAMEWORK_VALIDATION_REPORT.md) |
| Data | [`docs/GIS_DATA_SOURCES.md`](docs/GIS_DATA_SOURCES.md) |
| Operations | [`docs/DEPLOY.md`](docs/DEPLOY.md), [`docs/DEPLOYMENT_RUNBOOK.md`](docs/DEPLOYMENT_RUNBOOK.md), [`docs/BACKUP_AND_RESTORE.md`](docs/BACKUP_AND_RESTORE.md), [`docs/PRODUCTION_READINESS.md`](docs/PRODUCTION_READINESS.md) |
| Security and tests | [`docs/SECURITY_REVIEW.md`](docs/SECURITY_REVIEW.md), [`docs/TEST_REPORT.md`](docs/TEST_REPORT.md) |
| AI | [`docs/AI_INTEGRATION.md`](docs/AI_INTEGRATION.md) |

## 🗺️ Roadmap

- [x] Phases 1-4: certification core, evidence intelligence, energy, water, carbon, materials, waste, net-zero
- [x] Phase 5 (in progress): hazard layers, climate connectors, risk matrix
- [ ] Phase 6: connected buildings (BACnet gateway, twin / IFC)
- [ ] Phase 7: AI provider integration, finance, marketplace, billing
- [ ] Phase 8: security hardening, production release
- [ ] OCR, weather-normalised energy performance, second-person approval for emission factors

Known limits are listed honestly in [`docs/REMAINING_GAPS.md`](docs/REMAINING_GAPS.md).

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
