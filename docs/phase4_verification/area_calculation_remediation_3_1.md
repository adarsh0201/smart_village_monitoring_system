# Phase 3.1 — Area Calculation Correctness and Geographic Consistency Remediation

**Date:** 2026-12-13  
**Branch:** `feature/phase4-scientific-validation` (`stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development` preserved)  
**Database Verified (Read-Only):** `smart_village_db` (20 villages; zero production records modified)  
**Status:** **PASS**

---

## 1. Executive Summary

Phase 3.1 resolved the area calculation defects identified in [area_calculation_audit.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/area_calculation_audit.md) across vector geometry area calculation, raster pixel-area validation, in-boundary Land Use/Land Cover (LULC) class accounting, temporal change-detection analytics, boundary management commands, and frontend presentation. All area calculations now enforce equal-area `EPSG:6933` or validated projected meter-based CRSs, reject missing/geographic/invalid CRSs and degenerate transforms explicitly without silent fallback values, account for `classified_in_boundary_ha + nodata_in_boundary_ha == boundary_area_hectares`, preserve class summation invariants, and model **Kuldhara (ID 5)** explicitly as an abandoned settlement (`boundary_authority_not_established`, `area_scope = mapped_analysis_area`) without altering its historical `1800.0 ha` database record.

---

## 2. Code & Behavior Changes (Before vs. After)

### 2.1 Silent Area Fallbacks & CRS/Geometry Guards
- **Files Modified:**
  - `backend/villages/services/area.py` (`calculate_geometry_area_hectares`, `get_raster_pixel_area_hectares`)
  - `backend/change_detection/views.py` (`compare_categorical_lulc_rasters`, `analyze_village_change_and_disagreement`)
  - `backend/satellite/services/worldcover_ingestion.py` (`calculate_class_distribution`)
- **Previous Behavior:**
  - `compare_categorical_lulc_rasters` and `analyze_village_change_and_disagreement` caught `ValueError` from raster pixel area validation and silently substituted `px_ha = 0.01`.
  - Geometry and class-distribution helpers lacked uniform validation for missing/invalid CRSs, non-projected/geographic CRSs, degenerate affine determinants, or invalid/empty geometries.
- **New Behavior:**
  - `get_raster_pixel_area_hectares(crs, affine_transform)` explicitly rejects `None`, unparseable CRSs, geographic/non-projected CRSs (`EPSG:4326`, `EPSG:4269`), non-linear axis units (`axis_info[0]`/`axis_info[1]`), and missing/degenerate affine transforms (`|a*e - b*d| <= 0`), raising `ValueError`.
  - `calculate_geometry_area_hectares(geom, source_crs="EPSG:4326")` validates geometry non-nullity, non-emptiness, and topology (`is_valid`), and validates `source_crs` before reprojecting into `EPSG:6933`.
  - `compare_categorical_lulc_rasters` and `analyze_village_change_and_disagreement` remove both `except ValueError: px_ha = 0.01` fallbacks and return an explicit unavailable payload (`available: False`, `reliability_status: "invalid_or_geographic_crs"`, `changed_area_hectares: None`, `pixel_area_hectares: None` / no fabricated gain/loss hectares).
  - `calculate_class_distribution` accepts `crs` + `affine_transform` (delegating to `get_raster_pixel_area_hectares`) or validates positive finite `pixel_size_meters`.
  - `water_loss_hectares` is emitted alongside backwards-compatible `water_loss_ha`.

### 2.2 In-Boundary LULC Accounting (`EPSG:6933`)
- **Files Modified:**
  - `backend/villages/services/area.py` (`compute_in_boundary_lulc_breakdown`, `_round_hectares_preserving_sum`)
  - `backend/villages/views.py` (`VillageLulcAnalyticsView`, `StateDashboardSummaryView`)
  - `backend/reports/views.py` (`VillageMonitoringReportView` JSON & CSV exports)
- **Previous Behavior:**
  - Analytics and report endpoints mixed unclipped raster pixel counts (including exterior pixels or `all_touched=True` edge pixels) with boundary totals and did not separate in-boundary classified area, NoData area, and exterior pixels.
- **New Behavior:**
  - `compute_in_boundary_lulc_breakdown` uses a single pass via `rasterio.features.shapes`, intersects polygonized class shapes with the village polygon in `EPSG:6933`, applies largest-remainder rounding (`_round_hectares_preserving_sum`), excludes exterior pixels outside the village polygon (`exterior_pixels_excluded`), keeps NoData strictly separate (`nodata_in_boundary_ha`), and reports pixel-centre `valid_pixels` separately from `all_touched_valid_pixels`.
  - `classified_in_boundary_ha + nodata_in_boundary_ha` reconciles to `boundary_area_hectares` (`EPSG:6933`), and `sum(breakdown[].hectares)` equals `total_area_hectares`.
  - Both `/api/villages/<id>/analytics/` and `/api/reports/villages/<id>/` (JSON and CSV) consume `compute_in_boundary_lulc_breakdown`.

