# Test report

Latest runs on this build (framework lifecycle phase):
- SQLite: 117 passed, 2 skipped.
- PostgreSQL (restricted role, RLS): run started after the SQLite pass; result recorded in EXECUTION_LOG.md when it finishes.
- Migration 0036 upgrade/downgrade/upgrade and `alembic check` on PostgreSQL: clean.
- Not run: Docker build, production-config checks, form-level browser interaction tests.
