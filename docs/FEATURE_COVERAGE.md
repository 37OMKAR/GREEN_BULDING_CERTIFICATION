# Feature Coverage Audit

Checked against: the original 18-module blueprint, the PRD (`docs/PRD.md`) requirement IDs, and the code actually in `app/` (63 routes, 22 tables, 24 tests; verified by listing the routes, not from memory).
Date: 2026-12-12. Legend: **DONE** = works and is tested. **PARTIAL** = some of it works, gaps listed. **NOT STARTED**.

## Honest summary
- The **core certification path works end to end** and the platform now also covers the data modules: energy, water, waste, carbon (with target and scenarios), IEQ and comfort surveys, climate risk and adaptation, construction monitoring, map views, recommendations, benchmarking, fees/invoices, green finance readiness, a marketplace directory, an optional AI assistant, PKI signatures, SSO, MFA, row-level security, retention and export.
- **Tenant portal** (public per-building page: certification status, optional performance figures, tips, comfort survey link, report/idea form with staff triage) is done.
- **Operational digital twin** (live schematic: floors stacked, sensors placed with latest reading vs comfort band, stale-data detection, alerts, daily energy vs norm, open non-conformances) is done. A 3D/BIM twin is not.
- **Still not built**: 3D/BIM digital twin, native BACnet (only via an MQTT gateway), ERP adapters, BIM geometry (IFC floors/areas/site location import is done), subscriptions and a payment gateway, native/offline mobile app, SAML/SCIM, OCR of scanned documents (text-based PDF/DOCX/XLSX/CSV extraction is done).
- Framework content: **GRIHA 2019, IGBC New Buildings v4.0 (owner and tenant occupied), ECBC 2017 and LEED v4.1 BD+C NC are loaded from the official public documents** (structure, points, thresholds; not the copyrighted requirement text). **LEED v4.1 BD+C New Construction** (110 points, levels 40/50/60/80) is loaded too; other LEED adaptations and LEED v5 are not. See BUILD_PLAN.
- Deployment needs a VPS/Docker host (see `docs/DEPLOY.md`); pre-launch items: SMTP, backups, CA-issued signing certificate, ClamAV/S3 decisions.
- The per-module tables below are the source of truth; the older one-line status table was removed because it had gone stale.

## Detail by module

### 01 Organisation and user management
| Feature | Status | Note |
|---|---|---|
| Organisation registration (ORG-001) | PARTIAL | Name and type only. Missing registration details, address, contacts, org document repository |
| Users and roles (ORG-003) | PARTIAL | Roles: admin, owner, consultant, assessor, reviewer, authority, contractor (site/material/waste evidence, inspections, photos, NC responses), facility_manager (operations data), regulator (read-only across all), investor (read-only on team projects). Single sign-on via OpenID Connect (any compliant provider; Admin tab, callback `PUBLIC_BASE_URL/sso/callback`; privileged roles stay password-only unless explicitly allowed; `SSO_ALLOW_HTTP=1` only for local testing). Role profiles (restrict-only custom roles: a base role minus chosen capabilities, assigned per user; cannot add privileges). Missing: SAML, SCIM provisioning, a profile that grants new permissions |
| Invite flow (ORG-002) | DONE | Admin invites by e-mail (or gets a link when no mail is set up); single-use 72 h link sets the password; forgot/reset password too. Self-service organisation sign-up and SSO not built |
| Login, signed tokens, hashed passwords | DONE | |
| Project teams, assignment/reassignment (ORG-004) | DONE | Per-building team of users from any organisation with view / contribute / manage access; enforced in the app and, on PostgreSQL, by row-level security; members can leave; changes audited. Team members do not yet receive org-wide notifications |
| Tenant isolation (ORG-005) | DONE | App-layer checks plus PostgreSQL row-level security (needs the app to connect as a non-superuser role). SQLite dev mode has app-layer checks only |
| MFA (ORG-006) | DONE | TOTP + recovery codes, optional enforcement per role |
| SSO (ORG-007) | DONE | See users and roles above |
| In-app notifications (ORG-008) | DONE | Notices for assignment, observations, review, rejection, withdrawal, appeals, SLA, certificates, alerts, reports; e-mail copies with retry, per-user opt-out and muting. No unread badge, no SMS/push |
| Subscription management | NOT STARTED | Needs a commercial model from the client; per-application fees exist (see Fees) |
| Token revocation, rate limiting | DONE | Server-side sessions, logout/refresh, lockout (DB-backed), per-process request limiter |

