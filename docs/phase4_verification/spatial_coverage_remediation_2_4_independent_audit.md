# Phase 4 Remediation 2.4 — Independent Post-Recovery Spatial Coverage Audit

**Project:** Satellite Data-Based Smart Village Monitoring System  
**Branch:** `feature/phase4-scientific-validation` (read-only audit; zero modifications to DB, rasters, models, git history, or `stash@{0}`)  
**Audit Date:** 2026-12-13  
**Audited Report:** [spatial_coverage_remediation_2_3.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_remediation_2_3.md)

---

## Executive Verdicts by Audit Category

| Audit Category | Verdict | Summary of Independent Evidence |
|---|---|---|
| **1. All-20-Village Coverage Verification** | **PASS** | Independently recomputed (`EPSG:6933` + raw `rasterio` opening of all GeoTIFFs including `SAR_CrossRatio_VH_VV.tif`); `20/20` villages achieve `98.56%–100.26%` valid prediction coverage (`complete_coverage`). |
| **2. Three Recovered Villages & Bhatkaon `100.04%` Investigation** | **PASS (with scale-discretization note)** | Ujhiyani (`99.99%`), Baidpura (`99.97%`), and Bhatkaon (`100.04%` pixel-center / `99.8948%` exact continuous `EPSG:6933` intersection) verified directly; `100.04%` explained quantitatively as UTM conformal scale (`+0.07%`) + discrete center sampling (`+0.35 px` across `177` edge cells). |
| **3. Acquisition Provenance & Non-Duplication** | **PASS** | Ujhiyani & Baidpura DEM mosaics carry `N26_E079,N26_E078` (`MOSAIC_COVERAGE_PCT=100.00`); S2 mosaics use same-date `2026-11-26` `44RKQ+44RLQ` (`obs_count` strictly `{0, 1}`, `0` overlap double-counting); Bhatkaon SAR Option A carries compatible `rel_orbit=92` slices `002740+002715`. |
| **4. Database Integrity vs Baseline** | **PASS** | Zero duplicate scenes/bands/indices; zero unintended changes to the 17 untouched villages (`Mandawa` unchanged at `98.56%`); expected `+2` `S2C_44RKQ` scenes (`+14` bands, `+8` indices) and clean update of Bhatkaon scene `id=18`. |
| **5. Backup Integrity (`remediation_2_3_backup_20261213T125400Z`)** | **PARTIAL** | All `50/50` backed-up raster files match manifest byte sizes and SHA-256 digests (`0` mismatches/extras/stray tmp files); minor gap: DB backup is structured JSON metadata only rather than a full `pg_dump` SQL file. |
| **6. Code Review (Windowed COG, Atomic Writes, CRS/NoData)** | **PARTIAL** | `sar_ingestion.py` windowed COG reads, `dem_ingestion.py` multi-tile mosaicking + atomic writes, and `quality.py` multi-MGRS compositing pass review; two secondary/legacy paths (`download_and_clip_sar_raster` intermediate raw write & `process_sar_scene_for_village`) still write non-atomically, and `coverage.py` does not explicitly open `SAR_CrossRatio_VH_VV.tif`. |

---

## 1. Independent All-20-Village Coverage Table (Task 1)

Every metric below was recalculated independently from PostGIS geometries (`EPSG:6933`), raw `VV_db.tif`, `VH_db.tif`, `SAR_CrossRatio_VH_VV.tif` (`SAR_CR`), `elevation_aligned.tif`, `slope_aligned.tif`, `NDVI.tif`, `NDWI.tif`, `SCL.tif`, and `rf_predicted_lulc.tif` using strict pixel-center masking (`all_touched=False`).