### 2.3 Kuldhara Abandoned Settlement Handling & Boundary/IoU Standardization
- **Files Modified / Added:**
  - `backend/villages/services/area.py` (`is_boundary_authority_unestablished`, `get_village_boundary_authority_meta`)
  - `backend/villages/serializers.py` (`VillageSerializer`)
  - `backend/villages/views.py` (`StateDashboardSummaryView`, `VillageLulcAnalyticsView`)
  - `backend/reports/views.py` (`VillageMonitoringReportView`)
  - `backend/villages/services/registry.py` (`compute_geometry_iou`)
  - `backend/villages/management/commands/update_village_boundaries.py`, `load_village_shapefile.py`, `fallback_geometries.py`
  - `backend/villages/management/commands/reconcile_village_areas.py` (new)
- **Key Semantics Implemented:**
  - **Kuldhara (ID 5)** is classified with `boundary_authority = "boundary_authority_not_established"`, `is_official_administrative_boundary = False`, `area_scope = "mapped_analysis_area"`, `analysis_area_hectares = 688.8475` (`EPSG:6933`), and `official_village_area_hectares = None`, while keeping `registry_status = "unverified"` and leaving stored `area_hectares = 1800.0` untouched.
  - `StateDashboardSummaryView` reports `with_verified_official_boundary = 0` for both states and `boundary_authority_not_established = 1` for Rajasthan.
  - `compute_geometry_iou` computes IoU in `EPSG:6933` meters and rejects empty/invalid geometries cleanly.
  - `update_village_boundaries.py`, `load_village_shapefile.py`, and `fallback_geometries.py` compute `EPSG:6933` area via `calculate_geometry_area_hectares` without UTM/stored-area fallbacks and never overwrite Kuldhara automatically.
  - `reconcile_village_areas` defaults to `--dry-run` (read-only), classifies discrepancies (`legacy_seed_discrepancy`, `utm_projection_drift`, `aligned_within_tolerance`, `boundary_authority_not_established`), skips Kuldhara even during `--apply`, and requires explicit `--apply --confirm-db <active_db_name>` before writing.

### 2.4 Frontend Scientific & Unit Consistency
- **Files Modified:**
  - `frontend/src/components/analytics/LulcAnalyticsDashboard.jsx` (displays dynamic `area_crs`, raster resolution badge, native cell `m²`, exterior-pixel exclusion note, explicit `% of classified area` vs `% of boundary`, and Kuldhara mapped-analysis-area callout)
  - `frontend/src/components/reports/Reports.jsx` (wired live Tab 4 using `getVillageMonitoringReport`, JSON download, and `getVillageReportCsvUrl` instead of placeholder text; clarified polygon vs DB area scope)
  - `frontend/src/components/change-detection/ChangeDetection.jsx` (displays `water_gain_hectares` and `water_loss_hectares ?? water_loss_ha`)
  - `frontend/src/components/villages/VillageRegistry.jsx` (separates `Mapped Geometries` from `Verified Official Boundaries`)
  - `frontend/src/components/landing/LandingPage.jsx` (standardized label to `EPSG:6933 Equal-Area Grid`)

---

## 3. Stored `Village.area_hectares` Audit Across All 20 Pilot Villages

Read-only command executed against live `smart_village_db`:
```powershell
backend\venv\Scripts\python.exe backend/manage.py reconcile_village_areas --dry-run --json-output "<scratch>\reconcile_3_1_dryrun.json"
```

**Summary Counts (`total_villages = 20`, zero DB modifications applied):**
- `legacy_seed_discrepancy`: **4**
- `boundary_authority_not_established`: **1** (Kuldhara — skipped in `--apply`)
- `utm_projection_drift`: **9**
- `aligned_within_tolerance`: **6**

