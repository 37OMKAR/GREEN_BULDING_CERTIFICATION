# Framework validation report

Generated from `data/frameworks/*.json` (`lifecycle` and `validation`); sources are in the [source register](FRAMEWORK_SOURCE_REGISTER.md).

**Validated** means structural validation only: credit names, point allocations, mandatory flags and certification thresholds were checked against the published checklist, and the calculated point total equals the source total. It does not mean the requirement text has been verified, and it is not an authorisation to issue an official rating.

**Summary:** 52 versions: 10 validated, 40 under validation, 2 imported (counted from the data; checked by `test_docs_framework_counts_match_data`).

Lifecycle states are imported, under validation, validated, suspended and superseded. Imported versions cannot be published. New certification applications are accepted only for **validated** versions that are in force (`app/frameworks.py: enabled`). A version cannot be moved to validated while it records unresolved issues, has no provenance, or its integrity report is unclean.

Repeated notes in the last column:

- **[V]** Certificate validity is not stated in the source; an administrator must configure it (clone the version, set the period, publish) before certificates are issued.
- **[A]** Credit points were extracted automatically; independent credit-by-credit verification (codes, names, prerequisites, dependencies, conditional applicability) against the rating system is outstanding.
- **[L]** The pilot guide prints identical module lists for logistics parks and warehouses; it has not been established whether this is the real methodology or a limitation of the abridged document. Obtain the full guide from IGBC.

