# GreenBuild

A portal for green building certification: applications, evidence, assessment, certificates and the building's measured performance afterwards.

**Status: a release candidate for evaluation. It is not production-ready and not an official certification system.** The IGBC, GRIHA, ECBC and LEED frameworks are platform-supported definitions with no agreement with the publishers, and their requirement wording is not reproduced. The optional AI assistant never awards points or issues certificates. See the [implementation status](docs/IMPLEMENTATION_STATUS.md) for what was checked and what was not.

![Owner dashboard](docs/screenshots/owner-dashboard.png)

*The owner's dashboard: buildings, active certificates, applications in progress and unread notifications; where each application is; what needs attention; and, for each building, what is recorded for site, climate risk, energy, water and carbon, with the next step. Missing values are shown as missing.*

## How it works

1. An owner registers a building and can check which frameworks look realistic.
2. They apply to a framework, claim credits and upload evidence. The platform points out obvious document problems.
3. An assessor decides each credit, giving a reason to reject or award less; a technical reviewer can check the work; an authority approves. Points are decided by people.
4. A certificate with a QR code is issued, and anyone can verify it.
5. Afterwards the building's energy, water, waste and carbon can be tracked, with climate risk screening and adaptation actions.

## Features

- **Certification:** draft to certificate with clarification threads, optional technical review, appeals, separation of duties, public verification, optional PDF digital signature and recertification.
- **Evidence:** hashed and versioned files, malware scanning (built-in checks plus optional ClamAV), local or S3 storage, consistency checks and text extraction with credit suggestions that a person accepts or rejects. No OCR.
- **Energy and water:** meters, bills, tariffs, BMS/IoT ingestion, baselines, performance figures (not weather-normalised) and night-flow leak screening (indicative).
- **Carbon and materials:** operational carbon uses only approved, in-date, scope-matched emission factors; embodied carbon also accepts typed factors, flagged as unverified. No factor values are shipped. Material and EPD catalogue, waste register, net-zero evaluation and whole-life view.
- **Climate and site:** indicators with sources, uploaded hazard layers (a hazard without data reads *no data*, never low risk), a 4x4 risk matrix, site boundaries as typed corner points, a building passport PDF. Open-Meteo, NASA POWER and ISRO/NRSC Bhuvan connections are off by default; the first two have not been verified against the live services, and Bhuvan approval and terms of use are pending.
- **Around it:** portfolio and peer benchmarking, construction and inspections, comfort surveys, a tenant page, a schematic live view, green-finance readiness, a marketplace directory, fees and invoices (no payment gateway).

The full list, with limits, is in [feature coverage](docs/FEATURE_COVERAGE.md).

## Screens

Real screenshots of the portal with seeded demo data. Buildings and names are fictional, many pages are sparse because the demo holds little data, and some images predate recent interface changes. The Connected building page has no screenshot.

### Sign in and certification

#### Sign in
![Sign in](docs/screenshots/new_login.png)

Email and password; accounts with two-factor authentication then enter a six-digit code. In production it is required by default for administrators, authorities and assessors (`REQUIRE_MFA_ROLES`). Single sign-on and password reset are linked from here.

#### Workflow
![Certification workflow](docs/screenshots/owner-workflow.png)

One column per stage, from waiting for an assessor to ready for approval. Each card shows whom it waits on and when it is due.

#### Certificates
![Certificates](docs/screenshots/owner-certificates.png)

Issued certificates with PDF download, public verification page, QR link and history, plus a box that checks an uploaded certificate PDF's signature and current status. Recertification opens 180 days before expiry, and only the authority can suspend, reinstate or revoke (the image predates this and shows every button).

#### Evidence checks
![Evidence checks](docs/screenshots/owner-evidence-checks.png)

Choose an application and run the checks. The results are advice only; scanned files cannot be compared because there is no OCR.

#### Feasibility
![Feasibility](docs/screenshots/owner-feasibility.png)

