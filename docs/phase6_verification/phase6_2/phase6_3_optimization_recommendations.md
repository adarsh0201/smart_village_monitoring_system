# Phase 6.3 — U-Net Optimization Recommendations

1. **Combined Loss (CE + Dice):** Add masked soft-Dice loss alongside weighted Cross-Entropy to directly optimize per-class IoU and minority classes (`Herbaceous Wetland 90`, `Permanent Water 80`, `Shrubland 20`).
2. **Capacity & Regularization:** Evaluate `base_width=32` (with dropout `0.15` and cosine annealing) vs. `base_width=16`.
3. **Class-Aware Patch Oversampling:** Oversample training patches containing minority classes (`90`, `80`, `20`, `30`) rather than uniform stride-32 sampling.
