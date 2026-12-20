# Phase 6.4 — Production Candidate Recommendation

- **Recommended Primary Candidate:** **`UNet_Dice_86`** (`LightweightUNet`, `base_width=32`, 41ch, `0.7*CE_moderated + 0.3*Dice`), which achieved the highest **Supported Macro F1 (`0.5133`)** and **Supported Mean IoU (`0.3936`)** on the 10 independent evaluation sites (`75.96%` accuracy).
- **Secondary Candidate:** **`UNet_Tversky_86`** (`76.56%` independent eval accuracy, `0.5060` F1, `0.3847` mIoU).
- **Classical Benchmark:** **`XGBoost_86`** (`74.27%` independent eval accuracy, `0.5125` F1, `0.3894` mIoU).
- **Scientific Caveat:** All metrics measure agreement with ESA WorldCover 2021, not independently verified ground-truth accuracy. Production `hist_gb_9feat_v2` remains untouched pending Phase 6.5 approval.
