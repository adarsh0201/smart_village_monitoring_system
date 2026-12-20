# Phase 4.1 — Mandatory Pre-Acquisition Gates & Grid Policy

These five checks are locked in as mandatory acceptance gates before and during Phase 4.1 acquisition (`Oct–Nov 2024` vs `Oct–Nov 2026`). No imagery has been downloaded and no database records have been modified.

1. **Sentinel-2 Post-Acquisition Quality Gate:**
   - Tile-level `eo:cloud_cover` metadata is used only for candidate screening, never as proof of AOI quality.
   - Every acquired Sentinel-2 epoch must be verified **after** download/clipping for:
     - AOI-level SCL-valid pixel percentage (`SCL` classes excluding `0, 1, 3, 7, 8, 9, 10`) `>= 90%` (or documented fallback threshold if cloudy).
     - Multi-granule MGRS seam/overlap consistency (`Juggaur, Itaunja, Baidpura, Parasana, Phoolpur, Tulsipur, Ujhiyani, Haswapara`).
     - Final common-grid valid-pixel coverage `>= 95%` inside the village boundary.

2. **Sentinel-1 Comparability Gate:**
   - Exact `relative_orbit` and `orbit_state` (`ascending`/`descending`) matching is necessary but **not sufficient**.
   - Every S1 pair must also verify:
     - Polarization (`IW VV+VH`, `10 m` dB backscatter).
     - Acquisition geometry and incidence-angle compatibility (`view:incidence_angle` / swath consistency).
     - Processing consistency (`sentinel-1-rtc` vs `sentinel-1-grd`, radiometric calibration, terrain correction, speckle/resampling).

3. **Bhatkaon (ID 27) SAR Provenance Reconciliation Gate (Before Any New SAR Acquisition):**
   - Preserve the 4 existing GeoTIFFs under `media/satellite/sar/village_27/S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc/` (`VV_db.tif`, `VH_db.tif`, `SAR_CrossRatio_VH_VV.tif`, `SAR_RVI.tif`) untouched.
   - Reconcile their missing `SatelliteScene` / `SatelliteBand` provenance in PostgreSQL (`COLLECTION: sentinel-1-rtc`, `RELATIVE_ORBIT: 92`, `ORBIT_STATE: descending`, `ACQUISITION_DATES: 2026-11-21`, `ACTUAL_COVERAGE_PCT: 100.00%`, `SOURCE_SCENES: S1D_IW_GRDH_1SDV_20261121T002740_..._rtc,S1D_IW_GRDH_1SDV_20261121T002715_..._rtc`) before acquiring historical `2024` SAR data.

4. **Temporal Comparison Design Gate:**
   - **Primary Design:** `October–November 2024` vs `October–November 2026` (`Rabi / Post-Monsoon`, `±30` DOY tolerance) across all 20 villages.
   - **Optional Separate Analysis:** `March–April 2026` (`Zaid / Pre-Monsoon`) is strictly an optional seasonal contrast and will never be substituted for the primary `Oct–Nov 2024 vs Oct–Nov 2026` historical comparison.

5. **Canonical Grid Consistency Policy:**
   - Every temporal pair (`T1` and `T2` S2 indices, S1 SAR rasters, and Epoch 1 / Epoch 2 LULC predictions) for village `V` must be reprojected/resampled onto that village's canonical `10.0 m × 10.0 m` UTM grid defined by `dem/village_<id>/elevation_aligned.tif`:
     - Exact target CRS (`EPSG:32642` / `32643` / `32644` / `32645`), exact `height × width`, and exact affine geotransform (`10.0 m` pixel alignment, zero sub-pixel shift).
     - Continuous variables (`NDVI`, `NDWI`, `VV_db`, `VH_db`): bilinear/average resampling with strict NoData preservation (`NaN`).
     - Categorical variables (`SCL`, `LULC`): nearest-neighbor resampling with strict NoData preservation (`0` / `255`).
