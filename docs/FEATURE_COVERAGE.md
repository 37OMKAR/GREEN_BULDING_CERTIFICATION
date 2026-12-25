# Feature coverage

What is built, compared with the original 18-module blueprint and the requirement IDs in [PRD.md](PRD.md), as of commit `adf462c` (2026-12-25).

**DONE** = works and is tested. **PARTIAL** = some of it works; the gap is named. **NOT STARTED**. Open work in priority order is in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## 01 Organisation and users
| Feature | Status | Notes |
|---|---|---|
| Organisation registration (ORG-001) | PARTIAL | Legal, contact and billing profile with verification; no organisation document repository |
| Invite and password reset (ORG-002) | DONE | Single-use links (invite 72 h, reset 1 h); no self-service organisation sign-up |
| Roles (ORG-003) | PARTIAL | 10 roles, plus custom profiles that only remove capabilities; no SAML or SCIM |
| Project teams (ORG-004) | DONE | View, contribute or manage access per building, across organisations; members get the building's notices |
| Tenant isolation (ORG-005) | DONE | App checks plus PostgreSQL row-level security; SQLite has app checks only |
| MFA (ORG-006), SSO (ORG-007) | DONE | TOTP with recovery codes, enforceable per role; OpenID Connect |
| Notifications (ORG-008) | DONE | In-app and e-mail with retry and muting; no SMS or push |
| Sessions, lockout, rate limit | DONE | |
| Subscriptions | NOT STARTED | Per-application fees exist (module 18) |

## 02 Building registry and passport
| Feature | Status | Notes |
|---|---|---|
| Registration with building ID and duplicate flag (REG-001) | DONE | |
| Guided wizard with drafts (REG-002) | PARTIAL | One form with a completeness score; no saved drafts |
| Profile, edit history, stage | DONE | Core fields lock during assessment |
| Digital passport, on screen and PDF (REG-003) | DONE | Missing values print as "not recorded" or "not assessed" |
| Campuses and floors (REG-004), ownership transfer (REG-005) | DONE | |
| CSV bulk import (REG-006) | DONE | Dry run, row errors, 500 rows |
| IFC import of storeys, floor areas and location | DONE | Preview then apply; no geometry viewer |
| Map view (REG-007) | DONE | Boundary entered as corner points; optional tile basemap (`MAP_TILE_URL`); no in-map editing |

## 03 Project lifecycle
| Feature | Status | Notes |
|---|---|---|
| Stages and history (LIF-001) | DONE | Moving backwards is admin-only, with a reason |
| Estimate and measured basis tags (LIF-002) | DONE | |
| Stage checklists (LIF-003) | DONE | Advisory; does not block |
| Feasibility screening | DONE | Indicative only, never a rating |

## 04 Framework engine
| Feature | Status | Notes |
|---|---|---|
| Library, versions, project pinned to version (FWK-001, 003) | DONE | Published versions are immutable |
| Lifecycle: imported, under validation, validated, suspended, superseded | DONE | Only validated versions accept new applications |
| Credit attributes (FWK-002) | PARTIAL | Objective and evidence requirements are stored but never evaluated; no review procedure or validation rules |
| Addenda, effective dates, migration with impact preview (FWK-004) | DONE | Draft applications can move to the new version |
| Admin credit editor (FWK-005) | DONE | No drag-to-reorder; no file import into an existing draft |
| Draft validation and bulk import (FWK-006, 007) | DONE | CSV, Excel or JSON with dry run; version comparison |
| Real framework content | PARTIAL | 52 definitions: 10 validated, 40 under validation, 2 imported only |

## 05 Scoring
| Feature | Status | Notes |
|---|---|---|
| Prerequisites, points, caps, levels, percentile mode | DONE | |
| Stored score versions with methodology; indicative vs final | DONE | |
| Conditional credits and alternative paths (SCR-001) | DONE | Point thresholds are not rescaled for not-applicable credits; no assessor override |
| Assessor adjustments (SCR-005) | PARTIAL | A reason is required to reject or award less; no separate adjustment record |
| Site, IEQ and materials assessment forms | NOT STARTED | |

## 06 Evidence
| Feature | Status | Notes |
|---|---|---|
| Credit mapping, versions, hashes, statuses, duplicates | DONE | |
| Stored files, 11 standard folders plus Other (EVD-001) | DONE | |
| Automated checks (EVD-007) | DONE | Unreadable files, another building's code, dates, missing metadata, unevidenced credits |
| Per-credit evidence checklist (EVD-008) | PARTIAL | Gap report shows each credit's evidence state; no checklist defined by the framework |
| Expiry | DONE | Expired evidence cannot be accepted |
| Virus scanning | DONE | Built-in layer plus ClamAV; quarantine and rescan |
| Object storage (S3-compatible) | DONE | Local disk is the default |
| Text extraction and credit suggestions | PARTIAL | PDF, DOCX, XLSX, CSV; word overlap, a person decides; no OCR |

