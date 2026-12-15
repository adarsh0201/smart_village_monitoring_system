# Phase 4.0.1 — Temporal Acquisition Plan Correction and Archive Feasibility Audit

**Audit Timestamp (UTC):** `2026-12-13T19:43:29.084580+00:00`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Scope:** Strictly **READ-ONLY** archive feasibility and inconsistency audit (`1,126` STAC archive candidates evaluated; `0` downloads, `0` DB writes).

---

## 1. Executive Summary & Corrected Temporal Design

Phase 4.0 established that **20/20** pilot villages already possess a completed **October–November 2026 (`Rabi / Post-Monsoon`)** Sentinel-2 L2A epoch and a **November 2026** Sentinel-1 SAR baseline on disk. Rather than acquiring scattered years, the corrected Phase 4.1 design standardizes on a **common two-epoch historical comparison**:

1. **Common Multi-Year Primary Comparison (`Oct–Nov 2024` vs `Oct–Nov 2026`):**
   - **Sentinel-2 L2A:** `2024-10-01` to `2024-11-30` matched within `±30` DOY (`Rabi / Post-Monsoon`) against the existing `Oct–Nov 2026` epoch, with `AOI coverage >= 95%` and tile cloud cover `<= 15%`.
   - **Sentinel-1 SAR:** `2024-10-01` to `2024-11-30` matched within `±20` days of the optical window, enforcing identical `relative_orbit`, `orbit_state` (`ascending`/`descending`), and `IW VV+VH` polarization.
2. **Seasonal Agricultural & Vegetation Contrast (`Mar–Apr 2026` vs `Mar–Apr 2024`):**
   - All **20/20** villages also have **9–28** low-cloud Sentinel-2 L2A candidates in `Mar–Apr 2026` (`Zaid / Pre-Monsoon`), which can be paired with `Mar 2024` (already present in Piplantri, Bhadla, Gahmar, Atirajpur) or `Mar–Apr 2024` archive scenes for intra-annual phenology once the primary `Oct–Nov 2024` baseline is complete.

**Feasibility Summary Across All 20 Villages (`Oct–Nov 2024`):**
- **Sentinel-2 L2A:** **20/20 `READY_TO_ACQUIRE`** (`12` single-granule villages + `8` two-granule MGRS mosaic villages). `0` `ARCHIVE_UNAVAILABLE`.
- **Sentinel-1 GRD:** **19/20 `READY_TO_ACQUIRE`** (exact relative-orbit + pass-direction match verified), **1/20 `NEEDS_INVESTIGATION`** (**Bhatkaon, ID 27**, due to its missing `SatelliteScene` DB row; archive scenes exist on orbit `92` descending).

---

## 2. Deliverables Generated

- Corrected Acquisition Plan (`40` rows — S2 + S1 per village): [temporal_acquisition_plan_corrected_4_0_1.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/temporal_acquisition_plan_corrected_4_0_1.csv)
- Full STAC Archive Candidate Inventory (`1,126` candidate records): [temporal_archive_inventory_4_0_1.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/temporal_archive_inventory_4_0_1.csv)
- Structured Audit & Inconsistency JSON: [temporal_acquisition_feasibility_4_0_1.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/temporal_acquisition_feasibility_4_0_1.json)

---

## 3. Task 4 — Resolution of Phase 4.0 Audit Inconsistencies

| Village(s) | Observed Symptom in Phase 4.0 | Root Cause (DB / Disk / Observation Distinction) | Classification |
|---|---|---|---|
| **Gahmar (ID 22)** | 4 distinct S2 dates (`2024-03-15`, `2024-03-25`, `2024-03-30`, `2026-10-26`) yet `observed_temporal_change.available = False` | **Missing processing product, NOT missing observations.** All 3 March 2024 scenes have all 7 `SatelliteBand` rows (`B02..B12, SCL`), but **0 per-scene `SpectralIndex` rows** (`indices: []`); only `2026-10-26` has per-scene `SpectralIndex` rows. | Missing DB/index product + `Zaid` vs `Rabi` season mismatch |
| **Piplantri (ID 1) & Bhadla (ID 4)** | 2 distinct S2 epochs (`2024-03` vs `2026-10/11`) with `SpectralIndex` rows, yet `available = False` | **Two independent issues:** (1) `misaligned_rasters` — Piplantri T1 `(496, 505)` vs T2 `(204, 214)` (`EPSG:32643`), Bhadla T1 `249,856 px` vs T2 `90,552 px` (`EPSG:32642`) due to legacy provisional buffer grid vs tight AOI grid; (2) `139d` (Piplantri) and `154d` (Bhadla) seasonal DOY offset. | Grid misalignment + seasonal mismatch |
| **Atirajpur (ID 30)** | `CONDITIONALLY_READY` with `alignment_verified = True` (`2024-03-31` vs `2026-11-11`) | Grids align (`EPSG:32644`), `955` days apart, but `Zaid / Pre-Monsoon` vs `Rabi / Post-Monsoon` yields a **141-day seasonal DOY difference**. | Seasonal mismatch only |
| **Baidpura (ID 31) & Ujhiyani (ID 35)** | 2 completed S2 scene rows in DB | Both records (`S2C_44RLQ_20261126_0_L2A` and `S2C_44RKQ_20261126_0_L2A`) are from the **same date (`2026-11-26`)** across adjacent MGRS tiles (`44RLQ` + `44RKQ`). They form **1 temporal epoch**, not 2 epochs. | Same-date MGRS mosaic (1 epoch) |
| **Sentinel-1 DB vs Disk (All 20, incl. Bhatkaon ID 27)** | DB shows `19/20` villages with 1 S1 `SatelliteScene`, `Bhatkaon = 0` | **20/20** villages have valid SAR GeoTIFFs on disk. **Bhatkaon (ID 27)** has 4 valid GeoTIFFs under `satellite/sar/village_27/S1D_IW_GRDH_1SDV_20261121T002740_..._rtc/` (`COLLECTION: sentinel-1-rtc`, `RELATIVE_ORBIT: 92`, `ORBIT_STATE: descending`, `ACQUISITION_DATES: 2026-11-21`, `ACTUAL_COVERAGE_PCT: 100.00%`) written during Remediation 2.3 without a `SatelliteScene` DB row. | Missing DB metadata row on Bhatkaon |

