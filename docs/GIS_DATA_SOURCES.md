# GIS, climate and data sources

This is an independent personal learning and technology project. It is not an official employer initiative and there is no NRSC/ISRO collaboration.

## In the platform
- **Sites:** building coordinates, boundary polygons (corner points typed on the Map page), portfolio map, optional tile basemap (`MAP_TILE_URL`).
- **Climate indicators:** entered by people, each with a source and evidence type (`app/resilience.py`).
- **Hazard layers:** an administrator uploads a GeoJSON FeatureCollection of polygons for one hazard (`properties.level` = low, moderate, high or very_high) with provider, source URL, licence, data year, resolution and version. A layer starts as a draft; approval needs an https URL, a licence, a data year and an explicit `terms_verified` confirmation; retiring needs a reason; the history is kept and the content is hashed.
- **Screening** (`GET /buildings/{id}/hazard-screen`): the level at the registered point and, with a site boundary, the share of the footprint in each level (a 24x24 grid sample, so an estimate). Layers are shown separately, never averaged. A hazard with no approved layer is reported as **no data**, never as low.
- **Climate connectors** (`app/climatedata.py`, off unless `CLIMATE_DATA_ENABLED=1`): Open-Meteo (historical weather) and NASA POWER (solar and meteorology). Each fetch records provider, years, coordinates sent, licence, source URL, a SHA-256 of the response and the summary. **The parsers were tested against fixtures only, never the live services.** Check each provider's terms and attribution before enabling.
- **Weather normalisation** (`WEATHER_ENABLED=1`): Open-Meteo degree days; not exercised against the live service. It and the climate connectors send the building's rounded coordinates to a third party, which is why they are opt-in.

**The platform ships no hazard data.** Which public datasets may be used, and on what terms, has not been verified.

## Bhuvan land cover (NRSC/ISRO)
`app/bhuvan.py`, off unless `BHUVAN_ENABLED=1`, because a lookup sends the chosen area to NRSC. It gives class shares and change around a building or inside its boundary (1:250,000 yearly 2004-05 to 2018-19, or 1:50,000), the class at the building's point, and district figures (2005-06, 2011-12). The maps are coarse: they describe the surroundings, not the plot, and are never a certification input without a person confirming them.

- **Approval is pending** (the owner intends to obtain it). Until then the feature stays off by default and is used for testing only, not for published results.
- **Terms of use are not verified**; no terms page was found from the API pages.
- A token is needed per theme and lasts about a day. It is pasted for one request (or set in `BHUVAN_TOKEN_LULC_250K`, `_50K` or `_STATS`); the application does not store pasted tokens.
- Request formats and class codes come from the Bhuvan API documentation. A dummy token is rejected with `invalid_token`, a token for another service with `insufficient_scope`.
- Checked with real tokens on 2026-12-25 (sample area in central Bengaluru): single-year 1:250,000, 1:50,000, point and district requests answered, and all four work from the Map page. Requests for several years at once, or `all`, returned an empty reply, so the connector asks one year at a time.
- Listed by the API page but not integrated: village geocoding and reverse geocoding, postal and hospital proximity (Andhra Pradesh only), routing, ellipsoid-to-geoid height conversion.

## MOSDAC (Space Applications Centre, ISRO)
- The project owner holds an approved MOSDAC registration (website and SFTP download). It is a MOSDAC account, not a Bhuvan approval, and says nothing about Bhuvan's terms.
- Stated condition: acknowledge MOSDAC in any publication that uses MOSDAC data. Further reuse rights have not been checked.
- The platform uses no MOSDAC data. No account details or passwords belong in this repository.

## Not implemented
Sentinel, Landsat, MODIS, ERA5 or other connectors; raster handling and zonal statistics; PostGIS; drawing on a basemap or loading boundary files; polygon holes (outer rings only, ignored holes are counted); automated hazard datasets; a climate-risk score computed from hazard layers (risk scoring uses people-entered indicators).
