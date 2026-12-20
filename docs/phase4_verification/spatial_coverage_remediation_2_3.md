# Phase 4 Remediation 2.3 — Controlled Live Satellite Data Acquisition and Coverage Recovery

**Project:** Satellite Data-Based Smart Village Monitoring System  
**Branch:** `feature/phase4-scientific-validation` (no commits, merges, resets, or branch switches; `stash@{0}` preserved)  
**Execution Date:** 2026-12-13  
**Authorized Targets:** Ujhiyani (`ID 35`), Baidpura (`ID 31`), Bhatkaon (`ID 27`)  
**Prerequisite Plan:** [targeted_acquisition_plan.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/targeted_acquisition_plan.md)

---

## Executive Recovery Verdict: **PASS (3/3 Targets Recovered >= 95%)**

All three authorized villages exceeded the **>= 95% valid prediction coverage** target based on direct post-ingestion raster inspection against their `EPSG:6933` PostGIS boundaries:

| Village (ID) | Boundary Area (`EPSG:6933`) | Before Coverage (`class`) | After Valid Prediction Coverage (`class`) | After NoData Area (`%`) | Target (>= 95%) |
|---|---:|---:|---:|---:|---|
| **Ujhiyani (`35`)** | `307.2794 ha` | `3.69%` (`insufficient_coverage`) | **`99.99%`** (`307.24 ha`, `complete_coverage`) | `0.0394 ha` (`0.01%`) | **PASS** |
| **Baidpura (`31`)** | `270.3452 ha` | `20.34%` (`insufficient_coverage`) | **`99.97%`** (`270.26 ha`, `complete_coverage`) | `0.0852 ha` (`0.03%`) | **PASS** |
| **Bhatkaon (`27`)** | `9.5966 ha` | `26.78%` (`insufficient_coverage`) | **`100.04%`** (`9.60 ha`, `complete_coverage`) | `0.0000 ha` (`0.00%`) | **PASS** |
| **Mandawa (`3`)** *(Excluded / Untouched)* | `1889.4153 ha` | `98.56%` (`complete_coverage`) | **`98.56%`** *(Unchanged per scope rule)* | `27.2353 ha` (`1.44%`) | Untouched |
| **Pilot Fleet Total (`20/20`)** | — | `17 complete / 3 insufficient` | **`20 / 20 complete_coverage`** | — | **20/20** |

> [!NOTE]
> `100.04%` (`9.60 ha` / `960 px` at `0.01 ha/px` vs `9.5966 ha` `EPSG:6933` area) on Bhatkaon reflects discrete `10 m` UTM grid pixel discretization along a `9.6 ha` polygon boundary. Spatial coverage measures valid pixels inside the polygon and does not imply LULC classification accuracy (`hist_gb_9feat_v2` 4-village holdout `Macro F1 = 0.3636`; Bhatkaon `LOW_CONF_PCT = 49.14%`, Ujhiyani `35.18%`, Baidpura `37.99%`).

---

## 1. Pre-Ingestion Verification & Safety Backup

1. **Timestamped Backup Created Before Any Write:**
   - Path: `C:\Users\bit\Desktop\smart-village-monitor\backend\backups\remediation_2_3_backup_20261213T125400Z`
   - Contents: `50` original artifact files (with SHA-256 manifest in `backup_and_preflight_manifest.json`) spanning existing `dem`, `optical`, `villages`, `sar` (village `27`), and `worldcover` directories plus DB baseline JSON.
