<div align="center">

<img src="docs/screenshots/new_login.png" alt="GreenBuild" width="860">

# 🌿 GreenBuild
### The green building certification platform

*Applications · Evidence · Assessment · Signed certificates · Real building performance*

![Python](https://img.shields.io/badge/Python-3.13-0f9d74?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-0b7f8f?logo=fastapi&logoColor=white) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20RLS-2563eb?logo=postgresql&logoColor=white) ![SQLite](https://img.shields.io/badge/SQLite-dev-475569?logo=sqlite&logoColor=white) ![Docker](https://img.shields.io/badge/Docker-ready-0ea5e9?logo=docker&logoColor=white)
![Frameworks](https://img.shields.io/badge/frameworks-52-e08e0b) ![Validated](https://img.shields.io/badge/validated-10-0f9d74) ![Under validation](https://img.shields.io/badge/under%20validation-40-f59e0b) ![Migrations](https://img.shields.io/badge/migrations-48-7c3aed) ![Status](https://img.shields.io/badge/status-release%20candidate-0b7f8f)

[Quick start](#-quick-start) · [Features](#-features) · [Screens](#%EF%B8%8F-screens-one-by-one) · [Frameworks](#-frameworks) · [Architecture](#%EF%B8%8F-architecture) · [Security](#-security) · [Docs](#-documentation) · [Roadmap](#%EF%B8%8F-roadmap)

<img src="docs/screenshots/new_dashboard.png" alt="Dashboard" width="900">

</div>

> **⚠️ Honest status.** An actively developed platform, **not** production-validated. Frameworks are *platform-supported*: it holds **no official certification rights**. The AI assistant **never awards points or issues certificates**, and publisher text is not reproduced (names, points, flags and thresholds only). See [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) and [`docs/REMAINING_GAPS.md`](docs/REMAINING_GAPS.md).

## 🤔 What is this?

Green building certification (GRIHA, IGBC, LEED, ECBC) is slow and paper-heavy: an owner gathers hundreds of documents, an assessor checks them against a long list of credits, and the result is a certificate that is hard to verify and rarely compared with how the building actually performs afterwards.

**GreenBuild puts that whole journey in one portal:**

1. **An owner** registers a building and checks feasibility.
2. **They apply** to a framework, claim credits and upload evidence. The platform checks the documents for obvious problems.
3. **Assessors, reviewers and an authority** review each credit and record decisions with reasons. Final points are theirs, never the software's.
4. **A signed certificate** with a QR code is issued and can be verified by anyone.
5. **After certification** the building's real energy, water, waste and carbon are tracked against a baseline, with climate risk screening and adaptation planning.

## 📊 At a glance

| 52 | 25 | ~350 | 48 | 10 | 29 |
|:--:|:--:|:--:|:--:|:--:|:--:|
| framework definitions | UI modules | API routes | DB migrations | user roles | screens captured |

## 📈 The numbers

<p align="center"><img src="docs/charts/quality_tiles.svg" alt="Quality tiles" width="740"></p>
<p align="center"><img src="docs/charts/frameworks_by_status.svg" alt="Frameworks by family and status" width="740"></p>
<p align="center"><img src="docs/charts/credits_by_family.svg" alt="Credit entries per family" width="740"></p>

<sub>Framework and credit figures are counted from `data/frameworks/*.json`; test figures are from the full runs on commit `84b98f1` (plus the framework and doc-count tests after the last data-only addition).</sub>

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

### 🛰️ Geospatial view and building passport
- **Environmental dashboard:** location, site area, climate, energy, water, carbon, certificate and next step for each building, with "not recorded" where there is nothing
- **Site boundary:** type the corner points or load a GeoJSON or KML polygon
- **Land cover from ISRO/NRSC Bhuvan:** around a building, inside its boundary, at its point or for its district. Off by default; needs your own Bhuvan token, which is not stored. Bhuvan approval and terms of use are still pending for this project
- **Digital Building Passport:** a printable PDF of what is recorded about a building
- **Whole-life carbon:** recorded material stages plus operation over a lifetime you choose; unrecorded stages are listed, not estimated

### 🏦 Ecosystem
- Portfolio and peer benchmarking, green-finance eligibility screen, marketplace, calculators, construction and inspection tools, map and live twin

## 🖼️ Screens, one by one

Every image below is a real screenshot of the running portal with seeded demo data (the buildings and names are fictional, and many pages are sparse because the demo has little data). Each screen is shown full width and explained under it.

### Getting in

#### Sign in

<p align="center"><img src="docs/screenshots/new_login.png" alt="Sign in" width="900"></p>

The entry point. Email and password; accounts with two-factor authentication (MFA) switched on then confirm a six-digit code. In production, administrators, authorities and assessors must switch it on by default (`REQUIRE_MFA_ROLES`); reviewers are not in the default list. SSO and password reset are linked from here.

#### Dashboard

<p align="center"><img src="docs/screenshots/owner-dashboard.png" alt="Dashboard" width="900"></p>

What an owner sees first: counts of buildings, active certificates, applications in progress and unread notifications, a six-stage pipeline showing where each application is, the list of buildings with their status and rating, and a **Needs your attention** list of actions that are due.

### Certification

#### Certification workflow

<p align="center"><img src="docs/screenshots/owner-workflow.png" alt="Certification workflow" width="900"></p>

A board with one column per stage: **Waiting for an assessor, Being assessed, Waiting for the applicant, Technical review, Ready for approval**. Each application is a card showing how long it has waited and when it is due; the demo has one card waiting on the authority, due 2026-12-16.

#### Certificates

<p align="center"><img src="docs/screenshots/owner-certificates.png" alt="Certificates" width="900"></p>

Issued certificates (CERT-2026-00001, Gold, Active, valid to 2029-12-13) with **Download PDF**, **Public verification** and a QR link, plus actions to start recertification, suspend, reinstate, revoke and view history. A box lets anyone upload a certificate PDF to check its digital signature and current status.

#### Evidence checks

<p align="center"><img src="docs/screenshots/owner-evidence-checks.png" alt="Evidence checks" width="900"></p>

Choose an application and press **Run checks**. The platform compares the uploaded documents for obvious problems and reports them as advice only. It states plainly that scanned files cannot be compared because there is no OCR engine yet.

#### Feasibility

<p align="center"><img src="docs/screenshots/owner-feasibility.png" alt="Feasibility" width="900"></p>

**Indicative only; never a rating or certificate.** Enter the category, built-up area, floors and the share of points you expect to earn, and press Screen to see which frameworks and levels are realistic before applying.

#### Notifications

<p align="center"><img src="docs/screenshots/owner-notifications.png" alt="Notifications" width="900"></p>

Messages from the workflow, such as decisions made and evidence requested.

### Building performance

#### Portfolio

<p align="center"><img src="docs/screenshots/owner-portfolio.png" alt="Portfolio" width="900"></p>

The organisation's summary: number of buildings, built-up area, active certificates, average EUI, open observations and non-conformances, expired evidence. It breaks buildings down by stage, rating and application status, lists **expiring certificates**, and offers **Download PDF** and **Download Excel** reports.

#### Map

<p align="center"><img src="docs/screenshots/owner-map.png" alt="Map" width="900"></p>

All of the organisation's buildings as markers on a site map, coloured by status: active certificate, lapsed or suspended, or not certified. Select one for its details; below the map, the building's site boundary can be drawn.

#### Meters

<p align="center"><img src="docs/screenshots/owner-meters.png" alt="Meters" width="900"></p>

Each meter (grid electricity, rooftop solar, mains water in the demo) with its unit, how many readings it has and the date of the latest. Readings can be pasted from a CSV, added by hand, or the meter retired. Below, a bar chart of monthly consumption with a **coverage** figure showing how complete the data is.

#### Live twin

<p align="center"><img src="docs/screenshots/owner-live-twin.png" alt="Live twin" width="900"></p>

A schematic live view built from the building's sensors, meters and records (it is not a 3D or BIM model). It lists floors, sensors and open alerts. The demo building has no live data yet, so it says so instead of showing invented values.

#### Water and waste

<p align="center"><img src="docs/screenshots/owner-water-waste.png" alt="Water and waste" width="900"></p>

The **water balance**: supply against use by month, fresh-water intensity, share from alternative sources and wastewater reuse. The demo has only three months of data, so the page warns that annual figures are scaled up and are estimates. Forms below record monthly sources (municipal, borehole, tanker, rainwater, recycled) and uses (flushing, cooling, landscape and so on).

#### Energy and water performance

<p align="center"><img src="docs/screenshots/owner-energy-water-performance.png" alt="Energy and water performance" width="900"></p>

Metered performance in plain numbers: energy use intensity (EUI), renewable share and base load for energy; fresh-water intensity and unaccounted water for water. Anything that cannot be calculated says **not available** (for example change vs baseline until a baseline is set). It states that results are not weather-normalised and are not a certification result. A form at the bottom sets baselines.

#### Air and comfort

<p align="center"><img src="docs/screenshots/owner-air-comfort.png" alt="Air and comfort" width="900"></p>

Indoor environment quality. Choose a time window, add sensors (temperature, humidity, CO₂, PM2.5 and so on) and see the limits each reading is judged against; limits can be changed where the standard requires a different value.

#### Net zero and materials

<p align="center"><img src="docs/screenshots/owner-net-zero-materials.png" alt="Net zero and materials" width="900"></p>

The **net-zero evaluation** judges four dimensions (energy, water, waste, operational carbon) and says honestly when it cannot conclude: here it reads *Incomplete* because carbon data is missing. The materials list shows embodied carbon per line and warns when a line has no third-party-verified environmental product declaration (EPD).

#### Carbon

<p align="center"><img src="docs/screenshots/owner-carbon.png" alt="Carbon" width="900"></p>

Operational and embodied carbon calculators on top of the **emission-factor registry**. The registry shows each factor with its scope, year and status; in the demo the only factor is a *legacy* one, labelled as never verified and unusable until an administrator approves it with full provenance. Only approved, in-date factors can be used in calculations.

#### Climate

<p align="center"><img src="docs/screenshots/owner-climate.png" alt="Climate" width="900"></p>

The hazard profile for the building: flood, heat, cyclone, coastal, landslide, water stress, air quality and biodiversity. Each reads **requires assessment** until an indicator is recorded, which is deliberate: missing data is never shown as low risk. Further down are the hazard screening panel (against approved map layers), the 4×4 risk matrix and adaptation actions.

### Tools and delivery

#### Calculators

<p align="center"><img src="docs/screenshots/owner-calculators.png" alt="Calculators" width="900"></p>

Engineering calculators used while preparing credits. Pick an indicator such as energy use intensity (EUI), enter annual kWh and floor area, choose whether the numbers are a design estimate or measured, and calculate. Below it, an **energy savings vs baseline** calculator compares a baseline year with a reporting year.

#### Construction

<p align="center"><img src="docs/screenshots/owner-construction.png" alt="Construction" width="900"></p>

Progress during the construction stage: overall percentage, milestones (done, delayed), an inspection schedule and a **design checklist** of required items such as the energy model, water balance, materials list and daylight review. The demo building has no milestones yet, so progress reads 0%.

#### Improve

<p align="center"><img src="docs/screenshots/owner-improve.png" alt="Improve" width="900"></p>

Tells the owner **which credits could still add points** (for example Waste management +4, Water efficiency +3, each with an effort rating), how the building compares with similar buildings (only once at least five comparable results exist), measures from an administrator-maintained catalogue, and a forecast that needs 12 months of readings.

#### Inspections

<p align="center"><img src="docs/screenshots/owner-inspections.png" alt="Inspections" width="900"></p>

Record a **site inspection**: choose a checklist or free-form notes, attach a photo, tag the location with GPS, and submit. Assessors can raise a **non-conformance** against a credit from the same screen.

### Ecosystem and account

#### Green finance

<p align="center"><img src="docs/screenshots/owner-green-finance.png" alt="Green finance" width="900"></p>

A **readiness check** against lenders' criteria entered by an administrator. In the demo no finance programmes are set up, so it says so; a lender always makes its own decision.

#### Marketplace

<p align="center"><img src="docs/screenshots/owner-marketplace.png" alt="Marketplace" width="900"></p>

A directory of consultants, products and services listed by organisations on the platform, with search and filters, and a form to add your own listing. Empty in the demo because nothing is listed.

#### Organisation

<p align="center"><img src="docs/screenshots/owner-organisation.png" alt="Organisation" width="900"></p>

The organisation's registration profile (legal name, registration number, address, contact and authorised admin e-mail). The page lists exactly which fields are still missing, and the status stays **unverified** until they are complete and verified.

#### Security

<p align="center"><img src="docs/screenshots/owner-security.png" alt="Security" width="900"></p>

The signed-in user's security settings: multi-factor authentication and active sessions.

### Administrator

#### Admin

<p align="center"><img src="docs/screenshots/admin-admin.png" alt="Admin" width="900"></p>

Administrator tools: **fees and invoices** (fee schedules, outstanding and paid invoices), **e-mail templates** for notifications with placeholders, and **role profiles** that restrict what a role may do.

#### Admin: hazard layers

<p align="center"><img src="docs/screenshots/admin-climate.png" alt="Admin: hazard layers" width="900"></p>

The administrator's Climate page. The hazard profile is the same as the owner's; scroll down for the admin-only **hazard layers** panel to upload GeoJSON layers with provider, licence and year, approve a layer before screening uses it, or retire it with a reason.

#### Admin: net zero and materials

<p align="center"><img src="docs/screenshots/admin-net-zero-materials.png" alt="Admin: net zero and materials" width="900"></p>

The same net-zero evaluation and materials list, opened by an administrator.

#### Admin: organisations

<p align="center"><img src="docs/screenshots/admin-organisation.png" alt="Admin: organisations" width="900"></p>

The same organisation profile page for the platform's own organisation (Platform Operations), also unverified until its details are filled in.

#### Admin: security

<p align="center"><img src="docs/screenshots/admin-security.png" alt="Admin: security" width="900"></p>

Security settings for the administrator account, including multi-factor authentication.

Browse them all in one page: [`docs/screenshots/index.html`](docs/screenshots/index.html).

## 📚 Frameworks

Loaded as 52 JSON definitions in `data/frameworks/`:

| Family | Included |
|---|---|
| **GRIHA** | v2019 incl. mandatory appraisals |
| **IGBC** | New Building v4 (owner and tenant), Homes, Existing Buildings (O&M), Service Buildings, Campus, Place of Worship, NEST (imported only), Interiors, Data Centres, Logistics, Landscape, Townships, Villages, Resorts, Factory, Net Zero (Energy, Water, Waste, Carbon) and more |
| **LEED v4.1 BD+C** | New Construction, Core and Shell, Schools, Retail, Hospitality, Data Centers, Warehouses, Healthcare |
| **ECBC** | 2017 |

> **IGBC coverage is still partial.** The IGBC website lists 34 rating systems; 24 of the 32 I could name are now loaded (NEST as imported only, because its public deck has no per-parameter points) and 8 are not (Cities, Existing Cities, Hill Habitat, the transit and rail ratings, Schools) because no public guide is linked. See [`docs/IGBC_COVERAGE.md`](docs/IGBC_COVERAGE.md).

Lifecycle: `imported → under_validation → validated → suspended → superseded`. Today **10 are validated, 40 are under validation and 2 are imported only**; the counts are asserted against the data by a test.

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
Alembic (48 migrations)         Object storage · SMTP · scheduler
```

**Roles:** owner, consultant, contractor, facility_manager, investor (applicant side); assessor, reviewer, authority (certifier side); regulator, admin.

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
| Full suite, PostgreSQL + RLS (strict CSP) | **143 passed** |
| Full suite, SQLite (strict CSP) | **141 passed**, 2 skipped |
| CI (3 jobs: sqlite, postgres, docker) | green on `b6c4dce` (run 69) |
| Browser tests (Playwright) | carbon factors, performance page, hazard layers |
| Migrations | upgrade / downgrade / upgrade and `alembic check` clean through 0048 |

Both suites include the climate connector and risk matrix tests. Details in [`docs/EXECUTION_LOG.md`](docs/EXECUTION_LOG.md).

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
| Final report | [`docs/FINAL_REPORT.md`](docs/FINAL_REPORT.md) (what exists, what was verified, what is not, what blocks go-live) |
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
First call `POST /bootstrap` to create `admin@platform` (in production this is refused unless `BOOTSTRAP_TOKEN` is set and sent in the `X-Bootstrap-Token` header); sample framework: `data/sample_framework.json` (invented, not real rating content).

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
