# Phase 4.2 — Stage 1: Sentinel-1 October–November 2024 Historical Acquisition Preflight

**Audit Timestamp (UTC):** `2026-12-13T23:23:24.281855+00:00`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Scope:** Strictly **READ-ONLY** archive and comparability preflight (`459` STAC candidates evaluated; `0` downloads, `0` DB writes).

---

## 1. Executive Summary & Critical Baseline Findings

1. **All 20/20 Villages Use `sentinel-1-rtc` in Their 2026 Baseline:**
   - Independent STAC verification of every 2026 `scene_id` (`*_rtc`) and embedded GeoTIFF tags confirms that **20/20** villages' Nov 2026 SAR baselines originate from **`sentinel-1-rtc`** on Microsoft Planetary Computer (`19` were labelled `'sentinel-1-grd'` in the DB `collection` column, and **Bhatkaon ID 27** is labelled `'sentinel-1-rtc'`).
   - To preserve processing consistency (RTC radiometric terrain correction), all `Oct–Nov 2024` candidates are matched strictly against **`sentinel-1-rtc`**.
2. **20-Village Feasibility Summary (`Oct–Nov 2024`):**
   - **`READY_TO_ACQUIRE`: 19 / 20** villages — exact match on `collection='sentinel-1-rtc'`, `relative_orbit`, `orbit_state` (`ascending`/`descending`), `IW` mode, `VV+VH` polarization, and **`100.0%` AOI boundary coverage** (`EPSG:6933`).
   - **`NEEDS_INVESTIGATION`: 1 / 20** (**Mandawa, ID 3**) — `5` matching `orbit 136 descending` dates exist in `sentinel-1-rtc`, with maximum single-scene AOI footprint coverage of **`98.73%`** (`2024-10-10`) / **`98.03%`** (`2024-11-27`), just below the `99.0%` full-AOI gate (`1.27%` edge gap in the RTC swath footprint).
   - **`INCOMPATIBLE_ORBIT`: 0** | **`ARCHIVE_UNAVAILABLE`: 0**.
3. **Bhatkaon (ID 27) Verified:**
   - Existing 2026 baseline (`S1D_IW_GRDH_1SDV_20261121T002740_20261121T002805_005558_00AA46_rtc`, `sentinel-1-rtc`, `2026-11-21`, `orbit 92 descending`, `IW VV+VH`) was preserved untouched.
   - Matching 2024 candidate verified: `S1A_IW_GRDH_1SDV_20241031T002838_20241031T002903_056339_06E6AD_rtc` (`2024-10-31`, `orbit 92 descending`, `IW VV+VH`, `100.0%` AOI coverage) — **`READY_TO_ACQUIRE`**.
4. **Incidence-Angle Metadata Limitation:**
   - Planetary Computer's `sentinel-1-rtc` STAC items do not populate `view:incidence_angle` / `sar:incidence_angle` in top-level STAC properties (empty string in manifest). Incidence-angle compatibility is constrained via identical `relative_orbit` + `orbit_state` (`IW` swath) and will be verified against actual raster/metadata upon approved download.

---

## 2. Deliverables

- Per-Village Acquisition Manifest (`20` rows): [sentinel1_historical_manifest_4_2.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel1_historical_manifest_4_2.csv)
- Full Archive Candidate Inventory (`459` rows): [sentinel1_archive_inventory_4_2.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel1_archive_inventory_4_2.csv)
- Complete Preflight JSON: [sentinel1_historical_preflight_4_2.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel1_historical_preflight_4_2.json)

---

## 3. 20-Village Sentinel-1 Comparability & Acquisition Manifest

