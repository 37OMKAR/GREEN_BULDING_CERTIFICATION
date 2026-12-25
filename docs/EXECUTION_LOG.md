# Execution log

## Session checkpoint (continues from earlier sessions in the same project)
- Earlier: platform built through updates 1-10 (team notifications, mail templates, custom roles, MQTT, weather, extraction, forecast, tenant portal, twin, IFC), real GRIHA/IGBC/ECBC/LEED frameworks, GRIHA mandatory appraisals, audit fixes (Notifications crash, assessor/reviewer portfolio access), 22 further IGBC frameworks, 7 LEED adaptations.
- This phase (Phase 1): framework lifecycle states, provenance and validation records (migration 0036), declarative category caps, applications limited to validated versions, 37 versions published with real statuses, lifecycle endpoint with validation gate, integrity endpoint, UI lifecycle chips, docs (validation report, source register, status, gaps).
- Not started: Phases 2-8 beyond what already existed (see IMPLEMENTATION_STATUS.md).
- Resume from: `docs/REMAINING_GAPS.md` item 1-3, then Phase 2.

## Phase 2 (in progress)
- Done: framework import from CSV / Excel / JSON with dry-run report (`app/fwimport.py`, `POST /frameworks/import`), credit metadata (migration 0037, `credits.meta`), framework comparison (`GET /framework-versions/{a}/compare/{b}`), methodology stamp on stored scores, approval blocked for suspended versions, approver separation of duties, written reason required for rejections and downward adjustments.
- Tests: `test_framework_import_dry_run_compare_and_meta`, `test_score_records_methodology_and_suspension_blocks_approval`. SQLite full run in progress at commit time; PostgreSQL last full run 119 passed (before these changes).
- Not done: configurable multi-level approval hierarchy, bulk update, migration impact preview UI, evidence-requirement enforcement from credit metadata.

## Phase 3 (continued): registration, feasibility, evidence intelligence
- Org registration profile + verification (`/orgs/{id}/profile`, `/verify`), migration 0038; owners/consultants may edit their own org under RLS (policy changed in 0039).
- `/feasibility` (indicative only), `/applications/{id}/evidence-checks` (advisory consistency checks), UI pages for both plus Organisation.
- Document intelligence: `extractions` table (0039) stores engine, status (extracted/needs_ocr/failed), sha256, text, figures, date candidates and suggestions; suggestions stay `proposed` until a person accepts/rejects; accepting maps the evidence to the credit; no points are ever awarded.
- NOT implemented: OCR (no engine installed, scanned files recorded as `needs_ocr`), confidence scores, page references, LLM-based mapping (suggestions are keyword overlap only).
- Tests: SQLite 121 passed/2 skipped before extraction work; PG found an RLS defect on org profile edit (fixed in 0039); full re-runs pending after this change.

## Phase 4 (started): emission-factor registry governance
- Migration 0040: factor status (draft/approved/retired), source URL, validity dates, scope, approver, supersedes, notes. New factors are drafts; only approved factors can be used in carbon calculations; approval needs a source URL or full citation and retires a superseded factor; duplicates refused; calculation results store factor value and source used.
- The platform ships NO emission-factor values; an administrator must enter them from cited sources.
- Existing tests that created factors now approve them first (behaviour change, not a hidden defect). Targeted tests pass; full SQLite/PG re-runs pending.

## Phase 4 hardening (review of 0040)
- CI run #41 failure: root cause = repository object format is SHA-256; actions/checkout inits SHA-1 and fetches a 64-hex id -> "couldn't find remote ref". Fixed with an explicit SHA-256-aware checkout step that fails if the checked-out commit differs from the triggering commit. After the fix the sqlite and docker jobs passed; the postgres job then failed because the restricted role had no password under the CI server's password auth (pre-existing, previously masked); fixed by giving gb_app a password from TEST_APP_DATABASE_URL in the test fixture.
- Framework counts reconciled to the data: 10 validated / 27 under validation; test `test_docs_framework_counts_match_data` guards the three docs.
- 0040 marked every existing factor 'approved' only by column default. 0041 converts rows with no approver to 'legacy' (history preserved, historical CalcResults untouched, unusable until approved).
- Fresh PostgreSQL database (UTF8): upgrade to 0040, insert a pre-governance row, upgrade head (row became 'legacy'), downgrade to 0038, upgrade head, `alembic check`: clean; `alembic current` = 0041.
- Carbon page tested in a real browser (Playwright, 16 checks): add draft, refused approval without https URL, approve, supersede (old retired with history), retire with reason, legacy labelled, draft/legacy/retired absent from the calculation list and refused by the API (422).

