# Phase 6.4 — Final WorldCover U-Net Independent Scientific Validation Report

## 1. Independent Geographic Evaluation (10 Sealed Sites)
| Frozen Candidate | Accuracy | Supported Macro F1 | Supported Mean IoU |
|---|---:|---:|---:|
| **`UNet_Dice_86`** | 0.7596 | **0.5133** | **0.3936** |
| `UNet_Tversky_86` | **0.7656** | 0.5060 | 0.3847 |
| `XGBoost_86` | 0.7427 | 0.5125 | 0.3894 |

## 2. Historical Holdout Evaluation (4 Sites)
| Frozen Candidate | Accuracy | Supported Mean IoU |
|---|---:|---:|
| `UNet_Tversky_86` | 0.6767 | 0.3681 |
| `UNet_Dice_86` | 0.6799 | 0.3640 |
| `XGBoost_86` | **0.6948** | **0.3892** |

## 3. Deliverables
Saved under `docs/phase6_verification/phase6_4/`: `historical_holdout_metrics.csv`, `independent_reference_agreement_metrics.csv`, `production_candidate_recommendation.md`, and `phase6_4_final_report.md`.
