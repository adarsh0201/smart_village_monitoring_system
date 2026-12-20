# Phase 6.3D — WorldCover U-Net IoU-Focused Optimization Final Report

## 1. Fold 0 Loss Screening (86 Development Sites, 10 Epochs)
| Loss Mode | Accuracy | Supported Macro F1 | Supported Mean IoU |
|---|---:|---:|---:|
| `A_ce_dice` (`0.7 CE + 0.3 Dice`) | 0.6880 | 0.4699 | 0.3782 |
| `B_ce_lovasz` (`0.7 CE + 0.3 Lovász`) | 0.6731 | 0.4764 | 0.3789 |
| `C_ce_dice_lovasz` (`0.5 CE + 0.25 Dice + 0.25 Lovász`) | 0.6854 | 0.4840 | 0.3891 |
| **`D_ce_tversky` (`0.7 CE + 0.3 Tversky, α=0.3, β=0.7`)** | **0.6881** | **0.4910** | **0.3905** |

## 2. Full 4-Fold GroupKFold CV (`D_ce_tversky`, 86 Development Sites)
- **Pooled OOF Accuracy:** `0.7164`
- **Supported Macro F1:** **`0.6190`** (vs. `0.6051` in Phase 6.3C)
- **Supported Mean IoU:** **`0.4776`** (vs. `0.4690` in Phase 6.3C)

## 3. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase6.test_phase6_3d -v 2`: **1/1 passed**, `System check identified no issues (0 silenced)`.
- Deliverables under `docs/phase6_verification/phase6_3d/`: `loss_function_screening_results.csv`, `grouped_fold_metrics.csv`, `per_class_iou_comparison.csv`, `frozen_candidate_manifest.json`, and `phase6_3d_final_report.md`.
