# Phase 4 Scientific LULC Model Validation Report

- **Model Version**: `hist_gb_9feat_v2`
- **Feature Schema**: `VV_db, VH_db, SAR_CR, RelElev, TPI, Slope, NDVI, NDWI, OpticalValid`
- **Reference Labels**: ESA WorldCover 10m (2021) vs Sentinel-2 (2026) — 5-year temporal gap
- **Training Villages**: 16 (230,953 pixels)
- **Untouched Holdout Villages**: 4 (183,144 pixels)

## 1. Geographic Validation Summary
- **Overall Holdout Accuracy**: 0.5745 | **Balanced Acc**: 0.4238 | **Macro F1**: 0.3636 | **Weighted F1**: 0.5727
- **Rajasthan Holdout**: Acc=0.5119, Macro F1=0.2455
- **Uttar Pradesh Holdout**: Acc=0.6493, Macro F1=0.2569
- **4-Fold Village-Grouped CV**: Mean Acc=0.5038, Mean Macro F1=0.2299

## 2. Per-Class Holdout Metrics (Overall)
| Class | Support | Precision | Recall | F1 | Omission Err | Commission Err |
|---|---:|---:|---:|---:|---:|---:|
| Tree cover (10) | 11,051 | 0.3830 | 0.4678 | 0.4212 | 0.5322 | 0.6170 |
| Shrubland (20) | 24,773 | 0.4237 | 0.5016 | 0.4594 | 0.4984 | 0.5763 |
| Grassland (30) | 18,112 | 0.1922 | 0.1506 | 0.1689 | 0.8494 | 0.8078 |
| Cropland (40) | 62,837 | 0.7776 | 0.6599 | 0.7140 | 0.3401 | 0.2224 |
| Built-up (50) | 22,906 | 0.4712 | 0.3960 | 0.4304 | 0.6040 | 0.5288 |
| Bare / sparse veg (60) | 43,462 | 0.6525 | 0.7905 | 0.7149 | 0.2095 | 0.3475 |
| Permanent water (80) | 3 | 0.0000 | 0.0000 | 0.0000 | 1.0000 | 1.0000 |
| Herbaceous wetland (90) | 0 | 0.0000 | 0.0000 | 0.0000 | 1.0000 | 1.0000 |

## 3. Probability Calibration & Uncertainty (Uncalibrated vs Holdout)
- **Multiclass Brier Score**: 0.5872
- **Log Loss**: 1.2183
- **Expected Calibration Error (10 bins)**: 0.0778
- **Recommended Review Threshold**: `max(proba) < 0.55`