## Phase 4: energy and water performance
- `app/performance.py` + migration 0042 (`baselines`, history, RLS). Endpoints: `PUT/GET /buildings/{id}/baselines`, `GET /buildings/{id}/performance/energy|water`.
- Energy: EUI from metered data, renewable share (on-site generation / total, export not netted), base load, reduction vs baseline. NOT weather-normalised (no degree-day or regression model yet).
- Water: freshwater intensity, litres/person/day (design capacity, labelled), unaccounted %, reduction vs baseline, night-flow leak screening of water meters with interval samples (UTC window, indicative only).
- UI page "Energy & water performance" (browser-checked: renders, baseline saved, no JS errors; `tests/ui/performance_page.js`). Test: `test_energy_water_performance_baselines_and_leak_screening`.
- CI run #44 (commit cc1164e): sqlite, postgres and docker jobs all success.

## Phase 4: materials, waste, net-zero data quality
- Materials roll-up reports `epd_coverage` (share of lines and of embodied carbon backed by a valid/expiring third-party verified EPD).
- Waste summary adds `strict_diversion_pct` (reuse + recycling only) next to the headline diversion that also counts recovery, `ticket_coverage_pct`, and a note when recovery is material.
- Net-zero dimensions now carry data quality: age and staleness of the operational-carbon calculation (>400 days), emission factors since retired/removed, a statement that offsets are self-declared, and strict waste diversion. The net-zero status rules themselves are unchanged.
- Bug found by the full suite and fixed: my new `PF` alias in `create_app` shadowed the portfolio module (4 portfolio tests failed on PostgreSQL); renamed to `PERF`. Lesson: targeted runs miss closure-name collisions.
- Still open: offsets are not verified against a registry; no material-level benchmark/target for embodied intensity; EPD data is entered manually (no registry lookup); no weather normalisation.

## Phase 5 (started): hazard layers and GIS screening
- Migration 0043 `geo_layers` (RLS: readable by signed-in roles, written by admin), endpoints `POST /geo-layers`, `PUT /geo-layers/{id}/status`, `GET /geo-layers`, `GET /buildings/{id}/hazard-screen`; geometry helpers in `app/geo.py`.
- Bug found while testing in the browser: non-numeric coordinates in uploaded GeoJSON caused a 500 (`parse_ring` compared None to numbers). Fixed to a 422 with a test.
- Browser test `tests/ui/hazard_layers.js` (upload draft, approve, screen, no-data for hazards without a layer, retire). Test `test_hazard_layers_provenance_and_screening`.
- Full suites on the previous commit bb7e386: PostgreSQL 130 passed; SQLite 128 passed, 2 skipped.

