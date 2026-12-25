# Execution log

Dated record of work, test results and bugs found, oldest first. Current status is in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md). "PG" means the full suite on PostgreSQL 16 under the restricted role with row-level security.

## 2026-12-12 and 2026-12-13: core platform (migrations 0001-0035)
- Built the core certification flow, registry, evidence store, row-level security, sign-in security, meters and feeds, indoor environment, workflow, e-mail and scheduler, framework addenda, SSO, retention, signing, object storage, construction, surveys, fees, finance, marketplace, tenant portal, twin and IFC import.
- Loaded GRIHA V.2019, IGBC, ECBC 2017 and LEED v4.1 definitions from public publisher documents.
- The remote repository uses the SHA-256 object format, so the local repository was recreated as SHA-256 to push.
- Bugs found and fixed: application endpoints did not check the caller's organisation; a row-level policy let the public verify role read evidence; unordered credit and assessment rows on PostgreSQL; the Notifications tab crashed for every role.
- Results: PG 103 (migrations through 0032), then 115 and 116 (through 0035).

## Framework lifecycle, import, registration and document intelligence (0036-0039)
- Lifecycle states, provenance and validation records, category caps; applications limited to validated versions.
- CSV/Excel/JSON framework import with dry run, credit metadata, version comparison, methodology stamp on scores, reasons required for rejections and reductions, approver separation of duties.
- Organisation profile and verification, feasibility (indicative), evidence checks, stored text extraction with suggestions a person accepts or rejects. No OCR.
- PostgreSQL found a row-level defect on organisation profile edits (fixed in 0039).

## Emission-factor governance (0040-0041)
- New factors are drafts; only approved factors are used; approval needs a source. No factor values ship.
- 0040 had marked every existing factor approved by default; 0041 converts factors with no approver to "legacy" (history kept, unusable until approved). Checked on a fresh PostgreSQL database by upgrade, downgrade and drift check.
- CI failures traced to the SHA-256 checkout (fixed with a custom step) and to the restricted role having no password on the CI server.

## Performance, materials, hazards, climate, connected buildings, AI (0042-0047)
- Energy and water baselines and performance (not weather-normalised); EPD coverage, strict waste diversion, net-zero data quality.
- Hazard layers and screening; Open-Meteo and NASA POWER connectors (**response parsers never verified against the live services**); 4x4 climate risk matrix.
- BMS point mapping, `scripts/bacnet_gateway.py` (**never run against a real device**), connectivity health. Modbus has a mapping record but no reader.
- Provider-neutral AI layer with usage log; the LongCat endpoint is **unverified**.
- Bugs found and fixed: closure-name collisions (`PF`, `BM`) broke the portfolio and benchmark modules; non-numeric GeoJSON coordinates caused a 500; the first AI usage policy refused owners on PostgreSQL only.
- Results: PG 130 and SQLite 128 + 2 skipped (`bb7e386`), PG 133 and SQLite 131 + 2 (`0d7dee5`), PG 135 and SQLite 134 + 2 (`89c9132`).

## 2026-12-14: more IGBC ratings
- Loaded Green Hotels (pilot) and NEST Self-developed Tenements. The tenements checklist prints 35 points but its items add to 36 (recorded, unresolved). Totals: 52 versions, 10 validated, 40 under validation, 2 imported.
- Results on `84b98f1`: PG 136; SQLite 134 + 2 skipped.

## 2026-12-14: security hardening
- Route inventory, cross-tenant read sweep, row-level catalogue check, `pip-audit`, `bandit`, secret scan. Fixed stored XSS, exposed `/openapi.json`, missing security headers and body limit, optional bootstrap token, SSO private-address check ([details](SECURITY_REVIEW.md)).
- Six write endpoints never ran their ownership check (it followed a `raise` on the same line); fixed with regression tests. MFA became the production default for admin, authority and assessor.
- Strict content security policy (no inline script); seven browser scripts in `tests/ui/` passed, including a sweep of every page.
- Each new migration up to 0047 had been upgraded, downgraded, upgraded and drift-checked on a fresh PostgreSQL database. One dump and restore of a small test database preserved row counts and row-level policies (`scripts/backup_restore_check.sh`).
- Results after the strict policy: PG 143; SQLite 141 + 2 skipped. CI green on `6f8f5d8`.

## 2026-12-25: dashboard, surroundings, passport, whole-life carbon
- Environmental intelligence dashboard panel; site boundary entry by typed corner points.
- Bhuvan land-cover connector and point and district lookups (0048; upgrade, drift check, downgrade and upgrade on PostgreSQL), later checked from the browser against the live service with a demo building. Tokens were not stored or logged.
- Passport PDF and whole-life carbon view. An earlier note that GeoJSON/KML boundary files can be loaded was wrong: no such code is in the repository.
- Server audit fixes (`adf462c`). CI run 80 on it: PostgreSQL job 189 passed, Docker job passed, SQLite job failed at `pip-audit` (`pillow` 13.0.0, CVE-2026-137940), as in runs 78 and 79.
- Local SQLite run: 187 passed, 2 skipped.

## 2026-12-25: documentation cleanup
- Final report, test report and remaining gaps merged into the status document; the Stage 2 geospatial plan into the data-source notes; registers regenerated from `data/frameworks/`.

- 25 Dec: parallel agents (integrity, deployment, clean-up, new features, portal fixes) stopped part-way on a usage limit. Their partial work was checked and kept: certification plan screen (work plan, target-rating gap, document checklist; migration 0049) linked into the portal, some integrity fixes, deployment files (preflight, start script, locked requirements, log redaction) and merged status documents. Unfinished: the rest of the integrity review, the go-live checklist, removal of code bloat and the rest of the portal review findings.
- 25 Dec: ran the production compose stack locally (DOMAIN=localhost, ClamAV included, scanning not required): `smoke_test.py --full --expect-scanner` passed every check, and backup/restore matched (row counts, 88 RLS tables, 322 policies, revision 0049). Added the go-live checklist. Not run: a public domain with a public TLS certificate, e-mail, signing keys, load.
