# Phase 4.5 — Controlled Change-Detection Execution & Independent Validation Report

**Execution Timestamp (UTC):** `2026-12-13T23:42:38.008593+00:00`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Database / Source Preservation:** `0` production DB writes, `232 / 232` source epoch rasters verified untouched (`source_tamper_count = 0`).

---

## 1. Executive Summary

- **Stage 1 (Isolated Canonical Inputs):** Reprojected pure `Oct–Nov 2026` `NDVI`/`NDWI` rasters for **Bhadla (ID 4)** and **Gahmar (ID 22)** onto each village's canonical 10 m UTM grid (`elevation_aligned.tif`) inside isolated `media/satellite/change_detection/village_<id>/inputs_2026/` directories (avoiding their mixed-year composites without touching original files).
- **Stage 2 (Sentinel-2 `ΔNDVI`, `ΔNDWI`):** **20 / 20 `PASS`** (`0` failed). Common valid-pixel AOI overlap: `92.53%` (`Sonbarsa`) – `100.00%` (`Mandawa, Itaunja, Haswapara`), all `>= 90.0%`.
- **Stage 3 (Sentinel-1 `ΔVV_dB`, `ΔVH_dB`, `ΔCR_dB`, `ΔRVI`):** **19 / 19 `PASS`**, **1 `EXCLUDED_WITH_REASON`** (**Mandawa ID 3**). Common valid-pixel AOI overlap: `100.00%` on all 19 villages (`>= 99.0%`), with Cross-Ratio definition (`VH_dB - VV_dB`) verified on both epochs.
- **Stage 4 (Independent Output Validation):** All **120** written GeoTIFFs (`4` isolated inputs + `40` S2 deltas + `76` S1 deltas) were reopened and verified for exact canonical CRS/transform/shape, `float32`, `nodata = -9999.0` (deltas) / `NaN` (inputs), exact mask equality, and sampled recomputation (`max_abs_err < 1e-5`).

---

## 2. Deliverables

- Per-Village Metrics (`20` rows): [change_detection_village_metrics_4_5.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/change_detection_village_metrics_4_5.csv)
- Quality Validation & SHA-256 Summary (`20` rows): [change_detection_quality_validation_4_5.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/change_detection_quality_validation_4_5.csv)
- Complete Execution JSON (including `min/max/std/median`, pos/neg distributions, and all checksums): [change_detection_execution_results_4_5.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/change_detection_execution_results_4_5.json)

---

## 3. Per-Village Change-Detection Results (`2026 - 2024`)

*(Note: Index differences represent spectral/radiometric differences between the `Oct–Nov 2024` and `Oct–Nov 2026` dates only—never physical water volume, verified vegetation loss, or LULC transitions.)*

