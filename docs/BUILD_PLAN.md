# Build plan and progress tracker

Living file. **Update the checkboxes after every work step** so context is never lost. Requirement IDs refer to [PRD.md](PRD.md). What is built is listed in [FEATURE_COVERAGE.md](FEATURE_COVERAGE.md); dated results are in [EXECUTION_LOG.md](EXECUTION_LOG.md).

## Stack
- Python 3.13, FastAPI, SQLAlchemy 2, Alembic. PostgreSQL in production (`DATABASE_URL`); SQLite for development and tests, which creates its tables itself.
- Code in `app/`, tests in `tests/`, framework definitions in `data/frameworks/`. Run `uvicorn app.main:app --reload`; test with `pytest -q`.
- `data/sample_framework.json` is **sample data only**, not real IGBC, GRIHA or LEED content.

## Architecture decisions
1. Frameworks, versions, credits and rules are data rows. Published versions are immutable (FWK-003).
2. Scores are computed from rules and accepted evidence and stored as append-only versions (SCR-006/008).
3. The audit log is append-only, enforced by a database trigger on PostgreSQL (ADM-001/003).
4. Evidence files are hashed (SHA-256) and versioned, never overwritten (EVD-005/006).
5. Sign-in uses passwords or OpenID Connect, signed tokens and server-side sessions. The `X-User` header works only with `ALLOW_DEV_HEADER=1` (tests).
6. In PostgreSQL, row-level security is enabled on every application table and the app connects as the restricted `gb_app` role.
7. Custom roles can only remove capabilities from a base role, never add them.
8. Every schema change ships as an Alembic revision.

## Done
- [x] Core: organisations, users, roles, building registry and passport, framework library, scoring, evidence, applications, observations, certificates and public verification, audit log, calculators (migrations 0001-0006)
- [x] Row-level security, MFA, session revocation, lockout and request limit (0007-0008)
- [x] Meters, BMS/IoT ingestion, alerts, operations reports, bills and tariffs, indoor environment (0009-0014)
- [x] Appeals, conflict declarations, SLA timers, project teams, four more roles, e-mail and scheduler (0015-0017)
- [x] Water and waste, materials and net zero, framework addenda, single sign-on, retention and erasure, signed certificates, object storage and malware scanning (0018-0023)
- [x] Construction, conditional credits, surveys, recommendations, fees, resilience, carbon targets, finance and marketplace, mail templates, custom roles, tenant portal; benchmarking, assistant, twin, IFC floor import, maps (0024-0035)
- [x] Framework lifecycle and provenance, framework import, organisation profile, document text extraction, emission-factor approval, performance baselines, hazard layers, climate data, risk matrix, BMS points, AI usage log, land cover (0036-0048)
- [x] Strict content security policy and a first security pass ([SECURITY_REVIEW.md](SECURITY_REVIEW.md))

## Open
- [ ] Requirement-level validation of the under-validation frameworks; load the missing IGBC ratings, LEED O+M, ID+C, Homes, Cities and v5 (needs publisher documents)
- [ ] Ratio-based rating (IGBC Net Zero Water)
- [ ] Multi-level approval hierarchy and escalation
- [ ] Saved drafts in building registration; a per-credit evidence checklist defined by the framework
- [ ] OCR for scanned evidence and bills; model-based document mapping
- [ ] Weather-normalised figures on the Energy and water performance page; local-time day boundaries for meter data
- [ ] 3D/BIM geometry, ERP connectors, native or offline app, payment gateway and subscriptions, SAML/SCIM, raster satellite analysis
- [ ] Minimum password length is not applied to the first administrator or to users an administrator creates
- [ ] The database policy lets a user update their own `users` row; role changes are blocked only in application code
- [ ] Database hardening: CHECK constraints on status and role values, timestamps with a time zone, review of foreign-key and audit-time indexes
- [ ] External penetration test, image vulnerability scan, compose stack on a real host, restore rehearsal
- [ ] Browser tests in CI

## Real framework content
Definitions were transcribed or extracted from public publisher documents (see the [source register](FRAMEWORK_SOURCE_REGISTER.md)). Only credit names, points, mandatory flags and thresholds are encoded; requirement wording and calculation methods belong to the publishers (copyright). Running certification under a rating body's name needs an agreement with it. `python scripts/load_frameworks.py <url> <admin email> <password>` loads them into a running instance as drafts; add `--publish` to publish them.
