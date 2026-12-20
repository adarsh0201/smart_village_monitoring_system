# Phase 4 Remediation 2.1 — Spatial Coverage and Ingestion Reliability

**Project:** Satellite Data-Based Smart Village Monitoring System  
**Branch:** `feature/phase4-scientific-validation` (`HEAD` & working tree preserved; zero commits, merges, resets, or stash modifications)  
**Date:** 2026-12-13  
**Prerequisite Audit:** [spatial_coverage_audit.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_audit.md)

---

## Executive Assessment

| Workstream | Verdict | Evidence Summary |
|---|---|---|
| 1. DEM Multi-Tile Mosaicking & Validation | **PASS** | `mosaic_and_clip_dem_tiles` validates CRS, positive/compatible resolution, preserves valid `0.0 m` pixels, mosaics all intersecting tiles, enforces `>=95%` strict in-polygon coverage, and writes atomic outputs. |
| 2. Sentinel-1 SAR Full-AOI Selection & Mosaicking | **PASS** | `select_sar_scenes_for_full_aoi`, `are_sar_scenes_compatible`, and `ingest_sentinel1_sar_mosaic` score compatible clusters (`collection`, `instrument_mode`, `VV/VH`, `orbit_state`, `relative_orbit`, temporal window), combine compatible scenes over a snapped full-AOI grid, enforce shared VV/VH NoData consistency, and never fabricate missing pixels. |
| 3. Sentinel-2 Multi-MGRS Compositing & Discovery | **PASS** | `build_optical_temporal_composite` mosaics same-date MGRS granules in `ref_crs` before NDVI/NDWI calculation & bilinear resampling (eliminating seam NaNs and same-day overlap double-counting in `optical_obs_count.tif`), and `acquire_sentinel2_optical` schedules across all intersecting MGRS tiles. |
| 4. Coverage API & Reporting Separation | **PASS** | `assess_village_spatial_coverage` exposed separately in `/api/villages/<id>/analytics/`, `/api/villages/state-summary/`, `/api/reports/villages/<id>/` (JSON & CSV), and `monitor_single_village` with explicit non-conflation disclaimers (`coverage_class` != LULC accuracy != `monitoring_status`). |
| 5. Automated & Frontend Regression Checks | **PASS** | `102/102` backend tests passed (`test_phase4_scientific`, `test_cloud_masking`, `test_phase3_pipeline`, `villages.tests`, `satellite`, `reports`, `change_detection`); `makemigrations --check` & `manage.py check` clean; `frontend` `oxlint` (`0` errors) & `vite build` clean. |
| Production Village Re-Acquisition (`35, 31, 27`) | **PENDING APPROVAL** | Per safety constraints, **no live imagery was downloaded and no production DB rows or GeoTIFFs were altered**. Real coverage on Ujhiyani, Baidpura, and Bhatkaon remains unchanged (`insufficient_coverage`) until approved re-ingestion runs. |

---

## 1. Root Causes Resolved in Code

