# Phase 4.8D — Scientific Interpretation and Environmental Change Report

**Report Date (UTC):** `2026-12-14`  
**Schema Version:** `1.0.0`  
**Comparison Window:** October–November 2024 (Period A) vs. October–November 2026 (Period B)  
**Scope:** 20 pilot villages (`5` Rajasthan, `15` Uttar Pradesh)

---

## 1. Executive Summary
- **Optical Availability (Sentinel-2 NDVI & NDWI):** `20 / 20` villages (`883,825` common valid pixels total; coverage `92.53%` in Sonbarsa to `100.00%` in Mandawa, Itaunja, and Haswapara).
- **Radar Availability (Sentinel-1 SAR):** `19 / 20` villages (`100.0%` AOI coverage); **Mandawa (`ID 3`)** is explicitly excluded (`1.27%` orbit-136 boundary gap), while its optical NDVI/NDWI comparison remains available.
- **Rajasthan (`n = 5` villages, `383,056` S2 valid px):** Equal-village mean `ΔNDVI = -0.123` vs. pooled-pixel mean `ΔNDVI = -0.076` (pooled median `-0.0593`).
- **Uttar Pradesh (`n = 15` villages, `500,769` S2 valid px):** Equal-village mean `ΔNDVI = 0.0602` vs. pooled-pixel mean `ΔNDVI = -0.0255` (pooled median `-0.0111`). Notice the sign divergence between village-weighted and pixel-pooled means, driven by small positive villages vs. larger negative/mixed villages.
- **All 20 Pilot Villages (`883,825` S2 valid px):** Equal-village mean `ΔNDVI = 0.0144` vs. pooled-pixel mean `ΔNDVI = -0.0474` (pooled median `-0.0362`).
- **Key Caveat:** All reported differences are two-epoch radiometric/spectral index differences between October–November 2024 and October–November 2026. They do not establish crop yield, ecological improvement/degradation, physical water volume, groundwater storage, or confirmed land-cover transitions.

---

## 2. Methodology
- **Native GeoTIFF Source:** Every statistic is computed directly from validated native Phase 4 GeoTIFFs (`float64` accumulators, population `std` with `ddof=0`, NumPy `method="linear"` percentiles `P10/P25/P75/P90`).
- **AOI Denominator:** Rasterized PostGIS `Village.boundary` (`all_touched=False`) on each village's canonical 10 m UTM grid.
- **Descriptive ±0.05 Change Categories:**
  - **Negative:** `Δindex < -0.05`
  - **Near-zero:** `-0.05 <= Δindex <= +0.05`
  - **Positive:** `Δindex > +0.05`
  - All category percentages use `valid_pixel_count` as denominator and are **descriptive index-change categories**, not proven environmental degradation, stability, or improvement.
- **Regional Estimand Separation:** `equal_village` weights each village equally (`1/N`), whereas `pooled_pixel` concatenates all valid pixels in the region. Village medians, standard deviations, and percentiles are never averaged to synthesize pooled statistics.

---

## 3. Regional Findings

### 3.1 Sentinel-2 `ΔNDVI` & `ΔNDWI` Regional Summaries

| Region | Villages | S2 Valid Px | Equal-Village Mean `ΔNDVI` | Pooled Mean `ΔNDVI` | Pooled Median `ΔNDVI` | Pooled Std `ΔNDVI` | Pooled P10 / P90 `ΔNDVI` | Pooled Mean `ΔNDWI` |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| Rajasthan | 5 | 383,056 | -0.123 | -0.076 | -0.0593 | 0.1212 | -0.2392 / 0.0512 | 0.0643 |
| Uttar Pradesh | 15 | 500,769 | 0.0602 | -0.0255 | -0.0111 | 0.2273 | -0.3473 / 0.2243 | 0.0304 |
| All 20 Pilot Villages | 20 | 883,825 | 0.0144 | -0.0474 | -0.0362 | 0.1904 | -0.2817 / 0.1551 | 0.0451 |

### 3.2 Regional `ΔNDVI` Descriptive Category Breakdown (`±0.05` Pooled Pixels)

