# GIS data sources

## Implemented
- Building coordinates, site boundary polygons, GeoJSON, configurable map tiles (`MAP_TILE_URL`), portfolio map.
- Screening climate indicators entered by people with a source and evidence type (`/buildings/{id}/climate`, `app/resilience.py`).
- Optional Open-Meteo weather normalisation (`WEATHER_ENABLED=1`; needs outbound access to the Open-Meteo host, which this build environment does not allow, so it was not exercised live).
- **Hazard layers (Phase 5, migration 0043):** an administrator uploads a GeoJSON FeatureCollection of polygons with `properties.level` (low/moderate/high/very_high) for one hazard, with provider, https source URL, licence, data year, resolution and version. A layer starts as a draft and is approved only with an https URL, a licence, a data year and an explicit `terms_verified` confirmation; retiring needs a reason; status changes are kept in the layer history; the uploaded content is hashed.
- **Screening** (`GET /buildings/{id}/hazard-screen`): point-in-polygon at the registered coordinates and, when a site boundary exists, the share of the footprint in each level (regular 24x24 grid sample, so an estimate of area share, not an exact overlay). Layers are shown separately, never averaged. A hazard with no approved layer is reported as **no data**, never as low. Results are not written into the climate profile automatically.

- **Bhuvan (NRSC/ISRO) land-cover statistics** (`app/bhuvan.py`, `POST /buildings/{id}/land-cover`, migration 0048): off unless `BHUVAN_ENABLED=1`, because a lookup sends the chosen area to NRSC; needs a Bhuvan access token. The maps are coarse and describe the surroundings, not the plot. **Terms of use have not been verified.**

## Not implemented
- Connectors for Sentinel, Landsat, MODIS, ERA5 or other external sources beyond those named on this page (Open-Meteo, NASA POWER and Bhuvan land cover are implemented), raster handling and true zonal statistics, PostGIS, polygon holes (outer rings only; the number of ignored holes is recorded), automated hazard datasets.
- **The platform ships no hazard data.** Which public datasets may be used, and under what terms, has not been verified; an administrator must obtain data from a source whose licence permits this use and record that confirmation (`terms_verified`).
- No automatic climate-risk score from layers; the existing risk score still uses people-entered indicators.

## Climate data connectors (Phase 5)
Open-Meteo (historical weather) and NASA POWER (solar and meteorology) are implemented in `app/climatedata.py`. They are disabled unless an administrator sets `CLIMATE_DATA_ENABLED=1`, because they send the building's rounded coordinates to a third party. Each fetch records the provider, years, coordinates sent, licence, source URL, a SHA-256 of the response and the derived summary. **The parsers have only been tested against fixtures, not the live services.** Check each provider's terms and attribution before enabling in production.