1. **Copernicus DEM `tiles[0]` Single-Tile Truncation ([dem_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/dem_ingestion.py#L311-L550)):**
   - *Before:* `download_and_clip_dem` opened only `tiles[0]` (`N26_E079`), truncating villages crossing the `79.0°E` `1° × 1°` grid boundary (`Ujhiyani` dropped `96.31%`; `Baidpura` dropped `79.66%`).
   - *After:* `mosaic_and_clip_dem_tiles` opens every STAC candidate tile, verifies CRS, resolution compatibility, and spatial overlap against the AOI geometry, normalizes varying NoData sentinels into `float32` (`-9999.0`) without clobbering valid `0.0 m` sea-level values, merges via `rasterio.merge.merge`, clips to the PostGIS AOI, and raises `ValueError` if in-polygon DEM validity falls below `min_coverage_pct` (`95.0%`).

2. **Sentinel-1 Partial-Swath Single-Scene Selection ([sar_search.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/sar_search.py#L181-L210), [sar_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/sar_ingestion.py#L220-L790), [acquire_sentinel1_sar.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/management/commands/acquire_sentinel1_sar.py)):**
   - *Before:* `batch_ingest_sar_for_villages` queried `limit=1` and `acquire_sentinel1_sar` blindly grabbed `scenes[0]` without computing AOI footprint %, compatibility, or post-clip valid pixels (`Bhatkaon` accepted a `26.78%` swath edge).
   - *After:* `sar_search.py` exposes STAC item `geometry`, `bbox`, and `collection`. `select_sar_scenes_for_full_aoi` ranks compatible candidate groups (`sentinel-1-rtc` preferred, matching `collection`, `instrument_mode`, `VV/VH`, `orbit_state`, `relative_orbit`, `<=12` days), while `ingest_sentinel1_sar_mosaic` reprojects compatible candidates onto one full-AOI UTM reference grid (`_build_aoi_reference_grid`), combines valid pixels without inventing missing values, enforces shared `VV/VH` validity symmetry, writes scene provenance tags atomically, and rejects partial/insufficient stacks when `require_full_coverage=True`.

3. **Sentinel-2 Multi-MGRS Tile Seams & Early Stopping ([search.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/search.py#L134-L152), [quality.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/quality.py#L480-L890), [acquire_sentinel2_optical.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/management/commands/acquire_sentinel2_optical.py#L234-L295)):**
   - *Before:* `acquire_sentinel2_optical` stopped after the first scene with `aoi_cloud <= 5.0` even when an adjacent MGRS tile (`44RKQ` + `44RLQ`) was missing, and `build_optical_temporal_composite` resampled each granule individually (risking edge seam loss and double-counting same-day tile overlap in `optical_obs_count.tif`).
   - *After:* `acquire_sentinel2_optical` round-robins across every intersecting MGRS `tile_id` and waits until every intersecting tile achieves clean coverage. `build_optical_temporal_composite` groups granules by `observation_date`, merges same-day MGRS granules (in both same-CRS and cross-UTM setups via `WarpedVRT` + `rasterio.merge.merge`) prior to NDVI/NDWI calculation & resampling, counts same-day multi-tile passes as **1** observation in `optical_obs_count.tif`, and records `mgrs_tiles` and `per_date_mosaics` in `optical_provenance.json`.

4. **Spatial Coverage Exposure in Monitoring, Analytics & Reports ([coverage.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/coverage.py), [views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/views.py), [monitoring.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/monitoring.py), [reports/views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/reports/views.py)):**
   - Exposes separate metrics (`raster_footprint_pct`, `s2_footprint_pct`, `optical_valid_pct`, `sar_valid_pct`, `dem_coverage_pct`, `slope_coverage_pct`, `common_all9_pct`, `predicted_coverage_pct`, `nodata_pct`, `coverage_class`, `coverage_note`) across `/api/villages/<id>/analytics/`, `/api/villages/state-summary/` (`spatial_coverage_breakdown`), `/api/reports/villages/<id>/` (JSON & CSV), and `monitor_single_village` return payloads, automatically flagging incomplete coverage as `prediction_requires_review`.

---

## 2. Files Changed

| File | Summary of Change |
|---|---|
| [dem_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/dem_ingestion.py) | Added `mosaic_and_clip_dem_tiles`, `_normalize_dem_dataset_for_merge`, CRS/resolution/footprint/coverage validation, atomic writes, multi-tile metadata tags, and geometry passthrough in STAC search. |
| [sar_search.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/sar_search.py) | Added STAC `bbox`, `geometry`, and `collection` fields to SAR search output items. |
| [sar_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/sar_ingestion.py) | Added `calculate_scene_aoi_footprint_coverage`, `are_sar_scenes_compatible`, `select_sar_scenes_for_full_aoi`, `_build_aoi_reference_grid`, `_reproject_sar_polarization_to_grid`, `ingest_sentinel1_sar_mosaic`, mutual VV/VH NoData masking, atomic writes, and full-AOI `batch_ingest_sar_for_villages`. |
| [acquire_sentinel1_sar.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/management/commands/acquire_sentinel1_sar.py) | Switched default CLI scene acquisition (`limit=15`) to `ingest_sentinel1_sar_mosaic` instead of `scenes[0]`. |
| [search.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/search.py) | Added `bbox` and `geometry` to Sentinel-2 STAC result dictionaries. |
| [quality.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/quality.py) | Added `_parse_mgrs_tile_from_id`, `_load_masked_granule_bands`, `_compute_indices_and_align_to_ref`, and `_mosaic_same_date_granules_to_ref`; grouped by observation date inside `build_optical_temporal_composite`. |
| [acquire_sentinel2_optical.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/management/commands/acquire_sentinel2_optical.py) | Scheduled candidates across all intersecting MGRS `tile_id`s and prevented premature early exit before every tile achieves clean coverage. |
| [coverage.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/coverage.py) | Added `raster_footprint_pct`, `s2_footprint_pct`, `nodata_pct`, explicit `coverage_note` non-conflation text, and resilient media-root asset lookup. |
| [views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/views.py) | Integrated `spatial_coverage` into `build_village_data_quality_summary`, `VillageLulcAnalyticsView`, and `spatial_coverage_breakdown` in `StateDashboardSummaryView`. |
| [monitoring.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/monitoring.py) | Attached `spatial_coverage` and `coverage_warning` cleanly to `monitor_single_village` outputs (both fresh & cached runs). |
| [reports/views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/reports/views.py) | Exposed `spatial_coverage` in report JSON, report limitations, and CSV export `Coverage` rows. |
| [test_phase4_scientific.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/ml/tests/test_phase4_scientific.py#L3015-L3480) | Added isolated `SpatialCoverageRemediationTests` suite (`4` comprehensive multi-tile / SAR / MGRS / API test methods). |

---

## 3. Before / After Synthetic Verification Summary

| Scenario Tested (`SpatialCoverageRemediationTests`) | Before Remediation Behavior | Verified Remediated Synthetic Result |
|---|---|---|
| **DEM across `79.0°E` seam (`N26_E078` + `N26_E079`)** | Single tile (`N26_E079`) silently truncated west `~50%`. | Single partial tile (`~50%`) raises `ValueError`; two-tile mosaic returns `tile_count=2`, `mosaic_coverage_pct >= 99%`, preserves `0.0 m` valid elevation & positive Horn slopes; rejects `5x` resolution mismatch. |
| **SAR multi-scene & partial swath handling** | Single partial swath accepted silently; incompatible collections/orbits unguarded. | Selects `S1A_WEST_PARTIAL` + `S1A_EAST_COMPAT` (`union >= 98%`) while rejecting `S1A_INCOMPAT_GRD_DESC`; full mosaic achieves `>=99%` with identical VV/VH NoData mask; gapped pool leaves middle `[35:45]` strictly `-9999.0` NoData (`require_full_coverage=True` raises `ValueError`, `False` classifies `partial`). |
| **Sentinel-2 adjacent & cross-UTM MGRS seams** | Early stop skipped complementary MGRS tile; per-granule resampling risked seam holes & overlap `obs_count` doubling. | `S2A_44RKQ` + `S2A_44RLQ` same-date mosaic achieves `100.0%` coverage (`0` NaN seams, exact `NDVI = 0.50`, `obs_count = 1` across overlap, `2` only on distinct date); cross-UTM (`EPSG:32644` + `EPSG:32645`) achieves `>=98%`; CLI ingests both `44RLQ` and `44RKQ`. |
| **Coverage API vs Monitoring/Accuracy separation** | `monitoring_status='completed'` returned analytics without spatial coverage metrics. | Synthetic `20%` DEM village with `monitoring_status='completed'` returns `coverage_class='insufficient_coverage'`, `predicted_coverage_pct` ~ `20%`, `nodata_pct` ~ `80%`, `prediction_status='prediction_requires_review'`, `StateDashboardSummaryView` counter increment, Report JSON/CSV rows, and `monitor_single_village` `coverage_warning`. |

---

## 4. Actual Automated Verification Outputs

### Backend Checks & Full Suite (`task-6273`, isolated `test_smart_village_db`)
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
# Ran 102 tests in 38.988s
# OK
```

### Frontend Regression Verification (`task-6245`)
```powershell
Set-Location frontend; npm run lint; npm run build
# Found 3 warnings and 0 errors. (3 pre-existing warnings; 0 new errors)
# vite v8.3.6 building client environment for production...
# ✓ 2183 modules transformed.
# dist/assets/index-Cm_BuSLp.js 622.58 kB │ gzip: 181.95 kB
# ✓ built in 3.11s (LINT_EXIT=0 BUILD_EXIT=0)
```

### Production Invariance Check
- `Villages: {'unverified': 20}`, `Monitoring: {'completed': 20}`, `Scenes: 46`, `Bands: 222`, `Indices: 132`.

---

## 5. Remaining Data-Acquisition Requirements & Production Rollout Plan

Because real imagery downloads were explicitly excluded from this task, **Ujhiyani (`35`), Baidpura (`31`), and Bhatkaon (`27`) remain truncated on disk until approved re-acquisition executes.** Upon explicit authorization for live Planetary Computer STAC / Copernicus access:

1. **Pre-Run Backup:** Snapshot `backend/media/satellite/dem/village_{31,35}`, `backend/media/satellite/sar/village_{3,27}`, `backend/media/satellite/optical/village_{31,35}`, and `backend/media/satellite/worldcover/village_{27,31,35}`.
2. **DEM Mosaicking + Alignment (`Ujhiyani`, `Baidpura`):**
   ```powershell
   python manage.py acquire_dem --village Baidpura --force
   python manage.py acquire_dem --village Ujhiyani --force
   ```
   *(Expected to fetch and mosaic both `N26_E078` and `N26_E079` across `79.0°E`, raising DEM/Slope coverage from `3.69%` / `20.34%` toward `~100%`.)*
3. **Full-AOI SAR Mosaic Re-Acquisition (`Bhatkaon`, optional perimeter gap `Mandawa`):**
   ```powershell
   python manage.py acquire_sentinel1_sar --village Bhatkaon --collection sentinel-1-rtc --force
   python manage.py acquire_sentinel1_sar --village Mandawa --collection sentinel-1-rtc --force
   ```
4. **Sentinel-2 Multi-MGRS Re-Compositing (`Baidpura`, `Ujhiyani` western edge `16.11%` / `10.42%`):**
   ```powershell
   python manage.py acquire_sentinel2_optical --village Baidpura --force
   python manage.py acquire_sentinel2_optical --village Ujhiyani --force
   ```
5. **Post-Acquisition Re-Inference & Coverage Audit Re-Run:**
   - Re-run `predict_village_lulc_raster` ONLY for `[27, 31, 35, 3]` (without modifying model weights in `rf_lulc.joblib`).
   - Re-run read-only spatial coverage audit across all 20 villages to verify updated `predicted_coverage_pct` and `complete_coverage` transition before updating production documentation.
