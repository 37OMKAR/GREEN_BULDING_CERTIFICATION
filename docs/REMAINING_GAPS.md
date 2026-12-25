# Remaining gaps

Ordered by priority. BLOCKED items need something only the owner can supply.

1. **Framework validation (critical for certification use).** Independent credit-by-credit verification of the seven LEED adaptations, GRIHA criteria 6/13/17, ECBC limits, IGBC Logistics, Net Zero Energy thresholds. Needs the full publisher documents (some IGBC guides are gated; request from IGBC). BLOCKED/VALIDATION REQUIRED.
2. **Net Zero Water ratio-based rating** and any metric-driven rating method (needs application-level metric inputs plus a ratio rule type). NOT IMPLEMENTED.
3. **Security review.** First pass done (see `docs/SECURITY_REVIEW.md`): route inventory, cross-tenant read sweep, six write endpoints whose ownership check never ran were fixed, strict CSP, headers, limits, SSRF guard, `pip-audit`, `bandit`. STILL OPEN: external penetration test, Docker image vulnerability scan, write-side isolation proof for every route, restricted-role check in the production compose file on a real host. PARTIAL.
4. **Docker and restore.** The image builds in CI and a smoke step starts it, checks `/healthz`, a non-root user and the absence of secrets; a dump/restore was demonstrated once on a small test database (`docs/BACKUP_AND_RESTORE.md`). STILL OPEN: the full compose stack (PostgreSQL, ClamAV, Caddy) has not been run anywhere, and restore time and data-loss window have not been measured with real data or on the target host.
5. **Full UI interaction tests** for every role. PARTIAL: seven real-browser scripts exist (`tests/ui/`), including a sweep of every page for CSP violations and unparsed actions, but most buttons and forms are not clicked by any test and the browser scripts do not run in CI.
6. **Phase 2-7 functionality** listed in the brief that is not yet built: multi-level approval hierarchy, saved drafts in a building wizard, OCR, an external EPD-registry check (catalogue states exist), raster satellite data and zonal statistics, a 3D/BIM twin, payment gateway, SAML/SCIM. Built, with limits: CSV/Excel/JSON framework import and version comparison; feasibility screening (indicative only); evidence-to-credit suggestions (word overlap, a person decides); LongCat provider (not verified against the service); Open-Meteo and NASA POWER connectors (tested with fixtures only) and Bhuvan land cover (terms of use not verified); adaptation actions; a schematic (not 3D) operational twin; building passport.
7. **External dependencies (BLOCKED):** production host (VPS/Docker), SMTP, CA-issued signing certificate, S3 credentials if used, LongCat API key, satellite/geospatial service credentials, payment gateway credentials, agreements with IGBC, GRIHA Council and USGBC to issue ratings under their names.
8. Per-credit source page references; publication years for several IGBC guides.


## Emission factors (Phase 4)
- Governance implemented (migrations 0040, 0041): drafts, approval with citation + https URL + scope + validity start, history, supersession, retirement, validity-window enforcement, scope consistency, legacy rows kept but unusable until approved. Embodied carbon accepts registry factors (scope 3); manually typed factors are still allowed but flagged unverified.
- Still open: no factor VALUES are shipped (an administrator must enter them from cited sources); no second-person approval; manual embodied factors are not yet blocked; no EPD-registry verification; no unit-conversion check between factor unit and meter unit.

## CI
- Repository uses the SHA-256 git object format; actions/checkout cannot fetch such ids. CI uses a custom checkout step that verifies the exact triggering commit. Moving the repository to SHA-1 would let the standard action work again but means recreating history.
