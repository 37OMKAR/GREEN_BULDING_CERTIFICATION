# IGBC coverage

Checked against https://igbc.in/igbcratingsystems on 2026-12-13 and re-checked on 2026-12-14. The page states 34 ratings in six groups (Residential 4, Commercial 9, Industrial 2, Built Environment 10, Net Zero 4, Other Building Typologies 5) and its readable text names 32; the other two could not be identified.

**24 of the 32 named ratings are loaded (NESTPLUS as imported only) and 8 are not**, because their pages link no public guide. NEST Self-developed Tenements, found separately, is also loaded. Counted by page link, 28 of the pages linked (36 links, with duplicates) are loaded and 8 are not. All 42 IGBC framework files trace to a rating page.

Loaded ratings are platform-supported only, with no official certification rights.

| Group | IGBC rating | Our codes | Status | Source note |
|---|---|---|---|---|
| Residential | Green Homes | IGBC-HOMES | validated | |
| Residential | Green Residential Societies | IGBC-RS | validated | |
| Residential | Green Affordable Housing | IGBC-AFH | under validation | |
| Residential | NEST Self-developed Tenements | IGBC-NEST-TEN | under validation | Checklist prints 35 points, items add to 36 |
| Residential | NESTPLUS | IGBC-NEST-NEW, -EX | imported only | 2024 presentation without per-parameter points |
| Commercial | Green New Buildings | IGBC-NB-OO, -TO | validated | |
| Commercial | Green Existing Buildings | IGBC-EB | under validation | O&M guide v2 |
| Commercial | Health and Well-being | IGBC-HWB | under validation | Pilot guide |
| Commercial | Green Healthcare | IGBC-HC-NEW, -EX | validated | |
| Commercial | Green Data Center | IGBC-DC-NEW, -EX | validated | |
| Commercial | Green Service Buildings | IGBC-SB-NEW, -EX | under validation | Pilot guide, May 2020 |
| Commercial | Green Resorts | IGBC-RESORTS | under validation | |
| Commercial | Green Interiors | IGBC-INT-NEW, -EX | under validation | |
| Commercial | Green Hotels | IGBC-HOTELS-NEW, -EX | under validation | Pilot guide |
| Industrial | Green Factory Buildings | IGBC-FACTORY | validated | |
| Industrial | Green Logistics Parks and Warehouses | IGBC-LOG-OO, -TO, -FIT (new and existing) | under validation | 6 files |
| Built Environment | Green Townships | IGBC-TOWN | under validation | |
| Built Environment | Green Landscapes | IGBC-LAND-L, -S | under validation | |
| Built Environment | Green Villages | IGBC-VILLAGE | under validation | |
| Net Zero | Net Zero Energy | IGBC-NZE | under validation | |
| Net Zero | Net Zero Water | IGBC-NZ-WATER | under validation | |
| Net Zero | Net Zero Waste | IGBC-NZW-DC, -OP | under validation | |
| Net Zero | Net Zero Carbon | IGBC-NZC-DC, -OP | under validation | Pilot rating system |
| Other | Green Campus | IGBC-CAMPUS-NEW, -EX | under validation | v1.0 with second addendum, January 2026 |
| Other | Green Place of Worship | IGBC-POW-NEW, -EX | under validation | Pilot guide |
| Built Environment | Green Cities | | **not loaded** | Only a short brochure without a checklist |
| Built Environment | Green Existing Cities | | **not loaded** | |
| Built Environment | Green Hill Habitat | | **not loaded** | |
| Built Environment | Green Mass Rapid Transit System | | **not loaded** | |
| Built Environment | Green Existing Mass Rapid Transit System | | **not loaded** | |
| Built Environment | Green Railway Stations | | **not loaded** | |
| Built Environment | Green High Speed Rail | | **not loaded** | |
| Other | Green Schools | | **not loaded** | |

Nothing for the missing ratings has been invented or approximated: they need the publisher's documents. To add a rating, transcribe names, points, flags and thresholds into `data/frameworks/` with its source details. Unresolved points in loaded ratings (totals that differ from the printed figure, conditions the platform records but does not calculate) are in the [validation report](FRAMEWORK_VALIDATION_REPORT.md); sources are in the [source register](FRAMEWORK_SOURCE_REGISTER.md).