## Phase 5: climate data connectors and climate risk matrix
- **Connectors** (`app/climatedata.py`, migration 0044 `climate_data`, `POST/GET /buildings/{id}/climate-data`): Open-Meteo and NASA POWER. Off unless `CLIMATE_DATA_ENABLED=1`; sends only rounded coordinates; stores provider, years, what was sent, licence, a SHA-256 of the response and the derived summary (climatology, annual values, trend); an identical fetch within 10 minutes is reused; failures are stored and return 502. Tested with an injected HTTP function. **The response parsers have not been verified against the live services** (the hosts are not reachable from the build sandbox).
- **Risk matrix** (`app/riskmodel.py`, migration 0045 `risk_inputs` + `adaptation_actions.reduction_steps`, `PUT /buildings/{id}/risk-inputs/{hazard}`, `GET /buildings/{id}/climate-risk`): likelihood = highest recorded indicator level (1-4); consequence 1-4 is a human judgement saved with a rationale (10+ characters); inherent score = likelihood x consequence; only DONE actions with a user-declared `reduction_steps` (cap 2 levels per hazard) lower likelihood for the residual score; bands 1-3 low, 4-6 moderate, 8-9 high, 12-16 very high; overall band is the worst scored hazard; hazards without data are not scored and never counted as low. Assumptions are returned with every result.
- UI: matrix panel on the Climate page with consequence selector and assumptions; declared reduction field on the adaptation-action form. Browser test `tests/ui/risk_matrix.js` (8 checks, all pass).
- Tests: `test_climate_data_connectors`, `test_climate_risk_matrix` (validation, scoring, controls only when done, tenant isolation).
- Results on commit 0d7dee5: PostgreSQL (restricted role, RLS) 133 passed; SQLite 131 passed, 2 skipped. Migrations 0044/0045 upgrade-downgrade-upgrade and `alembic check` clean on a fresh PostgreSQL database. Later full PostgreSQL run on ecb76b8 (IGBC additions): 134 passed.
- Still open: live verification of the connector parsers; no hazard-specific consequence guidance; the consequence rating is subjective and not benchmarked; adaptation reduction steps are declared, not evidenced.

## Phase 6: connected buildings (BMS point mapping and gateway)
- What already existed: per-building ingest keys, `POST /ingest/samples` (meters) and `POST /ingest/ieq` (sensors), `scripts/mqtt_bridge.py`, the schematic live twin (`app/twin.py`) and IFC quantity import (`app/ifc.py`).
- New: **point mapping** (`app/bms.py`, migration 0046 `bms_points` with RLS, `POST /buildings/{id}/bms-points`, `DELETE /bms-points/{id}`): a BACnet object (device instance, object type, instance, device address), Modbus register or MQTT topic is mapped to a meter or sensor with a source unit (converted to the platform unit: Wh/MWh to kWh, W to kW, L/m3 to kL, F/K to C), a poll interval and a plausible range. Validation covers the BACnet instance range, object types, known units and duplicate BACnet objects.
- New: **gateway** `scripts/bacnet_gateway.py` (reads `GET /ingest/config` with the ingest key, polls via BAC0, applies conversion and the plausible range, posts to the existing ingest endpoints; a timing-out device or nonsense value is reported and dropped without stopping other points). The polling and conversion logic (`bms.collect`, `gateway.cycle`) is tested with a fake reader.
- New: **connectivity health** `GET /buildings/{id}/connectivity` (per point: ok, stale after 3 missed polls, no data, out of range, disabled; overall healthy / degraded / offline) and a **Connected building** page.
- Tests: `test_bms_points_gateway_and_connectivity`; browser test `tests/ui/connected_building.js` (8 checks pass: map a point, refused unknown unit, gateway config, ingest, healthy state, retire).
- Bug avoided: my first alias `BM` collided with the benchmark module in `create_app`; renamed `BMS` (same closure-alias hazard as `PF` in Phase 4).
- **Not verified:** the gateway has never been run against a real BACnet device or the BAC0 library on a real network; BACnet COV subscriptions, writes, schedules and alarms are not implemented; Modbus has a mapping record but no reader.
- Still open for Phase 6: BIM/IFC geometry viewer (the twin stays schematic), automatic device discovery, per-point alarm rules.
- Phase 6 results on 89c9132: PostgreSQL (restricted role, RLS) 135 passed; SQLite 134 passed, 2 skipped.

## Phase 7 (started): provider-neutral AI layer
- `app/assistant.py`: providers `anthropic` (default), `openai_compat` and a `longcat` preset (OpenAI-style chat completions). A non-Anthropic provider stays off until key, base URL and model are all set. Request builders and response parsers are pure and tested; the LongCat endpoint is from the provider's documentation and **unverified** (no key, host unreachable).
- Guardrail: answers phrased as awarding points or certifying get a warning prefix and are counted; AI never decides.
- Usage log: migration 0047 `ai_usage` (provider, model, tokens, latency, status, guard flag; no prompt or answer text), `GET /ai/usage` (admin).
- Bug found on PostgreSQL only: the first 0047 select policy was admin-only, so `INSERT ... RETURNING` was refused for owners; the policy is now building-scoped. SQLite hides this class of error.
- Tests: `test_ai_provider_layer_usage_and_guard` (passes on SQLite and PostgreSQL). Docs: `docs/AI_INTEGRATION.md` rewritten.
- Still open in Phase 7: billing (the existing fee schedules and invoices have no payment provider), finance, marketplace, LLM-assisted document mapping.

