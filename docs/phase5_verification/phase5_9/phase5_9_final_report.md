# Phase 5.9 — Optimized Classical ML Benchmarking Final Report

## 1. Feature Ablation (4-Fold GroupKFold CV across 36 Development Sites)
| Features | Random Forest (Acc / F1) | HistGB (Acc / F1) | XGBoost (Acc / F1) | LightGBM (Acc / F1) |
|---:|---|---|---|---|
| `9f` | 0.6536 / 0.4221 | 0.6481 / 0.4111 | 0.6528 / 0.4141 | 0.6502 / 0.4170 |
| `29f` (+spatial) | 0.6973 / 0.4471 | 0.6929 / 0.4498 | 0.6997 / 0.4565 | 0.6961 / 0.4526 |
| `46f` (+spectral) | 0.7092 / 0.4693 | 0.7029 / 0.4573 | 0.7103 / 0.4689 | 0.7047 / 0.4616 |
| `61f` (+temporal) | **0.7227 / 0.4833** | **0.7324 / 0.4979** | **0.7309 / 0.4903** | **0.7320 / 0.4883** |

## 2. Reference Weighting Ablation (`61f`, XGBoost CV)
- `unweighted`: `0.7308` acc (`0.4707` F1)
- `moderated_inv_sqrt`: `0.7309` acc (`0.4903` F1)
- `temporal_ref`: `0.7296` acc (`0.4637` F1)
- `combined` (`moderated_inv_sqrt * temporal_ref`): **`0.7400`** acc (**`0.4908`** F1)

## 3. Frozen Candidate Historical Holdout Evaluation (XGBoost `61f`)
- **Historical Holdout Accuracy:** **`68.44%`** (`0.6844`)
- **Supported Macro F1:** **`0.5148`**
- **Sealed Independent Evaluation Set (10 sites):** Remained completely sealed.

## 4. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase5.test_phase5_9 -v 2`: **2/2 passed**, `System check identified no issues (0 silenced)`.