| Code | Name | Version | Credits | Prereqs | Points, source / calculated | Validity (years) | Lifecycle | Unresolved |
|---|---|---|---|---|---|---|---|---|
| ECBC | Energy Conservation Building Code (BEE) | 2017 | 32 | 30 | 2 / 2 | not set | under validation | Numeric limits and tier thresholds are not encoded; requirement-by-requirement verification against the code is outstanding. |
| GRIHA | GRIHA (Green Rating for Integrated Habitat Assessment) | 2019 | 52 | 24 | 105 / 105 | 5 | under validation | Criteria 6, 13 and 17 (appraisals 17.1.2-17.1.4) are 'Partly Mandatory' in Table 6 but the appraisal text carries no explicit mandatory marker; not modelled. Appraisal-level points are not modelled; only criterion-level points. |
| IGBC-AFH | IGBC Green Affordable Housing | 2.0 | 48 | 8 | 100 / 100 | not set | under validation | [V] |
| IGBC-CAMPUS-EX | IGBC Green Campus (existing campus) | 1.0 | 34 | 5 | 100 / 100 | 3 | under validation | - |
| IGBC-CAMPUS-NEW | IGBC Green Campus (new campus) | 1.0 | 38 | 5 | 100 / 100 | 3 | under validation | - |
| IGBC-DC-EX | IGBC Green Data Centers (existing) | pilot | 35 | 9 | 100 / 100 | 3 | validated | - |
| IGBC-DC-NEW | IGBC Green Data Centers (new) | pilot | 36 | 10 | 100 / 100 | 3 | validated | - |
| IGBC-EB | IGBC Green Existing Buildings (O&M) | 2.0 | 32 | 8 | 100 / 100 | 3 | under validation | - |
| IGBC-FACTORY | IGBC Green Factory Buildings | 1.0 | 47 | 10 | 100 / 100 | 3 | validated | - |
| IGBC-HC-EX | IGBC Green Healthcare Facilities (existing facility) | 1.0 | 50 | 10 | 90 / 90 | 3 | validated | - |
| IGBC-HC-NEW | IGBC Green Healthcare Facilities (new facility) | 1.0 | 59 | 12 | 100 / 100 | 3 | validated | - |
| IGBC-HOMES | IGBC Green Homes | 3.0 | 47 | 10 | 100 / 100 | 3 | validated | - |
| IGBC-HOTELS-EX | IGBC Green Hotels (existing hotels) | pilot | 58 | 10 | 100 / 100 | not set | under validation | [V] |
| IGBC-HOTELS-NEW | IGBC Green Hotels (new hotels) | pilot | 60 | 11 | 100 / 100 | not set | under validation | [V] |
| IGBC-HWB | IGBC Health and Well-being | pilot | 31 | 4 | 100 / 100 | not set | under validation | [V] |
| IGBC-INT-EX | IGBC Green Interiors (existing interiors) | 1.0 | 30 | 3 | 75 / 75 | not set | under validation | [V] |
| IGBC-INT-NEW | IGBC Green Interiors (new interiors) | 1.0 | 37 | 3 | 100 / 100 | not set | under validation | [V] |
| IGBC-LAND-L | IGBC Green Landscape (large parks, over 5 acres) | pilot | 55 | 7 | 100 / 100 | not set | under validation | [V] |
| IGBC-LAND-S | IGBC Green Landscape (small parks, up to 5 acres) | pilot | 49 | 7 | 90 / 90 | not set | under validation | [V] |
| IGBC-LOG-FIT-EX | IGBC Green Logistics Interior Fit-outs (existing) | pilot | 40 | 8 | 75 / 75 | not set | under validation | [V] |
| IGBC-LOG-FIT-NEW | IGBC Green Logistics Interior Fit-outs (new) | pilot | 40 | 8 | 75 / 75 | not set | under validation | [V] |
| IGBC-LOG-OO-EX | IGBC Green Logistics Parks and Warehouses (owner-occupied, existing) | pilot | 44 | 9 | 100 / 100 | 3 | under validation | [L] |
| IGBC-LOG-OO-NEW | IGBC Green Logistics Parks and Warehouses (owner-occupied, new) | pilot | 46 | 9 | 100 / 100 | 3 | under validation | [L] |
| IGBC-LOG-TO-EX | IGBC Green Logistics Parks and Warehouses (tenant-occupied, existing) | pilot | 40 | 9 | 90 / 90 | 3 | under validation | [L] |
| IGBC-LOG-TO-NEW | IGBC Green Logistics Parks and Warehouses (tenant-occupied, new) | pilot | 41 | 9 | 90 / 90 | 3 | under validation | [L] |
| IGBC-NB-OO | IGBC Green New Buildings (owner-occupied) | 4.0 | 45 | 12 | 100 / 100 | 3 | validated | - |
| IGBC-NB-TO | IGBC Green New Buildings (tenant-occupied) | 4.0 | 45 | 12 | 100 / 100 | 3 | validated | - |
| IGBC-NEST-EX | IGBC NESTPLUS Individual Green Homes (existing) | 2024 | 35 | 3 | 75 / 0 | not set | imported | The public NESTPLUS presentation lists the green-building parameters and the points available and thresholds per level, but NOT the points for each parameter. Every parameter is therefore recorded with 0 points and the framework cannot be scored until the publisher's full rating document is loaded. Scope: individual homes under 3,000 sq ft; certification is based on photographic evidence and a checklist. [V] |
| IGBC-NEST-NEW | IGBC NESTPLUS Individual Green Homes (new) | 2024 | 35 | 3 | 85 / 0 | not set | imported | The public NESTPLUS presentation lists the green-building parameters and the points available and thresholds per level, but NOT the points for each parameter. Every parameter is therefore recorded with 0 points and the framework cannot be scored until the publisher's full rating document is loaded. Scope: individual homes under 3,000 sq ft; certification is based on photographic evidence and a checklist. [V] |
| IGBC-NEST-TEN | IGBC NEST Ecofriendly Self-developed Tenements | pilot | 22 | 3 | 35 / 36 | not set | under validation | The checklist prints 35 points in total and 8 for Energy Efficiency, but the five energy items listed add to 9 (so the items add to 36). The discrepancy is recorded, not resolved; confirm against the current IGBC document. Scope: owner-developed EWS/LIG/MIG homes up to 150 sq m built-up area; certification includes a building audit and geo-tagged photographs. [V] |
| IGBC-NZ-WATER | IGBC Net Zero Water | pilot | 4 | 0 | 100 / 100 | not set | under validation | Levels are set by water-performance ratios (alternate-water share above 0.75; zero net raw water use; water returned to source above 1.10), not by points. Ratio-based rating logic is not implemented, so no level can be awarded. [V] |
| IGBC-NZC-DC | IGBC Net Zero Carbon (design & construction phase) | pilot | 9 | 2 | 100 / 100 | 3 | under validation | Each level also needs embodied carbon at or below 700 kg CO2e/m2 and an operational-carbon offset of at least 75% (Near Net Zero Carbon) or 90% (Net Zero Carbon). The platform records the point thresholds only; these conditions must be checked by the reviewer. |
| IGBC-NZC-OP | IGBC Net Zero Carbon (operations phase) | pilot | 8 | 2 | 100 / 100 | 3 | under validation | Each level also needs an operational-carbon offset of at least 75% (Near Net Zero Carbon) or 90% (Net Zero Carbon). The platform records the point thresholds only; the offset condition must be checked by the reviewer. |
| IGBC-NZE | IGBC Net Zero Energy Buildings | pilot | 4 | 2 | 100 / 100 | not set | under validation | Only the Net Zero Energy Platinum threshold (80 points) is stated; the point rule for the plain Net Zero Energy level is not available from the abridged text. [V] |
| IGBC-NZW-DC | IGBC Net Zero Waste - Design & Construction | pilot | 10 | 2 | 50 / 50 | not set | under validation | [V] |
| IGBC-NZW-OP | IGBC Net Zero Waste - Operation | pilot | 7 | 2 | 50 / 50 | not set | under validation | [V] |
| IGBC-POW-EX | IGBC Green Place of Worship (existing place of worship) | pilot | 23 | 1 | 45 / 46 | not set | under validation | For existing places of worship the guide prints module totals of 10 (Energy Efficiency) and 11 (Health & Hygiene) and a grand total of 45, but its credit lines add to 12 and 10, giving 46. The one-point difference is unresolved and needs the publisher's clarification. The guide gives one rating level, IGBC Reverent, at 40% of the total points; the minimum shown here (18) is 40% of 45 and was computed by the platform, not printed. [V] |
| IGBC-POW-NEW | IGBC Green Place of Worship (new place of worship) | pilot | 25 | 1 | 50 / 50 | not set | under validation | The guide gives one rating level, IGBC Reverent, at 40% of the total points; the minimum shown here (20) is 40% of 50 and was computed by the platform, not printed. [V] |
| IGBC-RESORTS | IGBC Green Resorts | 2.0 | 37 | 6 | 100 / 100 | not set | under validation | [V] |
| IGBC-RS | IGBC Green Residential Societies | 1.0 | 33 | 5 | 100 / 100 | 3 | validated | - |
| IGBC-SB-EX | IGBC Green Service Buildings (existing buildings) | pilot | 28 | 7 | 50 / 50 | 3 | under validation | - |
| IGBC-SB-NEW | IGBC Green Service Buildings (new buildings) | pilot | 33 | 7 | 60 / 60 | 3 | under validation | - |
| IGBC-TOWN | IGBC Green Townships | pilot | 40 | 10 | 200 / 200 | not set | under validation | [V] |
| IGBC-VILLAGE | IGBC Green Village | pilot | 37 | 0 | 100 / 98 | not set | under validation | The printed checklist totals 98 points (Village Infrastructure lists 28 where the module summary says 30); no addendum resolving this has been found. [V] |
| LEED-BDC-CS | LEED v4.1 BD+C: Core and Shell | 4.1 | 51 | 12 | 110 / 110 | not set | under validation | [A] |
| LEED-BDC-DC | LEED v4.1 BD+C: Data Centers | 4.1 | 54 | 12 | 110 / 110 | not set | under validation | [A] |
| LEED-BDC-HC | LEED v4.1 BD+C: Healthcare | 4.1 | 63 | 15 | 110 / 110 | not set | under validation | [A] |
| LEED-BDC-HOS | LEED v4.1 BD+C: Hospitality | 4.1 | 54 | 12 | 110 / 110 | not set | under validation | [A] |
| LEED-BDC-NC | LEED v4.1 BD+C: New Construction | 4.1 | 54 | 12 | 110 / 110 | not set | validated | - |
| LEED-BDC-RET | LEED v4.1 BD+C: Retail | 4.1 | 53 | 12 | 110 / 110 | not set | under validation | [A] |
| LEED-BDC-SCH | LEED v4.1 BD+C: Schools | 4.1 | 58 | 14 | 110 / 110 | not set | under validation | [A] |
| LEED-BDC-WDC | LEED v4.1 BD+C: Warehouses and Distribution Centers | 4.1 | 54 | 12 | 110 / 110 | not set | under validation | [A] |

