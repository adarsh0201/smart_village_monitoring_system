# Phase 4 Remediation 2.0 — Spatial Coverage and Raster Reliability Audit

**Project:** Satellite Data-Based Smart Village Monitoring System  
**Branch:** `feature/phase4-scientific-validation` (working tree preserved; zero production DB or raster modifications)  
**Audit Date:** 2026-12-13  
**Model Under Audit:** `hist_gb_9feat_v2` (reported 4-village geographic holdout Macro F1: `0.3636`)  
**Machine-Readable Inventories:**
- [spatial_coverage_inventory.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_inventory.json)
- [spatial_coverage_inventory.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_inventory.csv)

---

## Executive Verdict: **PARTIAL**

| Dimension | Verdict | Summary |
|---|---|---|
| Production Database & Raster Safety | **PASS** | Strict read-only audit; `Villages: {'unverified': 20}`, `Monitoring: {'completed': 20}`, `Scenes: 46`, `Bands: 222`, `Indices: 132` preserved unchanged. |
| Artifact Readability & DB Consistency | **PASS** | `240` aligned per-village raster products (`12` per village), `222` `SatelliteBand` rows, and `132` `SpectralIndex` rows opened cleanly with `0` missing or unreadable files. |
| Synthetic Coverage & Area Unit Tests | **PASS** | `SpatialCoverageValidationTests` + `Phase4ScientificTests` + `villages.tests` (`26/26 OK`, `makemigrations --check` no changes, `manage.py check` 0 issues). |
| Pilot Spatial Coverage Reliability | **FAIL (3/20)** | Only **17/20** villages achieve `complete_coverage`; **3/20** (`Ujhiyani`, `Baidpura`, `Bhatkaon`) have `insufficient_coverage` (`3.69%`, `20.34%`, `26.78%`) while all 20 carry `monitoring_status='completed'`. |

> [!WARNING]
> **Operational Impact:** Completing `monitoring_status='completed'` in PostgreSQL does **not** guarantee full geographical coverage of a village boundary. Three UP villages (`Ujhiyani`, `Baidpura`, `Bhatkaon`) are currently missing **73.22% to 96.31%** of their polygon predictions on disk (`NoData`), yet return `available: True` with small partial areas (`11.95 ha`, `56.37 ha`, `2.88 ha`) from `VillageLulcAnalyticsView`.

---

## 1. Methodology, Area Reference & Definitions (Tasks 1–2)

To avoid trusting database completion flags or assuming `1 px = 100 m²` blindly, the read-only audit service (`assess_village_spatial_coverage` in [coverage.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/coverage.py)) and standalone inventory runner evaluated every village by opening all on-disk GeoTIFFs directly via `rasterio`:

