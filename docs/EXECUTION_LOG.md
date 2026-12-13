# Execution log

## Session checkpoint (continues from earlier sessions in the same project)
- Earlier: platform built through updates 1-10 (team notifications, mail templates, custom roles, MQTT, weather, extraction, forecast, tenant portal, twin, IFC), real GRIHA/IGBC/ECBC/LEED frameworks, GRIHA mandatory appraisals, audit fixes (Notifications crash, assessor/reviewer portfolio access), 22 further IGBC frameworks, 7 LEED adaptations.
- This phase (Phase 1): framework lifecycle states, provenance and validation records (migration 0036), declarative category caps, applications limited to validated versions, 37 versions published with real statuses, lifecycle endpoint with validation gate, integrity endpoint, UI lifecycle chips, docs (validation report, source register, status, gaps).
- Not started: Phases 2-8 beyond what already existed (see IMPLEMENTATION_STATUS.md).
- Resume from: `docs/REMAINING_GAPS.md` item 1-3, then Phase 2.

## Phase 2 (in progress)
- Done: framework import from CSV / Excel / JSON with dry-run report (`app/fwimport.py`, `POST /frameworks/import`), credit metadata (migration 0037, `credits.meta`), framework comparison (`GET /framework-versions/{a}/compare/{b}`), methodology stamp on stored scores, approval blocked for suspended versions, approver separation of duties, written reason required for rejections and downward adjustments.
- Tests: `test_framework_import_dry_run_compare_and_meta`, `test_score_records_methodology_and_suspension_blocks_approval`. SQLite full run in progress at commit time; PostgreSQL last full run 119 passed (before these changes).
- Not done: configurable multi-level approval hierarchy, bulk update, migration impact preview UI, evidence-requirement enforcement from credit metadata.
