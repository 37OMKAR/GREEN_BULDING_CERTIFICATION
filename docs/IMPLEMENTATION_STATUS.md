# Implementation status

As of 2026-12-25: **a release candidate for evaluation, not production-ready, and not an official certification system.** The IGBC, GRIHA, ECBC and LEED frameworks are platform-supported definitions for self-assessment and review, with no agreement with the publishers.

The feature-by-feature list is in [FEATURE_COVERAGE.md](FEATURE_COVERAGE.md).

## What is in the repository
Counted at commit `adf462c`.

- A FastAPI and SQLAlchemy application: 360 API routes, 87 database tables, 48 Alembic migrations, a portal of 25 pages (26 for administrators), public certificate verification, survey and tenant pages, a scheduler, object storage, malware scanning, signed certificates and OpenID Connect sign-on.
- Row-level security on every application table in PostgreSQL; the application connects as a restricted role.
- 52 framework definitions (42 IGBC, 8 LEED v4.1, 1 GRIHA, 1 ECBC): 10 validated, 40 under validation, 2 imported only. "Validated" means the structure was checked (names, points, mandatory flags, thresholds), not the requirement wording. See the [validation report](FRAMEWORK_VALIDATION_REPORT.md) and [IGBC coverage](IGBC_COVERAGE.md).

## What was checked
| Check | Result |
|---|---|
| Test suite (189 tests), PostgreSQL 16 with row-level security | 189 passed (CI run 80, commit `adf462c`) |
| Test suite, SQLite | 187 passed, 2 skipped that need PostgreSQL (2026-12-25) |
| Migrations | Each one upgraded, downgraded and drift-checked on PostgreSQL; CI repeats this for the latest |
| Docker image | Built and smoke-tested in CI: `/healthz`, non-root user, no secrets (run 80) |
| Dependency audit (`pip-audit`) | **Failing**: `pillow` 13.0.0, CVE-2026-137940, no fixed version listed (runs 78-80) |
| Browser tests (7 Playwright scripts in `tests/ui/`) | All passed on 2026-12-14, before later portal changes; run by hand, each against a freshly reset server |
| Backup and restore | One dump and restore of a small test database: row counts, row-level security and policies preserved ([details](BACKUP_AND_RESTORE.md)) |
| Security | First internal pass only; found and fixed an authorisation bug in six write endpoints and a stored XSS ([review](SECURITY_REVIEW.md)) |

CI has three jobs (SQLite, PostgreSQL, Docker). Because of the audit failure the SQLite job stops before its tests. The repository uses the SHA-256 git object format, which `actions/checkout` cannot fetch, so CI has its own checkout step.

## Not verified
- Open-Meteo and NASA POWER parsers against the live services.
- BACnet gateway and MQTT bridge on real devices or brokers; the LongCat AI endpoint.
- SMTP, ClamAV, S3 and OIDC against real providers.
- The production compose stack (PostgreSQL, ClamAV, Caddy); load and failover behaviour.
- The requirement wording of any framework.
- Bhuvan terms of use.

## Remaining gaps, in priority order
1. **Framework validation.** Credit-by-credit checks of the seven LEED adaptations, GRIHA criteria 6, 13 and 17, ECBC limits, IGBC Logistics and Net Zero Energy thresholds need the full publisher documents (some IGBC guides are gated). Eight IGBC ratings, LEED O+M, ID+C, Homes, Cities and LEED v5 are not loaded. Several IGBC sources lack a publication year, and no credit has a page reference.
2. **Ratio-based rating** (needed by Net Zero Water): application-level metric inputs and a ratio rule type are not built.
3. **Security.** External penetration test, image vulnerability scan, proof of write isolation for every route, the `pillow` advisory above, and the minimum password length, which is not applied to the first administrator or to users an administrator creates.
4. **Operations.** Run the full compose stack, including the restricted database role, on a real host and measure restore time and data loss with real data.
5. **UI tests.** Most buttons and forms are not exercised, and browser tests are not in CI.
6. **Not built:** multi-level approval hierarchy, saved drafts, OCR, model-based document mapping, EPD registry check, raster satellite data, 3D/BIM twin, payment gateway and subscriptions, SAML/SCIM, ERP connectors, native app.
7. **Data controls.** No emission-factor values are shipped; factors need no second approver; manually typed embodied factors are flagged but not blocked; factor units are not checked against meter units; performance figures are not weather-normalised.
8. **Database hardening.** No CHECK constraints on status or role values; timestamps are stored without a time zone.

## Needed from the owner before go-live
- A Linux host or VPS with Docker (shared hosting cannot run this), DNS, SMTP, a CA-issued signing certificate and production secrets; S3, AI, map-data or payment credentials if those are used.
- Publisher guides for the missing IGBC ratings, validation of every framework you intend to certify against, and agreements with the framework owners for official use.
- A restore rehearsal with real data and an independent security review.

The go-live checklist is in [DEPLOYMENT_RUNBOOK.md](DEPLOYMENT_RUNBOOK.md).
