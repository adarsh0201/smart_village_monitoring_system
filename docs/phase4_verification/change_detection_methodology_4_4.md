# Phase 4.4 — Change-Detection Remediation, Methodology & Execution Preflight

**Audit Timestamp (UTC):** `2026-12-13T23:39:19.378139+00:00`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Scope:** Strictly **READ-ONLY** harmonization, normalization, and execution preflight (`0` DB writes, `0` raster edits, `0` change-detection runs).

---

## 1. Stage 1 — Sentinel-2 Source Harmonization (`2024` vs `2026`)

| 2026 Source Mode | Village Count | Villages | Equivalence & Remediation Finding |
|---|---:|---|---|
| `per_scene_2026_direct` | **3** | `Kothariya (2), Mandawa (3), Itaunja (25)` | Already aligned on canonical 10 m UTM grid (`elevation_aligned.tif`); uses identical `SCL [0,1,3,7,8,9,10]` masking, `10000.0` reflectance scaling, and `float32` `nodata=NaN`. **No remediation needed.** |
| `optical_composite_2026` | **15** | `Piplantri (1), Kuldhara (5), Saifai (23), Juggaur (24), Dumri Khas (26), Bhatkaon (27), Chainpur (28), Sonbarsa (29), Atirajpur (30), Baidpura (31), Parasana (32), Phoolpur (33), Tulsipur (34), Ujhiyani (35), Haswapara (36)` | `optical_provenance.json` confirms pure `Oct–Nov 2026` scenes (zero `2024` scenes mixed in); aligned on canonical 10 m UTM grid; `NDVI` means match `per_scene_2026` within `±0.026`. **Equivalent for `Oct–Nov 2026` comparison.** |
| `per_scene_2026_needs_canonical_reproject` | **2** | **`Bhadla (4), Gahmar (22)`** | Their `optical/village_<id>/NDVI.tif` composites **include `2024-03` scenes** (`NDVI` mean drops from `0.1531` -> `0.1166` in Bhadla and `0.5207` -> `0.4196` in Gahmar). **REQUIRED REMEDIATION:** Reproject their pure `Oct–Nov 2026` `per_scene_2026` `NDVI.tif` and `NDWI.tif` onto each village's canonical `elevation_aligned.tif` grid into a dedicated change-detection input directory (never overwriting existing files). |

---

## 2. Stage 2 — Sentinel-1 Normalization Audit (`19` Ready, `1` Excluded)

- **Mandawa (`ID 3`):** Remains **`EXCLUDED_WITH_REASON`** (1.27% boundary gap in `orbit 136`, no orbit substitution).
- **19 Ready Villages:** All `19` pairs share identical `sentinel-1-rtc` radiometric terrain-corrected processing (`dB = 10 * log10(max(intensity, 1e-7))`), `float32`, `nodata = -9999.0`, `IW VV+VH`, matching `relative_orbit` and `orbit_state`, and canonical 10 m UTM alignment (`100.0%` AOI overlap).
- **Distribution Consistency:** Across all `19` villages, `VV_db`, `VH_db`, `SAR_CrossRatio_VH_VV` (`VH_dB - VV_dB`), and `SAR_RVI` (`(4 * VH) / (VV + VH)`) are consistent (`SAR_RVI` strictly within `[0.0051, 1.5000]` on both `2024` and `2026` epochs).
- **Geometry Caveat:** Because `sentinel-1-rtc` STAC items omit `view:incidence_angle`, local incidence-angle normalization relies on identical `relative_orbit` + `orbit_state` + RTC terrain correction; minor backscatter differences (`±0.5–1.5 dB`) can still reflect soil moisture, surface roughness, or crop moisture rather than structural land-cover change.

---

## 3. Stage 3 — Change-Detection Methodology Specification

### 3.1 Exact Calculations (Period B `2026` minus Period A `2024`)
- **Optical Differences (20 villages):**
  - `ΔNDVI = NDVI_2026 - NDVI_2024` (where `finite(NDVI_2026) & finite(NDVI_2024) & aoi_mask`)
  - `ΔNDWI = NDWI_2026 - NDWI_2024` (where `finite(NDWI_2026) & finite(NDWI_2024) & aoi_mask`)
  - Output: `float32`, `nodata = -9999.0`, canonical 10 m UTM grid.
- **SAR Differences (19 villages; Mandawa excluded):**
  - `ΔVV_dB = VV_2026 - VV_2024`
  - `ΔVH_dB = VH_2026 - VH_2024`
  - `ΔCR_dB = CR_2026 - CR_2024`
  - `ΔRVI = RVI_2026 - RVI_2024`
  - Output: `float32`, `nodata = -9999.0`, canonical 10 m UTM grid.

### 3.2 Thresholds, Uncertainty & Scientific Interpretation Rules
- **Common Valid-Pixel Gates:** `>= 90.0%` AOI valid overlap for Sentinel-2 (`NDVI`/`NDWI`) and `>= 99.0%` AOI valid overlap for Sentinel-1 (`VV`/`VH`/`CR`/`RVI`).
- **Interpretation Safeguard:** Index differences (`ΔNDVI`, `ΔNDWI`, `ΔVV`, `ΔVH`, `ΔCR`, `ΔRVI`) measure **radiometric / spectral change between two dates**, **NOT** physical water volume, groundwater storage, verified deforestation/vegetation loss, or confirmed LULC transitions. No LULC transition claims are generated in Phase 4.4.

---

## 4. Stage 4 — Execution Preflight, Deliverables & Rollback

- Sentinel-2 Harmonization Audit: [sentinel2_harmonization_audit_4_4.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel2_harmonization_audit_4_4.csv)
- Sentinel-1 Normalization Audit: [sentinel1_normalization_audit_4_4.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/sentinel1_normalization_audit_4_4.csv)
- Per-Village Execution Manifest (`20` rows with source paths, SHA-256 checksums, output paths, thresholds): [change_detection_execution_manifest_4_4.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/change_detection_execution_manifest_4_4.csv)
- Full Preflight JSON: [change_detection_preflight_results_4_4.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/change_detection_preflight_results_4_4.json)

**Backup & Rollback Policy Before Execution:**
- Take a pre-execution `pg_dump` before any DB/pipeline run; write all change-detection outputs exclusively into isolated `media/satellite/change_detection/village_<id>/{s2_2024_2026,s1_2024_2026}/` directories so existing `2024` and `2026` epoch rasters remain untouched.

---

## 5. Stop Condition

Per Phase 4.4 safeguards, **no change detection has been executed** and **no original rasters or database records have been modified**. Execution is paused for human review of the harmonization remediation (`Bhadla` and `Gahmar` canonical `2026` reprojection) and the execution manifest.
