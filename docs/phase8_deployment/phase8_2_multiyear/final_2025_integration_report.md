# Phase 8.2 — Final 2025 Satellite Integration & Multi-Year Change Detection Report

## Summary
October–November 2025 Sentinel-2 and Sentinel-1 observations were successfully acquired across all `102` monitoring locations and integrated into Gram Darpan's multi-year Environmental Change Detection pipeline (`2024–2025`, `2025–2026`, `2024–2026`), while preserving the `v1.0.0` release baseline, `main` branch, and all validated `2024–2026` products.

## Key Metrics
- **2025 Acquisition Coverage:** `102/102` Sentinel-2 (`>= 99.02%` AOI overlap), `102/102` Sentinel-1 (`100.0%` AOI overlap).
- **Multi-Year Difference Coverage:**
  - `2024–2025`: `S2 = 102/102`, `S1 = 101/102`
  - `2025–2026`: `S2 = 101/102`, `S1 = 100/102`
  - `2024–2026`: `S2 = 101/102`, `S1 = 100/102`
- **3-Year Common-Mask Identity:** `max_abs_error = 1.19e-07`.
- **Total Added Storage:** `1,924` files, `515.61 MB` (`0.5035 GB`) across `observations_2025/` (`280.41 MB`) and `change_detection_multiyear/` (`235.19 MB`).

## Deliverables Created
- `backend/ml/phase8_2_acquire_2025.py`
- `backend/ml/phase8_2_multiyear_comparisons.py`
- `backend/change_detection/data/supported_year_pairs_registry.json`
- `backend/change_detection/tests/test_phase8_2_multiyear.py`
- `frontend/src/components/change-detection/MultiYearChartsPanel.jsx`
- `docs/phase8_deployment/phase8_2_multiyear/multi_year_storage_requirements.json`
