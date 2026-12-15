# Phase 4.1 — Stage 3: Wave 2 Sentinel-2 Historical Acquisition Report

**Execution Timestamp (UTC):** `2026-12-13T23:14:12.316574+00:00`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Pre-Wave-2 DB Backup:** [smart_village_db_pre_wave2_4_1.dump](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups/phase4_1_wave2/smart_village_db_pre_wave2_4_1.dump) (`147,798` bytes, SHA-256 `77ba84ae12f34e567800ebc6c405cb17ffa076b119aa4bea8456cc3b0cf748f9`)

---

## 1. Executive Summary

Wave 2 acquired, cloud-masked, mosaicked, and validated **October–November 2024** Sentinel-2 Level-2A (`collection='sentinel-2-l2a'`, `processing_baseline='05.11'`) imagery for all **8 two-granule MGRS mosaic villages** from [temporal_acquisition_plan_corrected_4_0_1.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/temporal_acquisition_plan_corrected_4_0_1.csv).

- **Villages Passed:** **8 / 8 (`PASS`)** | **Failed:** **0**
- **Artifacts Written & Re-Opened:** **88 GeoTIFFs** (`7` bands `B02, B03, B04, B08, B11, B12, SCL` + `4` indices `NDVI, NDWI, SAVI, MNDWI` per village)
- **AOI SCL-Valid Coverage:** `99.83%` (`Tulsipur`) – `100.00%` (`Juggaur, Itaunja, Haswapara`) — all `>= 90.0%`
- **Common-Grid Boundary Coverage:** `99.83%` – `100.00%` — all `>= 95.0%`
- **Seam & Overlap Integrity:** `8/8` verified; mean NIR (`B08`) overlap difference `0.00106` – `0.01336` reflectance units (`max 0.0995`), `0` – `24` minor valid-SCL class transitions across overlap seams.
- **Canonical Grid & Data Integrity:** `8/8` match `dem/village_<id>/elevation_aligned.tif` (`EPSG:32644`, `10.0 m × 10.0 m`), `uint8` (`nodata=0`) for `SCL`, `float32` (`nodata=NaN`) for continuous bands/indices.
- **Preservation:** Wave 1 outputs, existing 2026 / 2024-03 scenes, and `optical/village_<id>/` composites remain intact. No Sentinel-1 or March–April 2026 acquisitions were started.

---

## 2. Deliverables

- Full Artifact Inventory (`88` rows with SHA-256): [wave2_acquisition_inventory_4_1.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/wave2_acquisition_inventory_4_1.csv)
- 8-Village Quality & Seam Validation Table: [wave2_quality_validation_4_1.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/wave2_quality_validation_4_1.csv)
- Detailed JSON Results (with per-index stats & all checksums): [wave2_acquisition_results_4_1.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/wave2_acquisition_results_4_1.json)

---

## 3. MGRS Mosaicking & Overlap Policy

1. **Same-Date & Baseline Verification:** Both granules in each pair were verified to share the exact acquisition date and `processing_baseline='05.11'` before download.
2. **Pre-Mosaic Canonical Reprojection & SCL Masking:** Each granule was independently reprojected onto the village's canonical `10.0 m × 10.0 m` UTM grid (`bilinear` for `B02..B12`, `nearest` for `SCL`), and `SCL` invalid classes `[0, 1, 3, 7, 8, 9, 10]` were masked to `NaN` **prior** to mosaicking.
3. **Overlap Priority & Pixel Selection:**
   - Single-granule valid pixels take the valid granule (`G1` or `G2`).
   - Dual-granule valid overlap pixels use **pixel-wise arithmetic mean** (`0.5 * (G1 + G2)`) for continuous reflectance bands (`B02..B12`) to prevent seam steps, and `G1` for `SCL`.
   - Pixels invalid in both granules remain `NaN` (`nodata`).

---

## 4. 8-Village Post-Acquisition & Seam Validation Table

