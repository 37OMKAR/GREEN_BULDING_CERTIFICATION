# Build Plan and Progress Tracker

Living file. **Update the checkboxes after every work step** so context is never lost. Requirement IDs refer to `docs/PRD.md`.

> **Gap audit:** see `docs/FEATURE_COVERAGE.md` for what is done vs the original 18 modules. Update it when features change.

## Stack (Phase 1 prototype)
- Database: `DATABASE_URL` (PostgreSQL via psycopg3; default SQLite for dev). Schema managed by Alembic (`alembic upgrade head`); SQLite dev/tests auto-create tables.
- Python 3.13, FastAPI, SQLAlchemy 2 (SQLite for dev; PostgreSQL target), pytest.
- Package: `app/`. Tests: `tests/`. Run: `uvicorn app.main:app --reload`. Test: `pytest -q`.
- Framework content in `data/sample_framework.json` is **SAMPLE ONLY, not real IGBC/GRIHA/LEED content**. Real content must come from authorised documents.

## Architecture decisions
1. Frameworks, versions, credits and rules are data rows. Published versions are immutable (FWK-003).
2. Scores are computed from rules + accepted evidence and stored as append-only versions (SCR-006/008).
3. Audit log is append-only; no update/delete endpoints (ADM-001/003).
4. Evidence files are hashed (SHA-256) and versioned; never overwritten (EVD-005/006).
5. Roles checked per request via `X-User` header in the prototype (real auth/MFA/SSO is a later task).

## Task checklist

### Milestone 0: Setup
- [x] PRD written (`docs/PRD.md`)
- [x] This tracker
- [x] Project scaffold, requirements.txt, .gitignore

### Milestone 1: Core domain (Phase 1)
- [x] Models: org, user, building, framework, version, credit, application, assessment, evidence, evidence version, evidence-credit link, observation, certificate, audit log
- [x] ORG-001/003: organisations, users, roles
- [x] REG-001/003: building registration, Building ID, duplicate flag, passport
- [x] FWK-001..004: framework + version library, publish (immutability), project pinning
- [x] SCR-001..004,006..008: scoring engine (prerequisites separate, thresholds, rating level, versions)
- [x] EVD-003..006: evidence upload w/ hash, versions, credit mapping, statuses
- [x] WFL-001..006,009: application, pre-submission validation, assessor actions, observations, approval validation, separation of duties
- [x] CRT-001,002,004: certificate, public verification, suspend/revoke
- [x] ADM-001/003: audit log, no silent edits
- [x] RPT-001/002: owner and authority summary endpoints

### Milestone 2: Quality
- [x] pytest suite covering end-to-end happy path and rule violations (3 tests passing)
- [x] Commit + push after each milestone (rule: push after every work step so mobile can continue)

### Milestone 3: Phase 2 calculators (PRD §9)
- [x] Calculation engine with units, boundaries, version and source stored per result
- [x] EUI, renewable share, water intensity/reuse, waste diversion, green cover
- [x] Carbon: versioned emission factors, scope 1/2, gross vs offsets reported separately

- [x] Embodied-carbon endpoint; site inspections (GPS, photo hash) and non-conformance lifecycle (Open, Action taken, Verified closed)
- [x] Energy baseline normalisation (`/energy/savings`): weighted drivers (area, occupancy, hours, weather), fixed-load share, labelled as estimated
- [x] GIS: site boundary polygon (validation, self-intersection, area, centroid, coordinate-in-boundary warning)
- [x] Climate screening: indicators with evidence type (observed/historical/modelled/projected/professional), mandatory source, per-hazard profile, 'requires assessment' when no data. No live external datasets yet (needs approved data sources)
- [x] UI tabs: Dashboard, Calculators (+energy savings, stored results), Inspections (GPS button, non-conformances), Climate (profile + add indicator); output HTML-escaped
- [x] Attachment storage: base64 upload, magic-byte type check (JPEG/PNG/WebP/PDF), 10 MB cap (`MAX_UPLOAD_BYTES`), content-addressed files in `UPLOAD_DIR` (default `uploads/`, gitignored), tenant-checked download, nosniff header; UI photo capture on Inspections
- [ ] Storage prod note: swap local disk for object storage (S3-compatible) and add virus scanning (EVD-002)
- [x] Carbon UI tab: factor list + admin add form, operational lines (scope 1/2/3) with gross/reductions/offsets shown separately, embodied carbon by life-cycle stage; `GET /emission-factors`
- [x] Certificate PDF (reportlab) with QR to `/verify/{num}?sig=`, HMAC integrity token, status watermark when suspended; `/certificates`, `/certificates/{n}/pdf`, `/verify/{n}/qr.png`; UI Certificates tab. Set `PUBLIC_BASE_URL` and `APP_SECRET` in production (QR links use it)
- [x] Validity: framework `validity_years` (optional; none = no expiry), `valid_until` set at issue, effective status `Expired` computed on read (verify page, list, PDF)
- [x] Recertification reminders at 180/90/30 days + expiry notice via `POST /admin/run-reminders` (admin; optional `today` for testing), deduplicated per user/stage; `/notifications` + mark-read; UI Notifications tab
- [x] Recertification (`POST /certificates/{n}/recertify`): opens 180 days before expiry or after expiry; blocks suspended/superseded/no-expiry/duplicate; optional newer published version of same framework (credits matched by code, dropped codes reported); evidence carried as 'Pending verification' (never auto-accepted), claims carried but decisions reset; on approval old cert becomes `Superseded` and verify page shows `superseded_by`; `GET /applications/{id}/evidence`; UI button on Certificates tab
- [x] Reminders follow-ups: scheduled by the built-in scheduler (step 8), e-mail delivery (step 8). Still open: in-app unread badge
- [ ] Cert follow-ups: true digital signature (PKI), revocation list
- [ ] M3 open: none blocking; see Backlog (needs factor admin screen), embodied carbon UI

