# Satellite Observation Comparison Methodology (Phase 8.1A)

## 1. Observation Sources & Isolation
- **20 Pilot Locations:** Uses locally stored Sentinel-2 `ndvi.tif` and `ndwi.tif` rasters under `backend/media/satellite/indices/villages/<village_id>/<scene_id>/`.
- **82 Expanded Locations:** Uses locally stored `monitoring_100_villages/village_<id>/s2/` (Oct–Nov 2024 baseline) and `seasons/{winter,pre_monsoon,monsoon,post_monsoon}/` (2026 composites), plus remediated `change_detection_v2_inputs/` rasters where applicable.
- **Strict Isolation:** Exploratory comparison caches are stored separately under `backend/media/satellite/observation_comparisons/` (bounded at 200 directories) and never overwrite or fall back to official 2024–2026 Change Detection rasters.

## 2. Grid Alignment, Clipping & Formulas
- **Index Formulas:** `NDVI = (NIR - Red) / (NIR + Red)` and `NDWI = (Green - NIR) / (Green + NIR)`.
- **Difference Direction:** `Delta NDVI = NDVI(To Date) - NDVI(From Date)` and `Delta NDWI = NDWI(To Date) - NDWI(From Date)`.
- **Grid & Masking:** Reprojects `To Date` onto `From Date` native UTM grid when needed (`Resampling.bilinear`), rejects non-finite / out-of-range `[-1, +1]` values, clips to the authoritative `village.boundary` polygon, and intersects valid pixels across both dates (`common_valid`).
- **Area Calculation:** Computed in **`EPSG:6933`** (`aoi_area_ha / aoi_pixels * pixel_count`).

## 3. Descriptive Change Thresholds & Caveats
- **Increased:** `delta > +0.05` | **Relatively stable:** `-0.05 <= delta <= +0.05` | **Decreased:** `delta < -0.05` (configurable descriptive tolerances, not statistical significance tests).
- **Non-Causation:** Spectral shifts do not establish deforestation, drought, groundwater depletion, water volume change, or environmental improvement/degradation.