| Region | Negative (`< -0.05`) | Near-Zero (`|Δ| <= 0.05`) | Positive (`> +0.05`) |
|---|---:|---:|---:|
| Rajasthan | 205,109 (53.55%) | 138,751 (36.22%) | 39,196 (10.23%) |
| Uttar Pradesh | 200,095 (39.96%) | 134,397 (26.84%) | 166,277 (33.2%) |
| All 20 Pilot Villages | 405,204 (45.85%) | 273,148 (30.91%) | 205,473 (23.25%) |

---

## 4. Village-Level Findings (All 20 Pilot Villages)

### 4.1 Optical `NDVI` Epoch & Delta Summary

| ID | Village | State | Valid Px (Cov %) | 2024 Mean | 2026 Mean | Mean `ΔNDVI` | Med `ΔNDVI` | Std | Min / Max | P10 / P90 | Neg / Near-0 / Pos (%) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---|---|---|
| 1 | Piplantri | Rajasthan | 27,180 (99.52%) | 0.5787 | 0.3515 | -0.2272 | -0.2288 | 0.0697 | -0.5666 / 0.1741 | -0.3137 / -0.1421 | 98.94% / 0.95% / 0.11% |
| 2 | Kothariya | Rajasthan | 29,639 (99.94%) | 0.5438 | 0.3346 | -0.2092 | -0.202 | 0.1372 | -0.7666 / 0.4309 | -0.3547 / -0.0569 | 90.93% / 7.16% / 1.91% |
| 3 | Mandawa | Rajasthan | 188,772 (100.0%) | 0.2697 | 0.2325 | -0.0372 | -0.0331 | 0.0964 | -0.7258 / 0.4708 | -0.1578 / 0.0754 | 42.25% / 41.98% / 15.76% |
| 4 | Bhadla | Rajasthan | 68,744 (99.76%) | 0.1732 | 0.1414 | -0.0319 | -0.0228 | 0.1074 | -0.6078 / 0.7227 | -0.1565 / 0.059 | 37.75% / 50.43% / 11.81% |
| 5 | Kuldhara | Rajasthan | 68,721 (99.76%) | 0.2095 | 0.1001 | -0.1094 | -0.088 | 0.1045 | -0.6123 / 0.3244 | -0.2534 / -0.0031 | 66.28% / 32.67% / 1.05% |
| 22 | Gahmar | Uttar Pradesh | 81,484 (98.98%) | 0.4907 | 0.4659 | -0.0248 | -0.0102 | 0.1448 | -0.7158 / 0.8474 | -0.1468 / 0.0858 | 28.33% / 54.0% / 17.67% |
| 23 | Saifai | Uttar Pradesh | 50,877 (99.77%) | 0.3059 | 0.3244 | 0.0185 | 0.0134 | 0.1395 | -0.5852 / 0.5674 | -0.1523 / 0.1979 | 29.12% / 32.52% / 38.37% |
| 24 | Juggaur | Uttar Pradesh | 85,609 (99.99%) | 0.3136 | 0.3943 | 0.0807 | 0.0828 | 0.1198 | -0.5667 / 0.6278 | -0.057 / 0.2187 | 11.03% / 26.72% / 62.25% |
| 25 | Itaunja | Uttar Pradesh | 24,188 (100.0%) | 0.349 | 0.3969 | 0.0479 | 0.0523 | 0.1509 | -0.5609 / 0.6744 | -0.1298 / 0.2111 | 19.08% / 30.13% / 50.79% |
| 26 | Dumri Khas | Uttar Pradesh | 1,986 (98.46%) | 0.2839 | 0.6794 | 0.3954 | 0.4322 | 0.1733 | -0.4835 / 0.7155 | 0.1687 / 0.586 | 1.46% / 2.32% / 96.22% |
| 27 | Bhatkaon | Uttar Pradesh | 959 (99.9%) | 0.2341 | 0.5984 | 0.3643 | 0.4003 | 0.1692 | -0.3411 / 0.7054 | 0.1282 / 0.5375 | 3.23% / 3.13% / 93.64% |
| 28 | Chainpur | Uttar Pradesh | 15,826 (98.69%) | 0.2141 | 0.6804 | 0.4663 | 0.494 | 0.1631 | -0.2504 / 0.8815 | 0.2471 / 0.6511 | 0.44% / 1.64% / 97.92% |
| 29 | Sonbarsa | Uttar Pradesh | 7,225 (92.53%) | 0.1642 | 0.5019 | 0.3377 | 0.3687 | 0.1715 | -0.2222 / 0.7395 | 0.0637 / 0.5482 | 0.83% / 8.0% / 91.17% |
| 30 | Atirajpur | Uttar Pradesh | 31,185 (99.88%) | 0.2933 | 0.2611 | -0.0322 | -0.0281 | 0.1176 | -0.6154 / 0.4884 | -0.1835 / 0.1125 | 42.61% / 34.83% / 22.56% |
| 31 | Baidpura | Uttar Pradesh | 26,957 (99.74%) | 0.391 | 0.319 | -0.072 | -0.0835 | 0.238 | -0.6454 / 0.692 | -0.384 / 0.2446 | 55.61% / 16.43% / 27.96% |
| 32 | Parasana | Uttar Pradesh | 61,172 (99.99%) | 0.5559 | 0.259 | -0.297 | -0.3179 | 0.1826 | -0.7139 / 0.649 | -0.5268 / -0.0577 | 91.09% / 6.89% / 2.02% |
| 33 | Phoolpur | Uttar Pradesh | 23,283 (99.92%) | 0.4305 | 0.3239 | -0.1066 | -0.1135 | 0.2213 | -0.7281 / 0.6704 | -0.3897 / 0.175 | 62.76% / 17.79% / 19.46% |
| 34 | Tulsipur | Uttar Pradesh | 16,877 (99.79%) | 0.4271 | 0.3476 | -0.0795 | -0.1078 | 0.2877 | -0.7512 / 0.7322 | -0.4244 / 0.3299 | 57.16% / 12.14% / 30.7% |
| 35 | Ujhiyani | Uttar Pradesh | 30,663 (99.8%) | 0.4258 | 0.2103 | -0.2156 | -0.177 | 0.1591 | -0.6669 / 0.5165 | -0.4581 / -0.04 | 88.59% / 9.37% / 2.04% |
| 36 | Haswapara | Uttar Pradesh | 42,478 (100.0%) | 0.3092 | 0.3288 | 0.0196 | 0.0085 | 0.1474 | -0.5832 / 0.7403 | -0.1597 / 0.2062 | 29.49% / 33.46% / 37.05% |

