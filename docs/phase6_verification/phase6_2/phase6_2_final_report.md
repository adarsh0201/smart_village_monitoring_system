# Phase 6.2 — Lightweight U-Net Training & Baseline Evaluation Final Report

## Verdicts
- **Training Stability:** **PASS** (All 4 folds converged cleanly in `668.9s` total on CPU with finite loss and early stopping at epochs 9–13).
- **Validation Integrity:** **PASS** (4-fold `GroupKFold` across 36 development sites; 4 historical holdout and 10 independent evaluation sites remain sealed).
- **Classical Baseline Comparison:** **COMPLETE** (`LightweightUNet` 41ch: `65.40%` OOF accuracy, `0.4135` Macro F1, `0.3176` mIoU vs. Phase 5.9 `XGBoost 61f`: `74.00%` CV accuracy, `0.4908` Macro F1).
- **Readiness for Phase 6.3:** **READY**.

## 4-Fold Grouped Cross-Validation Results (`LightweightUNet`, `base_width=16`)
| Fold | Best Epoch | Accuracy | Macro F1 (Fixed) | Macro F1 (Supported) | Mean IoU |
|---:|---:|---:|---:|---:|---:|
| 0 | 13 | 0.7938 | 0.4038 | 0.4038 | 0.3339 |
| 1 | 12 | 0.6224 | 0.4340 | 0.4340 | 0.3413 |
| 2 | 9 | 0.6342 | 0.3368 | 0.3368 | 0.2459 |
| 3 | 13 | 0.5393 | 0.3645 | 0.3645 | 0.2545 |
| **Pooled OOF** | — | **0.6540** | — | **0.4135** | **0.3176** |

## Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase6.test_phase6_2 -v 2`: **1/1 passed**, `System check identified no issues (0 silenced)`.