| ID | Village | State | Mon Status | Boundary (ha, `EPSG:6933`) | CRS / Shape | DEM | Slope | VV / VH / SAR_CR | Optical Valid | Common All-9 | Valid Pred (ha / %) | NoData In-Poly (ha / %) | Class |
|---:|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | Piplantri | Rajasthan | `completed` | 273.3032 | `32643` `[204,212]` | 99.93% | 99.93% | 99.93% | 99.90% | 99.90% | 273.1000 (99.93%) | 0.2032 (0.07%) | `complete_coverage` |
| 2 | Kothariya | Rajasthan | `completed` | 296.8410 | `32643` `[222,266]` | 99.91% | 99.91% | 99.91% | 99.85% | 99.85% | 296.5800 (99.91%) | 0.2610 (0.09%) | `complete_coverage` |
| 3 | Mandawa | Rajasthan | `completed` | 1889.4153 | `32643` `[528,657]` | 99.91% | 99.91% | 98.56% | 99.91% | 98.56% | 1862.1800 (98.56%) | 27.2353 (1.44%) | `complete_coverage` |
| 4 | Bhadla | Rajasthan | `completed` | 687.9708 | `32643` `[301,301]` | 100.16% | 100.16% | 100.16% | 100.16% | 100.16% | 689.0900 (100.16%) | 0.0000 (0.00%) | `complete_coverage` |
| 5 | Kuldhara | Rajasthan | `completed` | 688.8475 | `32642` `[301,301]` | 100.00% | 100.00% | 100.00% | 99.91% | 99.91% | 688.8600 (100.00%) | 0.0000 (0.00%) | `complete_coverage` |
| 22 | Gahmar | UP | `completed` | 821.8674 | `32645` `[353,452]` | 100.16% | 100.16% | 100.16% | 99.91% | 99.91% | 823.2200 (100.16%) | 0.0000 (0.00%) | `complete_coverage` |
| 23 | Saifai | UP | `completed` | 509.8468 | `32644` `[339,344]` | 100.02% | 100.02% | 100.02% | 99.80% | 99.80% | 509.9300 (100.02%) | 0.0000 (0.00%) | `complete_coverage` |
| 24 | Juggaur | UP | `completed` | 856.9035 | `32644` `[408,320]` | 99.91% | 99.91% | 99.91% | 99.91% | 99.91% | 856.1400 (99.91%) | 0.7635 (0.09%) | `complete_coverage` |
| 25 | Itaunja | UP | `completed` | 242.1025 | `32644` `[211,205]` | 99.91% | 99.91% | 99.91% | 99.91% | 99.91% | 241.8800 (99.91%) | 0.2225 (0.09%) | `complete_coverage` |
| 26 | Dumri Khas | UP | `completed` | 20.1517 | `32644` `[56,64]` | 100.09% | 100.09% | 100.09% | 98.55% | 98.55% | 20.1700 (100.09%) | 0.0000 (0.00%) | `complete_coverage` |
| **27** | **Bhatkaon** | UP | `completed` | **9.5966** | `32644` `[33,61]` | 100.04% | 100.04% | **100.04%** | 99.93% | **99.93%** | **9.6000 (100.04%)** | **0.0000 (0.00%)** | **`complete_coverage`** |
| 28 | Chainpur | UP | `completed` | 160.1350 | `32645` `[119,217]` | 100.14% | 100.14% | 100.14% | 98.83% | 98.83% | 160.3600 (100.14%) | 0.0000 (0.00%) | `complete_coverage` |
| 29 | Sonbarsa | UP | `completed` | 77.8782 | `32645` `[142,110]` | 100.26% | 100.26% | 100.26% | 92.77% | 92.77% | 78.0800 (100.26%) | 0.0000 (0.00%) | `complete_coverage` |
| 30 | Atirajpur | UP | `completed` | 312.0240 | `32644` `[296,220]` | 100.06% | 100.06% | 100.06% | 100.01% | 100.01% | 312.2200 (100.06%) | 0.0000 (0.00%) | `complete_coverage` |
| **31** | **Baidpura** | UP | `completed` | **270.3452** | `32644` `[207,274]` | **99.97%** | **99.97%** | 99.97% | **99.74%** | **99.74%** | **270.2600 (99.97%)** | **0.0852 (0.03%)** | **`complete_coverage`** |
| 32 | Parasana | UP | `completed` | 611.7751 | `32644` `[310,390]` | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 611.7900 (100.00%) | 0.0000 (0.00%) | `complete_coverage` |
| 33 | Phoolpur | UP | `completed` | 232.9651 | `32644` `[191,229]` | 100.02% | 100.02% | 100.02% | 99.99% | 99.99% | 233.0100 (100.02%) | 0.0000 (0.00%) | `complete_coverage` |
| 34 | Tulsipur | UP | `completed` | 169.0423 | `32644` `[225,143]` | 100.05% | 100.05% | 100.05% | 100.00% | 100.00% | 169.1200 (100.05%) | 0.0000 (0.00%) | `complete_coverage` |
| **35** | **Ujhiyani** | UP | `completed` | **307.2794** | `32644` `[294,217]` | **99.99%** | **99.99%** | 99.99% | **99.85%** | **99.85%** | **307.2400 (99.99%)** | **0.0394 (0.01%)** | **`complete_coverage`** |
| 36 | Haswapara | UP | `completed` | 425.1496 | `32644` `[321,256]` | 99.91% | 99.91% | 99.91% | 99.91% | 99.91% | 424.7800 (99.91%) | 0.3696 (0.09%) | `complete_coverage` |