### 4.2 Optical `NDWI` Summary & Automated / Human Review Status

| ID | Village | 2024 Mean `NDWI` | 2026 Mean `NDWI` | Mean `ΔNDWI` | Med `ΔNDWI` | Phase 4.6 Status | Phase 4.6.2 Review Status | Visually Inspected |
|---:|---|---:|---:|---:|---:|---|---|---|
| 1 | Piplantri | -0.5668 | -0.4726 | 0.0942 | 0.0974 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 2 | Kothariya | -0.5453 | -0.4507 | 0.0947 | 0.0848 | CREDIBLE_PATTERN | AGREE_VISUALLY_INSPECTED | True |
| 3 | Mandawa | -0.3985 | -0.3359 | 0.0626 | 0.0638 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 4 | Bhadla | -0.2668 | -0.2473 | 0.0195 | 0.0144 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 5 | Kuldhara | -0.3064 | -0.2175 | 0.0889 | 0.0736 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 22 | Gahmar | -0.4537 | -0.4306 | 0.023 | 0.0124 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 23 | Saifai | -0.3314 | -0.3288 | 0.0026 | 0.0043 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 24 | Juggaur | -0.352 | -0.4107 | -0.0587 | -0.062 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 25 | Itaunja | -0.3629 | -0.4224 | -0.0595 | -0.0631 | CREDIBLE_PATTERN | AGREE_VISUALLY_INSPECTED | True |
| 26 | Dumri Khas | -0.335 | -0.6419 | -0.3068 | -0.3372 | CONDITIONAL_PATTERN | AGREE_VISUALLY_INSPECTED | True |
| 27 | Bhatkaon | -0.274 | -0.5853 | -0.3112 | -0.3479 | CONDITIONAL_PATTERN | AGREE_VISUALLY_INSPECTED | True |
| 28 | Chainpur | -0.2704 | -0.6493 | -0.3788 | -0.3968 | CONDITIONAL_PATTERN | AGREE_VISUALLY_INSPECTED | True |
| 29 | Sonbarsa | -0.2367 | -0.5087 | -0.272 | -0.3036 | CONDITIONAL_PATTERN | AGREE_VISUALLY_INSPECTED | True |
| 30 | Atirajpur | -0.3308 | -0.2862 | 0.0446 | 0.0413 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 31 | Baidpura | -0.448 | -0.3599 | 0.0881 | 0.0938 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 32 | Parasana | -0.5595 | -0.3019 | 0.2576 | 0.283 | CONDITIONAL_PATTERN | AGREE_VISUALLY_INSPECTED | True |
| 33 | Phoolpur | -0.4793 | -0.3741 | 0.1051 | 0.1113 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 34 | Tulsipur | -0.4749 | -0.3887 | 0.0863 | 0.1154 | CONDITIONAL_PATTERN | AGREE_NOT_VISUALLY_INSPECTED | False |
| 35 | Ujhiyani | -0.4735 | -0.2571 | 0.2164 | 0.2237 | CONDITIONAL_PATTERN | UNREVIEWED | False |
| 36 | Haswapara | -0.324 | -0.3594 | -0.0355 | -0.0284 | CONDITIONAL_PATTERN | UNREVIEWED | False |