### Milestone 4: PostgreSQL
- [x] `DATABASE_URL` config (accepts postgres:// and postgresql://), pool_pre_ping, no auto-create on PostgreSQL unless `AUTO_CREATE_SCHEMA=1`
- [x] Alembic: `0001` initial schema (autogenerated, 22 tables), `0002` DB-level append-only audit (trigger blocks UPDATE/DELETE/TRUNCATE); `alembic check` clean; downgrade/upgrade round trip verified
- [x] Full suite passes on SQLite AND PostgreSQL 16 (`TEST_DATABASE_URL=postgresql://... pytest`); test fails on model/migration drift
- [x] Bug found by PG run: relationships returned unordered rows (credits/assessments); now ordered by id
- [x] Dockerfile + docker-compose.yml (postgres + app, runs migrations on start). NOT built/run here (no Docker in this environment)
- [x] Row-level security (migration `0007`): 29 tables, 116 policies, FORCE RLS; per-transaction context (`app.role/org_id/uid`) applied by a session hook, so it survives commits; applicants see only their organisation, staff roles read across orgs but write only where they should (e.g. assessors cannot edit buildings), 'verify' role reads only certificates/buildings/orgs, no context = no rows; whole suite (43 tests) passes with the app connected as a restricted role. Found and fixed while testing: a child-table EXISTS check let the public 'verify' role read evidence through the parent policy; notification de-duplication relied on reading other users' rows (now relies on the unique key); audit/notification inserts cannot use RETURNING
- [ ] RLS follow-ups: policies are coarse for staff (assignment still checked in app code); EXISTS chains need indexes on FK columns at scale; compose file updated for the two-role setup but not run here (no Docker)
- [ ] Add indexes (FK columns, certificates.number, audit.at), timestamptz columns, CHECK constraints on status/role values
- [ ] SQLite to PostgreSQL data copy script (only needed if dev data must be kept)
- [ ] New schema changes from now on MUST ship as Alembic revisions (`alembic revision --autogenerate`)

### Milestone 5: Close audit gaps (from FEATURE_COVERAGE.md, in priority order)
- [x] 1. Evidence files stored (type-sniffed PDF/JPEG/PNG/WebP, 10 MB cap, content-addressed), 11 standard folders (+Other), evidence expiry (effective status `Expired`, cannot be accepted, blocks approval), per-version download with tenant check, uploads locked after submit, credit ids validated against the framework version; Alembic `0003`; UI upload/view/accept/reject on application page (browser-tested)
- [ ] 1b. Still open for evidence: virus scan, object storage, auto-checks (building-ID mismatch, unreadable files), per-credit evidence checklist from the framework
- [x] 2a. Reject (authority, only from Ready for approval), withdraw (applicant, any non-final state), suspend/reinstate/revoke certificates (authority; revoked is terminal; reinstate blocked after validity ends); reason (5+ chars) mandatory; status history tables for applications and certificates (append-only via DB trigger on PG); notifications for assignment, reject, withdraw and certificate changes; state guards added to assign/observe/recommend (a withdrawn application can no longer be pushed forward); Alembic `0004`; UI buttons + history (browser-tested)
- [x] 2b. Observation threads (append-only messages, due dates + overdue flag, close/reopen with reason, lock when closed, recommend/resubmit blocked while observations unresolved, notifications both ways); technical reviewer role + optional per-framework `requires_technical_review` step (assign reviewer with conflict/separation-of-duties checks, reviewer pass/return with notes, cannot be skipped); Alembic `0005` (backfills old observations into threads); UI thread + reviewer buttons (browser-tested)
- [x] 2c. SECURITY FIX found while testing: application endpoints (detail, claims, submit, score, evidence, history) did not check the caller's organisation. `get_app` now enforces tenancy; assessors/reviewers only see applications assigned to them. Regression test added
- [ ] 2d. Still open: decision notifications for per-credit decisions (SLA timers, appeals and e-mail are done)
- [x] 3a. Building profile: ownership, developer, address/PIN, climate zone, plot/carpet/basement areas, height, year, occupancy, systems (typed keys), validation (`app/profile.py`), completeness % + missing list, edit with append-only field history (core fields lock during assessment), lifecycle stage endpoint with history (backwards = admin + reason), floors (area cannot exceed built-up), campuses, ownership transfer (admin only, history kept, old owner loses access), CSV bulk import (dry-run first, row report), near-coordinate duplicate check (25 m), richer passport (performance with basis, climate pending, open NCs, applications, certificates); building code now derived from id (was count+1, could collide); Alembic `0006` (+ ownership backfill); UI register form, profile page, stage buttons, floors, history (browser-tested)
- [ ] 3b. Still open: project teams (per-project access), extra roles (contractor, facility manager, regulator, investor), per-credit evidence checklist, map view
- [x] 4a. Row-level security (see Milestone 4)
- [x] 4b-i. MFA (TOTP + recovery codes), server-side sessions/token revocation, login lockout + request rate limit (migration 0008)
  - TOTP RFC 6238 (tested against RFC vectors), ±1 step drift, replay refused, secret Fernet-encrypted (`MFA_ENC_KEY` or derived from `APP_SECRET`), 8 single-use recovery codes stored hashed
  - `REQUIRE_MFA_ROLES=assessor,admin` forces enrolment (other endpoints return 403 until enrolled)
  - Tokens carry a session id; `/logout`, `/logout-all`, `/sessions`, `/token/refresh` (12 h absolute cap), `/password` (min 10, ends other sessions), admin disable/enable user and MFA reset
  - Lockout: 5 failures / 15 min per email+IP (20 per IP or per email), HTTP 429 + Retry-After, DB-backed (shared across workers); unknown emails look identical; `RATE_LIMIT_PER_MIN` is a per-process request limiter; `TRUST_PROXY=1` to use X-Forwarded-For
  - Limits: SSO/SAML/OIDC not done; a user may update own `users` row under RLS (role changes are blocked only in app code); password min length not applied at admin user creation
- [x] 4b-ii. Admin UI: Admin tab (admin only) lists/creates orgs and users, edits role/org, resets password, disables/enables, resets MFA, lists frameworks, creates draft from JSON, publishes, shows recent audit. API: GET /orgs, /users, /frameworks, PUT /users/{id}; role/duplicate-email validation; role/org/password change ends the user's sessions
- [x] 5. Portfolio dashboard (`GET /dashboard/portfolio`), PDF and Excel reports (`/reports/portfolio.pdf|.xlsx`), Portfolio UI tab. Owners/consultants see only their organisation; admin/authority see all or `?org_id=`. Still open: assessment and evidence-gap reports, benchmarking, map view
- [x] 6a. Meters, readings (manual + CSV), consumption summary (monthly allocation, coverage, anomalies), measured indicators saved as `basis=measured` results, Meters UI tab, migration 0009 with RLS
- [x] 6b. BMS/IoT ingestion: `POST /ingest/samples` with per-building `X-Ingest-Key` (hashed at rest, revocable), idempotent interval samples rolled up to daily readings (UTC days; manual readings win), alert rules (no_data, daily_max, daily_spike) with notifications, `/admin/run-alerts` sweep for silent meters (schedule it), migration 0010
- [x] 6c. Monthly operations report: `/buildings/{id}/ops-report[.pdf]?month=`, month-over-month and year-over-year, indicators, alerts, data-quality notes; `/admin/run-monthly-reports` (cron on the 1st) stores immutable snapshots and notifies; migration 0011
- [x] 6d. Utility bill upload (PDF/image stored content-addressed, unique bill number, no overlapping bills, optional reading creation) and tariffs (flat or slab, fixed charge, effective dates, no overlaps); cost in operations report (billed vs tariff estimate, 15% mismatch note) and `/buildings/{id}/costs`; migration 0012
- [x] 6e. IEQ sensor data: sensors (temperature, humidity, CO2, PM2.5, TVOC, illuminance, noise), manual/CSV/gateway (`/ingest/ieq`, same key as meter feeds) samples with plausibility checks, default bands overridable per building with a stated basis, compliance % per sensor and kind, exceedance events, save as measured results; "Air & comfort" tab; migration 0013
- [x] 6f. Time-of-use and demand-charge tariffs (electricity): periods by local hour and weekday/weekend (wrap past midnight, no overlaps), peak kW over fixed 15/30/60 min blocks x rate, priced from interval samples only when >=90% of the month is covered; peak kW/time and per-period split in the cost report; per-meter interval_minutes (inferred if unset); migration 0014
- [x] 7a. Workflow: appeals and reassessment, conflict-of-interest declarations, SLA timers (migration 0015).
- [x] 7b. Project teams (`/buildings/{id}/team`, `/my/projects`) and four extra roles; applicant-side roles share the 'owner' database policy class (`RLS_ROLE` map), regulator reads like a reviewer. Next: email delivery, assessment/evidence-gap reports, water balance, waste register, net-zero, framework addenda/migration, scheduler
- [x] 8. E-mail delivery + scheduler: `app/mailer.py` (SMTP or memory), outbox with retry/back-off, per-user preferences, invite / forgot / reset links (hashed single-use tokens), DB-leased scheduler (`SCHEDULER=1`) running outbox, alerts, reminders, SLA, monthly reports and cleanup; Admin UI cards; migration 0017 (RLS on outbox, tokens, job_runs)
- [x] 9. Assessment report + evidence-gap analysis (`app/appreports.py`): per-credit evidence state (none/pending/rejected/expired/accepted), gap severities, score and next-level distance, PDF/Excel export, UI card on the application screen; no migration
- [x] 10. Water balance (`app/water.py`) and waste register (`app/waste.py`): migration 0018 (water_entries, waste_entries, RLS), endpoints under `/buildings/{id}/water*`, `/waste*`, indicators saved to calc_results, UI tab 'Water & waste', rainwater_potential calculator
- [x] 11. Material/EPD catalogue + bill of quantities (`app/materials.py`) and net-zero evaluation (`app/netzero.py`): migration 0019 (materials with org-or-platform RLS, building_materials, net_zero_evals), UI tab 'Net zero & materials'
- [x] 12. Framework addenda + effective dates (`app/frameworks.py`, migration 0020): addendum = change set that publishes a new version, base never edited; effective-from/until gate new applications; impact preview per application; recertification defaults to the amended version. Draft applications can move to the new version (`/applications/{id}/version-preview`, `/move-version`). Still open: visual credit editor
- [x] 13. Production readiness: `APP_ENV=production` startup checks, `/healthz`, security headers, non-root Dockerfile, `docker-compose.prod.yml` + Caddy, restricted DB role init script, CI workflow, `docs/DEPLOY.md`. Hostinger web hosting cannot run Python: needs a VPS
- [ ] 6g. MQTT/BACnet adapters, local-time day boundaries, OCR of bills, carbon cost
- [ ] 7. Real framework content (needs client + authorised documents)

### Backlog (not started)
- [ ] Known gaps: draft framework editing (501), evidence-status role checks on all paths, SLA timers, fee mgmt
- [x] Basic web UI at `/ui` (mobile-friendly single page, done)
- [x] Draft framework credit editing (published stays immutable)
- [x] Real auth: PBKDF2 passwords, signed expiring bearer tokens, `/login`; `X-User` header only if `ALLOW_DEV_HEADER=1` (tests). Set `APP_SECRET` in production
- [ ] Still open: MFA, SSO, token refresh/revocation, rate limiting/MFA/SSO, object storage, PDF/QR generation, notifications, fees (OPEN), Phase 2+ modules

## Progress log
| Date | Step | Result |
|---|---|---|
| 2026-12-12 | PRD committed locally | Push to GitHub failed (hash algorithm error); retry later |
| 2026-12-12 | Milestone 1 API built (`app/`), `pytest -q` = 3 passed | Local commit; push still blocked |
| 2026-12-12 | Push fixed: remote repo uses SHA-256, so local repo was recreated as SHA-256 | Pushed to `origin/claude/gallant-shannon-otwrcn` |
| 2026-12-12 | Web UI `/ui` + list/detail endpoints, 4 tests pass | Pushed |
| 2026-12-12 | Draft credit editing, 5 tests | Pushed |
| 2026-12-12 | Real auth (login, tokens, hashed passwords), 6 tests | Pushed |
| 2026-12-12 | Calculators + emission factors + carbon (gross/offsets separate), 8 tests | Pushed |
| 2026-12-12 | Embodied carbon endpoint + inspections + non-conformances, 9 tests | Pushed |
| 2026-12-12 | Energy baseline normalisation + endpoint, 11 tests | Pushed |
| 2026-12-12 | GIS boundary + climate screening, 13 tests | Pushed |
| 2026-12-12 | UI screens for calculators, inspections, climate, 14 tests | Pushed |
| 2026-12-12 | Photo/attachment storage + UI upload, 16 tests | Pushed |
| 2026-12-12 | Carbon UI screens, 17 tests | Pushed |
| 2026-12-12 | PDF certificates + QR + integrity token, 18 tests | Pushed |
| 2026-12-12 | Certificate validity + expiry status + reminders + notifications, 20 tests | Pushed |
| 2026-12-12 | Recertification application flow, 22 tests | Pushed |
| 2026-12-12 | PostgreSQL migration: Alembic, DATABASE_URL, audit trigger, suite green on PG16, 24 tests | Pushed |
| 2026-12-12 | Feature coverage audit written (`docs/FEATURE_COVERAGE.md`); found evidence file content is not stored | Pushed |
| 2026-12-12 | Evidence file storage + folders + expiry + migration 0003, 26 tests (25 on PG) | Pushed |
| 2026-12-12 | Reject/withdraw/revoke/reinstate + status history + guards + migration 0004, 31 tests (30 on PG) | Pushed |
| 2026-12-12 | Observation threads + technical reviewer + tenancy fix on application endpoints + migration 0005, 37 tests (36 on PG) | Pushed |
| 2026-12-12 | Building profile, edit history, stage, floors, campuses, transfer, CSV import, passport + migration 0006, 47 tests (46 on PG) | Pushed |
| 2026-12-12 | PostgreSQL row-level security (migration 0007) + restricted app role + RLS test, 43 tests under RLS | Pushed |
| 2026-12-12 | MFA (TOTP), session revocation, refresh, password change, login lockout, request limiter + migration 0008; 51 tests (SQLite and PG under RLS) | Pushed |
| 2026-12-12 | Admin UI + admin list/edit endpoints; 52 tests on SQLite | Pushed |
| 2026-12-12 | Portfolio dashboard + PDF/Excel reports + UI tab; 53 tests on PG under RLS, 51 on SQLite | Pushed |
| 2026-12-12 | Meters + utility readings + consumption analytics + measured indicators + migration 0009; 55 tests on PG under RLS | Pushed |
| 2026-12-12 | BMS/IoT feeds: ingest keys, samples, roll-up, alert rules + notifications + migration 0010; 56 tests on PG under RLS | Pushed |
| 2026-12-12 | Monthly operations reports (live + PDF + scheduled snapshots) + migration 0011; 57 tests on PG under RLS | Pushed |
| 2026-12-12 | Utility bill upload, tariffs, cost reporting + migration 0012; 59 tests on PG under RLS | Pushed |
| 2026-12-12 | IEQ sensor data: sensors, samples, limits, compliance, gateway ingest + migration 0013; 60 tests on PG under RLS | Pushed |
| 2026-12-12 | Time-of-use + demand-charge tariffs, interval cost engine + migration 0014; 62 tests on PG under RLS | Pushed |
| 2026-12-13 | Appeals/reassessment, assessor conflict declarations, SLA timers, recommend now requires decisions on claimed credits + migration 0015; 65 tests on PG under RLS | Pushed |
| 2026-12-13 | Project teams + contractor/facility manager/regulator/investor roles + migration 0016 (RLS via SECURITY DEFINER membership lookup); 66 tests on PG under RLS | Pushed |
| 2026-12-13 | E-mail delivery, invite/reset links, notification preferences, scheduler + migration 0017; 73 tests on PG under RLS | Pushed |
| 2026-12-13 | Assessment report and evidence-gap reports (JSON, PDF, Excel) + UI; 75 tests on PG under RLS | Pushed |
| 2026-12-13 | Water balance and waste register + migration 0018; 77 tests on PG under RLS | Pushed |
| 2026-12-13 | Material/EPD catalogue, bill of quantities, net-zero evaluation + migration 0019; 79 tests on PG under RLS | Pushed |
| 2026-12-13 | Framework addenda, effective dates, production deployment files + CI; 82 tests on PG under RLS | Pushed |
| 2026-12-13 | Move draft applications to a new framework version + local run script; 83 tests on SQLite | Pushed |
| 2026-12-13 | Single sign-on (OpenID Connect, code + PKCE, id-token verification, domain allow-list, identity linking by subject, optional auto-create, MFA handling) + admin UI + migration 0021; 84 tests on PG under RLS | Pushed |
| 2026-12-13 | Data export (organisation ZIP, personal), retention policies + job, legal holds, identity erasure + migration 0022 | Pushed |
| 2026-12-13 | Visual credit editor: draft edit/clone/discard, validation gate on publish; 86 tests | Pushed |
| 2026-12-13 | PKI: PAdES-signed certificate PDFs, public PDF checker, admin signing status, deploy config; 87 tests | Pushed |
| 2026-12-13 | Object storage (S3) backend, malware scanning (built-in + ClamAV), quarantine, rescan job, admin screen + migration 0023; 89 tests | Pushed |

## UI redesign: dashboard, workflow and application screens (done)
- Dashboard: KPI tiles, application pipeline strip, building cards with certificate/application chips, "Needs your attention" (SLA + unread notifications).
- Workflow: Kanban board by status with SLA progress bars and overdue highlighting; appeals list kept.
- Application screen: stepper, role-gated actions, evidence-check banner, credits table with progress bars, evidence cards, status history timeline.
- Still to restyle: meters, water & waste, net zero, certificates, admin tabs (charts/KPIs per the design mockups).

## Construction monitoring (done)
Migration 0024; `app/construction.py`; milestones, stage checklists, inspection schedule; Construction tab; test `test_construction_monitoring`.

## Map views (done)
`/portfolio/map`, `/buildings/{id}/map`, `/map/config`; Map tab (SVG, optional tile basemap via MAP_TILE_URL); test `test_map_views`.

## Conditional credits and alternative paths (done)
Migration 0025; `Credit.condition/paths`, `Assessment.path`; scoring skips Not applicable; claims need a path where defined; credit editor Rules button; test `test_conditional_credits_and_paths`.

## Comfort surveys, authority analytics, recommendations (done)
Migrations 0026 (surveys), 0027 (measures); `app/comfort.py`, `app/analytics.py`, `app/recommend.py`, `app/survey.html`; tests `test_comfort_surveys`, `test_authority_analytics`, `test_recommendations`; UI: surveys card on Air & comfort, analytics tiles on Workflow, Improve tab.

## Fees and invoices (done)
Migration 0028; `app/fees.py`; fee schedules, invoice on submission, payment recording, PDF, optional review gate; admin card + application Fees card; test `test_fees_and_invoices`.

## Climate risk and adaptation (done)
Migration 0029; `app/resilience.py`; Climate tab section; test `test_resilience_and_adaptation`.

## Benchmarking, calculators (done)
`app/benchmark.py`, `/buildings/{id}/benchmark`; ventilation and daylight calculators; tests `test_benchmarking`, `test_ventilation_and_daylight_calculators`.

## Inspection checklists (done)
Migration 0030; templates and pass/fail/n-a results per inspection; test `test_inspection_checklists`.

## Carbon targets and scenarios (done)
Migration 0031; `app/carbonplan.py`; Carbon tab chart; test `test_carbon_target_and_scenarios`.

## Assistant and evidence suggestions (done)
`app/assistant.py`; test `test_assistant_and_evidence_suggestions`.

## Green finance readiness and marketplace (done)
Migration 0032; `app/finance.py`, `app/marketplace.py`; Green finance and Marketplace tabs; test `test_finance_readiness_and_marketplace`.

## Verification: full PostgreSQL run (migrations 0024-0032)
Complete suite under the restricted `gb_app` role with row-level security: **103 passed** (SQLite: 101 passed, 2 skipped, the PG-only tests). Alembic round trips and `alembic check` clean through 0032.

## Team notification feed (gap 1 of the final list)
- Project-team members (any organisation) now receive the same building notices as the owning organisation (rejection, appeals, certificate changes, meter alerts, operations reports) via `audience()`.
- `GET /notifications/team`: organisation-wide read-only feed of colleagues' notices about the organisation's buildings and applications; "Team activity" section on the Notifications screen.
- Test `test_team_notification_feed` (SQLite and PostgreSQL).

## Admin e-mail templates (gap 2)
- Migration 0033 `mail_templates` (admin-only RLS). `/admin/mail-templates` list/PUT/DELETE; per-kind or `*` default; placeholders `{message} {link} {kind} {kind_label}`; body must contain `{message}`; unknown placeholders rejected. Used by `queue_mail`. Admin screen card. Test `test_admin_mail_templates`; PG round trip + `alembic check` clean.

## Custom roles (gap 3)
- Migration 0034: `custom_roles` + `users.custom_role_id`. Restrict-only design: user keeps base role (so all existing checks, isolation and RLS apply) and the profile removes capabilities (`read_only, submit, claims, evidence, buildings, team, data_feeds, finance, appeals, exports`), enforced centrally in the `user` dependency.
- `/admin/capabilities`, `/admin/custom-roles` CRUD, `PUT /users/{id}` accepts `custom_role_id` / `clear_custom_role`; admin "Role profiles" card. Test `test_custom_roles_restrict_only`; SQLite 104 passed; PG round trip, check and targeted tests pass.
- Deliberately not built: profiles that grant extra permissions (would need every one of ~160 role checks refactored).

## MQTT/BACnet adapter (gap 4)
- `app/protocols.py` (pure parser + batcher), `scripts/mqtt_bridge.py` (broker -> `/ingest/samples`, retry, drops unreadable messages), DEPLOY.md section. Tests: parsing, bad payloads, batching, flush retry, end-to-end landing through ingest. Not tested against a live broker or real BACnet hardware (honest limit).

## Weather integration (gap 5)
- `app/weather.py`: Open-Meteo archive client (injectable), monthly heating/cooling degree days, OLS model (kWh = a + b·CDD + c·HDD, non-negative slopes only, simpler model preferred), typical-year estimate. `GET /buildings/{bid}/weather-normalised`; Improve-tab card. Opt-in `WEATHER_ENABLED=1` (sends rounded coordinates to a third party). Tests use synthetic weather (model recovers the known slope); never hit the live service in tests.

## Document extraction (gap 6)
- `app/extract.py`: text from PDF/DOCX/XLSX/CSV/TXT (size and page limits), plausible-range figure candidates (LPD, SRI, U-value, SHGC, VLT, COP, kW/TR, energy, EUI, PV, water, recycled content, embodied carbon, daylight factor, CO2 ppm), expiry-date candidates after "valid until/expires". `POST /evidence/{id}/extract` (same access rules as the file) returns candidates + credit suggestions; records nothing. UI "Read file" button. No OCR (scans are flagged). Test `test_document_extraction`.

## Predictions (gap 7)
- `app/forecast.py`: seasonal-naive forecast (same month last year x recent year-on-year trend, clamped 0.5-1.5), back-tested error band, honest confidence ("low" unless 24+ months and error < 15%). `GET /buildings/{bid}/forecast?kind=&horizon=` (1-12 months); Improve-tab chart. Statistical projection, not machine learning; certification-outcome prediction is covered by the existing score/readiness views.

## Tenant portal (gap 8)
- Migration 0035 (`tenant_portals`, `tenant_requests`, RLS like surveys). Public no-login page `/t/{token}` (info, tips, certificate badge, optional performance, open survey link, request form; per-connection rate limit `TENANT_MAX_PER_HOUR`, input limits, anonymous by default). Staff: `PUT/GET /buildings/{bid}/tenant-portal`, `GET /buildings/{bid}/tenant-requests`, `PUT /tenant-requests/{id}` (resolve requires a note), notifications to operations staff. UI card on Air & comfort. Test `test_tenant_portal`; PG round trip/check/targeted tests clean.
- Not built: tenant accounts/logins, per-tenant billing or sub-metering views.

## Operational digital twin (gap 9)
- `app/twin.py` + `GET /buildings/{bid}/twin`; "Live twin" tab (nav group Building performance). Stack of floors (top first), sensors placed by floor with latest value against the building's comfort bands (ok / out of range / no recent data after 6 h / no data), unplaced sensors, latest-day electricity vs 14-day median, open alerts, open non-conformances. No migration. Test `test_operational_twin`.
- Not built: 3D / BIM geometry, equipment-level simulation (needs BIM import; see integrations).

## BIM / ERP hooks (gap 10)
- `app/ifc.py`: dependency-free IFC STEP reader (IFC2X3/IFC4 text): building name, site lat/lon, storeys with elevation, space floor areas (GrossFloorArea/NetFloorArea) via containment/aggregation. `POST /buildings/{bid}/bim/preview` (writes nothing; warns on area overflow and level clashes) and `/bim/apply` (creates floors, never overwrites, respects the built-up area, optional location fill). UI: "Import from IFC model" on the building profile. Test `test_ifc_floor_import` with `tests/sample.ifc`.
- Not built: IFC geometry/3D viewer, zipped IFC, material/quantity take-off into the embodied-carbon module, ERP connectors (no vendor/system named; use the CSV imports or the ingest API).

## Final verification (end of the "complete it" list)
- Full PostgreSQL suite under RLS role: **115 passed** (migrations through 0035). SQLite: 113 passed, 2 skipped (PG-only).
- Fixed a UI bug found by the browser tour (e-mail template card read JSON from an HTML-escaped script tag). Visual check done for Live twin, Air & comfort/tenant portal, Green finance, Admin.

## Real framework content (from the official public documents)
Downloaded and read: GRIHA V.2019 Manual Vol. 1 (grihaindia.org), IGBC Green New Buildings v4.0 Abridged Reference Guide, Nov 2025 (igbc.in CDN), BEE ECBC 2017 (beeindia.gov.in). Encoded in `data/frameworks/`:
- `griha_v2019.json`: 30 criteria / 100 + 5 bonus points, mandatory criteria 27 and 29, star thresholds 25/41/56/71/86 (percentile), 5-year validity.
- `igbc_nb_v4_owner.json`, `igbc_nb_v4_tenant.json`: v4.0 checklists (SSP 15, WC 20, EE 26/29, BMR 13, IEQ 15/12, iD 11 = 100), mandatory requirements, levels 50/60/70/80, 3-year validity.
- `ecbc_2017.json`: mandatory and prescriptive requirement groups by chapter 4-7 and the ECBC / ECBC+ / Super ECBC ladder; technical review required.
- Scoring: percentile mode (`"unit":"percent"` on levels): not-applicable credits leave the denominator, Innovation is bonus; next-level report uses the percentile.
- `scripts/load_frameworks.py` loads them as drafts via the admin API. Test `test_real_framework_files_load_and_score`.
- Scope limits (stated in each file's `_note`): criterion/credit names, points, flags and thresholds only. Requirement wording, calculation methods and numeric limits belong to the publishers (copyright) and are not reproduced; GRIHA "partly mandatory" appraisals are not modelled; IGBC variable-point credits use the maximum as the cap. Publishers' current versions and state adoption must be checked before use; an agreement with each rating body is needed to run certification under their name.
- `leed_v41_bdc_nc.json`: LEED v4.1 BD+C New Construction from the USGBC rating system and guide: 9 categories, 110 points (IP 1, LT 16, SS 10, WE 11, EA 33, MR 13, EQ 16, IN 6, RP 4), prerequisites, thresholds 40/50/60/80. LT's neighbourhood-development credit is an alternative path (category cap of 16 is not enforced). Other adaptations and LEED v5 not loaded.
- Load into a running instance: `python scripts/load_frameworks.py <url> <admin email> <password>` creates drafts; review against the official documents, then publish in Admin.

### GRIHA mandatory appraisals
- `data/frameworks/griha_v2019.json` now carries 22 additional 0-point mandatory credits (`GRIHA-<criterion>-M<appraisal>`) for the mandatory appraisals found in the V.2019 manual (1.1.1, 1.1.2, 4.1.1, 7.1.1, 7.1.4/7.1.5 baseline, 8.1.1 baseline, 9.1.1-9.1.3, 10.1.1/10.1.2/10.1.3/10.1.5, 11.1.1, 12.1.4, 16.1.1, 17.1.1, 23.1.1, 26.1.3, 26.1.4, 28.1.1). They act as prerequisites: a missing one blocks the star rating.
- Open: criteria 6, 13 and 17.1.2-17.1.4 are "Partly Mandatory" in Table 6 but show no explicit marker in the appraisal text; not modelled, flagged in `_note`. Labels are own-words; verify against the manual.
- Audit fixes: Notifications tab crashed for every role (undefined ROLE) - fixed; assessors and reviewers may now open Portfolio/Map (API + test); weather 404 when WEATHER_ENABLED is off is intentional. Full PostgreSQL suite 116 passed; SQLite 115 passed/2 skipped; UI click-through of every tab for 3 roles shows no JS errors.

### Other IGBC ratings and LEED adaptations
- **IGBC (from the public abridged guides on igbc.in):** Green Homes 3.0, Affordable Housing 2.0, Residential Societies 1.0, Healthcare (new / existing), Data Centers (new / existing, pilot), Factory Buildings 1.0, Landscape (small / large parks, pilot), Townships (pilot, 200 points), Village (pilot), Interiors (new / existing), Logistics Parks and Warehouses (owner/tenant x existing/new, pilot), Logistics Interior Fit-outs (existing / new), Resorts 2.0, Net Zero Energy (simulation vs prescriptive as alternative paths), Net Zero Waste (design & construction; operation) and Net Zero Water (pilot).
- **LEED v4.1 BD+C adaptations:** Core & Shell, Schools, Retail, Data Centers, Warehouses & Distribution Centers, Hospitality, Healthcare (plus the earlier New Construction); credit points read from the USGBC rating-system text, each totals 110.
- Where a guide has separate columns (new/existing, owner/tenant, small/large) each is its own framework with its own thresholds. `tests/test_e2e.py::test_framework_files_internal_consistency` checks totals and unique codes.
- Known limits: the Village checklist prints 28 (not 30) points for Village Infrastructure, kept as printed (98); the pilot logistics guide prints the same module list for parks and warehouses, one list used for both; Net Zero Water levels depend on water performance ratios, so the level here is a placeholder; Net Zero Energy "Net Zero Energy" level (no point threshold) not modelled; LEED points were extracted automatically and spot-checked against the New Construction file (identical); LEED LT cap of 16 not enforced.
- Still not loaded: IGBC Green Cities, Green Schools, Existing Buildings and SEZ-type ratings (no public abridged guide found on igbc.in), LEED O+M / ID+C / Homes / Cities, LEED v5.
