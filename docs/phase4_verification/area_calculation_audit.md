# Phase 3.0 — Area Calculation and Spatial Accuracy Audit

**Project:** Satellite Data-Based Smart Village Monitoring System  
**Branch:** `feature/phase4-scientific-validation` (`stash@{0}` preserved)  
**Scope:** Strictly read-only audit across backend, API endpoints, PostgreSQL/PostGIS records, raster stacks, and frontend components. Zero code, database, raster, migration, or Git modifications performed.

---

## Executive Verdicts

| Audit Area | Verdict | Summary |
|---|---|---|
| **1. Area-Calculation Function Inventory** | **PARTIAL** | Core spatial utilities (`area.py`, `coverage.py`) enforce `EPSG:6933` and reject geographic CRSs, while legacy/secondary paths (`change_detection/views.py`, `worldcover_ingestion.py`, `update_village_boundaries.py`, `registry.py`) contain silent fallbacks, scalar GSD assumptions, UTM bias, or degree-space area ratios. |
| **2. Production 20-Village Accounting** | **PASS (for `coverage.py`) / PARTIAL (Analytics & DB)** | In-boundary accounting satisfies `Predicted + NoData = EPSG:6933 Boundary` (`0.0000 ha` residual across `20/20` villages). However, `VillageLulcAnalyticsView` / `VillageMonitoringReportView` include exterior `all_touched=True` perimeter pixels (`+0.89 ha` to `+10.67 ha` inflation vs in-polygon area), and Rajasthan `Village.area_hectares` DB values diverge by `+210.58 ha` to `+2,812.03 ha` from polygon area. |
| **3. Synthetic Numerical Verification** | **PARTIAL** | Projected metric identities (`100 px = 1 ha`, `500 px = 5 ha`, `1 ha = 0.01 km²`), UTM-vs-`EPSG:6933` scale (`+0.0689%`), partial/NoData exclusion, and 7-class accounting pass; **FAIL** on `compare_categorical_lulc_rasters` rejecting geographic `EPSG:4326` (silently uses `px_ha = 0.01`). |
| **4. Fallback & Error Handling Audit** | **FAIL** | Two active silent `px_ha = 0.01` fallbacks in `change_detection/views.py` plus silent exception/zone fallbacks in `update_village_boundaries.py` and unguarded `calculate_class_distribution` in `worldcover_ingestion.py`. |
| **5. API & Frontend Consistency** | **PARTIAL** | Backend `analytics` and `reports` match each other row-for-row (`0.00 ha` diff), but conflict with `spatial_coverage.predicted_in_poly_ha` and `Village.area_hectares`; UI hardcodes `"100 m² per grid cell"`, labels valid-pixel % as `"% of village area"`, mixes `_hectares`/`_ha`, and leaves stale Phase 4 placeholder copy in `Reports.jsx`. |

**Overall Audit Verdict:** **PARTIAL (Remediation Required Before Production Sign-Off)**

---

## 1. Inventory of All Area-Calculation Implementations