2. **Pre-Ingestion STAC Asset & HTTP HEAD Verification:**
   - **COP-DEM (`cop-dem-glo-30`, MPC STAC, `EPSG:4326`, `30 m`):**
     - `Copernicus_DSM_COG_10_N26_00_E078_00_DEM`: HTTP `200`, `42,316,056 B` full 1°×1° COG, ETag `"0x8D975BCBA8E867B"`.
     - `Copernicus_DSM_COG_10_N26_00_E079_00_DEM`: HTTP `200`, `41,957,572 B` full 1°×1° COG, ETag `"0x8D975BCEF99EA9E"`.
   - **Sentinel-2 L2A (`sentinel-2-l2a`, AWS Earth Search, `EPSG:32644`, `S2MSI2A`, Baseline `05.13`):**
     - `S2C_44RKQ_20261126_0_L2A`: `2026-11-26T05:31:33.077Z`, scene cloud `0.000491%`, all 7 band COGs HTTP `200` (exact same baseline `05.13`, sensor `S2C`, and overpass date as existing `S2C_44RLQ_20261126_0_L2A` acquired at `05:31:29.421Z`).
   - **Sentinel-1 RTC (`sentinel-1-rtc`, MPC STAC, `IW`, `VV+VH`, `descending`, `relative_orbit=92`, `2026-11-21`):**
     - Existing slice `S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc`: HTTP `200` (`vv=1,863,053,174 B`, `vh=1,860,842,732 B`).
     - Option A slice `S1D_IW_GRDH_1SDV_20261121T002715_20261121T002740_005558_00AA46_rtc`: HTTP `200` (`vv=1,859,532,833 B`, `vh=1,858,775,561 B`, `2026-11-21T00:27:28.490662Z`). Verified `are_sar_scenes_compatible = (True, "compatible")`.
     - *(Option B orbit `19` verified incompatible with orbit `92`, held unexecuted because Option A succeeded directly.)*
