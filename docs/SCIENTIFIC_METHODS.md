# Scientific Methods — Gram Darpan Smart Village Monitoring System

## 1. Satellite Sources & Observation Periods
- **Sentinel-2 Level-2A (Surface Reflectance)**: Acquired from AWS Earth Search / Microsoft Planetary Computer STAC catalogs (`B02, B03, B04, B08, B11, B12, SCL`) clipped to each village's EPSG:4326 boundary and reprojected onto the 10m UTM analysis grid.
- **Sentinel-1 C-Band SAR (GRD)**: Dual-polarization backscatter (`VV_db`, `VH_db`) calibrated to decibels (`10 * log10(max(intensity, 1e-7))`).
- **Copernicus DEM GLO-30**: 30m elevation resampled to 10m UTM (`elevation_aligned.tif`) with Horn's 3x3 slope (`slope_aligned.tif`).
- **Reference Labels**: ESA WorldCover 10m (2021 edition, `worldcover_aligned.tif`).

## 2. Cloud Masking & Temporal Compositing
- Sentinel-2 Scene Classification Layer (SCL) classes `(0, 1, 3, 7, 8, 9, 10)` are masked as invalid optical observations **before** bilinear resampling (`nodata = NaN`), preventing `-9999` nodata bleed.
- Classes `2` (dark surface) and `6` (water) are preserved.
- Multi-scene seasonal median compositing (`max_season_span_days = 120`) fills partial clouds and records `optical_obs_count.tif` and `optical_provenance.json`.

## 3. Spectral Indices & Feature Engineering
- `NDVI = (B08 - B04) / (B08 + B04)` clipped to `[-1.0, 1.0]`, masked where denominator `<= 0` or SCL invalid.
- `NDWI (McFeeters) = (B03 - B08) / (B03 + B08)` clipped to `[-1.0, 1.0]`.
- **9-Feature Generalized LULC Schema (`hist_gb_9feat_v2`)**:
  `VV_db`, `VH_db`, `SAR_CR (VH_db - VV_db)`, `RelElev (Elevation - village median)`, `TPI (3x3 Topographic Position Index)`, `Slope`, `NDVI`, `NDWI`, `OpticalValid`.

## 4. Area Calculations & Change Detection
- Polygon areas are projected to World Cylindrical Equal Area (`EPSG:6933`); raster pixel areas require a meter-based projected CRS (`get_raster_pixel_area_hectares` rejects geographic degree CRSs).
- **Observed Temporal Change** (bi-temporal S2 NDVI/NDWI with 60-day seasonal check and 5-pixel / `0.05 ha` MMU) is strictly separated from **Reference Classification Disagreement** (ESA WorldCover 2021 vs ML prediction).

## 5. Uncertainty & Limitations
- Model probabilities (`predict_proba`) are **uncalibrated**; pixels with `max(proba) < 0.55` are flagged as low-confidence.
- ESA WorldCover 2021 labels vs 2026 Sentinel-2 imagery introduce a 5-year temporal gap (crop rotation / fallow drift).
- Spectral indices are remote-sensing proxies and do not directly measure soil fertility, groundwater, or crop yield.
