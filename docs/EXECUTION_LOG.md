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

## Phase 3 (continued): registration, feasibility, evidence intelligence
- Org registration profile + verification (`/orgs/{id}/profile`, `/verify`), migration 0038; owners/consultants may edit their own org under RLS (policy changed in 0039).
- `/feasibility` (indicative only), `/applications/{id}/evidence-checks` (advisory consistency checks), UI pages for both plus Organisation.
- Document intelligence: `extractions` table (0039) stores engine, status (extracted/needs_ocr/failed), sha256, text, figures, date candidates and suggestions; suggestions stay `proposed` until a person accepts/rejects; accepting maps the evidence to the credit; no points are ever awarded.
- NOT implemented: OCR (no engine installed, scanned files recorded as `needs_ocr`), confidence scores, page references, LLM-based mapping (suggestions are keyword overlap only).
- Tests: SQLite 121 passed/2 skipped before extraction work; PG found an RLS defect on org profile edit (fixed in 0039); full re-runs pending after this change.

## Phase 4 (started): emission-factor registry governance
- Migration 0040: factor status (draft/approved/retired), source URL, validity dates, scope, approver, supersedes, notes. New factors are drafts; only approved factors can be used in carbon calculations; approval needs a source URL or full citation and retires a superseded factor; duplicates refused; calculation results store factor value and source used.
- The platform ships NO emission-factor values; an administrator must enter them from cited sources.
- Existing tests that created factors now approve them first (behaviour change, not a hidden defect). Targeted tests pass; full SQLite/PG re-runs pending.
