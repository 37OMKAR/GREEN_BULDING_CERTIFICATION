# Security review

**Status: Phase 8 first pass done; NOT a complete or independent review. No claim of "no critical issues" is made.** Nothing here replaces a penetration test by a third party.

Dated 2026-12-14. Everything below was checked in this repository; what was run is stated, and what was not run is listed at the end.

## What was reviewed and what was found

| Area | Method | Result |
|---|---|---|
| Unauthenticated routes | Enumerated all 356 registered routes with their dependencies; 28 have no sign-in dependency | All 28 are intended public endpoints: health, login/MFA/SSO, password reset and invite, public certificate verification, ingest (key-authenticated), survey/tenant token pages, the UI shell, API docs. |
| API schema exposure | Code review | **Fixed.** In production `/docs` was already off but `/openapi.json` still listed every route; it is now off too. |
| Security headers | Code review + test | **Added** Content-Security-Policy (`default-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`, `base-uri 'none'`), Permissions-Policy, Cross-Origin-Opener-Policy, `Cache-Control: no-store` on JSON, HSTS when served over https. Already present: nosniff, X-Frame-Options, Referrer-Policy. **Limit:** the portal page uses inline script and style, so the CSP keeps `'unsafe-inline'` for script and style until the page is split into files; it therefore gives clickjacking, framing, plugin and exfiltration-target protection but is not a strong XSS mitigation yet. |
| Request size | Code review | **Added** a body-size limit (`MAX_BODY_BYTES`, default 20 MiB) that rejects a declared oversize body with 413. A request without Content-Length is not measured by the app; the reverse proxy (Caddy in the compose file) must cap bodies as well. |
| Rate limiting | Code review | The in-process limiter was off unless `RATE_LIMIT_PER_MIN` was set and its table never shrank. **Fixed:** defaults to 600/min in production, and idle keys are dropped. It is still per worker; login lockout is database-backed and shared. |
| First-run takeover | Code review | `POST /bootstrap` is open until the first user exists. **Added** optional `BOOTSTRAP_TOKEN` (header `X-Bootstrap-Token`); when set it is required. Recommended in production. |
| SSRF | Reviewed every outbound HTTP call (assistant, climate data, weather, SSO) | Endpoints for the first three come from environment settings, not users. The SSO issuer is administrator-supplied: it already had to be https; **added** refusal of localhost, internal-only names and literal private/loopback/link-local IPs (override `SSO_ALLOW_PRIVATE=1`). Redirects are already off. **Limit:** DNS names are not resolved, so DNS rebinding to a private address is not blocked here; use network egress rules as well. |
| Cross-tenant reads (IDOR) | Automated sweep: every GET route with an id, called by a user of another organisation, on SQLite and on PostgreSQL (`test_phase8_cross_tenant_read_sweep`, 135 routes) | No other organisation's data returned. The only 200 answers are listed in the test: shared catalogues, the caller's own data, the UI shell. A new route that answers 200 fails the test until it is reviewed. |
| Role checks on writes | Static audit of every POST/PUT/PATCH/DELETE route outside the public set (26 without a literal `need(...)` in the handler) | All 26 read: self-service (logout, sessions, MFA, notification preferences) or delegating to helpers that enforce role and ownership (`cert_action` requires the authority role; `get_app`, `get_meter`, `get_sensor`, `team_building` check ownership). No unguarded write found. A name-based audit, not a proof. |
| MFA | Code review | Enforcement for configured roles already existed (an unenrolled user is limited to `/mfa/setup`) and the production compose file sets admin, authority and assessor. **Added** the same default in code when `APP_ENV=production` and `REQUIRE_MFA_ROLES` is unset; an explicit empty value turns it off. |
| Cross-tenant writes | Two sweeps with DELETE/POST/PUT/PATCH from another organisation (run once, not kept): empty bodies (152 routes; 103 answered 422 before any permission check) and then bodies generated from each route's request schema (149 routes: 78 404, 49 403, 16 422, 5 200) | **Found and fixed a real bug.** In `POST /applications`, `/calculations`, `/carbon/operational`, `/carbon/embodied`, `/energy/savings` and `/inspections` the ownership check sat on the same line as the not-found `raise` (`if not b: raise ...; own(s, u, b)`), so it never ran. On SQLite (no row-level security) any owner or consultant could act on any organisation's building. On PostgreSQL, RLS hid other organisations' buildings (404), but a **view-only project-team member from another organisation could still write** (reproduced: 200 on the old code), so the view-only restriction was bypassable in production. Now fixed; `test_phase8_building_ownership_enforced_on_writes` (outsider 404, view-only 403, contribute not blocked, on all six; fails on the old code on both databases) and `test_phase8_no_unreachable_statements_after_raise_or_return` (scans all of `app/`, finds none) keep it fixed. The other 200 answers were own-data or stateless routes (`/buildings`, `/campuses`, `/feasibility`, logout, MFA set-up, notification preferences). **Limit:** many of the 404s may be nonexistent ids rather than permission checks, and 16 routes still answered 422, so write-side isolation is improved but not proven for every route. A static audit of the 24 endpoints that take a building id without the usual helper names found no further missing ownership check (admin-only, oversight-only, token-based or differently named helpers). |
| Row-level security | Queried the PostgreSQL catalogue | 86 of 87 tables have RLS enabled; the exception is `alembic_version`. The application connects as a non-owner role, so RLS applies to it. |
| Stored XSS in the portal | Scanned the portal for unescaped fields in HTML strings | **Fixed one:** time-of-use period names and slab values on the Meters page were inserted unescaped. A browser test (`tests/ui/xss_tariff.js`) stores a name containing an `<img onerror>` tag; against the old page it fails 4 checks, against the fixed page it passes. The scan was a pattern search, not a proof that no other unescaped field exists. |
| CSRF | Code review | No cookies are set; the token is sent in the Authorization header and kept in memory, so cookie-based CSRF does not apply. |
| File upload and storage | Code review | Objects are named by the SHA-256 of their content (client filenames never reach the file system or bucket), ids are validated as 64 hex characters, content is integrity-checked on read, type is sniffed from magic bytes, size is capped. No path traversal found. |
| Password reset and invites | Code review | Single-use hashed tokens, 1-hour life, 3 links/hour/user, same answer whether or not the account exists, link built from `PUBLIC_BASE_URL` (no Host-header poisoning). |
| Secrets in the repository | `git grep` for key patterns and literals; history check for `.env`, key and database files | None found. The development compose file has `change-me` placeholders and must not be used in production (the production compose and `APP_ENV=production` checks refuse weak settings). Signing keys are git-ignored. |
| Dependencies | `pip-audit` on `requirements.txt` and `requirements-dev.txt` against PyPI advisories | No known vulnerabilities on 2026-12-14. **Added** to CI so it keeps being checked. This covers Python packages only, not the base images or system packages. |