| File & Function / Symbol | Input CRS | Output / Area CRS | Resolution & Pixel Area Formula | Geometry Transform | NoData Handling | Boundary Inclusion Rule | Unit Conversion |
|---|---|---|---|---|---|---|---|
| [area.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/area.py#L17-L39): `calculate_geometry_area_hectares` | `source_crs` (default `"EPSG:4326"`) | `"EPSG:6933"` | Vector polygon (`m²`) | `pyproj.Transformer(source_crs, "EPSG:6933", always_xy=True)` | Returns `0.0` for `None` | Exact continuous vector polygon | `area_m2 / 10000.0` (4 dp), `ha / 100.0` (6 dp) |
| [area.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/area.py#L42-L59): `get_raster_pixel_area_hectares` | Projected raster CRS (raises `ValueError` if geographic/missing) | Raster's own projected CRS | `abs(a)*unit_factor * abs(e)*unit_factor` (uses `axis_info[0]` only) | None | N/A | N/A | `pixel_area_m2 / 10000.0` |
| [area.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/area.py#L62-L71): `calculate_raster_area_summary` | Projected raster CRS | Raster's own projected CRS | `pixel_count * px_ha` | None | Caller-filtered | Caller-defined | `round(area_ha, 4)`, `round(area_ha / 100.0, 6)` |
| [coverage.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/coverage.py#L522-L834): `assess_village_spatial_coverage` & `_continuous_mask_area_6933` | `EPSG:4326` boundary + projected raster CRS (`32642–32645`) | `"EPSG:6933"` | Continuous polygonized mask intersection (`<= boundary_area`); pixel-centre count ratio `[0, 100%]` | Raster mask dissolved via `rasterio.features.shapes`, segmentized, transformed to `EPSG:6933` | Strictly excludes declared NoData (`-9999.0`, `NaN`, `0`) & invalid 9-feature pixels | Continuous `EPSG:6933` geometric intersection for geographic area; `all_touched=False` for `pixel_centre_coverage_pct` | `inter_m2 / 10000.0` (4 dp); `%` clamped `<= 100.0` (2 dp) |
| [villages/views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/views.py#L443-L576): `VillageLulcAnalyticsView` | Projected raster CRS (strict `get_raster_pixel_area_hectares`) | Raster's native UTM CRS | `pixel_cnt * px_ha` | None (bounds only to `EPSG:4326`) | Excludes `arr == 0` | Inherits upstream clip mask (`all_touched=True` — **includes perimeter pixels outside polygon**) | `round(..., 2)` |
| [reports/views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/reports/views.py#L53-L240): `VillageMonitoringReportView` | Projected raster CRS (`get_raster_pixel_area_hectares`) | Raster's native UTM CRS | `cnt * px_ha` | None | Excludes `arr == 0` | Inherits upstream `all_touched=True` grid | `round(cnt * px_ha, 2)` |
| [change_detection/views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/views.py#L55-L120): `compare_categorical_lulc_rasters` | Projected or **silent `0.01` fallback** | Native raster CRS | `cnt * px_ha` (**falls back to `0.01` on `ValueError`**) | Assumes co-registered shapes | Excludes `(arr_a == 0) \| (arr_b == 0)` into `excluded_nodata_area_hectares` | Entire rectangular raster grid (valid + bbox padding `0`s) | `round(..., 2)` (`ha`), `round(ha / 100.0, 4)` (`km²`), MMU `round(px * px_ha, 4)` |
| [change_detection/views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/views.py#L123-L342): `analyze_village_change_and_disagreement` | Projected or **silent `0.01` fallback** | Native raster CRS | `px * px_ha` (falls back to `0.01` if `ValueError`) | Checks CRS/shape/transform equality | Excludes `~isfinite \| == -9999.0` | Entire raster grid | `round(..., 2)` (note: mixes `water_gain_hectares` & `water_loss_ha`) |
| [worldcover_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/worldcover_ingestion.py#L260-L306): `calculate_class_distribution` | Scalar `pixel_size_meters` (ignores CRS!) | Assumes meters | `(float(pixel_size_meters) ** 2) / 10000.0` (assumes square pixels from `res[0]`) | None | Excludes `label_array == nodata_val` (`0`) | Downstream clip (`all_touched=True` at line 445) | `round(..., 2)` |
| [update_village_boundaries.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/update_village_boundaries.py#L145-L155), [fallback_geometries.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/fallback_geometries.py#L70-L73), [load_village_shapefile.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/load_village_shapefile.py#L391-L406) | `EPSG:4326` | Local UTM (`32642–32645`) | Vector polygon `geom_utm.area` | GeoDjango `transform(utm_epsg)` | Retains old `area_hectares` silently on error in `update_village_boundaries` | Continuous vector boundary | `round(area_m2 / 10000.0, 2)` |
| [registry.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/registry.py#L223-L233): `compute_geometry_iou` | `EPSG:4326` | **`EPSG:4326` (degree²)** | `geom_a.intersection(geom_b).area / union.area` | **None (computes planar area in degrees)** | Returns `0.0` if invalid/empty | Ratio only | Dimensionless (degree² distorted by `cos(lat)`) |

---

## 2. Production Read-Only 20-Village Area Audit

Executed read-only against live `smart_village_db` and `backend/media/satellite` (`phase30_area_audit.py`). All raster footprints are aligned `10 m × 10 m` (`px_ha_utm = 0.01`).

### Table A: Boundary vs. Coverage Hierarchy vs. Analytics/Reports

*(Separating: **DB Stored Area**, **Entire Village Boundary [`EPSG:6933`]**, **Raster Footprint**, **Model-Valid All-9**, **Classified In-Polygon**, **Boundary NoData**, and **Unclipped Analytics/Report Grid Area**)*

| ID | Village | State | DB `area_hectares` | Boundary `EPSG:6933` (ha) | DB − Boundary (ha) | Raster Footprint (ha / %) | Model-Valid All-9 (ha / %) | Classified In-Poly (ha / %) | In-Poly NoData (ha / %) | `Pred + NoData − Bnd` | Analytics / Report Total (ha) | Exterior `all_touched` Inflation vs In-Poly (ha) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Piplantri | RJ | `1050.00` | `273.3032` | **`+776.70`** | `273.3032 (100.0%)` | `273.2043 (99.96%)` | `273.2699 (99.99%)` | `0.0333 (0.01%)` | `0.0000` | `277.13` | `+3.86` |
| 2 | Kothariya | RJ | `1420.00` | `296.8410` | **`+1123.16`** | `296.8410 (100.0%)` | `296.5911 (99.92%)` | `296.8047 (99.99%)` | `0.0363 (0.01%)` | `0.0000` | `301.52` | `+4.72` |
| 3 | Mandawa | RJ | `2100.00` | `1889.4153` | **`+210.58`** | `1889.4153 (100.0%)` | `1863.7598 (98.64%)` | `1863.8192 (98.65%)` | `25.5961 (1.35%)` | `0.0000` | `1873.64` | `+9.82` |
| 4 | Bhadla | RJ | `3500.00` | `687.9708` | **`+2812.03`** | `687.9708 (100.0%)` | `687.9616 (100.0%)` | `687.9616 (100.0%)` | `0.0092 (0.00%)` | `0.0000` | `694.80` | `+6.84` |
| 5 | Kuldhara | RJ | `1800.00` | `688.8475` | **`+1111.15`** | `688.8475 (100.0%)` | `688.2133 (99.91%)` | `688.8418 (100.0%)` | `0.0057 (0.00%)` | `0.0000` | `694.86` | `+6.02` |
| 22 | Gahmar | UP | `822.83` | `821.8674` | `+0.96` | `821.8674 (100.0%)` | `819.7556 (99.74%)` | `821.8460 (100.0%)` | `0.0214 (0.00%)` | `0.0000` | `832.52` | **`+10.67`** |
| 23 | Saifai | UP | `509.95` | `509.8468` | `+0.10` | `509.8468 (100.0%)` | `508.7484 (99.78%)` | `509.8238 (100.0%)` | `0.0230 (0.00%)` | `0.0000` | `517.66` | `+7.84` |
| 24 | Juggaur | UP | `856.22` | `856.9035` | `-0.68` | `856.9035 (100.0%)` | `856.8496 (99.99%)` | `856.8955 (100.0%)` | `0.0080 (0.00%)` | `0.0000` | `865.01` | `+8.11` |
| 25 | Itaunja | UP | `241.91` | `242.1025` | `-0.19` | `242.1025 (100.0%)` | `242.0617 (99.98%)` | `242.0893 (99.99%)` | `0.0132 (0.01%)` | `0.0000` | `246.16` | `+4.07` |
| 26 | Dumri Khas | UP | `20.16` | `20.1517` | `+0.01` | `20.1517 (100.0%)` | `19.8308 (98.41%)` | `20.1463 (99.97%)` | `0.0054 (0.03%)` | `0.0000` | `21.34` | `+1.19` |
| 27 | Bhatkaon | UP | `9.60` | `9.5966` | `0.00` | `9.5966 (100.0%)` | `9.5820 (99.85%)` | `9.5865 (99.90%)` | `0.0101 (0.10%)` | `0.0000` | `10.48` | **`+0.89 (+9.3%)`** |
| 28 | Chainpur | UP | `160.30` | `160.1350` | `+0.17` | `160.1350 (100.0%)` | `158.0125 (98.67%)` | `160.1117 (99.99%)` | `0.0233 (0.01%)` | `0.0000` | `163.88` | `+3.77` |
| 29 | Sonbarsa | UP | `77.94` | `77.8782` | `+0.06` | `77.8782 (100.0%)` | `72.0516 (92.52%)` | `77.8721 (99.99%)` | `0.0061 (0.01%)` | `0.0000` | `80.47` | `+2.60` |
| 30 | Atirajpur | UP | `312.09` | `312.0240` | `+0.07` | `312.0240 (100.0%)` | `311.8196 (99.93%)` | `312.0053 (99.99%)` | `0.0187 (0.01%)` | `0.0000` | `317.46` | `+5.45` |
| 31 | Baidpura | UP | `270.39` | `270.3452` | `+0.04` | `270.3452 (100.0%)` | `269.7309 (99.77%)` | `270.3188 (99.99%)` | `0.0264 (0.01%)` | `0.0000` | `275.50` | `+5.18` |
| 32 | Parasana | UP | `611.82` | `611.7751` | `+0.04` | `611.7751 (100.0%)` | `611.6995 (99.99%)` | `611.7386 (99.99%)` | `0.0365 (0.01%)` | `0.0000` | `619.75` | `+8.01` |
| 33 | Phoolpur | UP | `233.00` | `232.9651` | `+0.03` | `232.9651 (100.0%)` | `232.8887 (99.97%)` | `232.9606 (100.0%)` | `0.0045 (0.00%)` | `0.0000` | `237.34` | `+4.38` |
| 34 | Tulsipur | UP | `169.06` | `169.0423` | `+0.02` | `169.0423 (100.0%)` | `168.9738 (99.96%)` | `169.0400 (100.0%)` | `0.0023 (0.00%)` | `0.0000` | `172.65` | `+3.61` |
| 35 | Ujhiyani | UP | `307.34` | `307.2794` | `+0.06` | `307.2794 (100.0%)` | `306.8307 (99.85%)` | `307.2530 (99.99%)` | `0.0264 (0.01%)` | `0.0000` | `312.62` | `+5.37` |
| 36 | Haswapara | UP | `424.81` | `425.1496` | `-0.34` | `425.1496 (100.0%)` | `425.1225 (99.99%)` | `425.1249 (99.99%)` | `0.0247 (0.01%)` | `0.0000` | `430.46` | `+5.34` |

### Conservation & Class-Sum Checks (`20/20`)
- **In-Polygon Conservation (`coverage.py`):** `predicted_in_poly_ha + nodata_in_poly_ha == boundary_area_ha` holds to **`0.0000 ha`** on all `20/20` villages.
- **Grid Conservation (`rf_predicted_lulc.tif` & `change_detection`):** On every village (`20/20`), `grid_valid_area_utm_ha + grid_nodata_area_utm_ha == grid_total_area_utm_ha == ref_disagreement (agreement + disagreement + excluded_nodata)` with zero residual (e.g., Gahmar `832.52 + 763.04 = 1595.56 ha`; Mandawa `1873.64 + 1595.32 = 3468.96 ha`).
- **Class-Wise Sum Identity:** `sum(breakdown[*].hectares) == analytics_total_area_ha == report_class_sum_ha` holds to **`0.00 ha`** on all `20/20` villages.

---

## 3. Synthetic Numerical Test Results (Read-Only)

| Case Tested | Function Exercised | Measured Output | Result |
|---|---|---|---|
| `100 px @ 10 m = 1 ha` | `calculate_raster_area_summary(100, "EPSG:32645", tr10)` | `pixel_area_hectares=0.01`, `area_hectares=1.0` | **PASS** |
| `500 px @ 10 m = 5 ha` | `calculate_raster_area_summary(500, "EPSG:32645", tr10)` | `area_hectares=5.0`, `area_sq_km=0.05` | **PASS** |
| `1 ha = 0.01 km²` | `calculate_raster_area_summary` & `calculate_geometry_area_hectares` | Exact `100:1` ratio (`1.0 ha -> 0.01 km²`) | **PASS** |
| Geographic CRS (`EPSG:4326`) rejection | `get_raster_pixel_area_hectares` vs `compare_categorical_lulc_rasters` | `area.py` raises `ValueError`; `compare_categorical_lulc_rasters` **silently sets `px_ha = 0.01`** (`changed_area_hectares = 0.50`!) | **FAIL** |
| `EPSG:32644` vs `EPSG:6933` (`83.46°E` 300×300m box) | UTM `32644` planar vs `calculate_geometry_area_hectares` (`EPSG:6933`) | UTM planar `9.0000 ha` vs `EPSG:6933` `8.9938 ha` (`+0.0689%` conformal expansion) | **PASS** |
| Partial coverage (80% valid, 20% missing) | `assess_village_spatial_coverage` | `predicted_coverage_pct=80.0%`, `nodata=20.0%`, `partial_coverage` (never flagged complete) | **PASS** |
| NoData hole exclusion (500/2500 px NoData) | `calculate_class_distribution` & `coverage.py` | Valid `2000 px = 20.00 ha`; `500` NoData pixels (`5.00 ha`) excluded cleanly | **PASS** |
| Boundary pixels | `coverage.py` (`EPSG:6933` continuous vs `all_touched=False`) vs upstream clip (`all_touched=True`) | Continuous stays `<=100%`; upstream `all_touched=True` adds `+0.89–10.67 ha` exterior pixels to Analytics/Reports | **PARTIAL** |
| All 7 LULC classes (`10,20,30,40,50,60,80`) | `calculate_class_distribution` | Class areas `[2.5, 2.5, 2.5, 5.0, 2.5, 2.5, 2.5] ha` sum to `20.00 ha` (`100.0%`) | **PASS** |

---

## 4. Production Fallback & Error-Handling Audit

1. **[change_detection/views.py#L68-L71](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/views.py#L68-L71) (`compare_categorical_lulc_rasters`):**
   ```python
   except ValueError:
       px_ha = 0.01
   ```
   Silently ignores missing/geographic CRSs and assumes `10 m × 10 m = 0.01 ha` even for degree-unit or non-10m rasters.
2. **[change_detection/views.py#L214-L217](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/views.py#L214-L217) (`analyze_village_change_and_disagreement`):**
   Identical silent `except ValueError: px_ha = 0.01` fallback affecting `excluded_area_hectares`, `vegetation_gain_hectares`, `vegetation_loss_hectares`, `water_gain_hectares`, `water_loss_ha`, and `minimum_mapping_unit_ha`.
3. **[worldcover_ingestion.py#L260-L283](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/worldcover_ingestion.py#L260-L283) (`calculate_class_distribution`):**
   Uses `(float(pixel_size_meters) ** 2) / 10000.0` (default `10.0`) with zero CRS verification — if passed `float(src.res[0])` of an `EPSG:4326` raster, computes meaningless degree-squared hectares.
4. **[update_village_boundaries.py#L145-L150](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/update_village_boundaries.py#L145-L150):**
   Silently falls back unknown districts to `32643` and wraps `multi_poly.transform` in bare `except Exception: calc_area_ha = village.area_hectares`.
5. **[area.py#L17-L23](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/area.py#L17-L23) (`calculate_geometry_area_hectares`):**
   Returns `0.0 ha` cleanly for `None`, and raises cleanly in `get_raster_pixel_area_hectares` for `None`/geographic CRSs (note: reads `axis_info[0]` only, assuming isotropic X/Y CRS linear units).

---

## 5. API & Frontend Consistency Findings

| Surface / File | Source Used | Discrepancies Found |
|---|---|---|
| `/api/villages/<id>/analytics/` & `/api/reports/villages/<id>/` | Counts non-zero pixels in `rf_predicted_lulc.tif`, multiplies by UTM `px_ha` | `analytics.total_area_hectares` (`sum(breakdown)`) matches `reports.domains.lulc.breakdown` identically, but **exceeds** `spatial_coverage.predicted_in_poly_ha` by `+0.89 ha` to `+10.67 ha` (`all_touched=True` exterior pixels). Meanwhile `reports.village_profile.area_hectares` shows `Village.area_hectares`, creating 3 conflicting areas (`1050.00`, `273.3032`, `277.13` ha on Piplantri) in one JSON payload. |
| `/api/change-detection/villages/<id>/` | `compare_categorical_lulc_rasters` + `analyze_village_change_and_disagreement` | Uses full rectangular bounding grid (`width × height`) so `excluded_nodata_area_hectares` mixes in-polygon NoData with exterior rectangular padding; keys mix suffixes (`water_gain_hectares` vs `water_loss_ha` at lines 339–340). |
| [LulcAnalyticsDashboard.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/analytics/LulcAnalyticsDashboard.jsx#L290-L420) | Consumes `/api/villages/<id>/analytics/` | Hardcodes `"Hectares computed at 100 m² per grid cell"` (line 417) & `"10m Resolution"` (line 419); labels `% of valid raster pixels` as `"% of village area"` (lines 320, 342, 364, 386); does not surface `spatial_coverage.boundary_area_ha` vs `predicted_in_poly_ha`. |
| [VillageTable.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/villages/VillageTable.jsx#L86), [SpatialInspector.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/gis/SpatialInspector.jsx#L109), [VillageMap.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/gis/VillageMap.jsx#L347), [Reports.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/reports/Reports.jsx#L194) | Display `village.area_hectares` as `"Area (Hectares)"` | Displays stale Rajasthan revenue/seed values (`1050–3500 ha`) alongside `10m` raster `total_area_hectares` (`277–695 ha`). `Reports.jsx:441` still contains stale copy stating Phase 4 NDVI/NDWI area change analytics are pending implementation. |

---

## 6. Discovered Bugs & Proposed Remediation Plan (Not Applied During Audit)

| Severity | Bug / Defect | Proposed Remediation |
|---|---|---|
| **High** | Silent `px_ha = 0.01` fallbacks in [change_detection/views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/views.py#L68-L71) and [L214-L217](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/views.py#L214-L217). | Remove `px_ha = 0.01`; explicitly return `"available": False, "reliability_status": "invalid_or_geographic_crs"` when `get_raster_pixel_area_hectares` raises `ValueError`. |
| **High** | Rajasthan `Village.area_hectares` (`+210.58 ha` to `+2,812.03 ha` higher than stored polygon area) misleads UI/reports. | Recompute `Village.area_hectares` in `EPSG:6933` via `calculate_geometry_area_hectares` for all boundary-bearing villages, or expose distinct `reported_revenue_area_ha` vs `boundary_area_epsg6933_ha` metadata fields. |
| **Medium-High** | `VillageLulcAnalyticsView` and `VillageMonitoringReportView` report `all_touched=True` exterior pixels (`+0.89–10.67 ha`) as village LULC area. | Mask LULC analytics & report breakdowns strictly inside the PostGIS polygon (and weight/normalize by `EPSG:6933` or report `in_boundary_lulc_area_ha` alongside `pixel_count`) so Analytics, Reports, and `spatial_coverage` reconcile cleanly. |
| **Medium** | `LulcAnalyticsDashboard.jsx` hardcodes `"100 m²"` / `"10m"`, labels valid-pixel ratio as `"% of village area"`, and omits boundary vs classified NoData distinction; `change_detection/views.py` uses inconsistent `water_loss_ha`. | Surface `spatial_coverage.boundary_area_ha`, `model_valid_coverage_ha`, and `nodata_in_poly_ha` in the UI; derive GSD dynamically; unify `water_loss_hectares`; remove stale placeholder note in `Reports.jsx:441`. |
| **Medium** | `calculate_class_distribution` in `worldcover_ingestion.py` computes area from unvalidated scalar `pixel_size_meters`. | Delegate area computation to `get_raster_pixel_area_hectares(src.crs, src.transform)`. |
| **Low** | `compute_geometry_iou` in `registry.py` runs in `EPSG:4326` degrees; `update_village_boundaries.py` / `load_village_shapefile.py` use UTM + silent district/except fallbacks; `area.py` uses `axis_info[0]` only for both axes. | Project both geometries in `compute_geometry_iou` to `EPSG:6933`; standardize boundary importers on `EPSG:6933`; check both `axis_info[0]` and `axis_info[1]` in `get_raster_pixel_area_hectares`. |