| ID | Village | State | Stored Area (ha) | EPSG:6933 Polygon Area (ha) | Diff (Stored − 6933, ha) | Classification | Boundary Authority | Proposed Action | Proposed Value (ha) |
|---:|---|---|---:|---:|---:|---|---|---|---:|
| 1 | Piplantri | Rajasthan | 1050.00 | 273.3032 | +776.6968 | `legacy_seed_discrepancy` | `registry_unverified` | `propose_update_to_epsg6933` | 273.30 |
| 2 | Kothariya | Rajasthan | 1420.00 | 296.8410 | +1123.1590 | `legacy_seed_discrepancy` | `registry_unverified` | `propose_update_to_epsg6933` | 296.84 |
| 3 | Mandawa | Rajasthan | 2100.00 | 1889.4153 | +210.5847 | `legacy_seed_discrepancy` | `registry_unverified` | `propose_update_to_epsg6933` | 1889.42 |
| 4 | Bhadla | Rajasthan | 3500.00 | 687.9708 | +2812.0292 | `legacy_seed_discrepancy` | `registry_unverified` | `propose_update_to_epsg6933` | 687.97 |
| 5 | Kuldhara | Rajasthan | 1800.00 | 688.8475 (`analysis_area_hectares`) | +1111.1525 | `boundary_authority_not_established` | `boundary_authority_not_established` | `skip_preserve_abandoned_heritage_record` | 1800.00 |
| 22 | Gahmar | Uttar Pradesh | 822.83 | 821.8674 | +0.9626 | `utm_projection_drift` | `registry_unverified` | `propose_update_to_epsg6933` | 821.87 |
| 23 | Saifai | Uttar Pradesh | 509.95 | 509.8468 | +0.1032 | `utm_projection_drift` | `registry_unverified` | `propose_update_to_epsg6933` | 509.85 |
| 24 | Juggaur | Uttar Pradesh | 856.22 | 856.9035 | -0.6835 | `utm_projection_drift` | `registry_unverified` | `propose_update_to_epsg6933` | 856.90 |
| 25 | Itaunja | Uttar Pradesh | 241.91 | 242.1025 | -0.1925 | `utm_projection_drift` | `registry_unverified` | `propose_update_to_epsg6933` | 242.10 |
| 26 | Dumri Khas | Uttar Pradesh | 20.16 | 20.1517 | +0.0083 | `aligned_within_tolerance` | `registry_unverified` | `no_change_within_tolerance` | 20.16 |
| 27 | Bhatkaon | Uttar Pradesh | 9.60 | 9.5966 | +0.0034 | `aligned_within_tolerance` | `registry_unverified` | `no_change_within_tolerance` | 9.60 |
| 28 | Chainpur | Uttar Pradesh | 160.30 | 160.1350 | +0.1650 | `utm_projection_drift` | `registry_unverified` | `propose_update_to_epsg6933` | 160.13 |
| 29 | Sonbarsa | Uttar Pradesh | 77.94 | 77.8782 | +0.0618 | `utm_projection_drift` | `registry_unverified` | `propose_update_to_epsg6933` | 77.88 |
| 30 | Atirajpur | Uttar Pradesh | 312.09 | 312.0240 | +0.0660 | `utm_projection_drift` | `registry_unverified` | `propose_update_to_epsg6933` | 312.02 |
| 31 | Baidpura | Uttar Pradesh | 270.39 | 270.3452 | +0.0448 | `aligned_within_tolerance` | `registry_unverified` | `no_change_within_tolerance` | 270.39 |
| 32 | Parasana | Uttar Pradesh | 611.82 | 611.7751 | +0.0449 | `aligned_within_tolerance` | `registry_unverified` | `no_change_within_tolerance` | 611.82 |
| 33 | Phoolpur | Uttar Pradesh | 233.00 | 232.9651 | +0.0349 | `aligned_within_tolerance` | `registry_unverified` | `no_change_within_tolerance` | 233.00 |
| 34 | Tulsipur | Uttar Pradesh | 169.06 | 169.0423 | +0.0177 | `aligned_within_tolerance` | `registry_unverified` | `no_change_within_tolerance` | 169.06 |
| 35 | Ujhiyani | Uttar Pradesh | 307.34 | 307.2794 | +0.0606 | `utm_projection_drift` | `registry_unverified` | `propose_update_to_epsg6933` | 307.28 |
| 36 | Haswapara | Uttar Pradesh | 424.81 | 425.1496 | -0.3396 | `utm_projection_drift` | `registry_unverified` | `propose_update_to_epsg6933` | 425.15 |

---

## 4. Read-Only Production API & Boundary Reconciliation Spot Check

Executed read-only against `smart_village_db` via Django `APIClient` and ORM (no writes):
- **DB Count & Kuldhara Preservation:** `Village.objects.count() == 20`; Kuldhara (`id=5`) retains `area_hectares = 1800.0` and `registry_status = "unverified"`.
- **Kuldhara API (`/api/villages/5/`, HTTP 200):** `boundary_authority = "boundary_authority_not_established"`, `is_official_administrative_boundary = false`, `area_scope = "mapped_analysis_area"`, `official_village_area_hectares = null`, `analysis_area_hectares = 688.8475`.
- **Bhatkaon (ID 27) Analytics (`/api/villages/27/analytics/`, HTTP 200) & Report (`/api/reports/villages/27/`, HTTP 200):**
  - `area_crs = "EPSG:6933"`
  - `boundary_area_hectares = 9.5966 ha`
  - `classified_in_boundary_ha = 9.5865 ha`, `nodata_in_boundary_ha = 0.0101 ha` -> sum = `9.5966 ha` (exact balance)
  - `total_area_hectares = 9.59 ha`, `breakdown_sum = 9.59 ha` (exact match across Analytics and Reports)
  - `valid_pixels (pixel-centre) = 960`, `all_touched_valid_pixels = 1048`, `exterior_pixels_excluded = 0`
