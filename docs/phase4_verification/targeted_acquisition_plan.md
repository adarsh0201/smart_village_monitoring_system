# Phase 4 Remediation 2.2 — Targeted Satellite Acquisition Preflight Plan

**Project:** Satellite Data-Based Smart Village Monitoring System  
**Branch:** `feature/phase4-scientific-validation` (read-only preflight; zero downloads, zero DB edits, zero raster/model changes)  
**Preflight Search Date:** 2026-12-13  
**Prerequisites:** [spatial_coverage_audit.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_audit.md), [spatial_coverage_remediation.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/spatial_coverage_remediation.md)

> [!IMPORTANT]
> **Preflight & Estimation Disclaimer:** No satellite GeoTIFFs were downloaded, no database records were changed, and no inference was executed during this preflight. All post-acquisition percentages reported below are **estimated** by intersecting public STAC item metadata polygons (`EPSG:6933` equal-area) with verified village boundaries and on-disk missing masks. Actual raster coverage can only be confirmed after COG streaming, swath valid-pixel inspection, and SCL cloud evaluation.

---

## Executive Acquisition Summary

| Village (ID) | Current Coverage (`class`) | Missing Area(s) & Root Cause | Minimum Additional Datasets Required | Expected Coverage *(Estimated)* | Remaining Uncovered *(Estimated)* |
|---|---|---|---|---|---|
| **Ujhiyani (`35`)** | **3.69%** (`insufficient_coverage`) | DEM missing `294.94 ha` (96.31%, west of `79.0°E`); Optical missing `31.67 ha` (west of `78.990°E`) | **2 products:** `N26_E078` DEM tile + `S2C_44RKQ_20261126_0_L2A` optical granule | **~100.0%** | **0.00 ha** *(est.)* |
| **Baidpura (`31`)** | **20.34%** (`insufficient_coverage`) | DEM missing `214.60 ha` (79.66%, west of `79.0°E`); Optical missing `43.25 ha` (west of `78.990°E`) | **2 products** *(same tiles as Ujhiyani, locally cacheable)*: `N26_E078` DEM + `S2C_44RKQ_20261126_0_L2A` | **~100.0%** | **0.00 ha** *(est.)* |
| **Bhatkaon (`27`)** | **26.78%** (`insufficient_coverage`) | Sentinel-1 SAR missing `6.90 ha` (73.22%, frame cut on `rel_orbit=92`) | **1 product:** either same-pass `002715` slice OR centered `rel_orbit=19` replacement (`1` single full-swath RTC scene) | **~100.0%** | **0.00 ha** *(est.)* |
| **Mandawa (`3`)** *(Optional)* | **98.56%** (`complete_coverage`) | Sentinel-1 SAR missing `25.37 ha` (1.44%, cross-track western edge on `rel_orbit=136`) | **1 product (replacement):** `S1D_...20261117T010007..._rtc` (or `20261211`, `rel_orbit=34`) | **~99.9%–100.0%** | **0.00 ha** *(est.)* |

**Cost & Access Restrictions:** All proposed datasets (`cop-dem-glo-30` and `sentinel-1-rtc` on Microsoft Planetary Computer STAC; `sentinel-2-l2a` on AWS Earth Search Element 84) are **free, publicly open datasets** with zero API fees or paid licenses. MPC COG streaming requires only free anonymous SAS token signing (`get_planetary_computer_sas_token`).

---

## 1. Village-by-Village Inspection & Acquisition Specification

### 1.1 Ujhiyani (`ID: 35` — Etawah, Uttar Pradesh)
- **Boundary Area (`EPSG:6933`):** `307.2794 ha` | **WGS84 BBox:** `[78.98193, 26.93758, 79.003519, 26.963947]`
- **Current Data & Provenance:**
  - **Predicted LULC:** `11.34 ha` (`3.69%`), `295.9394 ha` (`96.31%`) NoData (`insufficient_coverage`).
  - **Sentinel-1 SAR (`99.99%`, Complete):** `S1D_IW_GRDH_1SDV_20261119T004354_20261119T004419_005529_00A948_rtc` (`EPSG:32644`, `10.0 m`, bounds `[299650, 2981100, 301820, 2984040]`). No SAR re-acquisition required (`0.0 ha` missing).
  - **Copernicus DEM (`3.69%` Valid):** `Copernicus_DSM_COG_10_N26_00_E079_00_DEM` (`EPSG:4326`, `30 m`, clipped bounds `[78.999861, 26.937361, 79.003750, 26.964028]`). **Missing `294.9377 ha`** in bbox `[78.981948, 26.937589, 78.999911, 26.963909]`.
  - **Sentinel-2 Optical (`89.58%` Valid):** `single_scene` `S2C_44RLQ_20261126_0_L2A` (`2026-11-26`, `0.0%` cloud over `1,195` audited AOI pixels). **Missing `31.6740 ha`** along western edge `[78.981948, 26.937589, 78.990068, 26.963909]` (`MGRS-44RLQ` ends at `~78.990°E`).
