# Phase 7.9A — Scientific Consistency Verification Report

**Timestamp:** 2026-12-20 12:22 IST
**Verification Script:** [verify_phase7_9a_scientific.py](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_9/verify_phase7_9a_scientific.py)
**Status:** PASS

## A1. Temporal Provenance
- Verified all `82` newly registered villages in `expanded_temporal_acquisition_manifest.json`:
  - **`0` bad dates:** Every `s2_2024_dates` and `s1_2024_date` falls strictly within `2024-10-01..2024-11-30`; every `s2_2026_dates` and `s1_2026_date` falls strictly within `2026-10-01..2026-11-30`.
  - **Difference Direction (`2026 minus 2024`):** Pixel-level arithmetic check on representative villages (`42` Neemra, `52` Sardarpur, `71` Sawargaon Jahagir, `121` Birsing Halanga Char Pt I) confirmed `max_abs_error = 0.0`, `dtype = float32`, `nodata = -9999.0`, and matching native UTM CRS (`EPSG:32643` / `EPSG:32646`).

## A2. Scientific Assessment Consistency
- **82-Village Expanded Cohort:** `CREDIBLE_PATTERN = 43`, `CONDITIONAL_PATTERN = 39`, `INSUFFICIENT_EVIDENCE = 0`.
- **Criteria Enforced:** `CREDIBLE_PATTERN` requires both S2 (`>= 90%`) and S1 (`>= 99%`) valid overlap, same Sentinel-1 relative orbit (`s1_orbit_match == True`), `s2_seasonal_offset_days <= 21`, and `spatial_coherence >= 0.45`.
- **Human Review Separation:** All **`82 / 82`** newly registered villages remain **`UNREVIEWED`** (no fabricated reviews).

## A3. Model & Area Consistency
- **Monitoring Locations:** `102` total (`100` administrative villages + `2` special monitoring areas: Bhadla ID 4, Kuldhara ID 5).
- **Model Prediction Availability:** `100 / 100` `hist_gb_9feat_v2` and `100 / 100` `unet_dice_v1` predictions resolved via `model_registry.py` (`resolve_village_model_raster`), with Bhadla (ID 4) and Kuldhara (ID 5) excluded from LULC inference.
- **Caveats Preserved:** Prediction availability is distinguished from measured accuracy; frozen model checkpoints and `unet_dice_86_norm_v1.json` normalization are preserved unmodified.

## A4. Regional Aggregate Consistency
- **Original 20 Pilot Cohort:** Optical `20/20`, Radar `19/20` (Mandawa ID 3 excluded), Both `19/20`.
- **Expanded 82 Administrative Cohort:** Optical `81/82` (Sipur ID 87 excluded), Radar `81/82` (Sodvadar ID 84 excluded), Both `80/82`.
- **Combined 102 Locations:** Optical **`101/102`**, Radar **`100/102`**, Both **`99/102`**.
- **Cohort & Estimand Separation:** `original_pilot_20` and `expanded_monitoring_100` are stored and served separately (`regions` vs `expanded_regions`), and equal-village averages exclude unavailable villages rather than treating missing data as zero.