*Discrepancy check against Remediation 2.3 report:* Zero numerical discrepancies; independently computed `SAR_CR` coverage matches `VV`/`VH` on every village (`20/20`).

---

## 2. Three Recovered Villages & Bhatkaon `100.04%` Quantitative Analysis (Task 2)

### Exact Pixel-Center vs. Continuous `EPSG:6933` Polygon Intersection
To test whether pixel-center coverage (`all_touched=False`) over- or under-estimates physical continuous coverage, every predicted cell intersecting each village's projected boundary was clipped geometrically in UTM (`EPSG:32644`) and re-integrated in equal-area **`EPSG:6933`**:

| Village (ID) | Equal-Area Boundary (`EPSG:6933`) | UTM Polygon Area (`EPSG:32644`) | Discrete Center Pixels (`pred_pixels` × `0.01 ha`) | UTM Centers Projected in `EPSG:6933` | Exact Continuous Intersection (`EPSG:6933`) | Partial Edge Cells Crossed | Discretization Overshoot |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Bhatkaon (`27`)** | `9.5966 ha` | `9.6033 ha` | `960 px` (`9.6000 ha`, `100.04%`) | `9.5934 ha` (`99.97%`) | **`9.5865 ha` (`99.8948%`)** | `177` | `+0.0135 ha` |
| **Baidpura (`31`)** | `270.3452 ha` | `270.3940 ha` | `27,026 px` (`270.2600 ha`, `99.97%`) | `270.2112 ha` (`99.95%`) | **`270.3189 ha` (`99.9903%`)** | `1,036` | `-0.0589 ha` |
| **Ujhiyani (`35`)** | `307.2794 ha` | `307.3354 ha` | `30,724 px` (`307.2400 ha`, `99.99%`) | `307.1840 ha` (`99.97%`) | **`307.2530 ha` (`99.9914%`)** | `1,072` | `-0.0130 ha` |

### Why Bhatkaon Reports `100.04%` and Whether the Calculation Is Appropriate
1. **Conformal UTM Scale Distortion (`+0.07%`):** Bhatkaon (`~83.46°E`) sits east of UTM Zone 44N's central meridian (`81°E`). Its true equal-area polygon is `9.5966 ha`, whereas the same polygon in planar `EPSG:32644` measures `9.6033 ha` — and `960` planar `10 m × 10 m` cells (`9.6000 ha` in UTM) actually measure `9.5934 ha` (`99.97%`) when projected into equal-area `EPSG:6933`.
2. **Discrete Pixel-Center Boundary Sampling:** Across `177` edge pixels straddling Bhatkaon's perimeter, slightly more partially-overlapping pixels had their centers inside the polygon than outside, giving `9.6000 ha / 9.5966 ha = 100.035%` -> rounded to **`100.04%`**, whereas exact continuous fractional overlap in `EPSG:6933` equals **`9.5865 ha` (`99.8948%`)**.
3. **Scientific Appropriateness:** `all_touched=False` avoids the `+9.2%` exterior bloat (`1,048` px = `10.48 ha`) seen with `all_touched=True` and reliably captures coverage gaps to within `±0.3%` across all 20 villages. However, dividing un-projected UTM cell area by an `EPSG:6933` polygon area without normalizing pixel area to `EPSG:6933` or clamping introduces small `>100%` display artifacts on full small/medium polygons (`100.04%`–`100.26%`). Scientifically, Bhatkaon's true continuous covered fraction is **`99.89%`**, comfortably exceeding `95%`.

---

## 3. Acquisition Provenance & Duplicate Check (Task 3)