### 4.3 Priority Village Patterns & Review Coverage
- **Automated `CREDIBLE_PATTERN` (`2` villages):** **Kothariya (`ID 2`)** (`ΔNDVI` mean `-0.2092`, visually inspected `AGREE`) and **Itaunja (`ID 25`)** (`ΔNDVI` mean `+0.0479`, mixed field-like patches, visually inspected `AGREE`).
- **Reviewed `CONDITIONAL_PATTERN` (`5` visually inspected):** **Chainpur (`ID 28`, `+0.4663`)**, **Dumri Khas (`ID 26`, `+0.3954`)**, **Bhatkaon (`ID 27`, `+0.3643`, `959` valid px)**, **Sonbarsa (`ID 29`, `+0.3377`, `92.53%` optical coverage with northeastern cloud-masked gap)**, and **Parasana (`ID 32`, `-0.2970`)** — all carry 34–36 day intra-window phenology offsets or spatial/coverage caveats.
- **Agreed Without Visual Inspection (`1` village):** **Tulsipur (`ID 34`)** has `review_status = AGREE_NOT_VISUALLY_INSPECTED` (`visual_inspection_completed = false`); high `ΔNDVI` variability (`std = 0.2877`) warrants caution and must not be represented as a visually inspected map pair.
- **Unreviewed (`12` villages):** Villages `1, 3, 4, 5, 22, 23, 24, 30, 31, 33, 35, 36` have `review_status = UNREVIEWED` (`visual_inspection_completed = false`).

---

## 5. Sentinel-1 SAR Findings (Separate from Optical Indices)
- **Coverage & Exclusion:** `19 / 20` villages have `100.0%` AOI coverage across `ΔVV_dB`, `ΔVH_dB`, `ΔCR_dB`, and `ΔRVI`. **Mandawa (`ID 3`)** is excluded (`excluded_with_reason`: `1.27%` orbit-136 boundary gap); its optical NDVI/NDWI comparison remains valid.
- **Interpretation:** SAR backscatter and cross-ratio differences (`±0.5–1.5 dB`) are sensitive to surface moisture, roughness, and canopy structure; they do not independently prove land-cover, soil-moisture, or agricultural change.

| Region | S1 Villages | S1 Valid Px | Mean `ΔVV_dB` | Mean `ΔVH_dB` | Mean `ΔCR_dB` | Mean `ΔRVI` |
|---|---:|---:|---:|---:|---:|---:|
| Rajasthan | 4 | 194,763 | -0.0702 | -0.9388 | -0.8686 | -0.0946 |
| Uttar Pradesh | 15 | 502,780 | 0.1419 | -0.1135 | -0.2554 | -0.0299 |
| All 20 Pilot Villages | 19 | 697,543 | 0.0827 | -0.344 | -0.4266 | -0.0479 |