## 2026-12-14 — IGBC Green Hotels (pilot) loaded

- The Hotels page on igbc.in links the pilot Abridged Reference Guide (public PDF). Checklist transcribed into `igbc_hotels_new` (60 credits) and `igbc_hotels_ex` (58 credits); module totals and the printed 100 agree for both; thresholds 50/60/70/80; validity not stated, so it is unset and an administrator must configure it. Lifecycle `under_validation`.
- Totals now: 51 framework files — 10 validated, 39 under validation, 2 imported. IGBC coverage: 24 of 32 named ratings loaded; 8 have no public guide (Cities, Existing Cities, Hill Habitat, MRTS, Existing MRTS, Railway Stations, High Speed Rail, Schools).
- Checked: framework/doc-count tests on SQLite (3 passed). Full suites for this commit: see below once run.
- Unsloth/LongCat was not used: no API key or tool is available here and the host is not reachable from this sandbox.

## 2026-12-14 — NEST tenements loaded; full suites on 84b98f1

- Loaded `igbc_nest_tenements` (22 credits, Certified at 20+ points). The checklist prints 35 points, but its items add to 36 (energy section prints 8, items add to 9); recorded as an unresolved discrepancy. Totals now 52 files: 10 validated, 40 under validation, 2 imported.
- Full suites on commit `84b98f1` (clean, nothing run concurrently): PostgreSQL 136 passed; SQLite 134 passed, 2 skipped. An earlier PostgreSQL run showed 1 error because I ran tests against the same database at the same time; it passed alone and in the clean run.
- CI: runs 64-66 (commits b660b99, 029c346, 84b98f1) success. Runs 61 (5744990) and 63 (89c9132) failed on earlier commits and were not individually investigated; later runs pass.
- After adding the NEST file, only the framework/doc-count tests were re-run (3 passed); full suites were not repeated.

## 2026-12-14 — Phase 8 security hardening, first pass

- Route inventory (356 routes, 28 public by design), cross-tenant read sweep (135 GET routes, none leaked), RLS catalogue check (86 of 87 tables), `pip-audit` (no known vulnerabilities in either requirements file), `bandit` (no high-severity findings; 2 medium in dev helper scripts, 3 low), secret scan (none).
- Fixed: stored XSS in tariff time-of-use names, `/openapi.json` exposed in production, no CSP/HSTS/Permissions-Policy, no body-size limit, limiter off by default in production and unbounded, optional bootstrap token, SSO issuer private-address refusal; CI runs `pip-audit`.
- Full suites on this change (clean runs): PostgreSQL 139 passed; SQLite 137 passed, 2 skipped. Browser test `tests/ui/xss_tariff.js`: 5 PASS on the fixed page, 4 FAIL on the old page.
- Open: write-side IDOR sweep inconclusive for 103 routes; no external penetration test; CSP still allows inline script/style; Docker images not scanned. Details in `docs/SECURITY_REVIEW.md`.

## 2026-12-14 — Phase 8 continued: CI, scheduler logging, backup/restore demonstration

- CI green on `cd72da1` (run 68) and `b6c4dce` (run 69), including the dependency audit and docker jobs.
- Scheduler loop now logs tick-level failures. Only the scheduler and Phase 8 tests (5) were re-run for this one-line change; full suites were last run on `cd72da1` (139 PostgreSQL / 137 SQLite).
- New `scripts/backup_restore_check.sh`; run on the test database: dump and restore succeeded, row counts, RLS and policies identical, revision 0047. Small data only; production RPO/RTO not measured.

## 2026-12-14 — Phase 8: authorisation bug found by the write sweep

