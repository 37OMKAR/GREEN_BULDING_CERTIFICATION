# Green Building Certification Platform
Phase 1 prototype. See `docs/PRD.md` (requirements) and `docs/BUILD_PLAN.md` (progress tracker, read first).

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

## Authentication settings
`APP_SECRET` (required in production), `MFA_ENC_KEY` (Fernet key for TOTP secrets, optional), `REQUIRE_MFA_ROLES` (comma list, e.g. `admin,assessor`),
`TOKEN_TTL_SECONDS` (3600), `SESSION_MAX_SECONDS` (43200), `LOGIN_MAX_FAILURES` (5), `LOGIN_LOCK_MINUTES` (15), `RATE_LIMIT_PER_MIN` (0 = off, per process),
`MIN_PASSWORD_LENGTH` (10, applied on password change), `TRUST_PROXY=1` behind a reverse proxy.
