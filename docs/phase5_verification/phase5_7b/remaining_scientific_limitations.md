# Phase 5.7B — Remaining Scientific Limitations

1. **Unavailable Observations:** 28 site-season combinations had persistent cloud/fog/source-availability gaps (e.g., `s1_ok = 172/200`, `s2_nonzero = 172/200`, `dw_positive = 176/200`); missing observations are preserved as `NaN`/NoData and never fabricated.
2. **Temporal Feature Coverage:** `compute_temporal_features()` requires `>= 2` valid seasons for amplitude/variability and both required seasons for seasonal differences, so sites with <2 valid seasons retain `NaN` for those features.
3. **Reference Ground-Truth:** Dynamic World and ESA/Esri labels remain satellite-derived products, not independently verified ground truth.
