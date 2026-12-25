# Stage 2: geospatial and climate intelligence

Independent personal learning and technology project. It is not an official employer initiative and there is no NRSC/ISRO collaboration.

## Where each Stage 2 aim stands (2026-12-25)

| Aim | In the platform today | Still to do |
|---|---|---|
| Climate intelligence (flood, heat, cyclone, water stress) | Manual indicators with source and evidence type, admin-uploaded hazard layers screened against point and boundary, risk scoring | Real hazard layers with verified reuse terms; live weather providers not verified against the real services |
| Land use and land cover | Bhuvan LULC connector (1:250,000 yearly 2004-05 to 2018-19, and 1:50,000), class shares and change around a building or inside its boundary; off by default | Confirm the answer format with a real token; verify terms of use |
| Satellite-based assessment | Optional map tile URL (`MAP_TILE_URL`) | Bhuvan/NRSC service integration (access not yet verified) |
| Geospatial building intelligence | Coordinates, site boundary (entered as corner points on the Map page), area, hazard screening | Drawing on a basemap; GeoJSON file upload for boundaries |
| Digital building passport | Passport on the building profile; dashboard panel across buildings | Surrounding-environment section |
| Whole-life carbon | Operational and embodied calculations with a factor registry and material catalogue | A single whole-life view by life-cycle stage over the building's life |

## Bhuvan land cover: what was checked (2026-12-25)

- Request formats, parameters and class codes are taken from the Bhuvan API's own documentation pages.
- Both endpoints were reachable and rejected a dummy token with `invalid_token`.
- **Not verified:** an answer to a real token. The parsers follow the documented samples.
- **Not verified:** terms of use (no terms page was found from the API pages).
- A token is needed per theme and expires after about a day. It is used for one request and not stored.
- A lookup sends the chosen polygon to NRSC. It is off unless `BHUVAN_ENABLED=1`.
- These maps are coarse. They describe the surroundings, not the plot, and are never a certification input without a person confirming them.

## Other services the Bhuvan API page lists

Village geocoding and reverse geocoding, postal and hospital proximity (Andhra Pradesh only), routing, and ellipsoid-to-geoid height conversion. None is integrated.