3. **Production Engineering Bug Caught & Resolved During Live COG Streaming:**
   - First SAR Option A run timed out a 15-minute MPC SAS token (`HTTP 403` at tile 1502) because `_reproject_sar_polarization_to_grid` in [sar_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/sar_ingestion.py#L519-L558) called `src.read(1)` on the entire `1.86 GB` COG instead of a windowed AOI read.
   - Updated `_reproject_sar_polarization_to_grid` to compute `rasterio.windows.from_bounds` (+ 4 px padding) and stream strictly the AOI window, and updated `align_dem_to_sentinel` in [dem_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/dem_ingestion.py#L774-L810) to write aligned DEM/slope outputs atomically via `atomic_temp_path` while supporting `reference_raster_path` inside `ingest_sentinel1_sar_mosaic`. Re-execution completed all checks & Bhatkaon mosaic + prediction in **61 seconds**.

---

## 2. Actual Acquired Products, Sizes & Processing Outcomes

### 2.1 Ujhiyani (`ID 35`, Etawah, UP)
- **DEM Multi-Tile Mosaic:** `Copernicus_DSM_COG_10_N26_00_E079_00_DEM` + `Copernicus_DSM_COG_10_N26_00_E078_00_DEM` (`TILE_COUNT=2`, `MOSAIC_COVERAGE_PCT=100.00`).
  - `elevation_30m.tif`: `13,236 B`, `EPSG:4326`, `[95, 78]`, `3,810` valid px; aligned `elevation_aligned.tif`: `95,007 B`, `EPSG:32644`, `[294, 217]`, `10 m`, `transform [10, 0, 299650, 0, -10, 2984040]`, `31,262` valid px; `slope_aligned.tif`: `117,616 B`.
- **Sentinel-2 Same-Date MGRS Mosaic:** Streamed 7 clipped band COGs for `S2C_44RKQ_20261126_0_L2A` (`B02=91,233 B`, `B03=91,772 B`, `B04=93,569 B`, `B08=98,144 B`, `B11=24,731 B`, `B12=25,333 B`, `SCL=507 B`; total `425,289 B` / `0.41 MB`), derived 4 per-scene indices, and composited same-date `['44RKQ', '44RLQ']` (`selection_method="multi_tile_mosaic"`, `2026-11-26`, `obs_count` min=`0` max=`1`, `NDVI.tif` `220,942 B`, `NDWI.tif` `216,754 B`, `SCL.tif` `1,419 B`, `optical_obs_count.tif` `1,359 B`).
- **RF Prediction (`hist_gb_9feat_v2`, weights unchanged):** `rf_predicted_lulc.tif` (`6,842 B`), `rf_max_probability.tif` (`114,402 B`), `rf_review_mask.tif` (`5,951 B`), `[294, 217]`, `31,262` valid grid px (`30,724` strictly inside PostGIS polygon).

### 2.2 Baidpura (`ID 31`, Etawah, UP)
- **DEM Multi-Tile Mosaic:** `Copernicus_DSM_COG_10_N26_00_E079_00_DEM` + `Copernicus_DSM_COG_10_N26_00_E078_00_DEM` (`TILE_COUNT=2`, `MOSAIC_COVERAGE_PCT=100.00`).
  - `elevation_30m.tif`: `11,862 B`, `EPSG:4326`, `[67, 100]`, `3,362` valid px; aligned `elevation_aligned.tif`: `84,495 B`, `EPSG:32644`, `[207, 274]`, `10 m`, `transform [10, 0, 299340, 0, -10, 2974550]`, `27,550` valid px; `slope_aligned.tif`: `103,816 B`.
- **Sentinel-2 Same-Date MGRS Mosaic:** Streamed 7 clipped band COGs for `S2C_44RKQ_20261126_0_L2A` (`B02=82,431 B`, `B03=82,916 B`, `B04=86,230 B`, `B08=90,503 B`, `B11=22,601 B`, `B12=23,026 B`, `SCL=1,584 B`; total `389,291 B` / `0.37 MB`), composited same-date `['44RKQ', '44RLQ']` (`selection_method="multi_tile_mosaic"`, `obs_count` min=`0` max=`1`, `NDVI.tif` `195,790 B`, `NDWI.tif` `194,492 B`, `SCL.tif` `2,985 B`, `optical_obs_count.tif` `1,349 B`).
- **RF Prediction (`hist_gb_9feat_v2`):** `rf_predicted_lulc.tif` (`6,554 B`), `rf_max_probability.tif` (`100,868 B`), `rf_review_mask.tif` (`5,793 B`), `[207, 274]`, `27,550` valid grid px (`27,026` strictly inside PostGIS polygon).

### 2.3 Bhatkaon (`ID 27`, Gorakhpur, UP)
- **Sentinel-1 Option A Same-Pass Compatible Mosaic (`rel_orbit=92`, `descending`, `2026-11-21`):**
  - Mosaicked `S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc` (`26.77%`, `290` px) + `S1D_IW_GRDH_1SDV_20261121T002715_20261121T002740_005558_00AA46_rtc` (`73.23%`, `+765` px) directly onto the **established Bhatkaon reference grid** (`EPSG:32644`, `[33, 61]`, `10 m`, `transform [10, 0, 745540, 0, -10, 2924450]`) -> `ACTUAL_COVERAGE_PCT = 100.00` (`1,055` AOI grid px, zero interpolation).
  - Updated SAR products atomically: `VV_db.tif` (`5,366 B`), `VH_db.tif` (`5,222 B`), `SAR_CrossRatio_VH_VV.tif` (`5,375 B`), `SAR_RVI.tif` (`5,229 B`) with `SELECTION_METHOD="compatible_sar_mosaic"`, `COLLECTION="sentinel-1-rtc"`, `SOURCE_SCENES` preserving both slice IDs.
- **RF Prediction (`hist_gb_9feat_v2`):** `rf_predicted_lulc.tif` (`1,868 B`), `rf_max_probability.tif` (`4,846 B`), `rf_review_mask.tif` (`1,267 B`), `[33, 61]`, `1,048` valid grid px (`960` strictly inside PostGIS polygon).

---

## 3. Detailed Before vs. After Coverage & Database Comparison

### Spatial Coverage Metrics Across All Required Layers
| Village | Phase | Boundary (ha) | DEM Valid | Slope Valid | SAR Valid | Optical Valid | Common All-9 | Predicted In-Poly | NoData | Coverage Class |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Ujhiyani (`35`)** | **Before** | `307.2794` | `3.69%` | `3.69%` | `99.99%` | `89.58%` | `3.69%` | `3.69%` (`11.34 ha`) | `96.31%` (`295.94 ha`) | `insufficient_coverage` |
| **Ujhiyani (`35`)** | **After** | `307.2794` | **`99.99%`** | **`99.99%`** | `99.99%` | **`99.85%`** | **`99.85%`** | **`99.99%`** (`307.24 ha`) | **`0.01%`** (`0.04 ha`) | **`complete_coverage`** |
| **Baidpura (`31`)** | **Before** | `270.3452` | `20.34%` | `20.34%` | `99.97%` | `83.89%` | `20.34%` | `20.34%` (`54.98 ha`) | `79.66%` (`215.37 ha`) | `insufficient_coverage` |
| **Baidpura (`31`)** | **After** | `270.3452` | **`99.97%`** | **`99.97%`** | `99.97%` | **`99.74%`** | **`99.74%`** | **`99.97%`** (`270.26 ha`) | **`0.03%`** (`0.09 ha`) | **`complete_coverage`** |
| **Bhatkaon (`27`)** | **Before** | `9.5966` | `100.04%` | `100.04%` | `26.78%` | `99.93%` | `26.78%` | `26.78%` (`2.57 ha`) | `73.22%` (`7.03 ha`) | `insufficient_coverage` |
| **Bhatkaon (`27`)** | **After** | `9.5966` | `100.04%` | `100.04%` | **`100.04%`** | `99.93%` | **`99.93%`** | **`100.04%`** (`9.60 ha`) | **`0.00%`** (`0.00 ha`) | **`complete_coverage`** |

### Production Database Changes (Zero Duplicates / Zero Unrelated Record Edits)
- **Global Counts Before → After:**
  - `Village`: `20 → 20` (all `registry_status='unverified'`, `monitoring_status='completed'`)
  - `SatelliteScene`: `46 → 48` (`+2` new `S2C_44RKQ_20261126_0_L2A` scenes: ID `49` on Ujhiyani, ID `50` on Baidpura; Bhatkaon SAR mosaic updated existing ID `18` cleanly to `collection='sentinel-1-rtc'`, `processing_level='IW-MOSAIC'`, `aoi_cloud_cover=0.0`)
  - `SatelliteBand`: `222 → 236` (`+14`: `7` new bands × `2` S2 `44RKQ` scenes)
  - `SpectralIndex`: `132 → 140` (`+8`: `4` new indices × `2` S2 `44RKQ` scenes)
  - `MonitoringRun`: `40 → 40` (unchanged)

---

## 4. Automated Verification & Test Output (`task-6381`, Post-Final Code & Acquisition)

```powershell
backend\venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run
# No changes detected

backend\venv\Scripts\python.exe backend/manage.py check
# System check identified no issues (0 silenced).

backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific ml.tests.test_cloud_masking ml.tests.test_phase3_pipeline villages.tests satellite reports change_detection --verbosity=2
# ...
# test_coverage_api_serialization_and_non_conflation (ml.tests.test_phase4_scientific.SpatialCoverageRemediationTests) ... ok
# test_dem_multi_tile_mosaicking_and_incomplete_rejection (ml.tests.test_phase4_scientific.SpatialCoverageRemediationTests) ... ok
# test_sar_full_aoi_selection_compatibility_mosaicking_and_partial_detection (ml.tests.test_phase4_scientific.SpatialCoverageRemediationTests) ... ok
# test_sentinel2_multi_mgrs_compositing_same_and_cross_utm_plus_candidate_selection (ml.tests.test_phase4_scientific.SpatialCoverageRemediationTests) ... ok
# test_area_unit_identities_resolutions_and_invalid_crs (ml.tests.test_phase4_scientific.SpatialCoverageValidationTests) ... ok
# test_synthetic_coverage_full_partial_holes_outside_crs_resolution_misaligned (ml.tests.test_phase4_scientific.SpatialCoverageValidationTests) ... ok
# ----------------------------------------------------------------------
# Ran 102 tests in 40.723s
# OK
```

---

## 5. Remaining Limitations
1. **Model Uncertainty & Thematic Accuracy:** Achieving `>= 99.9%` spatial completeness does not raise classification accuracy on its own (`hist_gb_9feat_v2` uncalibrated scores still flag `35.18%` of Ujhiyani, `37.99%` of Baidpura, and `49.14%` of Bhatkaon pixels below the `0.60` probability review threshold).
2. **Mandawa (`ID 3`):** Excluded per task boundaries; remains untouched at `98.56%` (`27.2353 ha` western SAR swath gap).
3. **Registry Provenance:** Official LGD/subdistrict/boundary-source provenance remains incomplete (`20/20` `unverified`), completely independent of this spatial coverage recovery.
4. **Baseline Inventory Snapshots:** [spatial_coverage_inventory.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_inventory.json) and [spatial_coverage_inventory.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_inventory.csv) remain preserved as the Remediation 2.0 pre-recovery baseline.