### 02 Building registry and passport
| Feature | Status | Note |
|---|---|---|
| Registration with generated ID (REG-001) | DONE | Duplicate flag included |
| Wizard, drafts (REG-002) | PARTIAL | One long form with validation and a completeness score; no step-by-step wizard or saved drafts (minimal registration can be completed later by editing) |
| Profile fields | DONE | Ownership, developer, address, climate zone, elevation, plot/carpet/basement/floor-wise areas, height, year, occupancy, systems |
| Digital passport (REG-003) | DONE | Profile, performance (latest per indicator, with basis), climate coverage, site area, open non-conformances, applications and certificates |
| Campus, floors hierarchy (REG-004) | DONE | Campuses group buildings; floors with areas |
| Ownership change history (REG-005) | DONE | Admin-only transfer, full history |
| CSV bulk import (REG-006) | DONE | Dry run, row-level errors, 500 rows max |
| Map view (REG-007) | DONE | Map tab: site boundary drawn to scale with climate hazards; no external service needed. Optional street/satellite basemap by setting MAP_TILE_URL (e.g. a `{z}/{x}/{y}` tile server) and MAP_ATTRIBUTION. No in-map boundary drawing or editing (boundary is entered as coordinates) |
| Edit building after creation | DONE | Field-level history; core fields lock during assessment |

### 03 Project lifecycle
| Feature | Status | Note |
|---|---|---|
| Stage field and transitions (LIF-001) | DONE | Four stages, history; moving backwards is admin-only with a reason |
| Basis tags (estimate vs measured) (LIF-002) | DONE | On calculations and evidence |
| Stage checklists (LIF-003) | DONE | Template checklist per lifecycle stage (required / optional lines), tick with who and when, custom lines added by owner/consultant/admin; moving to the next stage reports outstanding required items (advisory, does not block) |
| Feasibility/pre-design assessment | NOT STARTED | |

### 04 Certification framework engine
| Feature | Status | Note |
|---|---|---|
| Framework + version library, credits | DONE | |
| Immutable published versions, draft edit | DONE | |
| Applicability by building type | DONE | |
| Project pinned to version | DONE | |
| Credit attributes | PARTIAL | Has code, category, name, mandatory, max points. Missing objective, eligibility conditions, required calculations, evidence requirements, validation rules, review procedure, effective date |
| Addenda, effective dates, migration with impact preview (FWK-003/004) | PARTIAL | Addenda (edit / add / remove credits, levels, validity) publish as a new version with the base left untouched; effective-from/until dates; impact preview per application (score and rating before and after); recertification uses the amended version. Draft applications can be moved to an in-force version of the same framework after a preview (claims carried by credit code and capped, evidence re-mapped, history entry); applications under review stay put. Not built: visual credit editor |
| Admin UI for frameworks (FWK-005) | DONE | Visual credit editor (Admin → Frameworks → Edit): draft details, rating levels, credits grouped by category with inline editing, add/remove, points bar with level thresholds, live validation (duplicate codes, unreachable levels, missing names/categories; errors block publishing), clone any version to a new draft, discard drafts; published versions are read-only. Open: drag-to-reorder credits, JSON/Excel import into an existing draft, per-credit evidence-requirement definitions |
| Draft validation, bulk import (FWK-006/007) | NOT STARTED | |
| Real IGBC/GRIHA/LEED/ECBC content | NOT STARTED | Needs authorised documents |

