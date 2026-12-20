# Phase 5.8B — Model-Driven Active Learning & Reference Quality Optimization Report

## Verdicts
- **Model Validation Integrity:** **PASS** (4-fold `GroupKFold` across 36 development sites only; 139,195 sampled pixels, 61 features; 4 historical holdout and 10 independent evaluation sites sealed).
- **Active Learning Readiness:** **PASS** (200-sample ranked candidate pool and 30-sample diverse review shortlist generated).
- **Reference Preservation:** **PASS** (Original ESA, Esri, and Dynamic World labels untouched).
- **Readiness for Phase 5.9:** **READY**.

## Preliminary Development-Only OOF Results (36 Sites, 61 Features)
| Model | 4-Fold GroupKFold CV Accuracy | Supported Macro F1 |
|---|---:|---:|
| Random Forest | 0.7212 | 0.4587 |
| XGBoost | **0.7400** | **0.4908** |
| LightGBM | 0.7366 | 0.4879 |

## Verification & Deliverables
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase5.test_phase5_8b -v 2`: **1/1 passed**, `System check identified no issues (0 silenced)`.
- Deliverables under `docs/phase5_verification/phase5_8b/`: `targeted_sensor_recovery_report.csv`, `preliminary_model_metrics.csv`, `active_learning_candidate_pool.csv`, `prioritized_review_samples.csv`, `resource_usage_summary.json`, and `phase5_8b_final_report.md`.
