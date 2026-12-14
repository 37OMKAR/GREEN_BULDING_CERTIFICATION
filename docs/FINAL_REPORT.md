# Final report (release candidate)

Dated 2026-12-14. Branch `claude/gallant-shannon-otwrcn`. **This is a feature-complete candidate for evaluation, not a production release.** It is not an official certification system: the IGBC, GRIHA, ECBC and LEED frameworks are platform-supported definitions for self-assessment and review workflow, with no agreement with the publishers.

## What exists (counted from the repository, not estimated)

- A FastAPI + SQLAlchemy application with 47 Alembic migrations, a single-page portal, public verification, tenant and survey pages, a scheduler, object storage, a malware-scan hook, PKI-signed certificates and OIDC single sign-on.
- 87 database tables; 86 have row-level security enabled (all except `alembic_version`), and the application connects as a restricted role.
- 52 framework definitions in `data/frameworks/`: 42 IGBC, 8 LEED v4.1, 1 GRIHA, 1 ECBC. **10 validated, 40 under validation, 2 imported only.** Under-validation means totals and structure were checked against the guide, not each requirement's wording.
- Modules: certification workflow and evidence, document intelligence, energy and water, materials and waste, carbon, net zero, climate hazard and risk matrix, resilience, connected buildings (BMS points and gateway), benchmarking, portfolio, finance and marketplace records, administration. See `docs/FEATURE_COVERAGE.md` for the line-by-line list and `docs/IMPLEMENTATION_STATUS.md` for status by part.

## IGBC accounting (confirmed against igbc.in on 2026-12-14)

Every rating page linked from `https://igbc.in/igbcratingsystems` (36 page links, some duplicates) was mapped by program: **28 pages are loaded, 8 are not**, and no page is unmapped. All 42 IGBC framework files trace to a rating page.

Not loaded, because the rating's page links no public guide and the publisher's checklist is needed: Green Cities, Green Existing Cities, Green Hill Habitat, Green Mass Rapid Transit System, Green Existing MRTS, Green Railway Stations, Green High Speed Rail, Green Schools. NESTPLUS is loaded as imported only (per-parameter points are not published). Details: `docs/IGBC_COVERAGE.md`.

## Verified

| Check | Result |
|---|---|
| Full test suite, PostgreSQL 16 with row-level security | 143 passed |
| Full test suite, SQLite | 141 passed, 2 skipped |
| CI (sqlite, postgres, docker jobs, dependency audit, container smoke) | green on `6f8f5d8`; the run for the latest commit is recorded in `docs/EXECUTION_LOG.md` |
| Real-browser tests | seven scripts pass against the strict CSP (every page swept) |
| Migrations | upgrade/downgrade/upgrade and `alembic check` clean through 0047 |
| Backup and restore | one dump and restore on a small test database: identical row counts, RLS and policies preserved |
| Dependencies | `pip-audit` clean on both requirements files |

## Security state

First hardening pass complete (`docs/SECURITY_REVIEW.md`): a real authorisation bug in six write endpoints was found and fixed; stored XSS fixed; strict CSP (no inline script); headers, body limit, rate limit, bootstrap token, SSO private-address refusal, MFA default for privileged roles in production. **Not done:** external penetration test, Docker image vulnerability scan, proof of write-side isolation for every route.

## Not verified at all

Open-Meteo and NASA POWER parsers against the live services; the BACnet gateway on real devices; the LongCat/Unsloth endpoint; SMTP, ClamAV, S3 and OIDC providers; the full production compose stack; any load or failover behaviour; requirement-level correctness of the 40 under-validation frameworks.

## What blocks go-live (needs the owner)

A Linux host or VPS with Docker (shared hosting cannot run it), DNS, SMTP, a CA-issued signing certificate, secrets in the environment, publisher guides for the 8 missing IGBC ratings, validation of the frameworks you intend to certify against, agreements with the framework owners if official use is wanted, a restore rehearsal with real data, and an independent security review. The go-live checklist is in `docs/DEPLOYMENT_RUNBOOK.md`.