### 05 Sustainability assessment engine (scoring)
| Feature | Status | Note |
|---|---|---|
| Prerequisites separate from credits | DONE | |
| Points, caps, rating levels | DONE | |
| Reproducible score versions, indicative vs final | DONE | |
| Conditional criteria, alternative paths (SCR-001) | DONE | A credit can carry a condition (building categories, built-up area range, floors range, lifecycle stages): when the building does not meet it, the credit (or prerequisite) becomes "Not applicable" at application time, is left out of scoring, claims are refused and the reason is shown. A credit can offer alternative compliance paths with their own point caps; the applicant must choose a path, and scoring caps by it. Edited in the credit editor (Rules button, JSON) and validated before publishing. Claims on path-based credits restart when an application moves to a new version. Rating thresholds are not rescaled for not-applicable credits; no assessor override of applicability yet |
| Assessor adjustments with reason (SCR-005) | PARTIAL | Assessor sets awarded points with a comment; no separate adjustment record |
| Site/IEQ/materials assessment forms | NOT STARTED | |

### 06 Document and evidence management
| Feature | Status | Note |
|---|---|---|
| Evidence-to-credit mapping, versions, hashes, statuses | DONE | |
| Duplicate detection | DONE | Same file hash within an application |
| Evidence file storage | DONE | Files stored, type-checked, downloadable per version (added after the first audit found it missing) |
| Standard folders (EVD-001) | DONE | Folder chosen per upload from the 11 standard folders + Other; not auto-created as empty folders |
| Automated checks beyond duplicates (EVD-007) | PARTIAL | Duplicates, format, expiry, wrong-credit checks done. Building-ID mismatch and unreadable-file checks missing |
| Evidence expiry status | DONE | Expired evidence cannot be accepted and blocks approval |
| Virus scanning | DONE | Every upload is scanned before it is kept: built-in layer always on (test virus; PDFs with JavaScript/launch/embedded-file actions flagged, optionally refused) plus ClamAV over the clamd protocol (compose service included). Refuses uploads when the scanner is down unless SCAN_FAIL_OPEN=1; verdict stored per file; scheduled re-scan with fresh signatures and back-fill of old files; infected files blocked from download (HTTP 423), admins notified, admin purge/accept screen; SCAN_REQUIRED=1 stops production start-up without ClamAV. Open: scanning at the object-store edge, async scanning of very large files, per-file quarantine bucket |
| Object storage (S3) | DONE | STORAGE_BACKEND=s3 for any S3-compatible bucket (server-side encryption on by default, KMS key option), content-addressed objects verified against their SHA-256 on every read, local backend still the default, `scripts/migrate_storage.py` copies existing uploads, admin reachability check. Open: pre-signed direct download URLs, lifecycle/versioning rules (set on the bucket), cross-region copies |

### 07-10 Energy, water, carbon, materials and waste
| Feature | Status | Note |
|---|---|---|
| EUI, renewable share | DONE | Calculators only |
| Energy baseline normalisation and savings | DONE | Estimated, labelled |
| Water intensity and reuse | DONE | Calculators only |
| Waste diversion | DONE | Calculator only |
| Operational carbon, scopes, versioned factors, offsets separate | DONE | No factor data shipped |
| Embodied carbon by life-cycle stage | DONE | |
| Meter readings, utility bill upload, time series | DONE (manual + CSV) | Meters per building, period readings with overlap checks, monthly allocation, coverage, spike/drop flags; no bill file upload, no live feed |
| Water balance, rainwater and STP tools | DONE | Monthly sources / uses / wastewater chain per building, supply-vs-use and STP consistency flags, freshwater intensity, alternative-source share, wastewater reuse, rainwater potential calculator; can be saved as indicators. No automatic link to water meters, no storage-tank sizing |
| Material/supplier/EPD database | DONE | Catalogue (platform-wide by admin, plus per-organisation entries) with category, unit, GWP per life-cycle stage, supplier, EPD number / programme / validity / third-party verified flag, recycled content, density; EPD state (valid, expiring, unverified, expired, generic); bill of quantities per building with carbon roll-up by stage, category and material, data-quality and recycled-content figures; saved as embodied-carbon indicator. No supplier portal, no EPD file upload or registry lookup, no cost data |
| Waste register, contractor records | DONE | Consignments by phase, stream, destination, hauler, facility and ticket; hazardous waste needs a manifest and cannot go to landfill; void with reason; diversion rate, by stream / hauler / month; CSV export; contractors record construction waste only. No file upload of tickets, no bulk import |
| Net-zero (energy/water/waste/carbon) evaluation | DONE | Four dimensions judged from meters, water balance, waste register and operational carbon, with explicit criteria, gaps and data source; manual what-if figures for design-stage buildings; recorded snapshots with history; offset reliance flagged; embodied carbon reported alongside. Thresholds are fixed in code, not configurable per framework |
| Carbon targets, scenarios, year-on-year | DONE | One target per building (baseline year, target year, % reduction or absolute); straight-line pathway against recorded operational carbon by year (period must start with the year); on track / behind; year-on-year change; named reduction scenarios (measure, tCO2e per year, from year) projected from the latest actual, with the year the target is met. Gross emissions, offsets never netted. Not built: non-linear/science-based pathways, embodied-carbon targets, intensity (per m²) targets |
| Calculation results saved in a general report | PARTIAL | Listed in UI; no report document |

