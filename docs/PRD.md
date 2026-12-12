# Product Requirements Document (PRD)
## Integrated Green Building Intelligence Platform

| Field | Value |
|---|---|
| Version | 0.1 (Draft for stakeholder review) |
| Date | 2026-12-12 |
| Status | Draft |
| Scope of detail | Phase 1 (core certification) in full; Phases 2-4 at capability level |

> **Provenance note.** This PRD is derived from a product blueprint, not from verified specifications of any client. The client, certification standard, existing software and exact scope are unknown. Rating-framework content (credits, points, thresholds) **must be loaded from authorised rating-system documents** (IGBC, GRIHA, LEED, ECBC, or the client's own methodology). The software team must not invent it. Items marked **[OPEN]** need a decision before build.

---

## 1. Product overview

### 1.1 Vision
A cloud-based platform for the registration, assessment, certification, monitoring and optimisation of buildings across their lifecycle. It rests on one principle:

> **One building, one digital record, one assessment framework, one traceable certification lifecycle.**

### 1.2 Problem statement
Evidence for a green certification is spread across architects, MEP engineers, contractors, consultants and facility managers. It sits in documents, spreadsheets and separate systems. This causes:
- missing or inconsistent evidence and repeated clarification cycles;
- no single, auditable record of who decided what, and why;
- certification treated as a one-off event, with no link to actual operating performance;
- hard-coded or manual scoring that cannot cope with new framework versions.

### 1.3 Objectives
1. Deliver an end-to-end digital certification workflow (application to certificate to verification).
2. Support multiple frameworks through configurable, version-controlled rules, with no code change to add a framework.
3. Keep design-stage estimates strictly separate from measured performance.
4. Make every assessment decision traceable and tamper-evident.
5. Lay the data foundation for operations monitoring, carbon, GIS and AI (later phases).

### 1.4 Non-goals (Phase 1)
- The platform does not *grant* certification by algorithm. Humans with authority approve.
- No marketplace, digital twin, predictive analytics or live IoT/BMS ingestion.
- No invented scoring content. All framework content comes from authorised sources.

### 1.5 Success metrics (baseline against the current process first)
| Area | KPI |
|---|---|
| Registration | Median time to register a building |
| Submission quality | % of submissions complete at first submit |
| Assessment | Avg. turnaround per application; clarification cycles per application |
| Throughput | Time from application to final decision |
| Data quality | % of validated records |
| Platform | Uptime, p95 response time |

---

## 2. Users and roles

| Role | Primary goals | Scope of access |
|---|---|---|
| Platform administrator | Configure frameworks, orgs, workflows | Platform-wide config; **no** ability to alter approved scores |
| Organisation admin | Manage own org's users and projects | Own organisation |
| Building owner / developer | Register buildings, track certification | Own organisation's buildings |
| Consultant (sustainability / engineering / architect) | Prepare calculations and submit evidence | Assigned projects only |
| Contractor | Submit construction-stage evidence | Assigned projects, construction scope |
| Facility manager | Enter operational data (Phase 2+) | Assigned buildings |
| Green building assessor | Verify evidence, record observations | Assigned applications |
| Technical reviewer | Review assessments, recommend approval/correction | Assigned applications |
| Certification authority | Approve rating, issue certificate | Approval queue |
| Regulator / investor (read-only) | Authorised reports | Explicitly granted scope |
| Public | Verify a certificate | Verification page only |

**Key rules**
- Strict multi-tenant isolation: users never see another organisation's data without explicit project assignment.
- **Separation of duties:** a user who prepared or submitted an application cannot review or approve it (conflict-of-interest declaration required for assessors).

---

## 3. Scope and phasing

| Phase | Theme | Contents |
|---|---|---|
| **1** | Core certification | Orgs/users/RBAC, building registry and passport, framework engine, scoring engine, evidence management, assessor workflow, observations, approval, certificate + QR verification, basic reports, audit log |
| 2 | Sustainability intelligence | Energy, water, waste, materials, carbon calculators; GIS and climate screening; mobile inspection app |
| 3 | Automation and integrations | BIM, BMS, smart meters, IoT, AI extraction and gap analysis, public APIs |
| 4 | Building intelligence | Digital twin, prediction, optimisation, benchmarking, green finance, marketplace |

The 18-module blueprint maps to phases as follows.

| Blueprint module | Phase |
|---|---|
| Organisation & user mgmt; Building registry; Lifecycle mgmt; Framework engine; Scoring; Evidence; Assessment workflow; Reporting (basic); Admin & audit | **1** |
| Energy, Water, Carbon, Materials & Waste, IEQ, GIS & climate, Construction monitoring | 2 |
| Operations/IoT, Integrations, AI assistant | 3 |
| Recommendations/optimisation engine, benchmarking, marketplace, tenant portal | 4 |

---

## 4. Phase 1 functional requirements

ID convention: `<MODULE>-<NNN>`. Priority: **M** = must, **S** = should, **C** = could.

### 4.1 Organisation, users and access (ORG)

| ID | Requirement | Pri |
|---|---|---|
| ORG-001 | Register an organisation (name, registration details, type, address, contacts, admin). | M |
| ORG-002 | Org admin invites users by email; invitee accepts and sets credentials. | M |
| ORG-003 | Role-based access control with the roles in §2; permissions configurable per role. | M |
| ORG-004 | Per-project team: assign organisations and users to a project with a project role; reassignment is logged. | M |
| ORG-005 | Tenant isolation enforced at data layer, not only in UI. | M |
| ORG-006 | Multi-factor authentication. | M |
| ORG-007 | SSO (OIDC/SAML) for enterprise orgs. | S |
| ORG-008 | In-app and email notifications for assignments, requests and decisions. | M |

### 4.2 Building registry and passport (REG)

**REG-001 Building registration** (worked example)
- *User story:* As a developer, I want to register a building with its location, type, area and ownership so that I can start a certification application.
- *Inputs:* building name, category, use, ownership, developer, site location (address, lat/long, optional boundary polygon), plot / built-up / carpet area, floors, basement, height, occupancy capacity, project stage, project team, selected framework.
- *Business rules:*
  1. A valid organisation must exist.
  2. Mandatory fields must be present.
  3. The selected framework must be applicable to the building category.
  4. A unique Building ID is generated (e.g. `GB-2026-00001`).
  5. Possible duplicates (same address/coordinates/name+org) are flagged for confirmation.
- *Acceptance criteria:*
  1. Form submits and mandatory fields are validated.
  2. Record is saved and a unique Building ID is issued.
  3. Building appears on the owner organisation's dashboard.
  4. An authorised user can edit a draft registration.
  5. All material changes are written to the audit history.

| ID | Requirement | Pri |
|---|---|---|
| REG-002 | Guided wizard: basic info, location, physical characteristics, systems, documents. Drafts can be saved and resumed. | M |
| REG-003 | **Digital building passport**: permanent record with ID, type, location, areas, year, certification status, framework and version, certification history. Performance fields show "pending/available". | M |
| REG-004 | Hierarchy: campus, buildings, floors. One building can have many certification applications over time. | M |
| REG-005 | Ownership or operator change preserves history; prior periods are not overwritten. | M |
| REG-006 | Bulk registration by CSV import with row-level validation report. | S |
| REG-007 | Map view of the building location (read-only pin in Phase 1; analysis is Phase 2). | S |

### 4.3 Project lifecycle (LIF)

| ID | Requirement | Pri |
|---|---|---|
| LIF-001 | Lifecycle stages: Pre-design, Design, Construction, Operation. Stage is recorded on the project with transition history. | M |
| LIF-002 | Evidence and data records carry a **basis tag**: `design_estimate`, `as_built`, `measured`, `calculated`, `self_reported`. Measured and estimated values are never merged or relabelled. | M |
| LIF-003 | Stage-specific checklists driven by the framework. | S |

### 4.4 Certification framework engine (FWK)

| ID | Requirement | Pri |
|---|---|---|
| FWK-001 | Data-driven library of frameworks, versions, categories and credits. | M |
| FWK-002 | Credit attributes: ID, name, category, objective, applicability, mandatory/optional, max points, eligibility conditions, required calculations, evidence requirements, validation rules, review procedure, version, effective date. | M |
| FWK-003 | **Versioning:** published versions are immutable. A project is pinned to the version it adopted. Moving to a new version needs a recorded, approved migration with impact preview. | M |
| FWK-004 | Record addenda, effective dates, project adoption date and migration history. | M |
| FWK-005 | Admins can define a new framework (categories, credits, rules, checklists, templates) through the UI with no code deploy. | M |
| FWK-006 | Framework drafts can be validated (rule completeness, no orphan references) before publishing. | S |
| FWK-007 | Bulk import of framework content from structured files, with review before publish. | S |

### 4.5 Scoring engine (SCR)

| ID | Requirement | Pri |
|---|---|---|
| SCR-001 | Configurable rule types: mandatory prerequisites, optional credits, points, minimum thresholds, conditional criteria, alternative compliance paths. | M |
| SCR-002 | Rules are declarative data (not code) and evaluated against the project's pinned framework version. | M |
| SCR-003 | Prerequisites are evaluated **separately** from optional credits and reported separately. | M |
| SCR-004 | Rating-level determination from total points and prerequisite status per framework rules. | M |
| SCR-005 | Assessor adjustments only where the framework permits; each adjustment needs a reason and is versioned. | M |
| SCR-006 | Every score is reproducible: store inputs, rule version, result and timestamp. | M |
| SCR-007 | "Indicative" scores (self-assessment, pre-verification) are labelled and cannot be used as final results. | M |
| SCR-008 | Approved scores are immutable. An amendment creates a new version and preserves the old one. | M |

### 4.6 Evidence and document management (EVD)

| ID | Requirement | Pri |
|---|---|---|
| EVD-001 | Standard folder structure created per project (Registration, Site, Architecture, Energy, Water, Materials, Waste, Indoor Environment, Climate, Construction, Certification). | M |
| EVD-002 | Upload with metadata (type, author, date, related credit(s)). Virus scan on upload. | M |
| EVD-003 | **Evidence-to-credit mapping:** one document can support many credits without re-upload. | M |
| EVD-004 | Evidence status: Not uploaded, Uploaded, Pending verification, Accepted, Rejected, Clarification required, Expired, Superseded. | M |
| EVD-005 | Version control: revisions retain original, revision date, uploader, reason, reviewer comments and status. Earlier versions are never silently removed. | M |
| EVD-006 | Content hash stored per file version for integrity. | M |
| EVD-007 | Automated checks: missing mandatory documents, disallowed formats, duplicates (by hash), expired certificates, missing mandatory metadata, building-ID mismatch, unreadable files. | S |
| EVD-008 | Evidence checklist per credit, generated from the framework. | M |

### 4.7 Assessment and certification workflow (WFL)

**Application states:** `Draft, Submitted, Under review, Clarification requested, Resubmitted, Technical review, Ready for approval, Approved, Rejected, Certificate issued, Suspended, Withdrawn, Expired`.

| ID | Requirement | Pri |
|---|---|---|
| WFL-001 | Application record: ID, building, framework and version, applicant, submission date, stage, assigned assessor, status. | M |
| WFL-002 | Pre-submission validation (mandatory credits addressed, mandatory evidence present). Submission blocked with a clear list of gaps. | M |
| WFL-003 | Assessor dashboard: all credits with submission, evidence and assessment status. | M |
| WFL-004 | Assessor actions: accept/reject evidence, request documents, record observation, comment, score (if permitted), mark ineligible, return for correction, recommend approval. | M |
| WFL-005 | **Observation / clarification tickets** (e.g. `OBS-00051`): issue, related credit, assignee, required action, due date, status (Open / Awaiting response / Responded / Closed / Reopened), full thread. | M |
| WFL-006 | Approval dashboard validates before enabling approval: all prerequisites met, minimum eligibility, evidence accepted, no unresolved observations, recommendation present, approver in the required hierarchy. | M |
| WFL-007 | Configurable approval hierarchy and SLA timers with reminders. | S |
| WFL-008 | Appeal and reassessment process with its own audit trail. | S |
| WFL-009 | Conflict-of-interest declaration for assessors; system blocks assignment where an org conflict exists. | M |

### 4.8 Certificate and verification (CRT)

| ID | Requirement | Pri |
|---|---|---|
| CRT-001 | On approval generate a certificate: number, building, owner, framework and version, category, rating, issue date, validity, QR code, PDF. | M |
| CRT-002 | Public verification page via QR/URL showing authenticity, building identity, rating, date and **current** status (active, suspended, renewed, expired, revoked). No project documents are exposed. | M |
| CRT-003 | Certificate is digitally signed or carries a tamper-evident token. | S |
| CRT-004 | Suspension/revocation updates verification status immediately, with reason and audit entry. | M |
| CRT-005 | Expiry and recertification reminders to owner (e.g. 180/90/30 days, configurable). | S |

### 4.9 Reporting (RPT, basic)

| ID | Requirement | Pri |
|---|---|---|
| RPT-001 | Owner dashboard: certification status, credit-wise progress, pending items, missing evidence. | M |
| RPT-002 | Authority dashboard: applications received, in review, pending documents, approved, rejected, average processing time, assessor workload. | M |
| RPT-003 | Assessment report and evidence-gap report (PDF/Excel export). | M |
| RPT-004 | Every report states assessment period, data sources, methodology, limitations and framework version. | M |
| RPT-005 | Portfolio dashboard across an owner's buildings. | S |

### 4.10 Administration, audit and governance (ADM)

| ID | Requirement | Pri |
|---|---|---|
| ADM-001 | Immutable, append-only audit log for critical events (who, what, when, before/after, source). | M |
| ADM-002 | Access logs and assessment revision history viewable by authorised auditors. | M |
| ADM-003 | **No silent changes:** administrators cannot edit an approved score or issued certificate. Amendments create new versions. | M |
| ADM-004 | Configurable notification and report templates. | S |
| ADM-005 | Data retention policies and export records. | S |
| ADM-006 | Fee management (registration, assessment, review fees; invoices; payment status). | **[OPEN]** |

---

## 5. Key business workflow (TO-BE, Phase 1)

```
Org registered -> Building registered (Building ID) -> Framework + version selected
 -> Checklist & forms loaded -> Self-assessment (indicative score)
 -> Consultants upload evidence, map to credits
 -> Pre-submission validation -> Application submitted
 -> Assessor review: accept / reject / observation
 -> Observation loop (respond, revise evidence, close)
 -> Technical review -> Approval dashboard validations
 -> Authority approves -> Certificate + QR generated
 -> Public verification; recertification reminders
```

---

## 6. Data model (Phase 1 core entities)

`organisations, users, roles, role_assignments, projects, project_teams, buildings, building_locations, building_components, certification_frameworks, framework_versions, credit_categories, assessment_criteria, scoring_rules, framework_migrations, applications, assessment_records, score_versions, evidence_documents, document_versions, evidence_credit_links, observations, observation_messages, approvals, certificates, certificate_status_history, notifications, audit_logs`

Design rules:
- Every domain table carries `organisation_id` / tenant key; row-level security enforced in the database.
- Versioned entities (frameworks, scores, documents) are append-only.
- Time-series (`meter_readings`, `sensor_observations`) and spatial (`climate_indicators`) tables are introduced in Phase 2/3 on the same building key.

---

## 7. Non-functional requirements

| Area | Requirement |
|---|---|
| Security | OWASP ASVS L2 baseline; MFA; encryption in transit (TLS 1.2+) and at rest; secrets management; periodic penetration test. |
| Privacy | Least-privilege access; PII minimisation; retention and deletion policy; compliance with applicable Indian data-protection law **[OPEN: confirm]**. |
| Availability | Target 99.5% monthly uptime (Phase 1) **[OPEN: confirm SLA]**. |
| Performance | p95 page response < 2 s for standard views; upload up to 100 MB per file (configurable). |
| Scalability | Hundreds of orgs, thousands of buildings, tens of thousands of documents without redesign. |
| Auditability | All state changes on applications, scores, evidence and certificates logged and exportable. |
| Backup / DR | Daily backups, point-in-time recovery, documented RPO/RTO **[OPEN: set targets]**. |
| Accessibility | WCAG 2.1 AA for web screens. |
| Localisation | English at launch; i18n-ready (e.g. Hindi, Marathi) and Indian date/number formats. |
| Observability | Centralised logs, metrics and alerting. |
| Browser support | Current and previous major versions of Chrome, Edge, Firefox, Safari. |

---

## 8. Integrations (Phase 1)

Required: email delivery, object storage, identity provider (OIDC), PDF generation. Everything else (BIM, BMS, meters, GIS datasets, ERP, finance, emission-factor databases) is deferred. Do not assume any third-party system exposes an open API.

---

## 9. Later-phase capability summary

- **Phase 2:** calculators with stored unit, boundary and method (EUI, water intensity/reuse, waste diversion, green cover, operational and embodied carbon with versioned emission factors; gross emissions, reductions and offsets reported separately); GIS/climate screening that labels evidence type (observed, historical, modelled, projected, professional); mobile inspection with GPS/timestamped photos and non-conformance tracking.
- **Phase 3:** BIM (IFC) import, BMS/meter/IoT ingestion, AI document extraction, evidence mapping suggestions, gap analysis, report drafting. AI assists. It never approves.
- **Phase 4:** digital twin, prediction, recommendations with cost/payback, anonymised benchmarking (only where boundaries are compatible), green-finance access, marketplace.

---

## 10. Assumptions, risks, open questions

### Risks
| Risk | Mitigation |
|---|---|
| Framework content licensing/accuracy | Source only from authorised documents; client or certifier signs off loaded rules. |
| Scope creep from the 18-module vision | Phase gates; Phase 1 exit criteria below. |
| Rule-engine over-flexibility | Start with a constrained rule vocabulary, extend from real frameworks. |
| Framework version transitions (e.g. IGBC moving new applications to v4.0 from 1 May 2026) | Versioning and migration (FWK-003/004) are Phase 1 must-haves. |
| Low data quality from many contributors | Evidence validations, basis tags, mandatory metadata. |

### Open questions for the client (blockers marked ★)
1. ★ Who owns the platform and who are the paying users?
2. ★ Which frameworks must be supported at launch (IGBC, GRIHA, LEED, ECBC, own methodology)?
3. ★ Does an approved scoring methodology already exist?
4. ★ Is certification issued by the platform owner or an external authority (approval workflow)?
5. New buildings, existing buildings, or both?
6. Greenfield product or enhancement of an existing system (migration)?
7. Approved cloud, SSO provider and data-residency requirements?
8. Fee and invoicing scope in Phase 1?
9. Is real-time meter data, BIM or GIS in initial scope?
10. Multi-tenant SaaS or single-tenant deployments?

### Phase 1 exit criteria
- One framework loaded end-to-end from authorised content, with two versions to prove versioning.
- A pilot building completes registration to certificate with a verifiable QR page.
- All **M** requirements pass UAT; audit log reconstructs every decision in the pilot.
- Security review and tenant-isolation tests passed.

---

## 11. Deliverables roadmap for the BA

1. This PRD (v0.1), then client validation of §10 questions.
2. BRD, FRS, NFR specification.
3. AS-IS and TO-BE process maps; data-flow diagrams; ERD.
4. User stories with acceptance criteria; traceability matrix; UAT scripts; gap analysis.

## Appendix A. Reference resources
- IGBC rating systems: https://www.igbc.in/igbcratingsystems
- GRIHA rating process: https://www.grihaindia.org/griha-rating
- USGBC, How LEED Works: https://www.usgbc.org/leed/how-leed-works
- BEE, ECBC: https://udit.beeindia.gov.in/ecbc-commercial-buildings-programme/
- USGBC Arc: https://usgbc.my.site.com/support/s/article/Arc-and-LEED
