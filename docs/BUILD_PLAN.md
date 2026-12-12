# Build Plan and Progress Tracker

Living file. **Update the checkboxes after every work step** so context is never lost. Requirement IDs refer to `docs/PRD.md`.

## Stack (Phase 1 prototype)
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
- [ ] Reminders follow-ups: schedule the job (cron/worker, daily), email delivery, in-app unread badge
- [ ] Cert follow-ups: true digital signature (PKI), revocation list
- [ ] M3 open: none blocking; see Backlog (needs factor admin screen), embodied carbon UI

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