### 11 Indoor environmental quality
| Feature | Status | Note |
|---|---|---|
| Sensor data (temperature, humidity, CO2, PM2.5, TVOC, light, noise), thresholds, compliance, exceedance events | DONE | Manual, CSV and gateway feed; default bands are generic and overridable per building |
| Occupant comfort surveys | DONE | Anonymous public survey link per building (optional zones): six 7-point questions plus comment; results per question (mean, % satisfied 5-7 against an 80% target), zones with fewer than 5 answers are hidden, minimum responses before a result counts, repeat-submission limit per connection, open/close, saved as the `occupant_satisfaction` measured indicator. No respondent identity, so no de-duplication beyond the rate limit; no seasonal comparison |
| Ventilation and daylight design checks | PARTIAL | Calculators: breathing-zone outdoor airflow check (Rp x people + Ra x area, rates supplied or office defaults) and BRE average daylight factor. No glare or daylight simulation, no spatial/annual daylight metrics, no CFD |

### 12 GIS and climate intelligence
| Feature | Status | Note |
|---|---|---|
| Site boundary validation, area, centroid | DONE | |
| Climate indicators with evidence types and sources | DONE | Manually entered |
| Hazard profile with "requires assessment" | DONE | |
| Interactive map, satellite layers | PARTIAL | Clickable markers and site boundary; basemap only through MAP_TILE_URL; no pan/zoom, no layers |
| Live hazard/vegetation/heat datasets | NOT STARTED | Needs approved sources |
| Site climate risk score, resilience assessment, adaptation planner | DONE | Screening risk score (0-100) from the highest recorded level per assessed hazard, incompleteness flagged, share of high risks with an action in progress or done; adaptation action register (hazard, owner, due, cost, status). Not a hazard model: it only summarises indicators entered by people, with their sources |
| GIS portfolio map | DONE | Portfolio map coloured by certificate status, with highest hazard, EUI and open non-conformances per building; no clustering |

### 13 Construction monitoring
| Feature | Status | Note |
|---|---|---|
| Site inspection with GPS and photo | DONE | |
| Non-conformance lifecycle | DONE | |
| Milestones and progress dashboard | DONE | Milestones by phase with planned/actual dates and percent complete, delayed/done-late detection, overall and per-phase progress, open non-conformances; contractors update progress |
| Contractor role | DONE | Waste, evidence, inspections, milestones; procurement and recycled-content declarations not built |
| Inspection scheduling | DONE | Scheduled inspections with assignee, overdue flag, linked to the inspection once done. Inspection checklists: four templates (general site, materials, waste, commissioning) where every item needs pass / fail / n/a and a fail needs a note; failures counted. No custom checklist templates yet |
| Native/offline mobile app | NOT STARTED | UI is mobile-friendly web only |

### 14 Operations and IoT
Meters, manual/CSV readings and BMS/IoT feeds (per-building ingest keys, interval samples rolled up to daily readings, alert rules for no data, daily maximum and spikes) are done. Monthly operations reports (live, PDF, scheduled immutable snapshots with notifications) are done. Utility bill upload, slab, time-of-use and demand-charge tariffs and cost reporting are done. Still NOT STARTED: protocol adapters (BACnet, MQTT).

