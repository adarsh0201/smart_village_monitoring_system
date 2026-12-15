# Phase 4 Remediation 2.5 — Raster Write Safety and Coverage Integrity

**Project:** Satellite Data-Based Smart Village Monitoring System  
**Branch:** `feature/phase4-scientific-validation` (unchanged; zero commits/merges/resets; `stash@{0}` preserved)  
**Predecessor Audit:** [spatial_coverage_remediation_2_4_independent_audit.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_remediation_2_4_independent_audit.md)  
**Execution Scope:** Code hardening + isolated tests only (zero production DB edits, zero raster re-writes, zero model retraining, zero downloads)

---

## Executive Verdicts

| Workstream | Verdict | Summary |
|---|---|---|
| **Task 1 — Atomic SAR & GeoTIFF Writes** | **PASS** | All remaining direct final-path GeoTIFF writers (`download_and_clip_sar_raster`, `process_sar_scene_for_village`, `clip_geotiff_to_village`, `worldcover_aligned.tif`) replaced with closed-temp-validated atomic writes (`os.replace`) and all-or-nothing multi-file staging. Zero non-atomic `rasterio.open(..., "w")` writes remain in production code. |
| **Task 2 — Nine-Feature Validation** | **PASS** | `coverage.py` explicitly validates all 9 model inputs (`VV_db`, `VH_db`, `SAR_CrossRatio_VH_VV`, `RelElev`, `TPI`, `Slope`, `NDVI`, `NDWI`, `OpticalValid`) for CRS, identical dimensions & affine transforms, dtypes, NoData declarations, finiteness, and `SAR_CR == VH_dB - VV_dB`. Missing/invalid mandatory features force `unavailable_or_invalid`. |
| **Task 3 — Standardized `EPSG:6933` Coverage** | **PASS** | Geographic boundary and raster intersections standardized on equal-area `EPSG:6933`, strictly separating `pixel_centre_coverage_pct`, `continuous_intersection_coverage_pct`, and `model_valid_coverage_pct`. `>100%` overshoot eliminated across all `20/20` pilot villages (`Bhatkaon`: `100.04% -> 99.90%`, `Sonbarsa`: `100.26% -> 99.99%`). |
| **Task 4 — Backup Recoverability Audit** | **PASS (Audit Complete)** | Confirmed existing backup (`remediation_2_3_backup_20261213T125400Z`) restores `50/50` pre-2.3 raster files and STAC provenance, while `before_db` JSON omits columns/sequences needed for native full DB restoration; documented custom-format `pg_dump -Fc` (`PostgreSQL 18.6`) procedure for future ingestion ops. |
| **Task 5 — Automated Verification** | **PASS** | `makemigrations --check --dry-run` clean, `manage.py check` clean, isolated test suite **`104/104` PASS** (`22.946s`), and read-only `20/20` village coverage check shows `feature_validation.passed=True` on all `20` villages. |

---

## 1. Changed Files & Engineering Summary

1. **[concurrency.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/concurrency.py):**
   - Added `_crs_matches` (via `pyproj.CRS`, immune to Windows PostGIS `PROJ_LIB` layout mismatches), `_transforms_match`, `_nodata_matches`, `validate_written_geotiff(raster_path, expected_meta, require_crs=True)`, `atomic_write_geotiff_group(items, require_crs=True)`, and `atomic_geotiff_write(...)`.
   - Enforces shape/band validation on input arrays, writes to a sibling `.tmp_<pid>_<tid>_<uuid>_<name>` file in the target directory, **closes** the write handle, **re-opens and validates** size, readability, CRS, affine transform, width/height/band count, dtype, and NoData, and **only after all rasters in the group pass**, promotes them via `atomic_file_replace` (`os.replace`). On any error, all temp files are removed in `finally`, leaving pre-existing valid destinations untouched.
2. **[sar_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/sar_ingestion.py):**
   - `download_and_clip_sar_raster`: replaced direct `rasterio.open(output_path, "w")` with `atomic_geotiff_write`.
   - `process_sar_scene_for_village`: wrapped `VV_raw.tif`/`VH_raw.tif` cleanup in `try ... finally` and replaced direct writes for `VV_db.tif`, `VH_db.tif`, `SAR_CrossRatio_VH_VV.tif`, and `SAR_RVI.tif` with `atomic_write_geotiff_group`.
   - `ingest_sentinel1_sar_scene` & `ingest_sentinel1_sar_mosaic`: upgraded sequential per-file `atomic_temp_path` writes to closed+validated `atomic_write_geotiff_group`, plus `finally` cleanup for temporary `VV_raw.tif`/`VH_raw.tif`.