1. **Ground-Truth Polygon Area (`boundary_area_ha`):** Each village's PostGIS `MultiPolygon` (`EPSG:4326`) was projected to equal-area **`EPSG:6933` (World Cylindrical Equal Area, meters)** via `calculate_geometry_area_hectares` in [area.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/area.py). This avoids both geographic-degree distortion and stale `Village.area_hectares` attributes (for instance, `Piplantri` stores `db_area_hectares = 1050.0` in DB while its actual polygon equals `273.3032 ha`).
2. **Per-Pixel Metric Area (`pixel_area_ha`):** Computed dynamically from each raster's projected CRS linear units and `affine_transform` via `get_raster_pixel_area_hectares` in [area.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/area.py#L36-L70) (`abs(a) * unit_factor * abs(e) * unit_factor / 10000.0`). Non-projected/geographic CRS inputs explicitly raise `ValueError`.
3. **Separate Coverage Dimensions Computed Inside Strict Polygon Mask (`all_touched=False` pixel centers):**
   - **Sentinel-2 Raster Footprint (`s2_footprint_pct`):** Pixels inside the boundary intersected by the aligned Sentinel-2 `NDVI`/`SCL` grid bounds where `SCL != 0`.
   - **Valid Optical Observations (`optical_valid_pct`):** Pixels passing `build_optical_valid_mask(SCL, NDVI, NDWI)` (cloud/shadow/invalid `SCL` classes `{0, 1, 3, 7, 8, 9, 10}` and non-finite `NDVI`/`NDWI` excluded).
   - **Sentinel-1 SAR Valid (`sar_valid_pct`):** Both `VV_db.tif` and `VH_db.tif` finite and `!= -9999.0`.
   - **DEM / Slope Valid (`dem_valid_pct`, `slope_valid_pct`):** `elevation_aligned.tif` / `slope_aligned.tif` finite and `!= -9999.0`.
   - **WorldCover Valid (`worldcover_valid_pct`):** `worldcover_aligned.tif != 0`.
   - **NDVI / NDWI Valid (`ndvi_valid_pct`, `ndwi_valid_pct`):** Index finite after cloud/NoData masking.
   - **Common All-9 Features (`common_all9_pct`):** Intersection of `sar_ok & dem_ok & tpi_ok & slope_ok & optical_ok` (all 9 model features genuinely observed without SAR-only median imputation).
   - **Predicted LULC Inside Polygon (`predicted_in_poly_ha`, `predicted_coverage_pct`):** Non-zero pixels in `rf_predicted_lulc.tif` whose pixel centers fall inside the PostGIS boundary (`all_touched=False`).
   - **Predicted LULC Total Grid (`predicted_total_grid_ha`):** Total non-zero pixels in `rf_predicted_lulc.tif` across the raster grid (`count(pred != 0) * px_ha`), matching what `VillageLulcAnalyticsView` returns.
   - **NoData Inside Boundary (`nodata_in_poly_ha`, `nodata_in_poly_pct`):** `boundary_area_ha - predicted_in_poly_ha`.

> [!NOTE]
> **Why some `complete_coverage` rows report `100.01%–100.26%`:** Pixel counts on 10 m UTM grids (`EPSG:32642`–`32645`) using discrete boundary centroids can exceed continuous `EPSG:6933` polygon area by a few border pixels (e.g., `Bhadla`: `689.09 ha` vs `687.9708 ha` = `100.16%`; `Sonbarsa`: `78.08 ha` vs `77.8782 ha` = `100.26%`). Conversely, `all_touched=True` perimeter masking adds ~`0.3–15.8 ha` of exterior edge pixels to `predicted_total_grid_ha` across villages.

---

## 2. Artifact Inventory Summary (Task 1)

All `20` registered villages had aligned GeoTIFF products present on disk in UTM zones `EPSG:32642` (1 village), `EPSG:32643` (4 villages), `EPSG:32644` (11 villages), and `EPSG:32645` (4 villages) at uniform `10.0 m × 10.0 m` (`0.01 ha/px`) grid resolution on the aligned SAR reference grid:

- **Aligned Rasters Checked (`240` across 20 villages, `0` missing, `0` unreadable):** `VV_db.tif`, `VH_db.tif`, `elevation_aligned.tif`, `slope_aligned.tif`, `worldcover_aligned.tif`, `NDVI.tif`, `NDWI.tif`, `SCL.tif`, `optical_obs_count.tif`, `rf_predicted_lulc.tif`, `rf_max_probability.tif`, `rf_review_mask.tif`.
- **Database Raster Records Verified (`222` `SatelliteBand` + `132` `SpectralIndex`, `0` missing, `0` unreadable):** Every PostgreSQL `SatelliteScene` (`46`), `SatelliteBand`, and `SpectralIndex` path opened cleanly with valid transforms and CRS.
- **Inspection Tags Verified:** `UNCERTAINTY_THRESHOLD = "0.60"` on `rf_review_mask.tif`, `UNITS = "dB (Decibels)"` on `VV_db.tif`/`VH_db.tif`, and per-scene `optical_provenance.json` manifests (for example, Piplantri `season_warning` confirming out-of-season March 2024 scene exclusion in favor of `2026-11-04`).

---

## 3. Per-Village Geographical Coverage Inventory (Task 2)