| ID | Village | State | AOI Denom (px) | S2 Valid (px / %) | `ΔNDVI` Mean (Med, Std) | `ΔNDVI` + / - (%) | `ΔNDWI` Mean (Med) | S1 Valid (%) | `ΔVV` / `ΔVH` Mean (dB) | `ΔCR` / `ΔRVI` Mean | S2 / S1 Status |
|---:|---|---|---:|---:|---|---|---|---:|---|---|---|
| 1 | Piplantri | RJ | 27,310 | 27,180 (99.52%) | -0.2272 (-0.2288, 0.0697) | 0.32% / 99.68% | +0.0942 (+0.0974) | 100.0% | -0.3477 / -0.3861 | -0.0384 / -0.0062 | **PASS** / **PASS** |
| 2 | Kothariya | RJ | 29,658 | 29,639 (99.94%) | -0.2092 (-0.2020, 0.1372) | 4.11% / 95.89% | +0.0947 (+0.0848) | 100.0% | -0.6415 / -0.5585 | +0.0830 / +0.0107 | **PASS** / **PASS** |
| 3 | Mandawa | RJ | 188,772 | 188,772 (100.0%) | -0.0372 (-0.0331, 0.0964) | 34.34% / 65.66% | +0.0626 (+0.0638) | — | *Excluded* | *Excluded* | **PASS** / **EXCL** |
| 4 | Bhadla | RJ | 68,909 | 68,744 (99.76%) | -0.0319 (-0.0228, 0.1074) | 35.64% / 64.36% | +0.0195 (+0.0144) | 100.0% | -0.7357 / -1.1660 | -0.4302 / -0.0532 | **PASS** / **PASS** |
| 5 | Kuldhara | RJ | 68,886 | 68,721 (99.76%) | -0.1094 (-0.0880, 0.1045) | 8.37% / 91.63% | +0.0889 (+0.0736) | 100.0% | +0.9515 / -1.0945 | -2.0460 / -0.2162 | **PASS** / **PASS** |
| 22 | Gahmar | UP | 82,322 | 81,484 (98.98%) | -0.0248 (-0.0102, 0.1448) | 43.54% / 56.46% | +0.0230 (+0.0124) | 100.0% | +0.3799 / -0.1381 | -0.5180 / -0.0636 | **PASS** / **PASS** |
| 23 | Saifai | UP | 50,993 | 50,877 (99.77%) | +0.0185 (+0.0134, 0.1395) | 54.42% / 45.58% | +0.0026 (+0.0043) | 100.0% | -0.0509 / -0.2579 | -0.2070 / -0.0239 | **PASS** / **PASS** |
| 24 | Juggaur | UP | 85,614 | 85,609 (99.99%) | +0.0807 (+0.0828, 0.1198) | 78.50% / 21.50% | -0.0587 (-0.0620) | 100.0% | +0.2102 / -0.0034 | -0.2136 / -0.0287 | **PASS** / **PASS** |
| 25 | Itaunja | UP | 24,188 | 24,188 (100.0%) | +0.0479 (+0.0523, 0.1509) | 68.93% / 31.07% | -0.0595 (-0.0631) | 100.0% | -0.2709 / -0.1592 | +0.1116 / +0.0136 | **PASS** / **PASS** |
| 26 | Dumri Khas | UP | 2,017 | 1,986 (98.46%) | +0.3954 (+0.4322, 0.1733) | 97.53% / 2.47% | -0.3068 (-0.3372) | 100.0% | -0.5960 / -0.1864 | +0.4096 / +0.0552 | **PASS** / **PASS** |
| 27 | Bhatkaon | UP | 960 | 959 (99.90%) | +0.3643 (+0.4003, 0.1692) | 95.41% / 4.59% | -0.3112 (-0.3479) | 100.0% | +0.5291 / -0.0977 | -0.6268 / -0.0799 | **PASS** / **PASS** |
| 28 | Chainpur | UP | 16,036 | 15,826 (98.69%) | +0.4663 (+0.4940, 0.1631) | 98.89% / 1.11% | -0.3788 (-0.3968) | 100.0% | +0.3365 / +0.6741 | +0.3376 / +0.0475 | **PASS** / **PASS** |
| 29 | Sonbarsa | UP | 7,808 | 7,225 (92.53%) | +0.3377 (+0.3687, 0.1715) | 96.55% / 3.45% | -0.2720 (-0.3036) | 100.0% | +1.6156 / +2.8469 | +1.2312 / +0.1289 | **PASS** / **PASS** |
| 30 | Atirajpur | UP | 31,222 | 31,185 (99.88%) | -0.0322 (-0.0281, 0.1176) | 39.38% / 60.62% | +0.0446 (+0.0413) | 100.0% | +0.5893 / +0.5598 | -0.0296 / -0.0010 | **PASS** / **PASS** |
| 31 | Baidpura | UP | 27,026 | 26,957 (99.74%) | -0.0720 (-0.0835, 0.2380) | 36.14% / 63.86% | +0.0881 (+0.0938) | 100.0% | -0.2210 / -0.7038 | -0.4829 / -0.0483 | **PASS** / **PASS** |
| 32 | Parasana | UP | 61,179 | 61,172 (99.99%) | -0.2970 (-0.3179, 0.1826) | 4.20% / 95.80% | +0.2576 (+0.2830) | 100.0% | +0.3126 / -0.1189 | -0.4316 / -0.0488 | **PASS** / **PASS** |
| 33 | Phoolpur | UP | 23,301 | 23,283 (99.92%) | -0.1066 (-0.1135, 0.2213) | 27.70% / 72.30% | +0.1051 (+0.1113) | 100.0% | -0.2975 / -0.7789 | -0.4815 / -0.0505 | **PASS** / **PASS** |
| 34 | Tulsipur | UP | 16,912 | 16,877 (99.79%) | -0.0795 (-0.1078, 0.2877) | 37.15% / 62.85% | +0.0863 (+0.1154) | 100.0% | -0.0435 / -0.6607 | -0.6173 / -0.0744 | **PASS** / **PASS** |
| 35 | Ujhiyani | UP | 30,724 | 30,663 (99.80%) | -0.2156 (-0.1770, 0.1591) | 5.38% / 94.62% | +0.2164 (+0.2237) | 100.0% | +0.9802 / +0.7903 | -0.1900 / -0.0190 | **PASS** / **PASS** |
| 36 | Haswapara | UP | 42,478 | 42,478 (100.0%) | +0.0196 (+0.0085, 0.1474) | 53.43% / 46.57% | -0.0355 (-0.0284) | 100.0% | -0.9443 / -1.1093 | -0.1650 / -0.0214 | **PASS** / **PASS** |

---

## 4. Stop Condition

Per Phase 4.5 safeguards, execution and independent validation are complete, no dashboards or production APIs were modified, and execution is **paused here** for human review.