3. **[clipping.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/clipping.py):**
   - Replaced direct `rasterio.open(output_raster_path, "w")` inside `clip_geotiff_to_village` with `atomic_geotiff_write` (updated default `BOUNDARY_SOURCE` tag to neutral `"Village Boundary Geometry"`).
4. **[worldcover_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/worldcover_ingestion.py):**
   - Replaced direct `rasterio.open(aligned_output_path, "w")` with `atomic_geotiff_write` and converted the secondary `dem_alt_path` copy to `atomic_temp_path`.
5. **[coverage.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/coverage.py) & [views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/views.py):**
   - Added `validate_nine_model_features(...)` validating all 9 inputs: `VV_db`, `VH_db`, `SAR_CrossRatio_VH_VV`, `RelElev` (explicit `RelElev.tif` or derived from validated `elevation_aligned.tif`), `TPI` (explicit `TPI.tif` or derived from `elevation_aligned.tif`), `Slope` (`Slope.tif` / `slope_aligned.tif`), `NDVI`, `NDWI`, and `OpticalValid` (explicit `OpticalValid.tif` or validated `SCL.tif + NDVI.tif + NDWI.tif`).
   - Enforces exact CRS matching (projected only), identical `(height, width)`, matching affine transform, expected dtypes (`float32` / `uint8`), declared NoData consistency, finiteness, physical `[-1, 1]` bounds on NDVI/NDWI, and strict `SAR_CrossRatio_VH_VV == VH_dB - VV_dB` (no missing/leaked CR pixels and max abs diff `<= 1e-2`).
   - Added `_continuous_mask_area_6933(...)` computing continuous geometric intersections in `EPSG:6933` (vectorized polygonization + segmentized reprojection + intersection clamped strictly to `<= boundary_area`), separating `pixel_centre_coverage_pct`, `continuous_intersection_coverage_pct`, and `model_valid_coverage_pct`, and surfacing them alongside `feature_validation_passed` in `villages/views.py`.
6. **[test_phase4_scientific.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/ml/tests/test_phase4_scientific.py):**
   - Updated `_stage_raster_stack` to write consistent `SAR_CrossRatio_VH_VV.tif` (`VH_db - VV_db`, `nodata=-9999.0`) by default (`include_sar_cr=True`).
   - Updated misaligned optical grid scenario (`v_mis` in `SpatialCoverageValidationTests`) from Remediation 2.0's `complete_coverage` expectation to Remediation 2.5's strict alignment contract (`feature_validation["passed"] is False`, `coverage_class == "unavailable_or_invalid"`).
   - Added `SpatialCoverageRemediation25Tests` covering atomic SAR writes, interrupted group writes, existing-file SHA-256 preservation, exact/partial/boundary-sliver/cross-CRS/NoData-hole `EPSG:6933` intersections, missing `SAR_CrossRatio_VH_VV.tif`, and corrupted cross-ratio formula detection.

---

## 2. Production Read-Only Validation (`20/20` Villages)

Executed read-only against existing `smart_village_db` and `backend/media/satellite` (no writes):
- **Nine-feature validation (`feature_validation.passed`):** `20 / 20` `True` (`0` errors, `SAR_CrossRatio_VH_VV` max abs diff `0.00e+00`).
- **Standardized `EPSG:6933` coverage bounds:** Maximum coverage across all `20` villages is **`100.00%`** (`0` values `> 100.00%`). Selected examples vs. Remediation 2.4 pixel-center UTM ratios:
  - `Bhatkaon (27)`: `pixel_centre=100.00%`, `continuous_intersection=99.90%`, `model_valid=99.85%`, `complete_coverage` (previously reported `100.04%`).
  - `Baidpura (31)`: `pixel_centre=100.00%`, `continuous_intersection=99.99%`, `model_valid=99.77%`, `complete_coverage`.
  - `Ujhiyani (35)`: `pixel_centre=100.00%`, `continuous_intersection=99.99%`, `model_valid=99.85%`, `complete_coverage`.
  - `Sonbarsa (29)`: `pixel_centre=100.00%`, `continuous_intersection=99.99%`, `model_valid=92.52%`, `complete_coverage` (previously reported `100.26%`).
  - `Mandawa (3)` *(untouched)*: `pixel_centre=98.65%`, `continuous_intersection=98.65%`, `model_valid=98.64%`, `complete_coverage`.

