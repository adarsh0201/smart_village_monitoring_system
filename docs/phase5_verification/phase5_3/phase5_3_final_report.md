# Phase 5.3 — Sentinel-2 Multispectral Data Acquisition & Preprocessing Final Report

## 1. Acquisition & Preprocessing Summary
- **Scope:** 20/20 pilot villages acquired (`[OK]`, 0 failures, 0 missing bands) from Earth Search STAC (`sentinel-2-l2a`) using the exact `SatelliteScene` IDs in the database.
- **Valid SCL Coverage:** `98.88%` to `100.0%` across all 20 villages.
- **Storage:** Git-ignored under `backend/media/experimental_phase5_spectral/village_<id>/`. Production rasters, models, and database records were not modified.
- **Resampling Disclosure:** 20 m bands (`B05`, `B06`, `B07`, `B8A`, `B11`, `B12`) were bilinearly resampled to the canonical 10 m grid; this does not create genuine 10 m spatial detail.

## 2. Spectral Indices & Enriched Feature Dataset
- Generated 9 `float32` indices (`NDVI`, `NDWI`, `EVI`, `SAVI`, `NDBI`, `MNDWI`, `BSI`, `NDRE`, `NDMI`) with zero-denominator (`|den| <= 1e-6`), invalid-reflectance, and `SCL` cloud/shadow masking (`NaN` propagation).
- Prepared `enriched_feature_manifest.json` with **46 candidate feature channels** (9 base + 20 spatial + 10 S2 bands + 7 additional indices).

## 3. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase5.test_phase5_3 -v 2`: **4/4 passed**, `System check identified no issues (0 silenced)`.

## 4. Phase 5.2B Metrics Confirmation
- From `docs/phase5_verification/phase5_2b/phase5_2b_final_report.md` and `benchmark_classical.py`:
  - **Strongest Phase 5.2B configuration:** XGBoost with 29 features and `moderated_inv_sqrt` (`1/sqrt(freq)`) weighting (`56.48%` CV accuracy, `61.87%` historical holdout accuracy, `0.4373` supported Macro F1).
  - **Macro F1 definition:** `macro_f1_supported` averages per-class F1 over classes with `support > 0` in `y_true` (excluding absent classes such as Wetland `90` when `support == 0`), whereas `macro_f1_fixed` averages over all 8 WorldCover classes (assigning `0.0` to absent classes).

## 5. Recommended Phase 5.4 Next Step
- Run a controlled spectral feature ablation & redundancy-pruning benchmark (e.g., 29f vs. 29f + 7 indices vs. 46f) on the 4-fold `GroupKFold` development split before U-Net training.