---

## 6. Quality, Provenance & Limitations
- **`boa_add_offset_corrected`:** `UNKNOWN` across all 20 villages.
- **Bhadla (`ID 4`) & Gahmar (`ID 22`):** Both use isolated pure `Oct–Nov 2026` canonical inputs (`inputs_2026/`). GeoTIFF-derived `s2_2026_observation_dates` remain `NOT_AVAILABLE`, while `manifest_provenance` preserves `S2A_42RYR_20261028_0_L2A` (`2026-10-28`) and `S2B_44RQP_20261026_0_L2A` (`2026-10-26`).
- **Registry & Boundary Caveats:** All 20 villages retain `registry_status = unverified`; **Kuldhara (`ID 5`)** uses a project-defined mapped analysis area (no established official boundary); **Bhadla (`ID 4`)** uses a synthetic analysis boundary.

### Explicit Scientific Limitations
- Only two comparison periods (October-November 2024 vs October-November 2026); this is not a continuous time series.
- October-November seasonal alignment does not eliminate crop phenology differences.
- Some acquisitions have 34-36-day intra-window day-of-year differences.
- Residual thin cloud/haze and SCL classification uncertainty have not been eliminated.
- Sonbarsa (ID 29) has 92.53% optical coverage and a substantial northeastern NoData/cloud-masked gap.
- BOA_ADD_OFFSET correction status is UNKNOWN across all 20 villages.
- Bhadla (ID 4) uses a synthetic analysis boundary.
- Kuldhara (ID 5) uses a project-defined mapped analysis area; no established official boundary is available.
- Mandawa (ID 3) has no eligible SAR comparison (excluded due to 1.27% orbit-136 boundary gap), while optical data remains available.
- Water index (NDWI) change is not physical water volume or groundwater storage measurement.
- NDVI is not a direct crop-yield, biomass-productivity, or ecological-health diagnosis measurement.
- The 20-village pilot is not a statistically representative sample of Rajasthan or Uttar Pradesh.
- Spatial autocorrelation means adjacent pixels are not independent village samples.
- The +/-0.05 threshold is a descriptive display and summary convention, not a validated ecological significance threshold.

---

## 7. Conclusion & Future Work
- **What the data demonstrates:** Reproducible pixel-wise spectral (`ΔNDVI`, `ΔNDWI`) and radar (`ΔVV_dB`, `ΔVH_dB`, `ΔCR_dB`, `ΔRVI`) differences exist between October–November 2024 and October–November 2026 across the 20 pilot villages (`19` for SAR), with Rajasthan showing negative `ΔNDVI` under both equal-village (`-0.123`) and pooled-pixel (`-0.076`) summaries, and Uttar Pradesh showing divergent signs (`+0.0602` equal-village vs. `-0.0255` pooled-pixel).
- **Patterns meriting investigation:** High-magnitude `ΔNDVI` shifts in `CREDIBLE_PATTERN` villages (`Kothariya`, `Itaunja`) and `CONDITIONAL_PATTERN` UP villages (`Chainpur`, `Dumri Khas`, `Bhatkaon`, `Sonbarsa`, `Parasana`), alongside visual inspection of the `12` unreviewed villages and `Tulsipur`.
- **What cannot be concluded:** Long-term environmental trends, crop-yield/ecological-health outcomes, groundwater/water-volume changes, or state-wide generalizations.
- **Recommended next steps:** Multi-season (annual + Rabi/Kharif) time-series compositing, independent field reference validation, explicit `BOA_ADD_OFFSET` verification at STAC ingestion, and completion of visual review for the remaining 13 villages.

---

## 8. Source Artifact References
- `docs/phase4_verification/phase4_8c/phase4_8c_village_comparison.json`
- `docs/phase4_verification/phase4_8c/phase4_8c_regional_comparison.json`
- `docs/phase4_verification/phase4_8c/phase4_8c_methodology.md`
- `docs/phase4_verification/phase4_6_human_review.json`
- `docs/phase4_verification/change_detection_execution_manifest_4_4.csv`