| ID | Village | State | 2026 Baseline Orbit / Pass | 2026 Date | 2024 `sentinel-1-rtc` Candidate Scene ID | 2024 Date | AOI Cov % | Matching Dates | Status |
|---:|---|---|---|---|---|---|---:|---:|---|
| 1 | Piplantri | RJ | `34` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241108T010149_20241108T010214_056456_06EB55_rtc` | `2024-11-08` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 2 | Kothariya | RJ | `34` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241108T010149_20241108T010214_056456_06EB55_rtc` | `2024-11-08` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 3 | Mandawa | RJ | `136` / `descending` | `2026-11-24` | *(best: `2024-10-10` at 98.73% / `2024-11-27` at 98.03%)* | — | < 99.0% | 5 | **NEEDS_INVESTIGATION** |
| 4 | Bhadla | RJ | `107` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241113T010908_20241113T010933_056529_06EE44_rtc` | `2024-11-13` | 100.0% | 3 | **READY_TO_ACQUIRE** |
| 5 | Kuldhara | RJ | `5` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241118T011735_20241118T011800_056602_06F130_rtc` | `2024-11-18` | 100.0% | 5 | **READY_TO_ACQUIRE** |
| 22 | Gahmar | UP | `19` / `descending` | `2026-11-23` | `S1A_IW_GRDH_1SDV_20241107T002032_20241107T002057_056441_06EABB_rtc` | `2024-11-07` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 23 | Saifai | UP | `63` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241122T004451_20241122T004516_056660_06F382_rtc` | `2024-11-22` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 24 | Juggaur | UP | `92` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241124T002812_20241124T002837_056689_06F4A4_rtc` | `2024-11-24` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 25 | Itaunja | UP | `56` / `ascending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241121T123840_20241121T123905_056653_06F339_rtc` | `2024-11-21` | 100.0% | 5 | **READY_TO_ACQUIRE** |
| 26 | Dumri Khas | UP | `92` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241124T002812_20241124T002837_056689_06F4A4_rtc` | `2024-11-24` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 27 | Bhatkaon | UP | `92` / `descending` | `2026-11-21` | `S1A_IW_GRDH_1SDV_20241031T002838_20241031T002903_056339_06E6AD_rtc` | `2024-10-31` | 100.0% | 3 | **READY_TO_ACQUIRE** |
| 28 | Chainpur | UP | `19` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241119T002006_20241119T002031_056616_06F1BC_rtc` | `2024-11-19` | 100.0% | 5 | **READY_TO_ACQUIRE** |
| 29 | Sonbarsa | UP | `19` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241119T002006_20241119T002031_056616_06F1BC_rtc` | `2024-11-19` | 100.0% | 5 | **READY_TO_ACQUIRE** |
| 30 | Atirajpur | UP | `63` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241122T004451_20241122T004516_056660_06F382_rtc` | `2024-11-22` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 31 | Baidpura | UP | `63` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241122T004451_20241122T004516_056660_06F382_rtc` | `2024-11-22` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 32 | Parasana | UP | `63` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241122T004451_20241122T004516_056660_06F382_rtc` | `2024-11-22` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 33 | Phoolpur | UP | `63` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241122T004451_20241122T004516_056660_06F382_rtc` | `2024-11-22` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 34 | Tulsipur | UP | `63` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241122T004451_20241122T004516_056660_06F382_rtc` | `2024-11-22` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 35 | Ujhiyani | UP | `63` / `descending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241122T004451_20241122T004516_056660_06F382_rtc` | `2024-11-22` | 100.0% | 4 | **READY_TO_ACQUIRE** |
| 36 | Haswapara | UP | `56` / `ascending` | `2026-11-24` | `S1A_IW_GRDH_1SDV_20241121T123840_20241121T123905_056653_06F339_rtc` | `2024-11-21` | 100.0% | 5 | **READY_TO_ACQUIRE** |

---

## 4. Stop Condition & Review Question

Per Phase 4.2 Stage 2 stop conditions, **no Sentinel-1 imagery has been downloaded** and no database records have been altered.
- **19 / 20** villages are `READY_TO_ACQUIRE` (`100.0%` AOI coverage, exact `sentinel-1-rtc` orbit/pass/mode/polarization match).
- **Mandawa (ID 3)** requires human review: either approve acquiring `S1A_IW_GRDH_1SDV_20241010T005258_20241010T005323_056033_06DA90_rtc` (`orbit 136 descending`, `98.73%` AOI coverage) with explicit partial-coverage documentation, or hold Mandawa out of the initial S1 download batch.
