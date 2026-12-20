# Phase 7.3B-R2 — U-Net Normalization and Sliding-Window Inference Remediation Report

## 1. Normalization Recovery Evidence (Stage 1)
- **Recovered Artifact:** [unet_dice_86_norm_v1.json](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/media/experimental_phase6_unet/frozen_candidates/unet_dice_86_norm_v1.json)
- **Recovery Report:** [normalization_recovery_report.json](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/normalization_recovery_report.json)
- **Checkpoint Preserved:** `unet_dice_86.pt` SHA-256 verified unchanged across recovery, inference, and Stage 8 tests.
- **Methodology:** Reproduced `fit_frozen_unet` in `run_phase6_4.py` across all **86 development sites** (excluding holdout and independent evaluation sites) using `float64` sum/squared accumulators, `np.isfinite` masking, `float32` cast, and `1e-6` variance floor.
- **Sentinel NoData Investigation:** 16 of the 86 development sites contained finite `-9999.0` sentinel pixels in `VV_db`, `VH_db`, `rel_elev`, or `slope` during `fit_frozen_unet`, explaining the large negative means (`-578.47`, `-584.54`, `-1542.92`, `-1937.90`). These parameters were preserved identically to match the frozen `unet_dice_86.pt` weights without retraining.

## 2. Inference Pipeline & Sliding-Window Implementation (Stages 2–3)
- Updated [unet_inference_service.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/ml/experiments/phase6/unet_inference_service.py):
  - Added `load_and_validate_normalization` (validates `preprocessing_version`, 41-channel count & ordering, `checkpoint_sha256`, finite `mean` & positive `std`, failing explicitly without silent fallback).
  - Added `build_gaussian_window_2d` (strictly positive 2D Gaussian spatial weighting window) and sliding-window probability aggregation before `argmax`, with reflection padding for rasters smaller than `64 × 64` and exact edge coverage.

## 3. Controlled A/B/C/D Diagnostic Comparison & Stride Selection (Stages 4–6)
- Full comparison table: [inference_configuration_comparison.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/inference_configuration_comparison.csv)
- Gahmar before-and-after maps: [gahmar_spatial_diagnostics/](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/gahmar_spatial_diagnostics/)

| Village | Config | Stride | Runtime (s) | Grid-64 Seam Ratio | Exploratory WC2021 Agree % |
|---|---|---:|---:|---:|---:|
| Gahmar (22) | A: Existing identity, s64 | 64 | — | **12.37×** | 39.64% |
| Gahmar (22) | B: Recovered norm, s64 | 64 | 0.94 | **3.51×** | 86.54% |
| Gahmar (22) | **C: Recovered norm, s32 + Gaussian** | **32** | **2.84** | **1.41×** | **86.77%** |
| Gahmar (22) | D: Recovered norm, s16 + Gaussian | 16 | 9.06 | 1.34× | 86.76% |

- **Selected Configuration:** **`stride = 32` with 2D Gaussian probability blending** (`C_norm_s32_gaussian`). It eliminates tile-boundary seams (`12.37× -> 1.41×` in Gahmar; `0.73×–1.73×` across all 20 villages) and restores Gahmar's northern Ganga river channel and central settlement, while running ~3.2× faster than `stride = 16`.

## 4. Isolated 20-Village Corrected Regeneration (Stage 7)
- **Output Directory:** `backend/media/experimental_phase6_unet/corrected_shadow_predictions/` (existing `shadow_predictions/` and production `rf_predicted_lulc.tif` untouched; `model_registry.py` **not** activated).
- **Summary & Provenance:** [all_village_corrected_prediction_summary.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/all_village_corrected_prediction_summary.csv) and `corrected_prediction_provenance.json`.
- **Verification:** All 20 villages passed dimension/CRS/transform checks, valid class codes (`{0, 10..90}`), probability bounds `[0, 1]`, `100%` valid-pixel coverage, seam-ratio reduction (`2.41×–17.13×` -> `0.73×–1.73×`), and `EPSG:6933` area reconciliation (`<= 0.01 ha`) in `37.7s` total.

## 5. Automated Tests (Stage 8)
- `manage.py check`: `System check identified no issues (0 silenced).`
- `manage.py test villages.test_phase7_3b_r2_inference villages.test_phase7_3a_r_model_api villages.tests`: **21/21 passed (`OK` in `1.459s`)**.

## 6. Candidate Activation & Rollback Plan (Awaiting Approval)
- **Activation (when approved):** Update `get_unet_shadow_dir(village_id)` in [model_registry.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/ml/model_registry.py) from `shadow_predictions` to `corrected_shadow_predictions`, then clear `_RENDER_CACHE` (or restart the backend server).
- **Instant Rollback:** Revert `get_unet_shadow_dir(village_id)` back to `shadow_predictions` (which remains completely intact on disk).

## 7. Remaining Scientific Limitations
- `unet_dice_v1` remains `CONDITIONAL`: corrected full-raster predictions are exploratory shadow outputs evaluated visually/diagnostically on pilot villages, not independently verified human ground truth, and the frozen `75.96%` Phase 6.4 patch-eval metric does not automatically transfer to full-raster inference.