### 15 Assessment and certification workflow
| Feature | Status | Note |
|---|---|---|
| Application, pre-submission validation | DONE | |
| Assessor decisions, observations, closure | DONE | Threaded messages, due dates, reopen |
| Approval validation, certificate, QR, PDF | DONE | |
| Public verification, suspend | DONE | |
| Validity, expiry, reminders, recertification, superseding | DONE | Reminders run daily from the built-in scheduler and are e-mailed |
| Conflict of interest | DONE | Same-organisation block plus per-application assessor declaration required before decisions/observations/recommend; declaring a conflict returns the file to the authority and bars that assessor |
| Reject / withdraw application | DONE | Reason required; status history kept |
| Suspend / reinstate / revoke certificate | DONE | History, notices, revoked is terminal; reasons are not shown publicly |
| Technical reviewer step (WFL-007) | DONE | Optional per framework version; configurable multi-level approval hierarchy still not built |
| SLA timers | DONE | Per-status targets (env `SLA_DAYS_JSON` to change), `/sla` list with overdue flag, `/admin/run-sla` cron sweep notifies whoever the application waits on; no escalation chain |
| Appeals and reassessment (WFL-008) | DONE | One appeal per rejection within 30 days; decided by a different authority user; reassessment resets decisions and excludes the original assessor |
| PKI digital signature | PARTIAL | Certificate PDFs signed with PAdES (pyHanko) using a supplied key (PEM or PKCS#12), optional RFC 3161 time-stamping, required-mode that blocks unsigned downloads and fails production start-up, public signing certificate and fingerprint on the verification page, public PDF checker (intact / unchanged since signing / trusted / current register status), admin status with expiry warnings and self-test. Missing: HSM/PKCS#11 keys, long-term validation data (revocation info embedded), per-assessor signatures, signing of reports, sign-off on approval |

### 16 Reporting and analytics
| Feature | Status | Note |
|---|---|---|
| Authority analytics | DONE | `/reports/authority`: counts by status, days from submission to certificate and time in each status, approval rate, assessor workload and unassigned files, ratings and certificate status, submissions and certificates by month; shown on the Workflow screen for authority/admin. No export of the analytics themselves, no per-framework split |
| Owner dashboard (RPT-001) | DONE | Portfolio tab: totals, EUI, ratings, expiring certificates, per-building indicators, open obligations
| Assessment and evidence-gap reports as PDF/Excel (RPT-003/004) | DONE | `/applications/{id}/evidence-gaps`, `/assessment-report` (+ `.pdf`, `.xlsx`): per-credit evidence state, blocking/warning/info gaps, claimed vs awarded score, next-level distance, observations; shown on the application screen |
| Portfolio dashboard, GIS portfolio, benchmarking | DONE | Portfolio dashboard (org-scoped; authority sees all), portfolio map, and peer benchmarking (Improve tab): latest result vs comparable buildings on the platform (same category and, by default, climate zone) as median, quartiles and share of peers beaten; only aggregates are returned and only for 5 or more peers. No size or age bands, no external benchmark datasets |

### 17 Recommendations, optimisation and AI
Consumption forecasting is **DONE** as a transparent statistical projection (see BUILD_PLAN, gap 7). Recommendations with payback are **DONE** as a rules engine, not machine learning: credits that could still add points ranked by evidence readiness, and measures from an admin-maintained catalogue (each entry must name a source; nothing is shipped) matched to the building's latest results with simple payback (energy price supplied or taken from the electricity tariff). Also DONE: optional assistant (Improve tab) that answers questions about one building from its recorded data using an Anthropic model; off unless `ASSISTANT_ENABLED=1` and `ANTHROPIC_API_KEY` are set, sends only a facts summary (no user identities), audit-logged, tells the user to check the answer; and rule-based credit suggestions for an evidence file (word overlap). Not built: document text extraction / OCR, automatic evidence mapping from file contents, prediction, image inspection, a conversational history.

### 18 Administration, audit and integration
| Feature | Status | Note |
|---|---|---|
| Append-only audit log (DB trigger on PostgreSQL) | DONE | |
| No silent edits to approved scores/certificates | DONE | |
| PostgreSQL, Alembic migrations | DONE | |
| Admin screens (users, orgs, frameworks, templates) | DONE | users, orgs, frameworks, audit, fees and e-mail templates (per notification kind, placeholders, reset). Report layouts are fixed |
| Fees and billing (ADM-006) | PARTIAL | Admin fee schedules (base + rate per m² + tax, optionally per framework and building category; most specific active schedule wins); an invoice is raised on first submission (numbered, line items, PDF, notification); staff record payment with a reference; admin can void unpaid invoices with a reason; optional `REQUIRE_FEE_BEFORE_REVIEW=1` stops assignment until paid. Not built: online payment gateway, credit notes, recurring/subscription billing, per-organisation discounts, tax registration details on the invoice (needs the client's legal details) |
| Retention policy, data export | DONE | Organisation export (ZIP of JSON-lines tables + manifest with SHA-256 of every member, optional stored files; admin or the organisation's owner), personal data export (`/me/export`), admin-set retention for read notifications, resolved alerts and raw meter/sensor samples (off by default, minimum periods, dry-run preview, daily `retention` job), legal holds per organisation that suspend purging and erasure, identity erasure for a person (records kept, e-mail/credentials/sessions/notifications removed). Never purged: audit log, certificates, applications, evidence records, score history. The append-only audit log keeps the old address of an erased person. Open: organisation deletion, per-class legal basis text, export of very large datasets as a background job |
| Integrations (BIM, BMS, ERP, finance, email, weather) | PARTIAL | BMS/IoT HTTP ingest, MQTT bridge (`scripts/mqtt_bridge.py`; BACnet via a BACnet-to-MQTT gateway, not tested against real devices) and SMTP e-mail done; weather-normalised energy (Open-Meteo, opt-in) done; BIM: IFC storey/area/site import done (preview then apply); ERP: not started (no vendor defined; existing CSV imports cover meters, bills and buildings) |
| Conflict-of-interest declarations, security monitoring | NOT STARTED | |

### Commercial and ecosystem extras (blueprint module 18 A-E and section 9)
- **Green finance: DONE (readiness).** Admin-defined programmes (lender name + criteria: acceptable certificate ratings, indicator thresholds with a minimum evidence basis, maximum climate hazard level); each building sees which criteria it meets and what is missing. Nothing shipped; no application submission to lenders, no loan tracking.
- **Consultant and green-materials marketplace: DONE (directory).** Organisations list consultancy, products or services; search by type, text, tag, region; enquiries notify the listing organisation (rate-limited); owners hide/show listings. No payments, ratings, reviews, quotes or ordering; listings are not vetted by the platform.
- **Occupant engagement: PARTIAL.** Anonymous comfort surveys (see module 11) and public certificate verification. No dedicated tenant login or tenant portal, no gamification.
- **Digital twin: NOT STARTED.** Needs BIM/3D models and live data models beyond this build.

## Priority order to close the gaps
1. ~~Evidence file storage, folders, expiry~~ (done).
2. ~~Reject/withdraw/reinstate/revoke, observation threads, technical reviewer, workflow notifications~~ (done). Remaining here: SLA timers, appeals, email.
3. Fuller building profile fields, edit, passport summary; project teams; extra roles (contractor, facility manager, reviewer, regulator).
4. ~~Row-level security~~ (done); ~~MFA; token revocation; rate limiting~~ (done); ~~admin UI~~ (done).
5. ~~Owner and portfolio dashboards, portfolio PDF/Excel~~ (done) and assessment / evidence-gap reports (done).
6. ~~Meters/utility data~~ (manual+CSV done); BMS/IoT feeds, alerts, monthly reports remain.
7. Real framework content once the client names the standard.

- UI redesign (dashboard, workflow board, application screen): done; remaining tabs still on the older card styling.


**Rating systems loaded (data/frameworks):** GRIHA 2019; ECBC 2017; IGBC New Buildings v4 (owner/tenant), Homes, Affordable Housing, Residential Societies, Healthcare, Data Centers, Factory, Landscape, Townships, Village, Interiors, Logistics, Fit-outs, Resorts, Net Zero Energy / Waste / Water; LEED v4.1 BD+C (NC, CS, Schools, Retail, Data Centers, Warehouses, Hospitality, Healthcare). See BUILD_PLAN.md for known limits.