## 07-10 Energy, water, carbon, materials, waste
| Feature | Status | Notes |
|---|---|---|
| Calculators: EUI, renewable share, water, waste, green cover, savings | DONE | Labelled as estimates where they are |
| Meters, readings (manual, CSV), bills, tariffs, costs | DONE | |
| Performance against baselines, night-flow leak screening | DONE | Not weather-normalised |
| Weather normalisation and consumption forecast | DONE | Statistical; weather data is opt-in |
| Water balance, waste register | DONE | No ticket upload or bulk import |
| Operational and embodied carbon, approved emission factors | DONE | No factor values shipped; no second-person approval |
| Whole-life carbon view | DONE | Recorded stages only; missing stages are listed |
| Material and EPD catalogue, bill of quantities | DONE | No EPD registry lookup |
| Net-zero evaluation | DONE | Thresholds are fixed in code |
| Carbon targets and scenarios | DONE | Linear pathway only |

## 11 Indoor environment
| Feature | Status | Notes |
|---|---|---|
| Sensors, limits, compliance, exceedances | DONE | Default limits are generic and can be changed per building |
| Comfort surveys | DONE | Anonymous; groups under 5 answers hidden |
| Ventilation and daylight checks | PARTIAL | Calculators only |

## 12 GIS and climate
| Feature | Status | Notes |
|---|---|---|
| Site boundary, area, portfolio map | DONE | |
| Hazard profile, screening score, 4x4 risk matrix, adaptation actions | DONE | Missing data is never scored as low |
| Admin-uploaded hazard layers screened at point and boundary | DONE | No hazard data shipped |
| Climate connectors (Open-Meteo, NASA POWER) | PARTIAL | Off by default; not verified against the live services |
| Bhuvan land cover | PARTIAL | Off by default; terms of use not verified |
| Satellite imagery, raster analysis, PostGIS, map layers | NOT STARTED | |

## 13 Construction
| Feature | Status | Notes |
|---|---|---|
| Inspections with GPS and photo, non-conformances | DONE | |
| Milestones, inspection schedule, four checklist templates | DONE | No custom templates |
| Native or offline mobile app | NOT STARTED | Mobile-friendly web only |

## 14 Operations and IoT
| Feature | Status | Notes |
|---|---|---|
| Ingest keys, interval samples, alert rules, monthly reports | DONE | |
| BMS point mapping and connectivity health | DONE | |
| MQTT bridge and BACnet gateway scripts | PARTIAL | Not tested on a live broker or real devices; Modbus points have no reader |
| Live twin | DONE | Schematic, not 3D |

## 15 Assessment and certification
| Feature | Status | Notes |
|---|---|---|
| Submission validation, assessor decisions, observation threads | DONE | |
| Technical review, conflict-of-interest, separation of duties | DONE | |
| Approval hierarchy and SLA timers (WFL-007) | PARTIAL | One optional review step and SLA reminders; no multi-level hierarchy or escalation |
| Appeals, reject, withdraw, suspend, reinstate, revoke | DONE | |
| Certificate, QR code, public verification, expiry, recertification | DONE | |
| Digital signature (PAdES) | PARTIAL | Signs with your key; no HSM or long-term validation data |

## 16 Reporting
| Feature | Status | Notes |
|---|---|---|
| Owner and portfolio dashboards, environmental panel | DONE | |
| Assessment, evidence-gap and portfolio reports (PDF, Excel) | DONE | Layouts are fixed |
| Authority analytics, peer benchmarking | DONE | Peer figures need 5 or more comparable buildings |

## 17 Recommendations and AI
| Feature | Status | Notes |
|---|---|---|
| Recommendations with simple payback | DONE | Rules over an admin-maintained catalogue; nothing shipped |
| Assistant (optional, off by default) | PARTIAL | See [AI_INTEGRATION.md](AI_INTEGRATION.md) |
| OCR, model-based document mapping, image inspection | NOT STARTED | |

## 18 Administration, audit and integration
| Feature | Status | Notes |
|---|---|---|
| Append-only audit log, no edits to approved results | DONE | |
| Admin screens for users, organisations, frameworks, templates | DONE | |
| Fees and invoices | PARTIAL | No payment gateway, credit notes or recurring billing |
| Retention, legal holds, export, erasure | DONE | No organisation deletion |
| Integrations | PARTIAL | HTTP ingest, MQTT, SMTP, weather, IFC; no ERP connector |
| Security monitoring | NOT STARTED | |

## Ecosystem
| Feature | Status | Notes |
|---|---|---|
| Green finance readiness | DONE | Admin-entered lender criteria; nothing is sent to lenders |
| Marketplace directory with enquiries | DONE | No payments or reviews; listings are not vetted |
| Occupant engagement: tenant page, surveys | DONE | No tenant accounts or sub-metering |
| 3D or BIM digital twin | NOT STARTED | |
