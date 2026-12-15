# Phase 4.3 — Independent Temporal Comparability and Change-Detection Validation Audit

**Audit Timestamp (UTC):** `2026-12-13T23:36:34.735885+00:00`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Scope:** Strictly **READ-ONLY** audit across all `20` pilot villages (`Oct–Nov 2024` vs `Oct–Nov 2026`; `0` DB writes, `0` raster edits, `0` change-detection runs).

---

## 1. Executive Summary & Readiness Counts

| Domain (`Oct–Nov 2024` vs `Oct–Nov 2026`) | `READY_FOR_CHANGE_DETECTION` | `CONDITIONALLY_READY` | `NOT_READY` | `EXCLUDED_WITH_REASON` |
|---|---:|---:|---:|---:|
| **Sentinel-2 (NDVI / NDWI)** | **20** | 0 | 0 | 0 |
| **Sentinel-1 (RTC SAR VV/VH)** | **19** | 0 | 0 | **1** (`Mandawa ID 3`) |
| **LULC Transition (9-Feat ML)** | **0** | 0 | **20** | 0 |

### Scientific Acceptance Thresholds Applied
- **Sentinel-2:** Same seasonal window (`Rabi / Post-Monsoon`), `DOY diff <= 45d`, `days_between >= 365`, exact canonical 10 m UTM grid alignment (`CRS`, `shape`, `transform` matching `dem/village_<id>/elevation_aligned.tif`), equivalent `SCL [0,1,3,7,8,9,10]` masking, and valid-pixel AOI overlap `>= 90.0%`.
- **Sentinel-1:** Exact `relative_orbit` + `orbit_state` (`ascending`/`descending`), `IW` mode, `VV+VH` polarization, verified `sentinel-1-rtc` processing consistency on both epochs, canonical 10 m UTM grid alignment, and valid-pixel AOI overlap `>= 99.0%`.
- **LULC Transition:** Requires two independently predicted project LULC rasters (`2024` and `2026`) using identical feature schema and model version. **WorldCover 2021 is never treated as a temporal ground-truth Period A.**

---

## 2. Deliverables Generated

- Combined Readiness Matrix (`20` villages): [temporal_comparability_matrix_4_3.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/temporal_comparability_matrix_4_3.csv)
- Sentinel-2 Pairwise Validation (`20` villages): [sentinel2_temporal_validation_4_3.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel2_temporal_validation_4_3.csv)
- Sentinel-1 Pairwise Validation (`20` villages): [sentinel1_temporal_validation_4_3.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel1_temporal_validation_4_3.csv)
- Per-Village Change-Detection Readiness: [change_detection_readiness_4_3.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/change_detection_readiness_4_3.csv)
- Full Audit JSON: [temporal_comparability_results_4_3.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/temporal_comparability_results_4_3.json)

---

## 3. Stage 2 — Sentinel-2 Temporal Comparability (`20/20 READY`)

- **Temporal Separation & Season:** All `20/20` villages pair `Oct–Nov 2024` against `Oct–Nov 2026` (`695` – `765` days apart; circular `DOY diff = 1 – 36 days`; all `Rabi / Post-Monsoon`).
- **Grid Alignment & Valid Overlap:** All `20/20` pairs align exactly to each village's canonical `10.0 m × 10.0 m` UTM grid (`elevation_aligned.tif`) with `92.53%` (`Sonbarsa`) to `100.00%` (`Mandawa, Bhadla, Itaunja, Haswapara`) valid-pixel AOI overlap.
- **Important Engineering Caveat for Change-Detection Execution:** `3` villages (`Kothariya, Mandawa, Itaunja`) align via their per-scene `2026` `ndvi.tif`, whereas **`17` villages** align via their canonical `optical/village_<id>/NDVI.tif` (`optical_composite_2026`) because their older per-scene `2026` `ndvi.tif` files were clipped to legacy bounding boxes. Before running automated change detection in Phase 4.4, `change_detection/views.py` must read the canonical `optical/village_<id>/NDVI.tif` (or canonicalized 2026 raster) rather than un-reprojected per-scene `2026` `ndvi.tif`.

---

## 4. Stage 3 & Stage 6 — Sentinel-1 Temporal Comparability (`19/20 READY`, `1/20 EXCLUDED`)

- **19 `READY_FOR_CHANGE_DETECTION` Villages:** All `19` pairs (`Piplantri, Kothariya, Bhadla, Kuldhara, Gahmar, Saifai, Juggaur, Itaunja, Dumri Khas, Bhatkaon, Chainpur, Sonbarsa, Atirajpur, Baidpura, Parasana, Phoolpur, Tulsipur, Ujhiyani, Haswapara`) share:
  - Identical `sentinel-1-rtc` radiometric terrain-corrected processing (`*_rtc` STAC items on both epochs), `IW` mode, `VV+VH` polarization, `float32`, `nodata=-9999.0`.
  - Identical `relative_orbit` and `orbit_state` (`ascending`/`descending`).
  - Exact canonical 10 m UTM grid alignment and **`100.00%` valid-pixel AOI overlap**.
- **Metadata Caveats Documented:**
  1. `19` 2026 S1 DB rows carry `collection='sentinel-1-grd'` despite referencing `*_rtc` STAC items (verified `sentinel-1-rtc` in Phase 4.2), and `18` lack `RELATIVE_ORBIT` GeoTIFF tags on disk.
  2. Planetary Computer `sentinel-1-rtc` STAC items do not populate `view:incidence_angle`, so incidence-angle compatibility is constrained via identical `relative_orbit` + `orbit_state` (`IW` swath).
- **Stage 6 — Mandawa (`ID 3`) Exclusion:** **Mandawa remains `EXCLUDED_WITH_REASON`** from SAR change analysis (`1.27%` / `24.07 ha` uncovered inside its `1,889.42 ha` PostGIS boundary on `orbit 136 descending`; `orbit 34/100` scenes are not substituted without scientific justification and a matching 2026 baseline).

---

## 5. Stage 5 — LULC Model & Uncertainty Audit (`0/20 READY`)

- **Single Prediction Epoch Only:** `20/20` villages have `2026` `rf_predicted_lulc.tif` (`hist_gb_9feat_v2`, 9-feature schema), while **`0/20` have a `2024` LULC prediction**.
- **Model Uncertainty:** `hist_gb_9feat_v2` has a 4-village geographic holdout Macro F1 of **`0.3636`**. Even if a `2024` 9-feature inference run is generated in a future phase, `LULC` transitions will remain exploratory model-derived comparisons subject to per-pixel uncertainty (`rf_max_probability.tif`, `rf_review_mask.tif`) and cannot be claimed as ground-truth transitions without independent reference evidence. **WorldCover 2021** remains strictly a static 2021 reference layer (`reference_classification_disagreement`).

---

## 6. Stop Condition

Per Phase 4.3 safeguards, execution is **paused here** for human review before any change-detection execution or code updates.
