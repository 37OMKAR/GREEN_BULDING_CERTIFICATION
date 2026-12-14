# IGBC coverage against the IGBC website

Checked on 2026-12-13 against https://igbc.in/igbcratingsystems. The site groups its ratings as Residential 4, Commercial 9, Industrial 2, Built Environment 10, Net Zero 4, Other Building Typologies 5 (34 in all, as stated on the page). The page text I could read names 32 of them (the Other group names three; I could not identify the other two from the page, so they are not listed).

**Result: 24 of the 32 ratings I could name are now loaded (Hotels added 2026-12-14; 6 added on 2026-12-13: Existing Buildings, Service Buildings, Campus, Place of Worship, Net Zero Carbon, Health and Well-being, and NEST as imported-only); 8 are not.** Some ratings map to several of our files (new/existing, owner/tenant).

The "Guide on the website" column says only whether the rating's own page links a public guide. It does not mean the credits have been transcribed.

| Group | IGBC rating | Our code(s) | Status | Guide on the website |
|---|---|---|---|---|
| Residential | IGBC Green Homes | IGBC-HOMES | Loaded (validated) |  |
| Residential | IGBC Green Residential Societies | IGBC-RS | Loaded (validated) |  |
| Residential | IGBC Green Affordable Housing | IGBC-AFH | Loaded (under validation) |  |
| Residential | IGBC NEST Ecofriendly Self-developed Tenements | IGBC-NEST-TEN | Loaded (under validation); checklist prints 35 but its items add to 36 (recorded) | pilot guide (Oct 2022), found 2026-12-14 on the abridged-guides path |
| Residential | IGBC NESTPLUS | IGBC-NEST-NEW, IGBC-NEST-EX | Loaded as imported only (parameters and thresholds; per-parameter points not published) | guide PDF on the rating page (NEST PLUS 2024) |
| Commercial | IGBC Green New Buildings | IGBC-NB-OO, IGBC-NB-TO | Loaded (validated) |  |
| Commercial | IGBC Green Existing Buildings | IGBC-EB | Loaded (under validation) | O&M guide v2 and checklist PDFs on the page |
| Commercial | IGBC Health and Well-being | IGBC-HWB | Loaded (under validation) | no rating guide link found on the page |
| Commercial | IGBC Green Healthcare | IGBC-HC-NEW, IGBC-HC-EX | Loaded (validated) |  |
| Commercial | IGBC Green Data Center | IGBC-DC-NEW, IGBC-DC-EX | Loaded (validated) |  |
| Commercial | IGBC Green Service Buildings | IGBC-SB-NEW, IGBC-SB-EX | Loaded (under validation) | pilot abridged guide (May 2020) on the page |
| Commercial | IGBC Green Resorts | IGBC-RESORTS | Loaded (under validation) |  |
| Commercial | IGBC Green Interiors | IGBC-INT-NEW, IGBC-INT-EX | Loaded (under validation) |  |
| Commercial | IGBC Green Hotels | IGBC-HOTELS-NEW, IGBC-HOTELS-EX | Loaded (under validation) | pilot abridged guide linked on the Hotels page |
| Industrial | IGBC Green Factory Buildings | IGBC-FACTORY | Loaded (validated) |  |
| Industrial | IGBC Green Logistics Parks and Warehouses | IGBC-LOG-* (4 variants) | Loaded (under validation) |  |
| Built Environment | IGBC Green Townships | IGBC-TOWN | Loaded (under validation) |  |
| Built Environment | IGBC Green Cities |  | **Missing** | no guide link on the page |
| Built Environment | IGBC Green Existing Cities |  | **Missing** | no guide link on the page |
| Built Environment | IGBC Green Hill Habitat |  | **Missing** | no guide link on the page |
| Built Environment | IGBC Green Mass Rapid Transit System |  | **Missing** | no guide link on the page |
| Built Environment | IGBC Green Existing Mass Rapid Transit System |  | **Missing** | no guide link on the page |
| Built Environment | IGBC Green Railway Stations |  | **Missing** | no guide link on the page |
| Built Environment | IGBC Green High Speed Rail |  | **Missing** | no guide link on the page |
| Built Environment | IGBC Green Landscapes | IGBC-LAND-L, IGBC-LAND-S | Loaded (under validation) |  |
| Built Environment | IGBC Green Villages | IGBC-VILLAGE | Loaded (under validation) |  |
| Net Zero | IGBC Net Zero Energy | IGBC-NZE | Loaded (under validation) |  |
| Net Zero | IGBC Net Zero Water | IGBC-NZ-WATER | Loaded (under validation) |  |
| Net Zero | IGBC Net Zero Waste | IGBC-NZW-DC, IGBC-NZW-OP | Loaded (under validation) |  |
| Net Zero | IGBC Net Zero Carbon | IGBC-NZC-DC, IGBC-NZC-OP | Loaded (under validation) | pilot rating system PDF on the page |
| Other typologies | IGBC Green Schools |  | **Missing** | no guide link on the page |
| Other typologies | IGBC Green Campus | IGBC-CAMPUS-NEW, IGBC-CAMPUS-EX | Loaded (under validation) | pilot guide and v1.0 with second addendum (Jan 2026) on the page |
| Other typologies | IGBC Green Place of Worship | IGBC-POW-NEW, IGBC-POW-EX | Loaded (under validation) | pilot rating guide on the page |

## What this means
- Nothing in the missing rows has been invented or approximated. They are simply not in the platform yet.
- Where a public guide exists on the rating's page, the next step is to transcribe names, points, flags and thresholds into `data/frameworks/` the same way as the existing ones, and record the source in `docs/FRAMEWORK_SOURCE_REGISTER.md`.
- Where the page links no guide (Cities, Existing Cities, Hill Habitat, the transit and rail ratings, Schools, Health and Well-being), the credit list cannot be taken from the website and needs the publisher's documents.
- All loaded IGBC ratings remain platform-supported only, with no official certification rights.

## Added in the second pass
- **Existing Buildings (O&M) v2, Service Buildings (pilot), Green Campus v1.0, Place of Worship (pilot), Net Zero Carbon (pilot)** were transcribed from the guides linked on their pages. Module and grand totals were recomputed and match the printed figures, except **Place of Worship (existing)**, where the guide's own credit lines add to 46 against a printed 45; that is recorded as unresolved, not corrected.
- **NEST** is loaded as *imported* only. The public presentation gives the parameters, the points available and thresholds per level, but not per-parameter points, so it cannot be scored or published until the full rating document is available.
- All new versions are *under validation*: structural totals match, but requirement-by-requirement validation against the guides is outstanding and certificate validity is not set where the guide does not state it.
- The Net Zero Carbon levels also depend on embodied-carbon and offset conditions that the platform records but does not calculate.

- **Health and Well-being (pilot)** was found on a second pass under the *Resources and rating page links*: its guide PDF is linked from the rating's page. Totals match the printed 100.
- The **NEST Ecofriendly Self-developed Tenements** pilot guide (Feb 2023 file) *was* reachable on the abridged-guides path and is now loaded as its own rating. It is not NESTPLUS, which stays imported-only.
- **Green Cities Initiative** is a short brochure (about 230 words) with no checklist; Cities remain unloaded.
