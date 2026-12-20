# Phase 6.3C — Expanded Dataset Training & Dynamic World Reference Evaluation Final Report

## 1. Controlled 4-Fold GroupKFold Results (36 vs. 86 Development Sites)
| Experiment | Sites | Target | CV / OOF Accuracy | Supported Macro F1 | Mean IoU |
|---|---:|---|---:|---:|---:|
| `XGB_36_WC2021` | 36 | WorldCover 2021 | 0.7194 | 0.4707 | — |
| `XGB_86_WC2021` | 86 | WorldCover 2021 | **0.7545** | **0.5421** | — |
| `XGB_36_DW2026` | 36 | Dynamic World 2026 | 0.7329 | 0.4058 | — |
| `XGB_86_DW2026` | 86 | Dynamic World 2026 | 0.7549 | 0.4619 | — |
| `XGB_86_DW2026_ConfW` | 86 | Dynamic World 2026 (ConfW) | **0.7567** | 0.4627 | — |
| `UNet_36_WC2021` (Phase 6.3A) | 36 | WorldCover 2021 | 0.6583 | 0.4954 | 0.3741 |
| **`UNet_86_WC2021`** | **86** | **WorldCover 2021** | **0.7225** | **0.6051** | **0.4690** |
| `UNet_86_DW2026` | 86 | Dynamic World 2026 | 0.6752 | 0.4722 | 0.3735 |

## 2. Key Findings
- **Dataset Expansion Impact (36 → 86 Sites):** Expanding from 36 to 86 development sites improved `UNet` OOF accuracy by **+6.42 pp** (`0.6583 → 0.7225`), Supported Macro F1 by **+0.1097** (`0.4954 → 0.6051`), and Mean IoU by **+0.0949** (`0.3741 → 0.4690`) on WorldCover 2021. `XGBoost` improved by **+3.51 pp** accuracy and **+0.0714** Macro F1.
- **Reference Comparison:** Both `XGBoost` and `UNet` achieved higher Macro F1 on WorldCover 2021 (`0.5421` and `0.6051`) than on Dynamic World 2026 (`0.4619` and `0.4722`), reflecting Dynamic World's higher class-boundary uncertainty and seasonal variability.
- **Sealed Evaluation Sets:** All 4 historical holdout and 10 independent evaluation sites remain completely sealed.

## 3. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase6.test_phase6_3c -v 2`: **1/1 passed**, `System check identified no issues (0 silenced)`.
- Deliverables under `docs/phase6_verification/phase6_3c/`: `matched_model_comparison.csv` and `phase6_3c_final_report.md`.
