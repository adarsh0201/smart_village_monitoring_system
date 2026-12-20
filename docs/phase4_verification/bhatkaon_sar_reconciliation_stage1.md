# Phase 4.1 Stage 1 — Gate 3: Bhatkaon (ID 27) SAR DB Reconciliation Report

**Audit Timestamp:** `2026-12-13`  
**Village:** `Bhatkaon` (`ID 27`, `Gorakhpur`, `Uttar Pradesh`)  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Database:** `smart_village_db` (**Read-Only — 0 DB writes, 0 file modifications**)

---

## 1. Executive Finding

**Bhatkaon's four SAR GeoTIFFs are NOT orphaned.** All four files are already linked in `smart_village_db` to:
- `SatelliteScene(id=18)` (`collection='sentinel-1-rtc'`, `processing_level='IW-MOSAIC'`, `status='completed'`)
- `SatelliteBand(id=65)` (`VV` -> `VV_db.tif`) and `SatelliteBand(id=66)` (`VH` -> `VH_db.tif`)
- `SpectralIndex(id=35)` (`SAR_CR` -> `SAR_CrossRatio_VH_VV.tif`) and `SpectralIndex(id=36)` (`RVI` -> `SAR_RVI.tif`)

**Why Phase 4.0 / 4.0.1 flagged `s1_db_scene_count = 0`:**  
The other 19 villages store their Nov 2026 Sentinel-1 scene under `collection='sentinel-1-grd'`, whereas Bhatkaon's Remediation 2.3 scene (`id=18`) was stored under `collection='sentinel-1-rtc'`. Queries filtering strictly on `collection='sentinel-1-grd'` therefore excluded `SatelliteScene(id=18)`.

---

## 2. Verification of All Four Existing SAR GeoTIFFs

Directory: `backend/media/satellite/sar/village_27/S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc/`

Canonical Reference Grid (`dem/village_27/elevation_aligned.tif`): `EPSG:32644`, `33 × 61`, `10.0 m × 10.0 m`, transform `[10.0, 0.0, 745540.0, 0.0, -10.0, 2924450.0]`.

| File | DB Record | Size (bytes) | SHA-256 | CRS / Shape / Res | Matches Canonical Grid | Dtype / NoData | Valid Pixels (of 2,013) | Min / Max / Mean |
|---|---|---:|---|---|---|---|---|---|
| `VV_db.tif` | `SatelliteBand(id=65, band='VV')` | 5,366 | `c0a59db528c4bb9b2e7aa88dab883464c6c0129525e676181dcfa51d0fd01984` | `EPSG:32644`, `33×61`, `10.0 m` | `True` | `float32`, `-9999.0` | `1,055` (`52.41%` bbox; `100.00%` AOI) | `-16.3591 / 3.1379 / -7.1493` |
| `VH_db.tif` | `SatelliteBand(id=66, band='VH')` | 5,222 | `6a4b2569fe3b6abbdae9552a092b857371b9be737ac3197e4fc54d7798769ce7` | `EPSG:32644`, `33×61`, `10.0 m` | `True` | `float32`, `-9999.0` | `1,055` (`52.41%` bbox; `100.00%` AOI) | `-21.7031 / -8.1973 / -13.4959` |
| `SAR_CrossRatio_VH_VV.tif` | `SpectralIndex(id=35, type='SAR_CR')` | 5,375 | `9ca61dea53ecccfb5a9c81ba5fc078a9cc83613942efe2f085732601ee43100a` | `EPSG:32644`, `33×61`, `10.0 m` | `True` | `float32`, `-9999.0` | `1,055` (`52.41%` bbox; `100.00%` AOI) | `-15.9662 / 4.3360 / -6.3465` |
| `SAR_RVI.tif` | `SpectralIndex(id=36, type='RVI')` | 5,229 | `4dea27a5e0f760105b4c4306bf63d7286e019498f501e43364be3930f48f81b6` | `EPSG:32644`, `33×61`, `10.0 m` | `True` | `float32`, `-9999.0` | `1,055` (`52.41%` bbox; `100.00%` AOI) | `0.0988 / 1.5000 / 0.8020` |

**Embedded GeoTIFF Provenance Tags (Consistent Across All 4 Files):**
- `COLLECTION`: `sentinel-1-rtc`
- `SENSOR`: `Sentinel-1 C-SAR IW`
- `RELATIVE_ORBIT`: `92`
- `ORBIT_STATE`: `descending`
- `ACQUISITION_DATES`: `2026-11-21`
- `SELECTION_METHOD`: `compatible_sar_mosaic`
- `ACTUAL_COVERAGE_PCT`: `100.00`
- `SOURCE_SCENES`: `S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc,S1D_IW_GRDH_1SDV_20261121T002715_20261121T002740_005558_00AA46_rtc`

---

## 3. STAC Provenance Verification (Microsoft Planetary Computer)

Both source scenes in `SOURCE_SCENES` were independently verified via Microsoft Planetary Computer STAC:

| STAC Item ID | Collection | Acquisition Timestamp (UTC) | Platform | Relative Orbit | Orbit State | Mode | Polarizations | Timeliness |
|---|---|---|---|---:|---|---|---|---|
| `S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc` | `sentinel-1-rtc` | `2026-11-21T00:27:53.490264Z` | `sentinel-1d` | `92` | `descending` | `IW` | `["VV", "VH"]` | `Fast-24h` |
| `S1D_IW_GRDH_1SDV_20261121T002715_20261121T002740_005558_00AA46_rtc` | `sentinel-1-rtc` | `2026-11-21T00:27:28.490662Z` | `sentinel-1d` | `92` | `descending` | `IW` | `["VV", "VH"]` | `Fast-24h` |

---

## 4. Proposed Database Changes

**No database mutations are required.**
- `SatelliteScene(id=18)`, `SatelliteBand(id=65, 66)`, `SpectralIndex(id=35, 36)`, and `MonitoringRun` (`e24c06be8002`, `8e81cfbd01a1`) already accurately reference the Bhatkaon `sentinel-1-rtc` mosaic on disk.
- **Operational Action for Future SAR Queries & Phase 4.1:**
  1. Treat `collection__in=['sentinel-1-grd', 'sentinel-1-rtc']` (or `collection__startswith='sentinel-1'`) as Sentinel-1 in audit/change-detection queries so `SatelliteScene(id=18)` is not overlooked.
  2. When acquiring `Oct–Nov 2024` SAR for Bhatkaon (`orbit 92 descending`), acquire **`sentinel-1-rtc`** (not `sentinel-1-grd`) so both epochs share identical RTC radiometric terrain-correction processing.
