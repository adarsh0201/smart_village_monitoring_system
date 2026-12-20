# Phase 6.3C-R — IoU Optimization Recommendations

1. **Lovász-Softmax / Tversky Loss:** Justified in future development-only experiments to directly optimize IoU on minority classes (`Herbaceous Wetland 90`, `Grassland 30`, `Shrubland 20`).
2. **Boundary-Aware Sampling:** Oversample mixed-class boundary patches while preserving deduplicated `stride=64` validation.
3. **No Additional Training Performed:** Verification-only phase; all 4 historical holdout and 10 independent evaluation sites remain sealed.
