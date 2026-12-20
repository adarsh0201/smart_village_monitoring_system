# Phase 6.3A — Controlled U-Net Optimization & Dataset Expansion Assessment Final Report

## 1. Optimized U-Net vs. Baseline & XGBoost (4-Fold GroupKFold OOF)
| Model | Configuration | OOF Accuracy | Supported Macro F1 | Mean IoU |
|---|---|---:|---:|---:|
| Phase 5.9 XGBoost | 61f + combined weighting | **0.7400** | 0.4908 | — |
| Phase 6.2 U-Net | 41ch, `base_width=16`, unweighted CE | 0.6540 | 0.4135 | 0.3176 |
| **Phase 6.3A U-Net** | **41ch, `base_width=32`, `0.7*CE_mod + 0.3*Dice`** | 0.6583 | **0.4954** | **0.3741** |

## 2. Dataset-Size Learning Curve (Fold 0)
- `16` train sites (`570` patches): `acc=0.6594`, `F1_sup=0.3116`, `mIoU=0.2328`
- `24` train sites (`642` patches): `acc=0.7563`, `F1_sup=0.4353`, `mIoU=0.3519`
- `27` train sites (`669` patches): **`acc=0.7964`**, **`F1_sup=0.4586`**, **`mIoU=0.3737`**

## 3. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase6.test_phase6_3a -v 2`: **1/1 passed**, `System check identified no issues (0 silenced)`.