| Village | Raster Provenance Verified On Disk |
|---|---|
| **Ujhiyani (`35`)** | **DEM (`30 m`, `EPSG:4326`, `[95,78]`):** `TILE_COUNT="2"`, `TILE_IDS="Copernicus_DSM_COG_10_N26_00_E079_00_DEM,Copernicus_DSM_COG_10_N26_00_E078_00_DEM"`, `MOSAIC_COVERAGE_PCT="100.00"`. Aligned to `VV_db.tif` (`EPSG:32644`, `[294,217]`, `10 m`).<br>**Optical:** `selection_method="multi_tile_mosaic"`, `mgrs_tiles=["44RKQ","44RLQ"]`, `observation_dates=["2026-11-26"]`, `season_span_days=0`, `aoi_cloud_cover_pct=0.0%`. `obs_count` histogram: `{0: 1302, 1: 62496}` (`0` double-counted pixels in overlap strip). `SCL` histogram: `{0: 1302, 4: 60, 5: 62436}` (`0` cloud/shadow). |
| **Baidpura (`31`)** | **DEM (`30 m`, `EPSG:4326`, `[67,100]`):** `TILE_COUNT="2"`, `TILE_IDS="Copernicus_DSM_COG_10_N26_00_E079_00_DEM,Copernicus_DSM_COG_10_N26_00_E078_00_DEM"`, `MOSAIC_COVERAGE_PCT="100.00"`. Aligned to `VV_db.tif` (`EPSG:32644`, `[207,274]`, `10 m`).<br>**Optical:** `selection_method="multi_tile_mosaic"`, `mgrs_tiles=["44RKQ","44RLQ"]`, `observation_dates=["2026-11-26"]`, `season_span_days=0`, `aoi_cloud_cover_pct=0.0%`. `obs_count` histogram: `{0: 1918, 1: 54800}` (`0` double-counted pixels). `SCL` histogram: `{0: 1918, 4: 5212, 5: 49588}`. |
| **Bhatkaon (`27`)** | **SAR (`EPSG:32644`, `[33,61]`, `nodata=-9999.0`):** All 4 GeoTIFFs (`VV_db.tif`, `VH_db.tif`, `SAR_CrossRatio_VH_VV.tif`, `SAR_RVI.tif`) share identical metadata: `SELECTION_METHOD="compatible_sar_mosaic"`, `COLLECTION="sentinel-1-rtc"`, `ORBIT_STATE="descending"`, `RELATIVE_ORBIT="92"`, `ACQUISITION_DATES="2026-11-21"`, `ACTUAL_COVERAGE_PCT="100.00"`, `SOURCE_SCENES="S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc,S1D_IW_GRDH_1SDV_20261121T002715_20261121T002740_005558_00AA46_rtc"`.<br>**Optical:** Untouched `S2B_44RQQ_20261026_0_L2A` (`obs_count` `{0: 66, 1: 1947}`, `SCL` `{0: 33, 4: 1630, 5: 350}`). |

**Compatibility Confirmation:** Zero incompatible scenes (cross-orbit SAR or out-of-season S2) and zero duplicate same-day overlap counts exist in any artifact.

---

## 4. Database Integrity Verification (Task 4)

- **Global Table Comparison (Pre-2.3 Baseline -> Current Production):**
  - `Village`: `20 → 20` (`20/20 unverified`, `20/20 completed`)
  - `SatelliteScene`: `46 → 48` (`+2`: new `S2C_44RKQ_20261126_0_L2A` scenes ID `49` for Ujhiyani, ID `50` for Baidpura)
  - `SatelliteBand`: `222 → 236` (`+14`: `7` bands × `2` newly ingested `S2C_44RKQ` scenes)
  - `SpectralIndex`: `132 → 140` (`+8`: `4` indices × `2` newly ingested `S2C_44RKQ` scenes)
  - `MonitoringRun`: `40 → 40` (unchanged)
  - `RegistryImportLog`: `2 → 2` (unchanged)
- **Target Record Update (`ID 18`, Bhatkaon S1):** Updated cleanly in-place (not duplicated) from `collection="sentinel-1-grd"` / `processing_level="GRD-IW"` to `collection="sentinel-1-rtc"` / `processing_level="IW-MOSAIC"` / `acquisition_date="2026-11-21T00:27:53.490264+00:00"`.
- **Uniqueness & Unrelated Villages:** `duplicate_scenes=[]`, `duplicate_bands=[]`, `duplicate_indices=[]`, `unrelated_village_diffs=[]` (`17` non-target villages including Mandawa ID `3` match the Remediation 2.0 baseline row-for-row).
- **Minor Historical Discrepancy Noted:** Existing untouched S1 scenes on Ujhiyani (`id=25`) and Baidpura (`id=21`) retain the historical `'sentinel-1-grd'`/`'GRD-IW'` label on `_rtc` IDs because their S1 layers were not re-ingested in 2.3.

