# IGBC coverage against the IGBC website

Checked on 2026-12-13 against https://igbc.in/igbcratingsystems. The site groups its ratings as Residential 4, Commercial 9, Industrial 2, Built Environment 10, Net Zero 4, Other Building Typologies 5 (34 in all, as stated on the page). The page text I could read names 32 of them (the Other group names three; I could not identify the other two from the page, so they are not listed).

**Result: 16 of the 32 ratings I could name are loaded; 16 are not.** Some loaded ratings map to several of our files (new/existing, owner/tenant).

The "Guide on the website" column says only whether the rating's own page links a public guide. It does not mean the credits have been transcribed.

| Group | IGBC rating | Our code(s) | Status | Guide on the website |
|---|---|---|---|---|
| Residential | IGBC Green Homes | IGBC-HOMES | Loaded (validated) |  |
| Residential | IGBC Green Residential Societies | IGBC-RS | Loaded (validated) |  |
| Residential | IGBC Green Affordable Housing | IGBC-AFH | Loaded (under validation) |  |
| Residential | IGBC NEST |  | **Missing** | guide PDF on the rating page (NEST PLUS 2024) |
| Commercial | IGBC Green New Buildings | IGBC-NB-OO, IGBC-NB-TO | Loaded (validated) |  |
| Commercial | IGBC Green Existing Buildings |  | **Missing** | O&M guide v2 and checklist PDFs on the page |
| Commercial | IGBC Health and Well-being |  | **Missing** | no rating guide link found on the page |
| Commercial | IGBC Green Healthcare | IGBC-HC-NEW, IGBC-HC-EX | Loaded (validated) |  |
| Commercial | IGBC Green Data Center | IGBC-DC-NEW, IGBC-DC-EX | Loaded (validated) |  |
| Commercial | IGBC Green Service Buildings |  | **Missing** | pilot abridged guide (May 2020) on the page |
| Commercial | IGBC Green Resorts | IGBC-RESORTS | Loaded (under validation) |  |
| Commercial | IGBC Green Interiors | IGBC-INT-NEW, IGBC-INT-EX | Loaded (under validation) |  |
| Commercial | IGBC Green Hotels |  | **Missing** | page links only New Buildings v3.0 addenda, no hotels guide |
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
| Net Zero | IGBC Net Zero Carbon |  | **Missing** | pilot rating system PDF on the page |
| Other typologies | IGBC Green Schools |  | **Missing** | no guide link on the page |
| Other typologies | IGBC Green Campus |  | **Missing** | pilot guide and v1.0 with second addendum (Jan 2026) on the page |
| Other typologies | IGBC Green Place of Worship |  | **Missing** | pilot rating guide on the page |

## What this means
- Nothing in the missing rows has been invented or approximated. They are simply not in the platform yet.
- Where a public guide exists on the rating's page, the next step is to transcribe names, points, flags and thresholds into `data/frameworks/` the same way as the existing ones, and record the source in `docs/FRAMEWORK_SOURCE_REGISTER.md`.
- Where the page links no guide (Cities, Existing Cities, Hill Habitat, the transit and rail ratings, Schools, Health and Well-being, Hotels), the credit list cannot be taken from the website and needs the publisher's documents.
- All loaded IGBC ratings remain platform-supported only, with no official certification rights.
