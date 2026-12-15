# Phase 4.2 — Stage 2: Sentinel-1 October–November 2024 Historical Acquisition Report

**Execution Timestamp (UTC):** `2026-12-13T23:32:13.085915+00:00`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Pre-Acquisition DB Backup:** [smart_village_db_pre_s1_2024_4_2.dump](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups/phase4_2_s1/smart_village_db_pre_s1_2024_4_2.dump) (`162,884` bytes, SHA-256 `80dfe5f43f039eee0694e1eb5e3b3414d82f8187e6b99eabaa6d22c2fd7a34bb`)

---

## 1. Executive Summary

Stage 2 acquired **October–November 2024** Sentinel-1 Radiometrically Terrain Corrected (`collection='sentinel-1-rtc'`, `IW`, `VV+VH`) historical scenes for **all 19 approved `READY_TO_ACQUIRE` villages** from [sentinel1_historical_manifest_4_2.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel1_historical_manifest_4_2.csv), while **excluding Mandawa (ID 3)**.

- **Villages Passed:** **19 / 19 (`PASS`)** | **Failed:** **0** | **Excluded:** **1** (`Mandawa ID 3`)
- **Artifacts Written & Re-Opened:** **76 GeoTIFFs** (`VV_db.tif`, `VH_db.tif`, `SAR_CrossRatio_VH_VV.tif`, `SAR_RVI.tif` × `19` villages)
- **AOI Boundary Coverage:** **100.00%** on all `19/19` acquired villages (`>= 99.0%` gate passed)
- **Canonical Grid & Data Integrity:** `19/19` aligned to `dem/village_<id>/elevation_aligned.tif` (`10.0 m × 10.0 m` UTM), `float32`, `nodata=-9999.0`, mutual `VV`/`VH` finite mask enforced.
- **Preservation:** All existing Nov 2026 SAR files (including Bhatkaon's `2026-11-21` RTC mosaic), Wave 1 & Wave 2 Sentinel-2 outputs, branch, uncommitted changes, and `stash@{0}` remain untouched.

---

## 2. Deliverables

- Full Artifact Inventory (`76` rows with SHA-256): [sentinel1_historical_inventory_4_2.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel1_historical_inventory_4_2.csv)
- 19-Village Quality Validation Table: [sentinel1_historical_quality_4_2.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel1_historical_quality_4_2.csv)
- Complete JSON Results (including Mandawa investigation & all checksums): [sentinel1_historical_results_4_2.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel1_historical_results_4_2.json)

---

## 3. Mandawa (ID 3) Exclusion & Separate Investigation

- **Status:** **Excluded from Phase 4.2 Stage 2 acquisition** (`99%` AOI threshold preserved).
- **Boundary Area (`EPSG:6933`):** `1,889.4153 ha`.
- **Uncovered 1.27% Finding:** For `S1A_IW_GRDH_1SDV_20241010T005258_20241010T005323_056033_06DA90_rtc` (`orbit 136 descending`), `98.73%` (`1,865.35 ha`) is covered and **`1.27%` (`24.0662 ha`) is uncovered inside the actual PostGIS village boundary** (not merely an exterior bbox edge).
- **Adjacent Dates & Complementary Swaths (`Sep–Dec 2024`, `orbit 136 descending`):**
  - All `9` orbit-136 descending scenes in `Sep–Dec 2024` cover `97.49%` – `98.86%` (`21.59` – `47.50 ha` uncovered), with **0** same-date complementary orbit-136 slices (`orbit_136_same_date_complementary_slices = {}`).
- **Alternative Orbits (`100.0%` coverage):** `16` `sentinel-1-rtc` scenes on **`orbit 34 descending`** and **`orbit 100 ascending`** cover `100.0%` (`0.0 ha` uncovered) in `Sep–Dec 2024`, but would require pairing with a matching `Nov 2026` orbit-34/100 baseline.

---

## 4. 19-Village Post-Acquisition Quality & Provenance Table

| ID | Village | State | 2024 `sentinel-1-rtc` Scene ID | Date | Orbit / Pass | AOI Denom / Valid (px) | AOI Cov % | Canonical Grid | VV / VH Mean (dB) | CR (dB) / RVI | VV SHA-256 (prefix) | Status |
|---:|---|---|---|---|---|---:|---:|---|---|---|---|---|
| 1 | Piplantri | RJ | `S1A_IW_GRDH_1SDV_20241108T010149_..._06EB55_rtc` | `2024-11-08` | `34` / `desc` | 27,310 / 27,310 | 100.0% | `EPSG:32643` `204×212` | -8.4091 / -13.9482 | -5.5391 / 0.9086 | `675777d1...f5b35` | **PASS** |
| 2 | Kothariya | RJ | `S1A_IW_GRDH_1SDV_20241108T010149_..._06EB55_rtc` | `2024-11-08` | `34` / `desc` | 29,658 / 29,658 | 100.0% | `EPSG:32643` `222×266` | -8.1696 / -14.1546 | -5.9850 / 0.8504 | `1bac454e...62aa2` | **PASS** |
| 4 | Bhadla | RJ | `S1A_IW_GRDH_1SDV_20241113T010908_..._06EE44_rtc` | `2024-11-13` | `107` / `desc` | 68,909 / 68,909 | 100.0% | `EPSG:32643` `301×301` | -13.3840 / -19.1546 | -5.7705 / 0.8813 | `35445164...fa53d` | **PASS** |
| 5 | Kuldhara | RJ | `S1A_IW_GRDH_1SDV_20241118T011735_..._06F130_rtc` | `2024-11-18` | `5` / `desc` | 68,886 / 68,886 | 100.0% | `EPSG:32642` `301×301` | -11.2850 / -18.1764 | -6.8914 / 0.7408 | `de08d087...8ec23` | **PASS** |
| 22 | Gahmar | UP | `S1A_IW_GRDH_1SDV_20241107T002032_..._06EABB_rtc` | `2024-11-07` | `19` / `desc` | 82,322 / 82,322 | 100.0% | `EPSG:32645` `353×452` | -10.0887 / -15.8620 | -5.7733 / 0.8923 | `d3d5ed31...aa3e4` | **PASS** |
| 23 | Saifai | UP | `S1A_IW_GRDH_1SDV_20241122T004451_..._06F382_rtc` | `2024-11-22` | `63` / `desc` | 50,993 / 50,993 | 100.0% | `EPSG:32644` `339×344` | -9.1576 / -16.0203 | -6.8627 / 0.7454 | `396d2626...22481` | **PASS** |
| 24 | Juggaur | UP | `S1A_IW_GRDH_1SDV_20241124T002812_..._06F4A4_rtc` | `2024-11-24` | `92` / `desc` | 85,614 / 85,614 | 100.0% | `EPSG:32644` `408×320` | -9.7895 / -15.6006 | -5.8112 / 0.8764 | `48c69a6a...94a6e` | **PASS** |
| 25 | Itaunja | UP | `S1A_IW_GRDH_1SDV_20241121T123840_..._06F339_rtc` | `2024-11-21` | `56` / `asc` | 24,188 / 24,188 | 100.0% | `EPSG:32644` `211×205` | -8.5914 / -15.1486 | -6.5573 / 0.7802 | `9bc59e87...6e4d7` | **PASS** |
| 26 | Dumri Khas | UP | `S1A_IW_GRDH_1SDV_20241124T002812_..._06F4A4_rtc` | `2024-11-24` | `92` / `desc` | 2,017 / 2,017 | 100.0% | `EPSG:32644` `56×64` | -8.4436 / -15.3109 | -6.8674 / 0.7357 | `83d23ac4...0f42b` | **PASS** |
| 27 | Bhatkaon | UP | `S1A_IW_GRDH_1SDV_20241031T002838_..._06E6AD_rtc` | `2024-10-31` | `92` / `desc` | 960 / 960 | 100.0% | `EPSG:32644` `33×61` | -7.6103 / -13.3482 | -5.7379 / 0.8800 | `b335b1de...88e13` | **PASS** |
| 28 | Chainpur | UP | `S1A_IW_GRDH_1SDV_20241119T002006_..._06F1BC_rtc` | `2024-11-19` | `19` / `desc` | 16,036 / 16,036 | 100.0% | `EPSG:32645` `119×217` | -9.1458 / -15.2292 | -6.0833 / 0.8444 | `9a45179e...1fc2f` | **PASS** |
| 29 | Sonbarsa | UP | `S1A_IW_GRDH_1SDV_20241119T002006_..._06F1BC_rtc` | `2024-11-19` | `19` / `desc` | 7,808 / 7,808 | 100.0% | `EPSG:32645` `142×110` | -10.3064 / -18.3062 | -7.9998 / 0.6255 | `fe3ae95b...3ce64` | **PASS** |
| 30 | Atirajpur | UP | `S1A_IW_GRDH_1SDV_20241122T004451_..._06F382_rtc` | `2024-11-22` | `63` / `desc` | 31,222 / 31,222 | 100.0% | `EPSG:32644` `296×220` | -9.8621 / -17.5436 | -7.6815 / 0.6426 | `ca3239eb...0a8e1` | **PASS** |
| 31 | Baidpura | UP | `S1A_IW_GRDH_1SDV_20241122T004451_..._06F382_rtc` | `2024-11-22` | `63` / `desc` | 27,026 / 27,026 | 100.0% | `EPSG:32644` `207×274` | -9.0268 / -16.9768 | -7.9500 / 0.6181 | `0f97bf01...544d7` | **PASS** |
| 32 | Parasana | UP | `S1A_IW_GRDH_1SDV_20241122T004451_..._06F382_rtc` | `2024-11-22` | `63` / `desc` | 61,179 / 61,179 | 100.0% | `EPSG:32644` `310×390` | -10.5955 / -17.6657 | -7.0702 / 0.7156 | `25990a5a...18c96` | **PASS** |
| 33 | Phoolpur | UP | `S1A_IW_GRDH_1SDV_20241122T004451_..._06F382_rtc` | `2024-11-22` | `63` / `desc` | 23,301 / 23,301 | 100.0% | `EPSG:32644` `191×229` | -8.8524 / -16.5266 | -7.6742 / 0.6479 | `f50772da...7ca0e` | **PASS** |
| 34 | Tulsipur | UP | `S1A_IW_GRDH_1SDV_20241122T004451_..._06F382_rtc` | `2024-11-22` | `63` / `desc` | 16,912 / 16,912 | 100.0% | `EPSG:32644` `225×143` | -9.8184 / -17.3718 | -7.5534 / 0.6619 | `e2495242...93117` | **PASS** |
| 35 | Ujhiyani | UP | `S1A_IW_GRDH_1SDV_20241122T004451_..._06F382_rtc` | `2024-11-22` | `63` / `desc` | 30,724 / 30,724 | 100.0% | `EPSG:32644` `294×217` | -10.6207 / -18.1338 | -7.5131 / 0.6601 | `b59c098e...864a8` | **PASS** |
| 36 | Haswapara | UP | `S1A_IW_GRDH_1SDV_20241121T123840_..._06F339_rtc` | `2024-11-21` | `56` / `asc` | 42,478 / 42,478 | 100.0% | `EPSG:32644` `321×256` | -9.3936 / -16.5447 | -7.1511 / 0.7068 | `a0480321...ae912` | **PASS** |

---

## 5. Stop Condition & Rollback Feasibility

- **Rollback Feasibility:** Native PostgreSQL dump [smart_village_db_pre_s1_2024_4_2.dump](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups/phase4_2_s1/smart_village_db_pre_s1_2024_4_2.dump) (`pg_restore`) + isolated per-scene `media/satellite/sar/village_<id>/<2024_scene_id>/` folders allow clean rollback without touching 2026 SAR or Wave 1/Wave 2 Sentinel-2 products.
- **Stop Condition Honored:** Execution is **paused here** for human review before any March–April 2026 acquisition or change-detection validation.
