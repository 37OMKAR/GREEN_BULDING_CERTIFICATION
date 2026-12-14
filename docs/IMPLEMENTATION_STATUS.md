# Implementation status

Legend: COMPLETE (implemented and covered by tests) / PARTIAL / NOT IMPLEMENTED / BLOCKED (needs an external input) / VALIDATION REQUIRED. Source of truth is the code and the test suite (`tests/test_e2e.py`, 118 tests); older documents do not override it. This matrix is conservative: a screen or table alone is not counted as complete. Part letters follow the brief.

| Part | Requirement | Status | Where / notes |
|---|---|---|---|
| B | Framework lifecycle (imported / under validation / validated / suspended / superseded), enabled for applications only when validated | COMPLETE | migration 0036; `app/frameworks.py: enabled, integrity`; `PUT /framework-versions/{id}/lifecycle`; test `test_framework_lifecycle_provenance_and_caps` |
| B | All 50 publishable framework versions published into the catalogue with actual status (2 NEST versions imported only) | COMPLETE | `scripts/load_frameworks.py --publish`; `docs/FRAMEWORK_VALIDATION_REPORT.md` (10 validated, 40 under validation) |
| B | Source provenance per version | PARTIAL | `provenance` JSON on each version; no per-credit page references; publication year missing for several IGBC guides |
| B | Village discrepancy stored (source 100, calculated 98) | COMPLETE | `validation` record; blocks validation |
| B | Logistics shared-list question | VALIDATION REQUIRED | needs the full IGBC guide |
| B | Net Zero Energy thresholds | VALIDATION REQUIRED | only Platinum 80 is stated in the available text |
| B | Net Zero Water ratio-based rating | NOT IMPLEMENTED | version cannot award a level or take applications |
| B | IGBC validity assumptions removed | COMPLETE | validity set only where the guide states it |
| B | LEED Location & Transportation cap | COMPLETE | declarative `category_caps` rule in `app/scoring.py` |
| B | LEED seven adaptations verified credit by credit | VALIDATION REQUIRED | automated extraction; totals (110) and NC cross-check only |
| B | GRIHA 24 prerequisites (22 appraisals + criteria 27, 29) | COMPLETE (count asserted); criteria 6, 13, 17 VALIDATION REQUIRED | GRIHA stays under validation |
| B | ECBC numeric limits and tiers | PARTIAL | structure only |
| C | Framework editor, versions, clone, addenda, effective dates, migration preview | COMPLETE (earlier work) | `app/frameworks.py`, `/frameworks*` |
| C | CSV / Excel framework import, bulk update, comparison, import error report | NOT IMPLEMENTED | JSON import only |
| C | Credit metadata (objective, evidence requirements, validation rules, references) | NOT IMPLEMENTED | |
| C | Scoring: prerequisites, paths, conditions, percentile mode, category caps, N/A | COMPLETE | `app/scoring.py` |
| C | Scoring audit report with every input and methodology version | PARTIAL | `app/appreports.py` report exists; methodology-version stamping not complete |
| C | Workflow, appeals, certificates, recertification, SLA | COMPLETE (earlier work) | verify against current tests; configurable multi-level approval hierarchy NOT IMPLEMENTED |
| C | Organisation registration fields, billing profile | PARTIAL | |
| C | Custom roles (restrict-only), RLS, MFA, OIDC SSO | COMPLETE | SAML / SCIM NOT IMPLEMENTED |
| C | Building wizard with drafts, passport, feasibility | PARTIAL / NOT IMPLEMENTED (feasibility) | |
| D | Evidence store, hashing, versions, duplicates, malware scan | COMPLETE | |
| D | Text extraction (PDF/DOCX/XLSX/CSV) | PARTIAL | `app/extract.py`; OCR NOT IMPLEMENTED |
| D | AI evidence mapping with human acceptance | NOT IMPLEMENTED | |
| E | Energy, water, carbon, materials, waste, net-zero modules | PARTIAL | modules exist (`app/netzero.py`, `app/materials.py`, `app/metering.py`, calculators); the full scope listed in the brief (emission-factor registry with provenance, EPD verification, manifests) is not complete |
| F | Map, GeoJSON, climate screening | PARTIAL | `app/geo.py`, `app/resilience.py`; satellite connectors, zonal statistics, PostGIS NOT IMPLEMENTED |
| G | IEQ sensors/surveys, construction inspections, MQTT, twin (schematic), IFC floors | PARTIAL | BACnet only via an MQTT gateway; no 3D |
| H | Anthropic assistant | COMPLETE (optional) | `app/assistant.py`; LongCat provider NOT IMPLEMENTED |
| I | Green finance readiness, marketplace directory, fee schedules and invoices | PARTIAL | payment gateway, subscriptions, reviews NOT IMPLEMENTED |
| J | Security review, monitoring dashboard, cross-tenant tests | PARTIAL | RLS and cross-tenant tests exist; a full route-by-route review has not been done |
| K | Role dashboards, redesigned UI | PARTIAL | click-through of all tabs for three roles shows no JS errors; form-level interaction tests not written |
| L | Docker/Caddy/ClamAV production files | PARTIAL | not built or run in this session (no Docker daemon in the cloud container) |
| L | Production bootstrap without demo data | VALIDATION REQUIRED | check existing first-run behaviour |
| L | Backup and restore demonstrated | NOT IMPLEMENTED (demonstrated) | |

| 4 | Emission-factor registry governance (status, provenance, validity, scope, history, legacy handling) | COMPLETE | migrations 0040-0041; `test_emission_factor_registry_governance`, `test_legacy_factors_stay_visible_but_unusable`; browser test `tests/ui/carbon_factors.js` (16/16) |
| 4 | Embodied carbon from registry factors | COMPLETE (manual factors still allowed, flagged) | `test_embodied_carbon_uses_registry_factors` |
| 3 | Org registration, feasibility, evidence checks, stored document extraction with human-decided suggestions | COMPLETE (no OCR, no LLM mapping, no confidence/page refs) | migrations 0038-0039; tests in TEST_REPORT |
| CI | Checkout of SHA-256 repository | FIXED in workflow (runs 42+ pass checkout) | `.github/workflows/ci.yml` |
