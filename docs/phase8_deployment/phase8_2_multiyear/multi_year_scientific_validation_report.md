# Phase 8.2 — Multi-Year Scientific Validation Report

## 1. Difference Raster Generation
- **Script:** `backend/ml/phase8_2_multiyear_comparisons.py` (runtime `37.9s`, `task-12311`).
- **Isolated Output Root:** `backend/media/satellite/change_detection_multiyear/village_<id>/<pair>/{s2,s1}/`
- **Difference Convention:** `to_year minus from_year` (`2025 - 2024`, `2026 - 2025`, and preserved `2026 - 2024`).
- **Storage Footprint (`change_detection_multiyear/`):** `1,210` files, `235.19 MB` (`0.2297 GB`).

## 2. Year-Pair Coverage Across 102 Locations
| Year Pair | Sentinel-2 Coverage | Sentinel-1 Coverage | Documented Exclusions |
| :--- | :--- | :--- | :--- |
| **2024–2025** | `102/102` | `101/102` | Mandawa (ID 3) S1 excluded (2024 S1 artifact) |
| **2025–2026** | `101/102` | `100/102` | Sipur (ID 87) 2026 S2 excluded; Mandawa (ID 3) & Sodvadar (ID 84) S1 excluded |
| **2024–2026** | `101/102` | `100/102` | Preserved `v1.0.0` baseline products |

## 3. Three-Year Common-Mask Consistency
- On the 3-year common valid mask (`2024`, `2025`, `2026` intersection), the additivity identity:
  `(2025 - 2024) + (2026 - 2025) == (2026 - 2024)`
  was verified across all valid locations with `max_abs_error = 1.19e-07` (`float32` precision).
- Newly generated `2024–2025` and `2025–2026` comparisons are explicitly marked `UNREVIEWED` (independent from `2024–2026` manual human reviews).

## 4. Registry & Statistical Artifacts
- `docs/phase8_deployment/phase8_2_multiyear/multi_year_change_detection_manifest.json`
- `docs/phase8_deployment/phase8_2_multiyear/multi_year_environmental_statistics.csv`
- `docs/phase8_deployment/phase8_2_multiyear/supported_year_pairs_registry.json`
- `backend/change_detection/data/supported_year_pairs_registry.json`