- Six endpoints (`/applications`, `/calculations`, `/carbon/operational`, `/carbon/embodied`, `/energy/savings`, `/inspections`) never ran their ownership check because it followed a `raise` on the same line. Impact: SQLite/dev no isolation on those writes; PostgreSQL RLS hid other organisations' buildings but a view-only project-team member could still write. Fixed; two regression tests added (the ownership test fails on the old code on both databases; the static scan finds no other unreachable statements in `app/`).
- Full suites after the fix (clean runs): PostgreSQL 141 passed; SQLite 139 passed, 2 skipped.
- Not proven: write isolation for every route; external penetration test; Docker image scan.

## 2026-12-14 — Phase 8: role-check audit and MFA default

- Static audit of 26 write routes without a literal `need(...)`: all self-service or delegating to helpers that check role and ownership; none unguarded.
- In production, MFA enrolment is required by default for admin, authority and assessor when `REQUIRE_MFA_ROLES` is unset (empty value disables). Test added.
- Full suites (clean runs): PostgreSQL 142 passed; SQLite 140 passed, 2 skipped. CI on `ff13a64` green; the run for `4848a42` was still in progress when last checked.

## 2026-12-14 — Phase 8: strict content security policy

- Moved the portal, survey and tenant scripts and styles to `app/static/`; replaced 228 inline event-handler attributes with `data-click`/`data-change`/`data-submit` read by a strict parser and an allow-list; compound handlers became named functions. CSP now `script-src 'self'` (no unsafe-inline).
- Browser checks (real Chromium, fresh server each): `csp_sweep.js` all pass (25 owner + 26 admin pages, ~1,800 actions, 0 violations); carbon_factors, performance_page, hazard_layers, risk_matrix, connected_building, xss_tariff all pass. CI on `6f8f5d8` (runs 74, 75) green including the container smoke step.
- Not covered by browser clicks: handlers that were not exercised by the six functional tests only have their form and allow-list membership checked, not their behaviour.
- Full suites after the strict-CSP change (clean runs): PostgreSQL 143 passed; SQLite 141 passed, 2 skipped. An earlier run failed 7 tests that looked for screen text in the page HTML; that text now lives in `/static/ui.js`, so those tests read the page plus its script and stylesheet (same assertions). No other test failed.

## 2026-12-14 — Finalisation pass

- IGBC accounting re-checked against the live ratings page: every linked rating page maps to a coverage row (36 page links, 28 loaded, 8 without a public guide); all 42 IGBC framework files trace to a page.
- Wrote `docs/FINAL_REPORT.md`, refreshed `docs/REMAINING_GAPS.md`, README status badge changed from "in development" to "release candidate" (not production-ready; see the report).

## 2026-12-25 — Stage 2 start: dashboard

- Added `GET /dashboard/environment` and the dashboard "Environmental intelligence" panel: coverage meters and a per-building table (site, climate risk, energy, water, operational and embodied carbon, next step). Missing values show as missing.
- Added site boundary entry (latitude, longitude per line) on the Map page; the API existed, the screen did not.
- Added `docs/STAGE2_GEOSPATIAL_PLAN.md`. Bhuvan/NRSC services not yet checked (hosts not reachable from the session).

- Added the Bhuvan land-cover connector (`app/bhuvan.py`, table `land_cover`, migration 0048, checked on PostgreSQL: upgrade, `alembic check`, downgrade, upgrade), the Map page card, the dashboard "Surroundings" column and the passport field. No real token has been used.

- Bhuvan point and district lookups added (API, `GET /bhuvan/districts`, Map page). Point and district results are kept out of the "surroundings" figures on the dashboard and passport. Checked from the browser against the live service with a demo building; tokens not stored or logged.

- Added the Digital Building Passport PDF (`GET /buildings/{id}/passport.pdf`, button on the building profile; "not recorded" and "not assessed" are printed as such) and GeoJSON/KML loading for site boundaries (read in the browser).

- Added whole-life carbon on the Carbon page (`GET /buildings/{id}/whole-life`): recorded embodied stages plus a user-confirmed one-year operational figure times a user-entered lifetime; unrecorded stages are listed as missing. New calculator results now store their stage split.
