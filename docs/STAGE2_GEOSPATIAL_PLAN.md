# Stage 2: geospatial and climate intelligence

Independent personal learning and technology project. It is not an official employer initiative and there is no NRSC/ISRO collaboration.

## Where each Stage 2 aim stands (2026-12-25)

| Aim | In the platform today | Still to do |
|---|---|---|
| Climate intelligence (flood, heat, cyclone, water stress) | Manual indicators with source and evidence type, admin-uploaded hazard layers screened against point and boundary, risk scoring | Real hazard layers with verified reuse terms; live weather providers not verified against the real services |
| Land use and land cover | Bhuvan LULC connector (1:250,000 yearly 2004-05 to 2018-19, and 1:50,000), class shares and change around a building or inside its boundary, the class at the building's point, and district figures (2005-06, 2011-12); off by default | Bhuvan approval and terms of use |
| Satellite-based assessment | Optional map tile URL (`MAP_TILE_URL`) | Bhuvan/NRSC service integration (access not yet verified) |
| Geospatial building intelligence | Coordinates, site boundary (entered as corner points on the Map page), area, hazard screening | Drawing on a basemap; GeoJSON file upload for boundaries |
| Digital building passport | Passport on the building profile; dashboard panel across buildings | Surrounding-environment section |
| Whole-life carbon | Operational and embodied calculations with a factor registry and material catalogue | A single whole-life view by life-cycle stage over the building's life |

## Bhuvan land cover: what was checked (2026-12-25)

- Request formats, parameters and class codes are taken from the Bhuvan API's own documentation pages.
- A dummy token is rejected with `invalid_token`; a token for another service with `insufficient_scope`.
- **Not verified:** terms of use (no terms page was found from the API pages).
- A token is needed per theme and expires after about a day. It is used for one request and not stored.
- A lookup sends the chosen polygon to NRSC. It is off unless `BHUVAN_ENABLED=1`.
- These maps are coarse. They describe the surroundings, not the plot, and are never a certification input without a person confirming them.

## Approval status

Bhuvan approval is **pending** (the owner intends to obtain it). Until then: one-day tokens, pasted in when needed and never stored; the feature stays off by default, terms stay marked unverified, and use is limited to testing, not published results.

## Checked with real tokens (2026-12-25, sample area in central Bengaluru)

- Single-year 1:250,000 area, 1:50,000 area, point class and district figures all answered, and all four work from the Map page (browser test with a demo building).
- Requests for several years at once, or `all`, ended with an empty reply; the connector asks one year at a time.

## Other services the Bhuvan API page lists

Village geocoding and reverse geocoding, postal and hospital proximity (Andhra Pradesh only), routing, and ellipsoid-to-geoid height conversion. None is integrated.

## MOSDAC (Space Applications Centre, ISRO)

- The project owner holds an approved MOSDAC registration (website and SFTP download). It is a MOSDAC account, not a Bhuvan approval, and says nothing about Bhuvan's terms.
- Stated condition: acknowledge MOSDAC in any publication that uses MOSDAC data. Reuse rights beyond that have not been checked.
- No MOSDAC data is used by the platform yet. No account details or passwords belong in this repository.