Indicative only, never a rating. Enter category, area, floors and the share of points you expect to earn to see which frameworks and levels look realistic.

#### Notifications
![Notifications](docs/screenshots/owner-notifications.png)

Workflow and alert messages. The demo account has none.

### Building performance

#### Portfolio
![Portfolio](docs/screenshots/owner-portfolio.png)

Totals for the organisation (buildings, area, certificates, energy use intensity, open observations, expired evidence), breakdowns by stage, rating and status, expiring certificates, and PDF and Excel reports.

#### Map
![Map](docs/screenshots/owner-map.png)

The organisation's buildings as markers coloured by certification status. Selecting one shows its details; below, a site boundary can be entered.

#### Meters
![Meters](docs/screenshots/owner-meters.png)

Each meter with its unit, number of readings and latest date. Readings are added by hand or pasted as CSV. The monthly chart shows how complete the data is.

#### Live twin
![Live twin](docs/screenshots/owner-live-twin.png)

A schematic view of floors, sensors and open alerts, not a 3D or BIM model. The demo building has no live data and the page says so.

#### Water and waste
![Water and waste](docs/screenshots/owner-water-waste.png)

Supply against use by month, fresh-water intensity and reuse. With only three months of demo data, the page warns that annual figures are scaled estimates.

#### Energy and water performance
![Energy and water performance](docs/screenshots/owner-energy-water-performance.png)

Energy use intensity, renewable share, base load, water intensity and unaccounted water. Anything that cannot be calculated reads *not available*. Baselines are set at the bottom.

#### Air and comfort
![Air and comfort](docs/screenshots/owner-air-comfort.png)

Indoor sensors (temperature, humidity, CO2, PM2.5 and others) and the limits their readings are judged against; limits can be changed per building.

#### Net zero and materials
![Net zero and materials](docs/screenshots/owner-net-zero-materials.png)

Energy, water, waste and operational carbon are judged separately; here the result is *Incomplete* because carbon data is missing. Materials show embodied carbon and warn when there is no verified EPD.

#### Carbon
![Carbon](docs/screenshots/owner-carbon.png)

Operational and embodied calculators over the emission-factor registry. The only demo factor is a *legacy* one, unusable until an administrator approves it with its source.

#### Climate
![Climate](docs/screenshots/owner-climate.png)

The building's hazard profile. Each hazard reads *requires assessment* until an indicator is recorded. Hazard screening, the risk matrix and adaptation actions are further down.

### Tools

#### Calculators
![Calculators](docs/screenshots/owner-calculators.png)

Calculators used when preparing credits, such as energy use intensity and energy savings against a baseline. Each result records whether it is a design estimate or measured.

#### Construction
![Construction](docs/screenshots/owner-construction.png)

Progress, milestones, inspection schedule and a stage checklist. The demo has no milestones, so progress reads 0%.

#### Improve
![Improve](docs/screenshots/owner-improve.png)

Credits that could still add points, with an effort rating; comparison with similar buildings (needs five or more); catalogue measures; and a forecast that needs 12 months of readings.

#### Inspections
![Inspections](docs/screenshots/owner-inspections.png)

Record a site inspection with a checklist or notes, a photo and GPS location, and follow up non-conformances.

### Account and directory

#### Green finance
![Green finance](docs/screenshots/owner-green-finance.png)

A readiness check against lender criteria entered by an administrator; none are set up in the demo. A lender always makes its own decision.

#### Marketplace
![Marketplace](docs/screenshots/owner-marketplace.png)

A directory of consultants, products and services listed by organisations on the platform. Listings are not vetted; the demo has none.

#### Organisation
![Organisation](docs/screenshots/owner-organisation.png)

The organisation's registration profile. It lists missing fields and stays *unverified* until complete and verified.

#### Security
![Security](docs/screenshots/owner-security.png)

Two-factor authentication, password change, active sessions, e-mail preferences and a download of your own data.

### Administrator

