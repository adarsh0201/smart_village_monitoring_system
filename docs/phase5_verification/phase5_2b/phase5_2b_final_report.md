# Phase 5.2B — Data Preprocessing, Feature Engineering & Dataset Optimization Report

## 1. Scope & Isolation
- **Code:** `backend/ml/experiments/phase5/spatial_features.py`, `run_phase5_2b.py`, `test_phase5_2b.py`
- **Artifacts:** `docs/phase5_verification/phase5_2b/`
- **Production Impact:** None. `hist_gb_9feat_v2`, Phase 4 rasters, Phase 5.2A results, database, and frontend remain untouched.

## 2. Feature Engineering & Normalization
- Added NoData-aware `float32` `3×3` (10 features) and `5×5` (10 features) neighbourhood mean and std for `NDVI`, `NDWI`, `VV_db`, `VH_db`, `Slope` (`spatial_features.py`), requiring at least 50% valid neighbours inside each window and masking optical neighbours where `OpticalValid == 0`.
- Implemented `TrainingOnlyNormalizer` (fitted on training folds only, preserving binary `OpticalValid` unscaled) and training-only median imputation.

## 3. Controlled Feature Ablation (4-Fold GroupKFold CV on 16 Dev Villages)
| Experiment | Features | XGBoost CV Acc | XGBoost CV Macro F1 | RF CV Acc | RF CV Macro F1 |
|---|---:|---:|---:|---:|---:|
| `Exp_A_Baseline_9f` | 9 | 0.4168 | 0.2461 | 0.4236 | 0.2426 |
| `Exp_B_Preprocessed_9f` | 9 | 0.4175 | 0.2451 | 0.4239 | 0.2427 |
| `Exp_C_Spatial_3x3_19f` | 19 | 0.4696 | 0.2782 | 0.4778 | 0.2707 |
| `Exp_D_Spatial_3x3_5x5_29f` | 29 | **0.4879** | **0.2876** | **0.5038** | **0.2825** |

Selected `Exp_D_Spatial_3x3_5x5_29f` (29 features) from CV.

## 4. Class-Imbalance Strategy Comparison (29 Features, XGBoost CV)
| Strategy | CV Accuracy | CV Macro F1 |
|---|---:|---:|
| `balanced` | 0.4879 | 0.2876 |
| `moderated_inv_sqrt` (`1/sqrt(freq)`) | **0.5648** | **0.2958** |
| `class_aware_sampling` | 0.5073 | 0.2855 |

Selected `moderated_inv_sqrt` from CV.

## 5. Final 4-Model Evaluation (29 Features + `moderated_inv_sqrt`)
| Model | CV Acc | Holdout Acc (5.2B) | Holdout Acc (5.2A) | Holdout Macro F1 (5.2B) |
|---|---:|---:|---:|---:|
| Random Forest | 0.6002 | **0.6118** | 0.5823 | 0.4227 |
| HistGradientBoosting | 0.5561 | **0.6130** | 0.5749 | 0.4251 |
| XGBoost | 0.5648 | **0.6187** | 0.5776 | **0.4373** |
| LightGBM | 0.5632 | **0.6173** | 0.5764 | **0.4373** |

All four models improved by **+2.95 to +4.11 percentage points** on the 4 historical holdout villages compared to Phase 5.2A.

## 6. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase5.test_phase5_2b -v 2`: **5/5 passed**, `System check identified no issues (0 silenced)`.
- Full 20-village pipeline (`run_phase5_2b.py`) exited with code 0.
