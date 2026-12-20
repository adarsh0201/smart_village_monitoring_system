# Phase 7.8A — Expanded Temporal Input Reuse and Acquisition Report

**Generated:** 2026-12-20T06:17:12.522856+00:00
**Total Newly Registered Administrative Villages:** `82`
**Sentinel-2 Ready (`>= 90%` AOI valid overlap):** `81/82`
**Sentinel-1 Ready (`>= 99%` AOI valid overlap):** `81/82`
**Complete Both-Sensor Ready:** `80/82`
**Sentinel-1 Same-Orbit Match:** `47/82`

## Methodology
- **Baseline (T1):** October–November 2024 (`s2/` and `s1/` under `monitoring_100_villages/` reused where AOI coverage met Phase 4 gates; remediated into `change_detection_v2_inputs/` otherwise).
- **Comparison (T2):** October–November 2026 (`seasons/post_monsoon/` reused where AOI coverage met Phase 4 gates; remediated into `change_detection_v2_inputs/` otherwise).
- **Preservation:** All existing 20 pilot rasters and `monitoring_100_villages/` files were preserved unmodified.

## Sensor Exclusions (Gate Failures)

### Sentinel-2 (`< 90.0%` Valid AOI Overlap)
- **ID 87 (Sipur, Gujarat):** `s2_common_cov_pct = 58.09%` (2024: `100.0%`, 2026: `58.09%`). Excluded with reason.

### Sentinel-1 (`< 99.0%` Valid AOI Overlap)
- **ID 84 (Sodvadar, Gujarat):** `s1_common_cov_pct = 83.93%` (2024: `100.0%`, 2026: `83.93%`). Excluded with reason.