- **Candidate STAC Products (Read-Only Search):**
  - **DEM:** `Copernicus_DSM_COG_10_N26_00_E078_00_DEM`
    - Provider/Collection: `Microsoft Planetary Computer (STAC)` / `cop-dem-glo-30` | CRS: `EPSG:4326` | Resolution: `30 m` (`~0.0002778°`)
    - Spatial Footprint: `[77.999861, 26.000139, 78.999861, 27.000139]`
    - Coverage: `96.31%` of village AOI; **`99.98%` (`294.88 ha`) of missing DEM**
    - Compatibility: Matches existing `N26_E079` (`cop-dem-glo-30`, `EPSG:4326`, `30 m`) seamlessly via `mosaic_and_clip_dem_tiles`.
    - Estimated Transfer: Whole `1°×1°` COG; windowed HTTP stream for village clip `< 1 MB`.
  - **Optical:** `S2C_44RKQ_20261126_0_L2A` *(Backup same-day/Dec pair: `S2C_44RKQ_20261206_0_L2A` cloud `0.0%` + `S2C_44RLQ_20261206_0_L2A` cloud `0.01%`)*
    - Provider/Collection: `AWS Earth Search (Element 84)` / `sentinel-2-l2a` | Processing Level: `Level-2A (S2MSI2A)` | Tile: `MGRS-44RKQ` | CRS: `EPSG:32644` | Resolution: `10 m` (`B02/B03/B04/B08/B11/B12`), `20 m` (`SCL`, `proj:shape [5490, 5490]`)
    - Acquisition Date: **`2026-11-26`** (same satellite `S2C` & exact date as existing `S2C_44RLQ_20261126_0_L2A`, scene cloud `0.0%`)
    - Coverage: `100.00%` of village AOI; **`100.00%` (`31.674 ha`) of missing optical**
    - Compatibility: Exact same observation date (`2026-11-26`), same CRS (`EPSG:32644`), and same L2A baseline as existing `S2C_44RLQ_20261126_0_L2A`. Same-date mosaic avoids cross-season distortion and preserves `obs_count = 1` over the overlap strip.
    - Estimated Transfer: STAC omits `file:size` on Element84 COGs; windowed AOI clip (`~294×217` px across 7 bands) transfers `< 2 MB` total.
- **Predicted Coverage *(Estimated)*:** DEM union = `100.00%` (`0.00 ha` missing); S2 `44RKQ + 44RLQ` union = `100.00%` (`0.00 ha` missing); Expected LULC prediction = **`~99.9%–100.0%` (`complete_coverage`)**.

---

### 1.2 Baidpura (`ID: 31` — Etawah, Uttar Pradesh)
- **Boundary Area (`EPSG:6933`):** `270.3452 ha` | **WGS84 BBox:** `[78.980057, 26.859735, 79.007680, 26.878190]`
- **Current Data & Provenance:**
  - **Predicted LULC:** `54.98 ha` (`20.34%`), `215.3652 ha` (`79.66%`) NoData (`insufficient_coverage`).
  - **Sentinel-1 SAR (`99.97%`, Complete):** `S1D_IW_GRDH_1SDV_20261119T004354_20261119T004419_005529_00A948_rtc` (`EPSG:32644`, `10.0 m`, bounds `[299340, 2972480, 302080, 2974550]`). No SAR acquisition required.
  - **Copernicus DEM (`20.34%` Valid):** `Copernicus_DSM_COG_10_N26_00_E079_00_DEM` (`bounds=[78.999861, 26.859583, 79.007917, 26.878194]`). **Missing `214.6021 ha`** in `[78.980106, 26.8598, 78.999911, 26.878189]`.
  - **Sentinel-2 Optical (`83.89%` Valid):** `single_scene` `S2C_44RLQ_20261126_0_L2A` (`2026-11-26`, `0.0%` cloud over existing subset). **Missing `43.2528 ha`** along west edge `[78.980106, 26.8598, 78.990136, 26.878189]`.