#### Admin
![Admin](docs/screenshots/admin-admin.png)

Fee schedules and invoices, notification e-mail templates and role profiles that restrict what a role may do.

#### Climate
![Administrator climate page](docs/screenshots/admin-climate.png)

The same hazard profile as the owner's. The administrator-only hazard layer panel (upload, approve, retire) is further down the page.

#### Net zero and materials
![Administrator net zero page](docs/screenshots/admin-net-zero-materials.png)

The same evaluation as the owner's, opened by an administrator.

#### Organisation
![Administrator organisation page](docs/screenshots/admin-organisation.png)

The profile of the platform's own organisation, unverified until filled in.

#### Security
![Administrator security page](docs/screenshots/admin-security.png)

The administrator's own security settings.

## Frameworks

52 definitions in `data/frameworks/`:

| Family | Definitions | Validated | Under validation | Imported only |
|---|---|---|---|---|
| IGBC | 42 | 9 | 31 | 2 |
| LEED v4.1 BD+C | 8 | 1 (New Construction) | 7 | 0 |
| GRIHA v2019 | 1 | 0 | 1 | 0 |
| ECBC 2017 | 1 | 0 | 1 | 0 |

*Validated* means the structure was checked (credit names, points, mandatory flags, thresholds), not the requirement wording. Only validated versions accept new certification applications. IGBC coverage is partial: 24 of the 32 ratings named on its website are loaded ([IGBC coverage](docs/IGBC_COVERAGE.md)). Sources and open questions are in the [source register](docs/FRAMEWORK_SOURCE_REGISTER.md) and [validation report](docs/FRAMEWORK_VALIDATION_REPORT.md).

![Frameworks by family and status](docs/charts/frameworks_by_status.svg)

![Credit entries per family](docs/charts/credits_by_family.svg)

## Checks

![Test and code counts](docs/charts/quality_tiles.svg)

| Check | Result |
|---|---|
| Tests on PostgreSQL with row-level security | 234 passed (25 December 2026, commit `9cd21c3`) |
| Tests on SQLite | 187 passed, 2 skipped (25 December 2026) |
| CI | **Failing** at the dependency audit (`pillow`, CVE-2026-137940); the PostgreSQL and Docker jobs pass (run 80) |
| Browser tests | 7 Playwright scripts, run by hand; last run 14 December 2026 |
| Security | First internal pass only; no external penetration test |

## Architecture

```text
Browser (vanilla JS, app/ui.html + app/static/)
        |  HTTPS / JSON
FastAPI (app/main.py): role checks, audit log
        |
Domain modules: scoring, performance, carbon, materials, waste, climate, signing, scanning
        |
SQLAlchemy 2 -> PostgreSQL (row-level security) or SQLite (development)
Alembic migrations; local or S3 file storage; SMTP; background scheduler
```

Roles: owner, consultant, contractor, facility_manager and investor (applicant side); assessor, reviewer and authority (certifier side); regulator and admin.

## Run it

```bash
sh scripts/run_local.sh    # virtualenv, SQLite (local.db), administrator admin@platform / Local-admin-pass-1
```

Open http://127.0.0.1:8000/ui. The API reference is at `/docs` (switched off in production). Shared web hosting cannot run the app; use a VPS with Docker ([deployment](docs/DEPLOY.md)).

**Demo data** needs a new, not yet set up database (it uses the invented sample framework, not real rating content):

```bash
pip install -r requirements.txt
DATABASE_URL=sqlite:///./demo.db uvicorn app.main:app    # terminal 1
python scripts/seed_demo.py                              # terminal 2
```

Sign in as `owner@demo` / `Demo-pass-1234` (administrator `admin@platform` / `Admin-demo-pass-1`).

**Without the script:** run `uvicorn app.main:app`, then `POST /bootstrap` with a name and `admin_password` to create `admin@platform`. In production this needs `BOOTSTRAP_TOKEN`, sent in the `X-Bootstrap-Token` header.