| ID | Village | State / District | Boundary Area (ha, `EPSG:6933`) | Grid CRS | S2 Footprint | Valid Optical | S1 SAR Valid | DEM / Slope Valid | WorldCover Valid | Common All-9 | Pred Total Grid (ha) | Pred In-Poly (ha / %) | NoData In-Poly (ha / %) | Classification |
|---:|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | Piplantri | Rajasthan / Rajsamand | 273.3032 | `EPSG:32643` | 99.90% | 99.90% | 99.93% | 99.93% | 99.93% | 99.90% | 277.13 | 273.10 ha (99.93%) | 0.2032 ha (0.07%) | `complete_coverage` |
| 2 | Kothariya | Rajasthan / Rajsamand | 296.8410 | `EPSG:32643` | 99.85% | 99.85% | 99.91% | 99.91% | 99.91% | 99.85% | 301.52 | 296.58 ha (99.91%) | 0.2610 ha (0.09%) | `complete_coverage` |
| 3 | Mandawa | Rajasthan / Jhunjhunu | 1889.4153 | `EPSG:32643` | 99.91% | 99.91% | 98.56% | 99.91% | 99.91% | 98.56% | 1873.64 | 1862.18 ha (98.56%) | 27.2353 ha (1.44%) | `complete_coverage` |
| 4 | Bhadla | Rajasthan / Phalodi | 687.9708 | `EPSG:32643` | 100.16% | 100.16% | 100.16% | 100.16% | 100.16% | 100.16% | 694.80 | 689.09 ha (100.16%) | 0.0000 ha (0.00%) | `complete_coverage` |
| 5 | Kuldhara | Rajasthan / Jaisalmer | 688.8475 | `EPSG:32642` | 99.94% | 99.91% | 100.00% | 100.00% | 100.00% | 99.91% | 694.86 | 688.86 ha (100.00%) | 0.0000 ha (0.00%) | `complete_coverage` |
| 22 | Gahmar | UP / Ghazipur | 821.8674 | `EPSG:32645` | 100.14% | 99.91% | 100.16% | 100.16% | 100.16% | 99.91% | 832.52 | 823.22 ha (100.16%) | 0.0000 ha (0.00%) | `complete_coverage` |
| 23 | Saifai | UP / Etawah | 509.8468 | `EPSG:32644` | 99.85% | 99.80% | 100.02% | 100.02% | 100.02% | 99.80% | 517.66 | 509.93 ha (100.02%) | 0.0000 ha (0.00%) | `complete_coverage` |
| 24 | Juggaur | UP / Lucknow | 856.9035 | `EPSG:32644` | 99.91% | 99.91% | 99.91% | 99.91% | 99.91% | 99.91% | 865.01 | 856.14 ha (99.91%) | 0.7635 ha (0.09%) | `complete_coverage` |
| 25 | Itaunja | UP / Lucknow | 242.1025 | `EPSG:32644` | 99.91% | 99.91% | 99.91% | 99.91% | 99.91% | 99.91% | 246.16 | 241.88 ha (99.91%) | 0.2225 ha (0.09%) | `complete_coverage` |
| 26 | Dumri Khas | UP / Gorakhpur | 20.1517 | `EPSG:32644` | 99.54% | 98.55% | 100.09% | 100.09% | 100.09% | 98.55% | 21.34 | 20.17 ha (100.09%) | 0.0000 ha (0.00%) | `complete_coverage` |
| **27** | **Bhatkaon** | **UP / Gorakhpur** | **9.5966** | `EPSG:32644` | 100.04% | 99.93% | **26.78%** | 100.04% | 100.04% | **26.78%** | **2.88** | **2.57 ha (26.78%)** | **7.0266 ha (73.22%)** | **`insufficient_coverage`** |
| 28 | Chainpur | UP / Deoria | 160.1350 | `EPSG:32645` | 100.08% | 98.83% | 100.14% | 100.14% | 100.14% | 98.83% | 163.88 | 160.36 ha (100.14%) | 0.0000 ha (0.00%) | `complete_coverage` |
| 29 | Sonbarsa | UP / Deoria | 77.8782 | `EPSG:32645` | 100.00% | 92.77% | 100.26% | 100.26% | 100.26% | 92.77% | 80.47 | 78.08 ha (100.26%) | 0.0000 ha (0.00%) | `complete_coverage` |
| 30 | Atirajpur | UP / Etawah | 312.0240 | `EPSG:32644` | 100.02% | 100.01% | 100.06% | 100.06% | 100.06% | 100.01% | 317.46 | 312.22 ha (100.06%) | 0.0000 ha (0.00%) | `complete_coverage` |
| **31** | **Baidpura** | **UP / Etawah** | **270.3452** | `EPSG:32644` | **83.89%** | **83.89%** | 99.97% | **20.34%** | 99.97% | **20.34%** | **56.37** | **54.98 ha (20.34%)** | **215.3652 ha (79.66%)** | **`insufficient_coverage`** |
| 32 | Parasana | UP / Etawah | 611.7751 | `EPSG:32644` | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 619.75 | 611.79 ha (100.00%) | 0.0000 ha (0.00%) | `complete_coverage` |
| 33 | Phoolpur | UP / Etawah | 232.9651 | `EPSG:32644` | 99.99% | 99.99% | 100.02% | 100.02% | 100.02% | 99.99% | 237.34 | 233.01 ha (100.02%) | 0.0000 ha (0.00%) | `complete_coverage` |
| 34 | Tulsipur | UP / Etawah | 169.0423 | `EPSG:32644` | 100.00% | 100.00% | 100.05% | 100.05% | 100.05% | 100.00% | 172.65 | 169.12 ha (100.05%) | 0.0000 ha (0.00%) | `complete_coverage` |
| **35** | **Ujhiyani** | **UP / Etawah** | **307.2794** | `EPSG:32644` | **89.58%** | **89.58%** | 99.99% | **3.69%** | 99.99% | **3.69%** | **11.95** | **11.34 ha (3.69%)** | **295.9394 ha (96.31%)** | **`insufficient_coverage`** |
| 36 | Haswapara | UP / Barabanki | 425.1496 | `EPSG:32644` | 99.91% | 99.91% | 99.91% | 99.91% | 99.91% | 99.91% | 430.46 | 424.78 ha (99.91%) | 0.3696 ha (0.09%) | `complete_coverage` |