- **Proposed Compatible Acquisitions (2 products — shares exact tiles as Ujhiyani):**
  1. `Copernicus_DSM_COG_10_N26_00_E078_00_DEM` (`cop-dem-glo-30`, `30 m`, `EPSG:4326`): covers `79.68%` of AOI and **`99.94%` of missing DEM area** (`N26_E078 + N26_E079` union = **`100.00%`**).
  2. `S2C_44RKQ_20261126_0_L2A` (`sentinel-2-l2a`, `MGRS-44RKQ`, `2026-11-26`, `0.0%` cloud, `EPSG:32644`, `10 m`/`20 m` `S2MSI2A`): covers `100.00%` of AOI and **`100.00%` of missing `43.2528 ha`** (`S2C_44RKQ + S2C_44RLQ` union = **`100.00%`**, same-date `multi_tile_mosaic`, `obs_count = 1`).
- **Predicted Coverage *(Estimated)*:** DEM union = `100.00%` (`0.00 ha` missing); S2 union = `100.00%` (`0.00 ha` missing); Expected LULC prediction = **`~99.9%–100.0%` (`complete_coverage`)**.

---

### 1.3 Bhatkaon (`ID: 27` — Gorakhpur, Uttar Pradesh)
- **Boundary Area (`EPSG:6933`):** `9.5966 ha` | **WGS84 BBox:** `[83.461851, 26.416114, 83.467864, 26.419117]`
- **Current Data & Provenance:**
  - **Predicted LULC:** `2.57 ha` (`26.78%`), `7.0266 ha` (`73.22%`) NoData (`insufficient_coverage`).
  - **Copernicus DEM (`100.04%`, Complete):** `Copernicus_DSM_COG_10_N26_00_E083_00_DEM`. No DEM acquisition needed.
  - **Sentinel-2 Optical (`99.93%`, Complete):** `S2B_44RQQ_20261026_0_L2A` (`2026-10-26`, `0.19%` nodata / `2` pixels). *(Note: recent `0.03%`-cloud `S2B_44RQQ_20261125_0_L2A` exists if ever refreshed, not required for spatial completeness).*
  - **Sentinel-1 SAR (`26.78%` Valid):** `S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc` (`descending`, `relative_orbit=92`, `2026-11-21T00:27:53Z`, `EPSG:32644`, `10 m`). STAC footprint covers only **`7.71%`** (`26.78%` valid raster px due to frame cut). **Missing `6.9001 ha`** in `[83.461851, 26.41716, 83.467835, 26.419117]`. *(Audit note: PostgreSQL `SatelliteScene.collection` recorded `'sentinel-1-grd'` from legacy hardcoding even though `_rtc` ID indicates `sentinel-1-rtc`.)*
- **Candidate SAR Acquisitions & Compatibility Assessment:**

| Option | Candidate Scene ID | Collection / Provider | Orbit / Rel. Orbit / Date | AOI Footprint % | Missing SAR Covered % | Compatibility Check (`are_sar_scenes_compatible`) | Recommendation |
|---|---|---|---|---:|---:|---|---|
| **Option A (Adjacent Same-Pass Mosaic)** | `S1D_IW_GRDH_1SDV_20261121T002715_20261121T002740_005558_00AA46_rtc` | `sentinel-1-rtc` / MPC STAC | `descending` / **`92`** / `2026-11-21T00:27:28Z` | `93.14%` | `100.00%` | **Compatible with existing `002740`** (exact same `IW`, `VV/VH`, `descending`, `rel_orbit=92`, 25 s offset; union with `002740` = **`100.00%`**). | Valid 2-slice mosaic (`1` extra scene), though frame seam crosses village. |
| **Option B (Centered Single-Scene Replacement — Recommended)** | `S1D_IW_GRDH_1SDV_20261210T001908_20261210T001933_005835_00B3EB_rtc` *(or `2026-11-16T00:19:09`, same orbit `19`)* | `sentinel-1-rtc` / MPC STAC | `descending` / **`19`** / `2026-12-10T00:19:21Z` | **`100.00%`** | **`100.00%`** | **Replaces `rel_orbit=92` cleanly** — do **not** mosaic `orbit=19` with `orbit=92` or `ascending orbit=158` (`S1D_...122916..._rtc`). | **Recommended:** Single centered full-AOI RTC scene (`GRD->RTC`, IW, VV+VH, ~`1.86 GB` full asset / **`< 0.5 MB` COG clip**). |

- **Predicted Coverage *(Estimated)*:** Option A 2-slice union or Option B single scene = **`100.00%` SAR (`0.00 ha` missing)** *(subject to verifying actual COG non-zero swath pixels during streaming)* -> Expected LULC = **`~100.0%` (`complete_coverage`)**.

---