---

## 3. Task 4 — Backup Recoverability Evaluation & `pg_dump` Design

Audit of `backend/backups/remediation_2_3_backup_20261213T125400Z` (`backup_and_preflight_manifest.json`, read-only):
- **Original raster files — RESTORABLE (`50/50`):** All `dem`, `optical`, `villages`, `sar` (`village_27`), and `worldcover` files overwritten during 2.3 match SHA-256 checksums and can be restored verbatim by directory copy. *(Untouched reference files on `35`/`31` S1 SAR were not modified and intentionally omitted.)*
- **Database records & relationships — PARTIAL (requires custom ORM scripting):** `before_db` snapshots select fields on `SatelliteScene`, `SatelliteBand`, and `SpectralIndex`, but omits columns (`processing_level`, `aoi_cloud_cover`, `cloud_cover`, `provider`, `footprint`, `error_message`, `is_provisional_aoi`, index summary stats `min_value`/`max_value`/`mean`/`median`/`std_dev`, `png_path`, `cloud_masked`, timestamps), `Village` (`monitoring_status`, `last_monitored_at`), `MonitoringRun`, and PostgreSQL auto-increment sequence states.
- **Acquisition provenance — RESTORABLE:** Pre-2.3 `optical_provenance.json` files and full STAC item metadata (`stac_s1_verified`, `stac_s2_verified`) are preserved.
- **Recommended `pg_dump` Custom-Format (`-Fc`) Standard (Verified Available: `pg_dump (PostgreSQL) 18.6` & `pg_restore.exe` at `C:\Program Files\PostgreSQL\18\bin\`):**
  Before any future production ingestion/migration, create a transactional binary dump alongside raster backups:
  ```powershell
  & "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" `
    --format=custom --compress=6 --no-owner --no-acl `
    --host=127.0.0.1 --port=5432 --username=postgres `
    --file="backend\backups\<op_tag>\smart_village_db.dump" smart_village_db
  ```
  - **Verification (`--list` dry inspection):** `pg_restore --list "...\smart_village_db.dump"` confirms complete TOC (tables, PostGIS extensions, indexes, FK constraints, sequences).
  - **Restore capability:** `pg_restore --clean --if-exists --no-owner --no-acl --dbname=smart_village_db "...\smart_village_db.dump"` restores full row fidelity, PostGIS geometries, foreign keys, and `setval` sequences deterministically without custom ORM scripts.

---

## 4. Verification Commands & Outputs

```powershell
# 1. Production GeoTIFF write audit (post-final edit)
# Result: 0 non-atomic rasterio.open(..., "w") calls remaining in production code.

# 2. Focused Remediation 2.5 tests (task-6637)
backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific.SpatialCoverageValidationTests ml.tests.test_phase4_scientific.SpatialCoverageRemediation25Tests --verbosity=2
# Ran 4 tests in 2.155s -> OK

# 3. Migration consistency, Django system check & full regression suite (task-6642)
backend\venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run
# No changes detected
backend\venv\Scripts\python.exe backend/manage.py check
# System check identified no issues (0 silenced).
backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific ml.tests.test_cloud_masking ml.tests.test_phase3_pipeline villages.tests satellite reports change_detection --verbosity=2
# Ran 104 tests in 22.946s -> OK
```

## 5. Remaining Limitations
1. Production backups in `remediation_2_3_backup_20261213T125400Z` remain untouched per constraints and lack a historical `pg_dump` `.dump` binary file; applying `-Fc` dumps starts cleanly on the next production operation.
2. In standard pipeline storage (`elevation_aligned.tif`, `slope_aligned.tif`, `SCL.tif`), `RelElev` and `TPI` are derived in-memory unless explicit `RelElev.tif`/`TPI.tif` GeoTIFFs are materialized; `validate_nine_model_features` handles both paths automatically.
3. Spatial coverage remains strictly decoupled from model predictive accuracy (`hist_gb_9feat_v2` 4-village holdout Macro F1 `0.3636`) and incomplete registry verification (`20/20` `unverified`).
