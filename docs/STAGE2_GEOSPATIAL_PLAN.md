# Stage 2: geospatial and climate intelligence

Independent personal learning and technology project. It is not an official employer initiative and there is no NRSC/ISRO collaboration.

## Where each Stage 2 aim stands (2026-12-25)

| Aim | In the platform today | Still to do |
|---|---|---|
| Climate intelligence (flood, heat, cyclone, water stress) | Manual indicators with source and evidence type, admin-uploaded hazard layers screened against point and boundary, risk scoring | Real hazard layers with verified reuse terms; live weather providers not verified against the real services |
| Land use and land cover | Nothing | Choose a dataset, check its terms, compute class shares inside a site boundary |
| Satellite-based assessment | Optional map tile URL (`MAP_TILE_URL`) | Bhuvan/NRSC service integration (access not yet verified) |
| Geospatial building intelligence | Coordinates, site boundary (entered as corner points on the Map page), area, hazard screening | Drawing on a basemap; GeoJSON file upload for boundaries |
| Digital building passport | Passport on the building profile; dashboard panel across buildings | Surrounding-environment section |
| Whole-life carbon | Operational and embodied calculations with a factor registry and material catalogue | A single whole-life view by life-cycle stage over the building's life |

## Bhuvan / NRSC integration: what has to be established first

This session could not reach the Bhuvan or NRSC hosts, so nothing about their services has been checked. Before writing a connector, confirm from their own documentation:

1. Which services are offered (map tiles/WMS, APIs, downloads), and their layer names.
2. Whether a token or registration is needed, and how long it lasts.
3. Terms of use: attribution, storage of derived results, commercial use.
4. Resolution and data year of each layer, to be shown beside every result.

No layer name, endpoint or dataset is assumed in the code. Results from any layer are screening information, never a certification input without a person confirming them.