**Tests:** `pip install -r requirements-dev.txt`, then `pytest -q`.

## PostgreSQL and row-level security

```bash
export DATABASE_URL=postgresql://user:pass@host:5432/gb
alembic upgrade head
uvicorn app.main:app
```

The database must use UTF8. Tenant isolation is enforced by the database as well as the app; SQLite has app checks only.
- The app must not connect as a superuser or a `BYPASSRLS` role. Run `scripts/db_roles.sql` once as an administrator to create the `gb_app` role.
- Run migrations as the owner (`MIGRATION_DATABASE_URL`) and the app as `gb_app` (`DATABASE_URL`).
- Tests (they wipe the database): `TEST_DATABASE_URL=<owner url> TEST_APP_DATABASE_URL=<gb_app url> pytest`.
- Schema changes need an Alembic revision: `alembic revision --autogenerate -m "describe change"`.

## Configuration

**Sign-in.** `APP_SECRET` (required in production, at least 32 characters), `MFA_ENC_KEY` (optional Fernet key), `REQUIRE_MFA_ROLES`, `TOKEN_TTL_SECONDS` (3600), `SESSION_MAX_SECONDS` (43200), `LOGIN_MAX_FAILURES` (5), `LOGIN_LOCK_MINUTES` (15), `RATE_LIMIT_PER_MIN` (per process; 600 in production, otherwise off), `MIN_PASSWORD_LENGTH` (10; applied to password changes and resets), `TRUST_PROXY=1` behind a reverse proxy.

**E-mail** is off until configured: `SMTP_HOST`, `SMTP_PORT` (587; 465 is implicit TLS), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS=0`; `MAIL_BACKEND=memory` for tests; `PUBLIC_BASE_URL` for links. Failed messages are retried after 2, 4, 8 and 16 minutes, then left for an administrator to retry (`/admin/outbox`). Invite links last 72 hours, reset links 1 hour; both are single use.

**Scheduler.** `SCHEDULER=1` runs background jobs (mail, alerts, reminders, SLA, cleanup, monthly reports); a database lease stops duplicate runs. Otherwise call the `/admin/run-*` endpoints from cron.

**Single sign-on.** Add an OpenID Connect provider on the Admin page and register `PUBLIC_BASE_URL/sso/callback` with it. Accounts can be created automatically for non-privileged roles only; administrator, assessor, reviewer and authority accounts need `allow_privileged`. Local two-factor still applies unless the provider is marked `trust_idp_mfa`.

**Data export, retention and erasure.** An administrator or an organisation's owner can export its data (`GET /orgs/{id}/export`; included files are capped by `EXPORT_MAX_FILE_BYTES`, 200 MB). Retention periods are off until set, and legal holds stop purging and erasure. Users can download their own data (`GET /me/export`). `POST /users/{id}/anonymise` removes a person's identity; the append-only audit log keeps the old address.

## Documentation

| Topic | Files |
|---|---|
| Requirements and progress | [PRD](docs/PRD.md), [build plan](docs/BUILD_PLAN.md), [execution log](docs/EXECUTION_LOG.md) |
| Status | [implementation status](docs/IMPLEMENTATION_STATUS.md), [feature coverage](docs/FEATURE_COVERAGE.md) |
| Frameworks | [source register](docs/FRAMEWORK_SOURCE_REGISTER.md), [validation report](docs/FRAMEWORK_VALIDATION_REPORT.md), [IGBC coverage](docs/IGBC_COVERAGE.md) |
| Data and AI | [GIS and data sources](docs/GIS_DATA_SOURCES.md), [AI integration](docs/AI_INTEGRATION.md) |
| Operations | [deployment](docs/DEPLOY.md), [runbook](docs/DEPLOYMENT_RUNBOOK.md), [backup and restore](docs/BACKUP_AND_RESTORE.md), [production readiness](docs/PRODUCTION_READINESS.md), [security review](docs/SECURITY_REVIEW.md) |