---

## 5. Backup Integrity Verification (Task 5)

- **Location:** `C:\Users\bit\Desktop\smart-village-monitor\backend\backups\remediation_2_3_backup_20261213T125400Z`
- **Hash & File Completeness:** **`50 / 50`** backed-up files verified cleanly against `backup_and_preflight_manifest.json` (`sha256_matched=50`, `mismatched=[]`, `missing=[]`, `extra_unlisted_files_in_backup=[]`, `stray_tmp_files_in_backups_dir=[]`).
- **Restorable Coverage:** All pre-2.3 files for `dem`, `optical`, `villages`, `worldcover` (`35`, `31`) and `sar`, `worldcover` (`27`) can be restored directly by directory copy.
- **Identified Backup Gaps:**
  1. No full PostgreSQL binary/SQL dump (`pg_dump`) exists in `remediation_2_3_backup_20261213T125400Z`; database state for `35, 31, 27` is captured as structured JSON in `backup_and_preflight_manifest.json`, so rolling back DB records would require deleting `SatelliteScene` IDs `49` & `50` and reverting `SatelliteScene` ID `18` via Django ORM rather than `pg_restore`.
  2. Untouched S1 SAR files on Ujhiyani & Baidpura (`S1D_..._005529`) were intentionally excluded from the backup since they were read-only references.

---

## 6. Code Review Findings (Task 6)

1. **`sar_ingestion.py` (`_reproject_sar_polarization_to_grid` & `ingest_sentinel1_sar_mosaic`):**
   - **PASS:** Uses `transform_bounds(grid["crs"], src.crs, *grid_bounds, densify_pts=21)` + `rasterio.windows.from_bounds` (+4 px padded, clamped to `[0..src.width, 0..src.height]`) to read strictly the AOI window instead of full 1.86 GB COGs; rejects zero-overlap windows cleanly; preserves `0.0` nodata strictly without inventing SAR observations; enforces mutual `(VV > 0) & (VH > 0)` validity; supports `reference_raster_path`; uses `atomic_temp_path` for `VV_db.tif`, `VH_db.tif`, `SAR_CrossRatio_VH_VV.tif`, and `SAR_RVI.tif`.
   - **Minor Findings (Non-Atomic Legacy Paths Untouched in 2.3):** `download_and_clip_sar_raster` ([sar_ingestion.py#L577](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/sar_ingestion.py#L577), intermediate raw clip cleaned after calibration) and `process_sar_scene_for_village` ([sar_ingestion.py#L950-L959](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/sar_ingestion.py#L950-L959), unused legacy path) still call `rasterio.open(..., "w")` directly without `atomic_temp_path`.
2. **`dem_ingestion.py` (`mosaic_and_clip_dem_tiles`, `download_and_clip_dem`, `align_dem_to_sentinel`):**
   - **PASS:** Preserves valid `0.0 m` sea-level values by testing `np.isnan` & explicit `src.nodata` rather than zero-masking; validates CRS presence and <=15% resolution consistency across tiles; enforces `>= 95%` strict in-polygon coverage; writes all 4 outputs (`elevation_30m.tif`, `slope_30m.tif`, `elevation_aligned.tif`, `slope_aligned.tif`) atomically via `atomic_temp_path`.
3. **`coverage.py` (`assess_village_spatial_coverage` & `classify_spatial_coverage`):**
   - **PASS / Minor Observation:** Properly isolates `sar_valid`, `dem_valid`, `slope_valid`, `optical_valid`, `common_all9`, `predicted_coverage_pct`, `nodata_pct`, and `coverage_class`. Minor observation: `sar_ok` checks `VV_db.tif` & `VH_db.tif` directly without opening `SAR_CrossRatio_VH_VV.tif` (verified equal across all 20 villages in Task 1), and discrete UTM pixel counts divided by `EPSG:6933` polygon area produce `<= 0.26%` overshoots above `100%` (`100.04%`–`100.26%`).
4. **No Regressions Found:** `feature/phase4-scientific-validation`, `stash@{0}`, all model weights, and unrelated village data remain intact.