## Known framework problems and their treatment

- **IGBC Village:** the printed checklist totals 98 (Village Infrastructure lists 28 where the module summary says 30). No addendum found; stays under validation.
- **IGBC Logistics:** the abridged pilot guide prints identical module lists for parks and warehouses. The owner/tenant and existing/new variants and the interior fit-outs keep separate identities and thresholds; whether the common list is the real methodology is unresolved.
- **IGBC Net Zero Energy:** only the Platinum threshold (80) is stated. The prescriptive and simulation approaches are modelled as two alternative paths of one credit (the guide's Credit 1 and Credit 2, 75 points each).
- **IGBC Net Zero Water:** levels depend on water-performance ratios. Ratio-based rating logic is not implemented; the level in the data is a placeholder and the version takes no applications.
- **Validity:** a period is set only where the data records one: 5 years for GRIHA and 3 years for 20 versions. It is not set for 31 versions, including LEED (see the table).
- **LEED Location and Transportation cap:** a declarative `category_caps` rule (`app/scoring.py`), set per adaptation to the maximum of the LEED ND Location credit. LEED NC is validated; the other seven adaptations stay under validation until checked credit by credit.
- **GRIHA v2019:** 22 mandatory appraisals plus mandatory criteria 27 and 29 give 24 prerequisites (asserted in `test_real_framework_files_load_and_score`). Criteria 6, 13 and 17.1.2-17.1.4 are unresolved, so GRIHA takes no new applications.
- **ECBC 2017:** numeric limits are not encoded.
