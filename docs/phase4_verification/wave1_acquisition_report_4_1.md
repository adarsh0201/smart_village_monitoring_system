# Phase 4.1 — Stage 2: Wave 1 Sentinel-2 Historical Acquisition Report

**Execution Timestamp (UTC):** `2026-12-13T23:01:09.254926+00:00`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Pre-Wave-1 DB Backup:** [smart_village_db_pre_wave1_4_1.dump](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups/phase4_1_wave1/smart_village_db_pre_wave1_4_1.dump) (`134,139` bytes, SHA-256 `dd9dae418a4fa322a7ac14bb50f5cba34b240933428146a6d2d27c8d55858710`)

---

## 1. Executive Summary

Wave 1 acquired **October–November 2024** Sentinel-2 Level-2A (`collection='sentinel-2-l2a'`, `processing_baseline='05.11'`) imagery for all **12 approved single-granule villages** from [temporal_acquisition_plan_corrected_4_0_1.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/temporal_acquisition_plan_corrected_4_0_1.csv) without scene substitution or threshold relaxation.

- **Villages Passed:** **12 / 12 (`PASS`)** | **Failed:** **0**
- **Artifacts Written & Re-Opened:** **132 GeoTIFFs** (`7` bands `B02, B03, B04, B08, B11, B12, SCL` + `4` indices `NDVI, NDWI, SAVI, MNDWI` per village)
- **AOI SCL-Valid Coverage:** `99.25%` – `100.00%` (Gate `>= 90.0%` passed for 12/12)
- **Common-Grid Boundary Coverage:** `99.25%` – `100.00%` (Gate `>= 95.0%` passed for 12/12)
- **Canonical Grid & Data Integrity:** `12/12` match `dem/village_<id>/elevation_aligned.tif` (`10.0 m × 10.0 m` UTM), `uint8` (`nodata=0`) for `SCL`, `float32` (`nodata=NaN`) for continuous bands/indices, all value ranges valid.
- **Scope Preserved:** Existing 2026 / 2024-03 scenes and `optical/village_<id>/` composites remain intact. No Wave 2, March–April 2026, or Sentinel-1 acquisitions were executed.

---

## 2. Deliverables

- Full Artifact Inventory (`132` rows with SHA-256): [wave1_acquisition_inventory_4_1.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/wave1_acquisition_inventory_4_1.csv)
- 12-Village Quality Validation Table: [wave1_quality_validation_4_1.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/wave1_quality_validation_4_1.csv)
- Detailed JSON Results (with per-index stats & all checksums): [wave1_acquisition_results_4_1.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/wave1_acquisition_results_4_1.json)

---

## 3. 12-Village Post-Acquisition Validation Table

