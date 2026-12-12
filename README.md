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
