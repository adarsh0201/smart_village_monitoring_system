# Phase 5.2B — U-Net Dataset & Training Plan

**Status:** Planning document only (no PyTorch installation or U-Net training performed in Phase 5.2B).

## 1. Hardware & Memory Constraints
- **System:** 12-core AMD64 CPU, 15.3 GB total RAM (~3.5 GB available), no NVIDIA GPU.
- **Implication:** Patch-based CPU training (or external GPU) with `float32` tensors, small batch sizes (4–8), and `128×128` or `256×256` spatial patches.

## 2. Dataset Specification
- **Input Channels:** Start with the 9-channel base raster (`VV_db`, `VH_db`, `SAR_CR`, `RelElev`, `TPI`, `Slope`, `NDVI`, `NDWI`, `OpticalValid`), optionally expanding to 19/29 channels or letting U-Net encoder convolutions learn spatial context directly from the 9-channel stack.
- **Normalization:** Reuse `TrainingOnlyNormalizer` (`backend/ml/experiments/phase5/spatial_features.py`) fitted strictly on the 16 development villages, preserving binary `OpticalValid` unscaled.
- **Loss & Class Imbalance:** Weighted Cross-Entropy + Dice/Focal loss using moderated inverse-frequency weights (`1 / sqrt(freq)`), which outperformed uniform `balanced` weighting in Phase 5.2B CV (`0.5648` vs `0.4879` accuracy; `0.2958` vs `0.2876` macro F1).
- **Geographical Split:** Strictly preserve the 16 development villages (4-fold `GroupKFold` by village) and 4 historical holdout villages (`Kothariya`, `Bhadla`, `Saifai`, `Atirajpur`).
- **Ignore Index:** Mask `worldcover == 0` and invalid SAR/DEM pixels as `ignore_index = 255`.