| ID | Village | Granules (`G1 + G2`) | Acq Date | G1 / G2 AOI Cov % | Overlap (px) | Seam Mean / Max NIR Diff | AOI Denom (px) | SCL-Valid % | Common-Grid Cov % | Gaps (px) | Canonical Grid | Aligned & Seam OK | NDVI Mean | NDVI SHA-256 (prefix) | Status |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---|---|
| 24 | Juggaur | `S2A_44RMQ_20241123_0_L2A` + `S2A_44RNQ_20241123_0_L2A` | `2024-11-23` | 99.36% / 100.00% | 85,066 | 0.01336 / 0.0995 | 85,614 | 100.00% | 100.00% | 0 | `EPSG:32644` `408×320` | `True` | 0.3136 | `5f937659...811a7` | **PASS** |
| 25 | Itaunja | `S2B_44RMR_20241128_0_L2A` + `S2B_44RMQ_20241128_0_L2A` | `2024-11-28` | 100.00% / 100.00% | 24,188 | 0.00386 / 0.0256 | 24,188 | 100.00% | 100.00% | 0 | `EPSG:32644` `211×205` | `True` | 0.3490 | `c2ac6b30...568a2` | **PASS** |
| 31 | Baidpura | `S2B_44RKQ_20241022_0_L2A` + `S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 99.97% / 83.92% | 22,680 | 0.00311 / 0.0219 | 27,026 | 99.97% | 99.97% | 8 | `EPSG:32644` `207×274` | `True` | 0.3909 | `51119adc...7e45d` | **PASS** |
| 32 | Parasana | `S2B_44RKQ_20241022_0_L2A` + `S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 3.46% / 99.99% | 2,117 | 0.00177 / 0.0068 | 61,179 | 99.99% | 99.99% | 4 | `EPSG:32644` `310×390` | `True` | 0.5559 | `0a20a04a...18ae1` | **PASS** |
| 33 | Phoolpur | `S2B_44RKQ_20241022_0_L2A` + `S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 99.95% / 99.95% | 23,289 | 0.00315 / 0.0300 | 23,301 | 99.95% | 99.95% | 12 | `EPSG:32644` `191×229` | `True` | 0.4306 | `2a8ecee3...6c869` | **PASS** |
| 34 | Tulsipur | `S2B_44RKQ_20241022_0_L2A` + `S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 99.83% / 99.83% | 16,884 | 0.00283 / 0.0168 | 16,912 | 99.83% | 99.83% | 28 | `EPSG:32644` `225×143` | `True` | 0.4271 | `06fb0ed4...021be` | **PASS** |
| 35 | Ujhiyani | `S2B_44RKQ_20241022_0_L2A` + `S2B_44RLQ_20241022_0_L2A` | `2024-10-22` | 99.93% / 89.66% | 27,548 | 0.00290 / 0.0152 | 30,724 | 99.93% | 99.93% | 20 | `EPSG:32644` `294×217` | `True` | 0.4260 | `1c3ecdf8...017f1` | **PASS** |
| 36 | Haswapara | `S2B_44RMR_20241128_0_L2A` + `S2B_44RNR_20241128_0_L2A` | `2024-11-28` | 100.00% / 100.00% | 42,478 | 0.00106 / 0.0076 | 42,478 | 100.00% | 100.00% | 0 | `EPSG:32644` `321×256` | `True` | 0.3092 | `f41d5e28...76c78` | **PASS** |

---

## 5. Stop Condition & Next Step

All **8 / 8 Wave 2** villages passed every optical, spatial, seam, and data-integrity gate (bringing **20 / 20** pilot villages to verified `Oct–Nov 2024` Sentinel-2 L2A coverage on canonical 10 m UTM grids). Per Stage 3 stop conditions, execution is **paused here** for human review before Sentinel-1 historical acquisition or temporal comparability re-evaluation.