| ID | Village | State | STAC Product ID | Acq Date | MGRS | AOI Denom (px) | SCL-Valid Num (px) | AOI SCL-Valid % | Common-Grid Cov % | Canonical Grid | Aligned | Seam Check | NoData & Range | NDVI Mean | NDVI SHA-256 (prefix) | Status |
|---:|---|---|---|---|---|---:|---:|---:|---:|---|---|---|---|---:|---|---|
| 1 | Piplantri | RJ | `S2B_43RCH_20241028_0_L2A` | `2024-10-28` | `43RCH` | 27,310 | 27,186 | 99.55% | 99.55% | `EPSG:32643` `204×212` | `True` | `single_granule_no_seam` | `True` | 0.5787 | `78430349...ffb0b` | **PASS** |
| 2 | Kothariya | RJ | `S2B_43RCH_20241028_0_L2A` | `2024-10-28` | `43RCH` | 29,658 | 29,658 | 100.00% | 100.00% | `EPSG:32643` `222×266` | `True` | `single_granule_no_seam` | `True` | 0.5438 | `ccc0f398...f434a` | **PASS** |
| 3 | Mandawa | RJ | `S2B_43REM_20241028_0_L2A` | `2024-10-28` | `43REM` | 188,772 | 188,772 | 100.00% | 100.00% | `EPSG:32643` `528×657` | `True` | `single_granule_no_seam` | `True` | 0.2697 | `9044f4ce...f6adf5` | **PASS** |
| 4 | Bhadla | RJ | `S2A_42RYR_20241026_0_L2A` | `2024-10-26` | `42RYR` | 68,909 | 68,909 | 100.00% | 100.00% | `EPSG:32643` `301×301` | `True` | `single_granule_no_seam` | `True` | 0.1733 | `4b71715d...7539ff` | **PASS** |
| 5 | Kuldhara | RJ | `S2B_42RXQ_20241011_0_L2A` | `2024-10-11` | `42RXQ` | 68,886 | 68,782 | 99.85% | 99.85% | `EPSG:32642` `301×301` | `True` | `single_granule_no_seam` | `True` | 0.2096 | `b779a233...87abe` | **PASS** |
| 22 | Gahmar | UP | `S2A_44RQP_20241031_0_L2A` | `2024-10-31` | `44RQP` | 82,322 | 81,705 | 99.25% | 99.25% | `EPSG:32645` `353×452` | `True` | `single_granule_no_seam` | `True` | 0.4905 | `9516b475...22c0f` | **PASS** |
| 23 | Saifai | UP | `S2B_44RKQ_20241101_0_L2A` | `2024-11-01` | `44RKQ` | 50,993 | 50,985 | 99.98% | 99.98% | `EPSG:32644` `339×344` | `True` | `single_granule_no_seam` | `True` | 0.3061 | `bd377724...fbbe6` | **PASS** |
| 26 | Dumri Khas | UP | `S2A_44RQQ_20241130_0_L2A` | `2024-11-30` | `44RQQ` | 2,017 | 2,017 | 100.00% | 100.00% | `EPSG:32644` `56×64` | `True` | `single_granule_no_seam` | `True` | 0.2836 | `66dcad81...47415` | **PASS** |
| 27 | Bhatkaon | UP | `S2A_44RQQ_20241130_0_L2A` | `2024-11-30` | `44RQQ` | 960 | 960 | 100.00% | 100.00% | `EPSG:32644` `33×61` | `True` | `single_granule_no_seam` | `True` | 0.2343 | `973369b3...cdc6b` | **PASS** |
| 28 | Chainpur | UP | `S2A_44RQQ_20241130_0_L2A` | `2024-11-30` | `44RQQ` | 16,036 | 16,036 | 100.00% | 100.00% | `EPSG:32645` `119×217` | `True` | `single_granule_no_seam` | `True` | 0.2126 | `675fb6ca...da390` | **PASS** |
| 29 | Sonbarsa | UP | `S2A_44RQQ_20241130_0_L2A` | `2024-11-30` | `44RQQ` | 7,808 | 7,808 | 100.00% | 100.00% | `EPSG:32645` `142×110` | `True` | `single_granule_no_seam` | `True` | 0.1655 | `eefac779...46013` | **PASS** |
| 30 | Atirajpur | UP | `S2B_44RKQ_20241101_0_L2A` | `2024-11-01` | `44RKQ` | 31,222 | 31,202 | 99.94% | 99.94% | `EPSG:32644` `296×220` | `True` | `single_granule_no_seam` | `True` | 0.2933 | `2d6fdee7...3bf5f` | **PASS** |

*(Full 64-character SHA-256 checksums for every band and index artifact are recorded in [wave1_acquisition_inventory_4_1.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/wave1_acquisition_inventory_4_1.csv) and [wave1_acquisition_results_4_1.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/wave1_acquisition_results_4_1.json).)*

---

## 4. Resampling, Masking & Database Provenance

- **Resampling Policy:** Continuous reflectance bands (`B02, B03, B04, B08, B11, B12`) reprojected onto each village's canonical `10.0 m × 10.0 m` UTM grid (`elevation_aligned.tif`) using `Resampling.bilinear` (`float32`, `nodata=NaN`, source `0` converted to `NaN`). Categorical `SCL` reprojected with `Resampling.nearest` (`uint8`, `nodata=0`).
- **SCL Cloud/Shadow Exclusion:** Classes `0, 1, 3, 7, 8, 9, 10` masked to `NaN` in `NDVI`, `NDWI`, `SAVI`, `MNDWI`.
- **Database Provenance:** Each scene is recorded in `SatelliteScene` (`provider='AWS Earth Search (Element 84)'`, `collection='sentinel-2-l2a'`, `processing_level='Level-2A (05.11)'`, `status='completed'`, `aoi_cloud_cover`), with `7` `SatelliteBand` rows and `4` `SpectralIndex` rows per village.

---

## 5. Stop Condition & Next Step

Per Phase 4.1 Stage 2 stop conditions, execution is **paused here** for human review before any Wave 2 (`8` multi-granule MGRS mosaic villages), Sentinel-1 historical acquisition, or temporal comparability / change-detection re-evaluation.
