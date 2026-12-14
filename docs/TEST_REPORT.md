# Test report

Figures below are from runs on this repository's own test suites. Each line says what was run; nothing is claimed beyond that.

## Latest full runs (2026-12-14, after the strict content security policy)

| Suite | Result | Notes |
|---|---|---|
| `pytest tests` on PostgreSQL 16 (restricted role `gb_app`, row-level security, schema built by the real migrations) | **143 passed** | 5 min 37 s |
| `pytest tests` on SQLite | **141 passed, 2 skipped** | 2 min 31 s; the skipped tests need PostgreSQL features |
| GitHub Actions CI (sqlite, postgres, docker jobs + dependency audit) | **green** on `cd72da1` (run 68) and `b6c4dce` (run 69) | includes the new pip-audit step |

Earlier clean runs: 136 passed (PostgreSQL) and 134 passed + 2 skipped (SQLite) on commit `84b98f1`.

## Browser tests (real Chromium, Playwright, against a local server with seeded demo data)

`tests/ui/carbon_factors.js`, `performance_page.js`, `hazard_layers.js`, `risk_matrix.js`, `connected_building.js`, `xss_tariff.js`, and `csp_sweep.js` (every page under the strict content security policy). Each must be run once against a freshly reset server; a second run on dirty state gives false failures. Last clean runs: all passed (xss_tariff: 5 checks pass on the fixed page and 4 fail on the old one).

## Migrations

Upgrade, downgrade and upgrade again plus `alembic check` were run on a fresh PostgreSQL database for each new migration through 0047; all clean.

## Security checks run

See `docs/SECURITY_REVIEW.md`: route inventory, cross-tenant read sweep (test kept), RLS catalogue check, `pip-audit`, `bandit`, secret scan.

## Known gaps in testing

- The Docker image is built in CI on every push; a CI step now also starts it, checks `/healthz`, a non-root user and the absence of secrets/test files (result in `docs/EXECUTION_LOG.md` once CI has run). The production compose stack (PostgreSQL, ClamAV, Caddy) has not been run anywhere.
- No load, soak or failover testing.
- External services were never called live: Open-Meteo and NASA POWER parsers, the BACnet gateway (no real devices), the LongCat endpoint, SMTP, ClamAV, S3, OIDC providers.
- Browser tests cover specific pages, not every form.
- Requirement-level correctness of the 40 under-validation framework definitions is not tested; the tests check structure and totals only.
