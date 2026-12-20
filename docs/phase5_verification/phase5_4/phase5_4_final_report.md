# Phase 5.4 — Spectral Feature Benchmark & Dataset Optimization Final Report

## 1. Spectral Preprocessing Verification
- Verified Phase 5.3 `NDVI.tif` against existing canonical `NDVI.tif` on Piplantri (ID 1): **Pearson r = 1.0000, MAE = 0.0000** across 42,520 matched pixels.
- No material preprocessing defects found.

## 2. Controlled Spectral Feature Ablation (4-Fold GroupKFold CV, `moderated_inv_sqrt`)
| Experiment | Features | XGBoost CV Acc | XGBoost CV Macro F1 | LightGBM CV Acc | LightGBM CV Macro F1 |
|---|---:|---:|---:|---:|---:|
| `Exp_A_9f` | 9 | 0.5360 | 0.2585 | 0.5301 | 0.2544 |
| `Exp_B_29f` | 29 | 0.5648 | 0.2958 | 0.5632 | 0.2941 |
| `Exp_C_36f_Indices` | 36 | 0.5987 | 0.3162 | 0.5813 | 0.3105 |
| `Exp_D_39f_Bands` | 39 | 0.5998 | 0.3143 | **0.6024** | 0.3122 |
| `Exp_E_46f_All` | 46 | **0.6019** | **0.3180** | 0.5946 | 0.3112 |
| `Exp_F_Top25_Selected` | 25 | 0.5992 | 0.3153 | 0.5924 | 0.3083 |

Selected `Exp_E_46f_All` (46 features) from CV (+3.71 pp CV accuracy and +0.0222 CV Macro F1 over the 29-feature baseline).

## 3. Final 4-Model Evaluation (`Exp_E_46f_All`, 46 Features)
| Model | CV Acc | Holdout Acc (5.4) | Holdout Acc (5.2B) | Holdout Macro F1 (5.4) | Holdout Macro F1 (5.2B) |
|---|---:|---:|---:|---:|---:|
| Random Forest | **0.6132** | **0.6298** | 0.6118 | 0.4461 | 0.4227 |
| HistGradientBoosting | 0.5973 | 0.6222 | 0.6130 | 0.4521 | 0.4251 |
| XGBoost | 0.6019 | 0.6239 | 0.6187 | **0.4627** | 0.4373 |
| LightGBM | 0.5946 | 0.6205 | 0.6173 | 0.4619 | 0.4373 |

## 4. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase5.test_phase5_4 -v 2`: **4/4 passed**, `System check identified no issues (0 silenced)`.
- Full 20-village benchmark (`run_phase5_4.py`) exited with code 0.

## 5. Recommended Phase 5.5 Plan
- Implement and train a lightweight CPU-feasible U-Net on the 26-channel spectral+SAR+DEM dataset (`unet_channel_recommendation.md`) using the same 4-fold `GroupKFold` development split and 4 historical holdout villages.