- **Gahmar (ID 22) Analytics (`/api/villages/22/analytics/`, HTTP 200) & Report (`/api/reports/villages/22/`, HTTP 200):**
  - `area_crs = "EPSG:6933"`
  - `boundary_area_hectares = 821.8674 ha`
  - `classified_in_boundary_ha = 821.8460 ha`, `nodata_in_boundary_ha = 0.0214 ha` -> sum = `821.8674 ha` (exact balance)
  - `total_area_hectares = 821.85 ha`, `breakdown_sum = 821.85 ha` (exact match across Analytics and Reports)
  - `valid_pixels (pixel-centre) = 82322`, `all_touched_valid_pixels = 83252`, `exterior_pixels_excluded = 0`
- **State Summary (`/api/villages/state-summary/`, HTTP 200):**
  - **Rajasthan:** `total_villages = 5`, `with_boundary = 5`, `with_verified_official_boundary = 0`, `boundary_authority_not_established = 1`, `verified_registry = 0`
  - **Uttar Pradesh:** `total_villages = 15`, `with_boundary = 15`, `with_verified_official_boundary = 0`, `boundary_authority_not_established = 0`, `verified_registry = 0`

---

## 5. Verification Results (Tests, Checks & Frontend Build)

1. **Django Migration Check:**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run`
   - Output: `No changes detected` (exit code `0`)
2. **Django System Check:**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py check`
   - Output: `System check identified no issues (0 silenced).` (exit code `0`)
3. **Full Isolated Backend Regression Suite:**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific ml.tests.test_cloud_masking ml.tests.test_phase3_pipeline villages.tests satellite reports change_detection --verbosity=2`
   - Result: **`Ran 108 tests in 26.887s` — `OK`** (executed against isolated temporary test database `test_smart_village_db`, exit code `0`).
   - Includes `Phase4ScientificTests.test_area_calculation_rejects_degrees_and_matches_known_utm_and_equal_area` (`100 px = 1 ha = 0.01 km²`, `500 px = 5 ha = 0.05 km²`, `EPSG:32645` vs `EPSG:6933`, geographic CRS rejection) and all 4 new `AreaCalculationRemediation31Tests`:
     - `test_area_guards_reject_invalid_crs_transform_empty_and_invalid_geometries`
     - `test_change_detection_rejects_geographic_crs_without_silent_fallback`
     - `test_in_boundary_seven_class_lulc_accounting_excludes_exterior_all_touched_pixels`
     - `test_kuldhara_abandoned_special_handling_and_reconciliation_safety`
4. **Frontend Lint & Production Build:**
   - Command: `Set-Location frontend; npm run lint; if ($LASTEXITCODE -eq 0) { npm run build }`
   - `oxlint`: `Found 3 warnings and 0 errors. Finished in 271ms on 33 files` (all 3 warnings are pre-existing in untouched `src/components/gis/VillageMap.jsx` and `src/components/VillageMap.jsx`; `0` errors or warnings in edited files).
   - `vite build`: `✓ built in 1.49s` (`dist/assets/index-Bk91d3-o.css 68.75 kB`, `dist/assets/index-DSX2nGOz.js 627.18 kB`).

---

## 6. Remaining Limitations

- All 20 pilot villages currently retain `registry_status = "unverified"` (`with_verified_official_boundary = 0`) until authoritative government LGD codes and official boundary provenance metadata are imported.
- Stored `Village.area_hectares` fields in `smart_village_db` still reflect legacy seed / UTM values intentionally pending explicit user approval to execute `manage.py reconcile_village_areas --apply --confirm-db smart_village_db` (which will update only non-Kuldhara discrepancies while preserving Kuldhara's `1800.0 ha` heritage figure).
- Multi-epoch temporal comparability across all 20 villages remains gated on accumulating comparable seasonal Sentinel-2 acquisitions; non-comparable scenes continue to return flagged/unavailable temporal change rather than unvalidated numbers.

---

## 7. Final Verdict

**PASS** — All Phase 3.1 scientific accuracy, CRS/transform validation, equal-area in-boundary LULC accounting, Kuldhara authority modeling, dry-run reconciliation, frontend transparency, and isolated test requirements passed with zero regressions and zero unintended changes to production database records, rasters, models, or git stashes.