---

## 4. Corrected Village-by-Village Acquisition Plan (`Oct–Nov 2024`)

All Sentinel-2 candidates below achieve **100.0% geometric AOI intersection** (`EPSG:6933`) and **`< 0.02%` tile cloud cover** (`eo:cloud_cover`). *(Note: AOI-level SCL valid-pixel % will be verified upon download in Phase 4.1.)*

| ID | Village | State | S2 Oct–Nov 2024 Candidate Scene(s) | S2 Date | Cloud % | MGRS Mosaic | S1 Oct–Nov 2024 Candidate Scene | S1 Date (Orbit) | Priority | S2 / S1 Status |
|---:|---|---|---|---|---:|:---:|---|---|---|---:|
| 1 | Piplantri | RJ | `S2B_43RCH_20241028_0_L2A` | `2024-10-28` | 0.00002 | No | `S1A_IW_GRDH_1SDV_20241129T131053_..._06F7D9` | `2024-11-29` (`173 ASC`) | `P1_HIGH` | `READY` / `READY` |
| 2 | Kothariya | RJ | `S2B_43RCH_20241028_0_L2A` | `2024-10-28` | 0.00002 | No | `S1A_IW_GRDH_1SDV_20241129T131053_..._06F7D9` | `2024-11-29` (`173 ASC`) | `P1_HIGH` | `READY` / `READY` |
| 3 | Mandawa | RJ | `S2B_43REM_20241028_0_L2A` | `2024-10-28` | 0.00002 | No | `S1A_IW_GRDH_1SDV_20241127T005256_..._06F668` | `2024-11-27` (`136 DESC`) | `P1_HIGH` | `READY` / `READY` |
| 4 | Bhadla | RJ | `S2A_42RYR_20241026_0_L2A` | `2024-10-26` | 0.00002 | No | `S1A_IW_GRDH_1SDV_20241129T131147_..._06F7D9` | `2024-11-29` (`173 ASC`) | `P1_HIGH` | `READY` / `READY` |
| 5 | Kuldhara | RJ | `S2B_42RXQ_20241011_0_L2A` | `2024-10-11` | 0.00010 | No | `S1A_IW_GRDH_1SDV_20241118T011735_..._06F130` | `2024-11-18` (`5 DESC`) | `P1_HIGH` | `READY` / `READY` |
| 22 | Gahmar | UP | `S2A_44RQP_20241031_0_L2A` | `2024-10-31` | 0.01219 | No | `S1A_IW_GRDH_1SDV_20241128T122952_..._06F744` | `2024-11-28` (`158 ASC`) | `P1_HIGH` | `READY` / `READY` |
| 23 | Saifai | UP | `S2B_44RKQ_20241101_0_L2A` | `2024-11-01` | 0.00059 | No | `S1A_IW_GRDH_1SDV_20241126T124644_..._06F628` | `2024-11-26` (`129 ASC`) | `P1_HIGH` | `READY` / `READY` |
| 24 | Juggaur | UP | `S2A_44RMQ_20241123_0_L2A; S2A_44RNQ_20241123_0_L2A` | `2024-11-23` | 0.00537 | Yes | `S1A_IW_GRDH_1SDV_20241129T003643_..._06F792` | `2024-11-29` (`165 DESC`) | `P1_HIGH_MOSAIC` | `READY` / `READY` |
| 25 | Itaunja | UP | `S2B_44RMR_20241128_0_L2A; S2B_44RMQ_20241128_0_L2A` | `2024-11-28` | 0.00231 | Yes | `S1A_IW_GRDH_1SDV_20241129T003618_..._06F792` | `2024-11-29` (`165 DESC`) | `P1_HIGH_MOSAIC` | `READY` / `READY` |
| 26 | Dumri Khas | UP | `S2A_44RQQ_20241130_0_L2A` | `2024-11-30` | 0.00917 | No | `S1A_IW_GRDH_1SDV_20241128T123017_..._06F744` | `2024-11-28` (`158 ASC`) | `P1_HIGH` | `READY` / `READY` |
| 27 | Bhatkaon | UP | `S2A_44RQQ_20241130_0_L2A` | `2024-11-30` | 0.00917 | No | `S1A_IW_GRDH_1SDV_20241031T002838_..._06E6AD` | `2024-10-31` (`92 DESC`) | `P1_HIGH` / `P2_INV` | `READY` / `NEEDS_INV` |
| 28 | Chainpur | UP | `S2A_44RQQ_20241130_0_L2A` | `2024-11-30` | 0.00917 | No | `S1A_IW_GRDH_1SDV_20241128T123017_..._06F744` | `2024-11-28` (`158 ASC`) | `P1_HIGH` | `READY` / `READY` |
| 29 | Sonbarsa | UP | `S2A_44RQQ_20241130_0_L2A` | `2024-11-30` | 0.00917 | No | `S1A_IW_GRDH_1SDV_20241128T123017_..._06F744` | `2024-11-28` (`158 ASC`) | `P1_HIGH` | `READY` / `READY` |
| 30 | Atirajpur | UP | `S2B_44RKQ_20241101_0_L2A` | `2024-11-01` | 0.00059 | No | `S1A_IW_GRDH_1SDV_20241126T124644_..._06F628` | `2024-11-26` (`129 ASC`) | `P1_HIGH` | `READY` / `READY` |
| 31 | Baidpura | UP | `S2B_44RKQ_20241022_0_L2A; S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 0.00140 | Yes | `S1A_IW_GRDH_1SDV_20241129T003643_..._06F792` | `2024-11-29` (`165 DESC`) | `P1_HIGH_MOSAIC` | `READY` / `READY` |
| 32 | Parasana | UP | `S2B_44RKQ_20241022_0_L2A; S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 0.00140 | Yes | `S1A_IW_GRDH_1SDV_20241129T003643_..._06F792` | `2024-11-29` (`165 DESC`) | `P1_HIGH_MOSAIC` | `READY` / `READY` |
| 33 | Phoolpur | UP | `S2B_44RKQ_20241022_0_L2A; S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 0.00140 | Yes | `S1A_IW_GRDH_1SDV_20241129T003643_..._06F792` | `2024-11-29` (`165 DESC`) | `P1_HIGH_MOSAIC` | `READY` / `READY` |
| 34 | Tulsipur | UP | `S2B_44RKQ_20241022_0_L2A; S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 0.00140 | Yes | `S1A_IW_GRDH_1SDV_20241129T003643_..._06F792` | `2024-11-29` (`165 DESC`) | `P1_HIGH_MOSAIC` | `READY` / `READY` |
| 35 | Ujhiyani | UP | `S2B_44RKQ_20241022_0_L2A; S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 0.00140 | Yes | `S1A_IW_GRDH_1SDV_20241129T003643_..._06F792` | `2024-11-29` (`165 DESC`) | `P1_HIGH_MOSAIC` | `READY` / `READY` |
| 36 | Haswapara | UP | `S2B_44RMR_20241128_0_L2A; S2B_44RNR_20241128_0_L2A` | `2024-11-28` | 0.00335 | Yes | `S1A_IW_GRDH_1SDV_20241129T003618_..._06F792` | `2024-11-29` (`165 DESC`) | `P1_HIGH_MOSAIC` | `READY` / `READY` |

---

## 5. Final Recommendation — Execution Order for Phase 4.1

1. **Wave 1 (Acquire First — 12 Single-Granule `P1_HIGH` Villages):**
   - `Piplantri, Kothariya, Mandawa, Bhadla, Kuldhara, Gahmar, Saifai, Dumri Khas, Bhatkaon, Chainpur, Sonbarsa, Atirajpur`.
   - **Why:** Each requires only **one** single-granule Sentinel-2 L2A scene (`100%` AOI coverage, `< 0.013%` tile cloud), immediately unlocking `Oct–Nov 2024` vs `Oct–Nov 2026` comparability across all 5 Rajasthan villages and 7 UP villages. Note that `Bhatkaon` S1 metadata (`S1D` RTC disk mosaic on orbit `92` descending) should be reconciled with DB before/alongside its `2024-10-31` S1 acquisition.
2. **Wave 2 (Acquire Second — 8 Multi-Granule MGRS Mosaic `P1_HIGH_MOSAIC` Villages):**
   - `Juggaur, Itaunja, Baidpura, Parasana, Phoolpur, Tulsipur, Ujhiyani, Haswapara`.
   - **Why:** Require same-date 2-granule MGRS mosaicking (`44RMQ+44RNQ`, `44RMR+44RMQ`, `44RKQ+44RLQ`, `44RMR+44RNR`) to achieve `100%` AOI coverage, sharing only 3 unique granule pairs across all 8 villages.
3. **Wave 3 (Optional Intra-Annual Agricultural Contrast):**
   - `Mar–Apr 2026` Sentinel-2 L2A scenes (candidates verified for 20/20 villages) to pair with `Mar 2024` / `Mar–Apr 2024` for `Zaid` vs `Rabi` crop-cycle monitoring.
