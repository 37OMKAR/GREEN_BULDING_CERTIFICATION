# Remaining gaps

Ordered by priority. BLOCKED items need something only the owner can supply.

1. **Framework validation (critical for certification use).** Independent credit-by-credit verification of the seven LEED adaptations, GRIHA criteria 6/13/17, ECBC limits, IGBC Logistics, Net Zero Energy thresholds. Needs the full publisher documents (some IGBC guides are gated; request from IGBC). BLOCKED/VALIDATION REQUIRED.
2. **Net Zero Water ratio-based rating** and any metric-driven rating method (needs application-level metric inputs plus a ratio rule type). NOT IMPLEMENTED.
3. **Security review** of every route (IDOR, SSRF, upload, path traversal), restricted-DB-role verification in the production compose file, expanded cross-tenant tests. PARTIAL.
4. **Docker build and a restore test** (no Docker daemon available in the cloud session; run on the target host). NOT DONE.
5. **Full UI interaction tests** (forms and buttons, not only tab navigation) for every role. PARTIAL.
6. **Phase 2-7 functionality** listed in the brief that is not yet built: CSV/Excel framework import and comparison, approval hierarchy, building wizard drafts and passport completion, feasibility screening, OCR, AI evidence mapping, LongCat provider, emission-factor registry, EPD verification, satellite/climate data connectors and zonal statistics, adaptation planner, 3D twin, payment gateway, SAML/SCIM.
7. **External dependencies (BLOCKED):** production host (VPS/Docker), SMTP, CA-issued signing certificate, S3 credentials if used, LongCat API key, satellite/geospatial service credentials, payment gateway credentials, agreements with IGBC, GRIHA Council and USGBC to issue ratings under their names.
8. Per-credit source page references; publication years for several IGBC guides.