### 1.4 Mandawa (`ID: 3` — Jhunjhunu, Rajasthan — *Optional Remediation*)
- **Boundary Area (`EPSG:6933`):** `1889.4153 ha` | **WGS84 BBox:** `[75.105475, 28.025616, 75.172233, 28.073125]`
- **Current Data & Provenance:**
  - **Predicted LULC:** `1862.18 ha` (`98.56%`), `27.2353 ha` (`1.44%`) NoData (`complete_coverage` threshold already met).
  - **DEM (`99.91%`, Complete):** `Copernicus_DSM_COG_10_N28_00_E075_00_DEM`. **Optical (`99.91%`, Complete):** `S2B_43REM_20261028_1_L2A`.
  - **Sentinel-1 SAR (`98.56%` Valid):** `S1D_IW_GRDH_1SDV_20261124T005200_20261124T005225_005602_00ABCA_rtc` (`descending`, `relative_orbit=136`, `2026-11-24T00:52:12Z`, `EPSG:32643`, `10 m`). STAC footprint = `98.42%`; **missing `25.3740 ha`** (`1.44%` / `1.58%`) along cross-track western edge `[75.10552, 28.048532, 75.112442, 28.054728]`.
  - *Swath Diagnosis:* Every `relative_orbit=136` repeat (`2026-10-19`: `98.17%`, `2026-11-12`: `98.30%`, `2026-11-24`: `98.42%`) clips the same western swath boundary.
- **Proposed Acquisition (1 replacement product, optional):**
  - `S1D_IW_GRDH_1SDV_20261117T010007_20261117T010032_005500_00A83B_rtc` *(close to 2026-10-28 optical window)* OR `S1D_IW_GRDH_1SDV_20261211T010006_20261211T010031_005850_00B46D_rtc` (`sentinel-1-rtc`, MPC STAC, `descending`, `relative_orbit=34`, `IW`, `VV/VH`, full COG `file:size ~1.85 GB`, clipped stream `< 4 MB`): covers **`100.00%`** of Mandawa AOI and **`100.00%`** of missing `25.374 ha`. Replace rather than mixing `rel_orbit=34` with `rel_orbit=136`.
- **Predicted Coverage *(Estimated)*:** `98.56%` -> **`~99.9%–100.0%`** (`0.00 ha` missing, `complete_coverage`).

---

## 2. Consolidated Acquisition Plan & Processing Sequence

| Step | Village(s) | Exact Target IDs | Command (When Approved) | Post-Step Verification |
|---:|---|---|---|---|
| 0 | `35, 31, 27, (3)` | Existing local rasters & DB snapshot | Copy existing `dem`, `sar`, `optical`, `worldcover` subdirs to `backend/backups/` | Verify backup readable before modifying village folders |
| 1 | `35` Ujhiyani, `31` Baidpura | `Copernicus_DSM_COG_10_N26_00_E078_00_DEM` (+ existing `E079`) | `python manage.py acquire_dem --village Ujhiyani --force` & `--village Baidpura --force` | Verify `TILE_COUNT=2`, `MOSAIC_COVERAGE_PCT >= 99%` on `elevation_30m.tif` & aligned 10 m grid |
| 2 | `35` Ujhiyani, `31` Baidpura | `S2C_44RKQ_20261126_0_L2A` (+ existing `S2C_44RLQ_20261126_0_L2A`) | `python manage.py acquire_sentinel2_optical --village Ujhiyani --force` & `--village Baidpura --force` | Verify `selection_method="multi_tile_mosaic"`, `mgrs_tiles=["44RKQ","44RLQ"]`, `obs_count=1`, clear coverage `>=99%` |
| 3 | `27` Bhatkaon *(+ opt. `3` Mandawa)* | `S1D_IW_GRDH_1SDV_20261210T001908_20261210T001933_005835_00B3EB_rtc` *(or `20261121T002715` 2-slice mosaic)*; optional `S1D_...20261117T010007..._rtc` | `python manage.py acquire_sentinel1_sar --village Bhatkaon --collection sentinel-1-rtc --force` | Verify `ACTUAL_COVERAGE_PCT >= 99%`, `VV`/`VH` identical NoData masks, accurate `collection="sentinel-1-rtc"` in DB |
| 4 | `35, 31, 27, (3)` | Existing `hist_gb_9feat_v2` model (`rf_lulc.joblib` unchanged) | Re-run LULC prediction for `[35, 31, 27]` (`monitor_single_village` / `predict_village_lulc_raster`) | Re-run `assess_village_spatial_coverage` & `spatial_coverage_inventory` audit to confirm actual `complete_coverage` transition |

**Approval Status:** Awaiting explicit user approval before running any live downloads (`Steps 0–4`).