*(Note: `NDVI` and `NDWI` valid percentages match `Valid Optical` on all 20 villages; all values are recorded verbatim in [spatial_coverage_inventory.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_inventory.csv).)*

---

## 4. Forensic Diagnosis of Suspicious Coverage (Task 3)

### What the previous `predicted area` numbers (`11.95 ha`, `56.37 ha`, `2.88 ha`) actually measure
Inspection of `VillageLulcAnalyticsView` ([views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/views.py#L410-L480)) and `predict_village_lulc_raster` ([train_random_forest.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/ml/train_random_forest.py#L606-L745)) proves that the previously reported `total_area_hectares` equals:

$$\text{valid\_pixels} \times \text{px\_ha}, \quad \text{valid\_pixels} = \text{count}(\texttt{rf\_predicted\_lulc.tif} \neq 0)$$

During inference ([train_random_forest.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/ml/train_random_forest.py#L687-L695)), although missing optical pixels (`OpticalValid = 0`) gracefully fall back to training-median imputation, **all SAR (`VV_db`, `VH_db`, `SAR_CR`), Terrain (`RelElev`, `TPI`, `Slope`), and `worldcover_aligned != 0` features are mandatory**. Whenever **any** of those rasters is `-9999`/NaN at a pixel, `rf_predicted_lulc.tif` outputs `0` (`nodata`). Moreover, [worldcover_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/worldcover_ingestion.py#L440-L447) and [dem_ingestion.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/dem_ingestion.py#L520) clip using `all_touched=True`, adding exterior boundary perimeter pixels to `rf_predicted_lulc.tif` (`+0.61 ha` on Ujhiyani, `+1.39 ha` on Baidpura, `+0.31 ha` on Bhatkaon relative to strict polygon-center counts).

### Pixel-Level Root Causes by Village

| Village (ID) | Boundary Pixels (`all_touched=False`) | Mandatory Mask Pass (`predicted_in_poly`) | Total Grid Predicted (`all_touched` included) | Exact Pixel Attribution | Root Cause |
|---|---:|---:|---:|---|---|
| **Ujhiyani (`35`)** | 30,724 | **1,134** (`11.34 ha`, `3.69%`) | `11.95 ha` (+61 edge px) | `vv_valid=30,724`, `vh_valid=30,724`, `wc_valid=30,724`, `opt_valid=27,527` (`89.58%`), **`dem_valid=1,134`, `slope_valid=1,134`, `dropped_by_dem_only=29,590`** | **1. Primary (96.31% loss):** Copernicus DEM `1°` tile boundary truncation at **`79.0°E`** (`N26_E079` clip bounds `left=78.99986°E`). `dem_ingestion.py` took `tiles[0]` (`N26_E079`) instead of mosaicking `N26_E078` + `N26_E079`.<br>**2. Secondary:** Sentinel-2 scene `S2C_44RLQ_20261126_0_L2A` truncates the western edge (`89.58%` S2 footprint), though SAR+DEM fallback masked it cleanly where DEM existed. |
| **Baidpura (`31`)** | 27,026 | **5,498** (`54.98 ha`, `20.34%`) | `56.37 ha` (+139 edge px) | `vv_valid=27,026`, `vh_valid=27,026`, `wc_valid=27,026`, `opt_valid=22,678` (`83.89%`), **`dem_valid=5,498`, `slope_valid=5,498`, `dropped_by_dem_only=21,528`** | **1. Primary (79.66% loss):** Same COP-DEM `tiles[0]` single-tile seam truncation at **`79.0°E`** (`left=78.99986°E`), dropping the western 79.66% (`N26_E078` missing).<br>**2. Secondary:** Single MGRS tile `S2C_44RLQ_20261126_0_L2A` truncates the western edge (`83.89%` S2 footprint; eastern tile `44RKQ`/`43R...` not mosaicked). |
| **Bhatkaon (`27`)** | 960 | **257** (`2.57 ha`, `26.78%`) | `2.88 ha` (+31 edge px) | `dem_valid=960`, `slope_valid=960`, `wc_valid=960`, `opt_valid=959` (`99.93%`), **`vv_valid=257`, `vh_valid=257`, `dropped_by_sar_only=703`** | **Sentinel-1 partial swath cutoff:** `batch_ingest_sar_for_villages` selected single scene `S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc` (`limit=1`) whose ground swath edge only covers `26.78%` (`257/960` px) of Bhatkaon, leaving 703 px as `-9999.0` NoData. |
| **Mandawa (`3`)** | 188,763 | 186,218 (`1862.18 ha`, `98.56%`) | `1873.64 ha` | `dem/slope/wc=99.91%`, `opt=99.91%`, **`sar_valid=98.56%`** (`27.24 ha` / `1.44%` NoData) | Minor Sentinel-1 scene swath edge shortfall along perimeter (`complete_coverage` >= 95%, documented as a `27.24 ha` gap). |

---

## 5. Coverage Classification System & Scientific Limitations (Task 4)

Implemented in `classify_spatial_coverage` ([coverage.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/coverage.py#L27-L47)):

| Classification | Threshold Criteria | Pilot Count | Scientific Interpretation & Limitations |
|---|---|---:|---|
| `unavailable_or_invalid` | Invalid/missing geometry, corrupt/unreadable core raster, or `predicted_coverage_pct <= 0%` | `0` | No defensible LULC statistics exist for the boundary. |
| `complete_coverage` | `predicted_coverage_pct >= 95.0%` **AND** `common_all9_pct >= 80.0%` | `17` | Full or near-full spatial coverage across SAR, DEM, and >=80% valid optical features. **Does NOT guarantee thematic LULC accuracy** (overall 4-village holdout `Macro F1 = 0.3636`; minor partial-optical edges like Sonbarsa `92.77%` rely on SAR+DEM median fallback). |
| `partial_coverage` | `50.0% <= predicted_coverage_pct < 95.0%` (or `>=50%` prediction with `<80%` common 9-feature coverage) | `0` | Spatial coverage represents only a geographic subset of the village; class proportions can reflect localized bias rather than village totals. |
| `insufficient_coverage` | `0% < predicted_coverage_pct < 50.0%` | `3` | Severe spatial truncation (**Bhatkaon `26.78%`**, **Baidpura `20.34%`**, **Ujhiyani `3.69%`**). Village-wide area totals and class percentages are **scientifically unrepresentative**. |

---

## 6. Automated Verification & Reproducibility (Task 5)

New isolated synthetic test suite `SpatialCoverageValidationTests` added to [test_phase4_scientific.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/ml/tests/test_phase4_scientific.py#L2768-L3014) covering all 11 required cases:
1. Exact unit identity: `100` pixels at `10 m × 10 m` = `1.0 ha` = `0.01 km²`.
2. Exact unit identity: `500` pixels at `10 m × 10 m` = `5.0 ha` = `0.05 km²`.
3. Non-10 m resolutions (`20 m` -> `0.04 ha/px`, `30 m` -> `0.09 ha/px`).
4. Geographic / missing CRS rejection (`EPSG:4326`, `EPSG:4269`, `None` -> `ValueError`).
5. Fully covered village (`complete_coverage`, `>= 99%`).
6. Partially covered village (`65%` -> `partial_coverage`; `20%` -> `insufficient_coverage`).
7. Village completely outside raster footprint (`+50 km` -> `unavailable_or_invalid`, `100%` NoData).
8. Internal `NoData` SAR/DEM holes + internal `SCL=9` cloud hole.
9. Different projected CRS (`EPSG:32643` vs `EPSG:32645`).
10. Different raster resolution (`20 m` `625 px = 25 ha` verified against `25 ha` boundary).
11. Misaligned optical grid (`EPSG:32644` at `20 m` reprojected/aligned to `EPSG:32645` `10 m` reference).

### Actual Executed Commands & Output
```powershell
backend\venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run
# No changes detected

backend\venv\Scripts\python.exe backend/manage.py check
# System check identified no issues (0 silenced).

backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific.SpatialCoverageValidationTests ml.tests.test_phase4_scientific.Phase4ScientificTests villages.tests --verbosity=2
# ...
# Ran 26 tests in 3.005s
# OK
```

---

## 7. Identified Defects & Recommended Remediations (Task 6 — Pending Approval)

No production files or ingestion pipelines were modified and no imagery was downloaded during this audit. Upon explicit approval, the following fixes should be executed in order:

1. **Defect 1 — Copernicus DEM single-tile selection cuts villages straddling 1° grid lines (`dem_ingestion.py` L344):**
   - *Cause:* `primary_tile = tiles[0]` ignores adjacent `1° × 1°` DEM tiles (`N26_E078` missing for Ujhiyani & Baidpura at `79.0°E`).
   - *Fix:* Mosaic all intersecting Copernicus DEM STAC items via `rasterio.merge.merge` before clipping to the village boundary, and assert post-clip valid DEM coverage `>= 95%`.
2. **Defect 2 — Sentinel-1 STAC ingestion picks `scenes[0]` without polygon footprint check (`sar_ingestion.py` L628–L645):**
   - *Cause:* Swath edges (e.g., `Bhatkaon` `26.78%`, `Mandawa` `98.56%`) pass silently into `completed` SAR scenes.
   - *Fix:* Filter STAC candidates for full AOI polygon containment (`>= 99%` intersection) or mosaic adjacent same-orbit slices, rejecting/flagging partial-swath `scenes[0]` matches.
3. **Defect 3 — Sentinel-2 single-tile MGRS clipping leaves seam NoData (`OpticalValid = 0` on Baidpura `16.11%` & Ujhiyani `10.42%`):**
   - *Fix:* Allow multi-tile MGRS compositing when a village crosses a UTM/MGRS tile boundary (`44RLQ` seam).
4. **Defect 4 — `monitoring_status='completed'` and `VillageLulcAnalyticsView` omit spatial coverage classification (`monitoring.py`, `views.py`):**
   - *Fix:* Integrate `assess_village_spatial_coverage` into monitoring completion checks and API analytics/report responses so `insufficient_coverage` (`<50%`) or `partial_coverage` (`50%–94.99%`) is surfaced prominently instead of appearing identically "completed".
5. **Defect 5 — Perimeter inflation from `all_touched=True` (`worldcover_ingestion.py`, `dem_ingestion.py`, `sar_ingestion.py`):**
   - *Fix:* Standardize reporting counts strictly inside the PostGIS polygon or explicitly annotate raster-grid total vs in-boundary hectares (`boundary_area_ha` vs `predicted_in_poly_ha`).
