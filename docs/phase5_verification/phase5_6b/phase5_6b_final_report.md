# Phase 5.6B — Controlled Geographic Dataset Expansion Final Report

**Verdict:** **PASS** (30/30 new experimental villages acquired in 32m32s; 50 total villages: 36 development, 4 historical holdout, 10 independent evaluation).

## 1. Final Village Allocation & Frozen Partitions
- **Existing (20):** 16 development + 4 historical holdout (`Kothariya`, `Bhadla`, `Saifai`, `Atirajpur`).
- **New Expansion (30, IDs `101–130`):** 6 per state across Rajasthan, Uttar Pradesh, Madhya Pradesh, Punjab, and Maharashtra (4 `development` + 2 `independent_eval` per state).
- **Split Integrity:** `frozen_dataset_split_manifest.json` locked with SHA-256 checksum; 0 spatial overlaps (`1.5 km × 1.5 km` experimental analysis areas).

## 2. Acquisition & Coverage Summary
- **Sentinel-2 L2A:** 30/30 `[OK]` (`98.93%–100.0%` valid SCL coverage, 10 bands + 9 indices).
- **Copernicus DEM, ESA WorldCover 2021, Esri 2021, Google Dynamic World:** 30/30 `[OK]` (`7–37` DW observations per village).
- **Confidence & Weights:** Generated `confidence_category.tif` and `ref_weight.tif` (`1.0 / 0.6 / 0.25 / 0.0`) for the 20 new development villages only; `independent_eval` villages remain sealed from model development.

## 3. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase5.test_phase5_6b -v 2`: **3/3 passed**, `System check identified no issues (0 silenced)`.
- Production model `hist_gb_9feat_v2`, production database, and frontend remain untouched.
