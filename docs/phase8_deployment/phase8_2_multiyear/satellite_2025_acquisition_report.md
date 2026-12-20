# Phase 8.2 — 2025 Satellite Data Acquisition Report

## 1. Objective & Scope
Acquire October–November 2025 Sentinel-2 optical (`NDVI`, `NDWI`) and Sentinel-1 SAR (`VV_db`, `VH_db`, `SAR_CR`, `SAR_RVI`) observations across all 102 monitoring locations (20 original pilot + 82 expanded administrative villages) without overwriting or modifying existing 2024 or 2026 observations or the `v1.0.0` release baseline.

## 2. Pre-Acquisition Inventory
- **Existing 2025 Observations:** `0` scenes in `SatelliteScene` and `0` in `monitoring_100_villages`.
- **Available Disk Space (Pre-Run):** `82.53 GB`
- **Inventory Artifact:** `docs/phase8_deployment/phase8_2_multiyear/satellite_2025_availability_inventory.csv` (`102` rows).

## 3. Acquisition Methodology & Results
- **Script:** `backend/ml/phase8_2_acquire_2025.py`
- **Target Window:** `2025-10-01` to `2025-11-30` (matching the validated Oct–Nov seasonal comparison window).
- **Output Root:** `backend/media/satellite/observations_2025/village_<id>/`
- **Pilot Run (`6` locations: IDs `2, 3, 22, 42, 84, 87`):** `6/6` passed (`99.77%–100.0%` S2 coverage, `100.0%` S1 coverage in `154.6s`).
- **Full Acquisition (`task-12300`):**
  - **Sentinel-2 (Oct–Nov 2025):** **`102/102`** locations acquired (`>= 99.02%` AOI overlap).
  - **Sentinel-1 (Oct–Nov 2025):** **`102/102`** locations acquired (`100.0%` AOI overlap).
  - **Disk Space Post-Acquisition:** `82.23 GB` free.
- **Storage Footprint (`observations_2025/`):** `714` files, `280.41 MB` (`0.2738 GB`).
- **Manifest Artifact:** `docs/phase8_deployment/phase8_2_multiyear/satellite_2025_acquisition_manifest.json`.
