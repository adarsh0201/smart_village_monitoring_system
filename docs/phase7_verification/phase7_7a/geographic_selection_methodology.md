# Phase 7.7A — Geographic Selection Methodology (100 Administrative Villages)

## 1. Authoritative Boundary Source
- **Source:** Survey of India Village Boundaries published via the National Water Data Portal (`https://nwdp.nwic.gov.in/dataset/village-boundary`).
- **Original CRS:** `EPSG:7755` (WGS 84 / India NSF LCC); transformed to `EPSG:4326` for GeoJSON interchange and `EPSG:6933` for equal-area calculations.

## 2. Pilot Reconciliation & Replacement Policy
- **18 Verified Existing Pilot Villages:** 15 Uttar Pradesh villages + 3 Rajasthan villages (Piplantri, Kothariya, Mandawa) matched Survey of India boundaries with `IoU = 1.000` and `100%` interior raster coverage.
- **2 Unresolved Existing Pilot Sites:**
  - **Bhadla (ID 4):** Synthetic `1.5 km` analysis buffer (`688.0 ha`) vs. `Bhadlachuhron Ki Basti` (`10,784.1 ha`, `IoU = 0.055`).
  - **Kuldhara (ID 5):** Mapped heritage analysis area (`688.8 ha`) vs. `Ganeshdas Ki Dhani` (`3,771.9 ha`, `IoU = 0.116`).
  - Retained in existing DB without deletion; **2 replacement Rajasthan administrative villages** were selected to reach `10` verified Rajasthan villages and `100` total verified administrative villages.

## 3. Selection Criteria for 82 New Villages
- **District Dispersion:** At most `1` village selected per district, stepped deterministically across all eligible districts in each state (`7` RJ, `10` MP, `10` PB, `10` MH, `10` GJ, `10` OR, `10` KA, `10` BR, `5` AS).
- **Area Bounds:** `100 ha` to `2,500 ha` (`EPSG:6933`) so 10 m rasters remain computationally tractable.
- **Non-Circularity:** No villages were selected based on model prediction outputs; uninhabited/forest-only codes were excluded.
- **Geometry Validation:** `100/100` geometries are valid (`0` repairs needed), non-empty `Polygon`/`MultiPolygon` with unique Census 2011 `vlcode`s.