## Tests added

- `test_phase8_security_headers_limits_and_bootstrap_token` (headers, HSTS, 413, bootstrap token, production hides the schema)
- `test_phase8_sso_issuer_refuses_private_addresses`
- `test_phase8_mfa_roles_default_in_production`
- `test_phase8_cross_tenant_read_sweep`
- `test_phase8_building_ownership_enforced_on_writes`
- `test_phase8_no_unreachable_statements_after_raise_or_return`
- `tests/ui/xss_tariff.js` (real browser)

## Not done

- No third-party penetration test, no dynamic scanner (e.g. ZAP), no fuzzing.
- Write-side isolation is not proven for every route (see the cross-tenant writes row).
- Docker images were not vulnerability-scanned. The image is built in CI and a smoke step checks it starts, runs as non-root and carries no secrets; the full compose stack has not been run. A `.dockerignore` now keeps local databases, uploads, keys and `.git` out of any local build. The app container trusts forwarded headers from any source (`--forwarded-allow-ips=*`), which is only safe because the production compose file publishes just Caddy's ports.
- No review of the BACnet gateway against real devices, nor of the third-party services' own security.
- CSP still allows inline script/style (see above).
- Per-user rate limits are per worker, not shared.
- Backup and restore was demonstrated once on a small test database only (`docs/BACKUP_AND_RESTORE.md`), not on a production host.
