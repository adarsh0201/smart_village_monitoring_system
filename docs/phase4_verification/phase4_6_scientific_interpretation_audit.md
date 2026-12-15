# Phase 4.6 — Independent Scientific Interpretation Audit

**Audit Timestamp (UTC):** `2026-12-14T00:00:19.007412+00:00`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Artifact Verification (Stage 0):** `116 / 116` Phase 4.5 output GeoTIFFs verified against documented SHA-256 checksums (`0` failed, `0` modified).

---

## 1. Executive Summary

Technical execution in Phase 4.5 achieved `20/20` Sentinel-2 `PASS` and `19/19` Sentinel-1 `PASS` (`1` excluded: `Mandawa ID 3`). However, **scientific interpretation** is more conservative than technical pass status:

- **`CREDIBLE_PATTERN`: 2 / 20** (**Kothariya ID 2**, **Itaunja ID 25**) — aligned single-scene/consistent Sentinel-2 processing, `99.94%–100.0%` valid overlap, `DOY diff = 6d`, high spatial coherence (`neighbor_corr = 0.8615–0.8891`), and `100.0%` aligned Sentinel-1 RTC (`S1` incidence-angle metadata remains `NOT_VERIFIED`).
- **`CONDITIONAL_PATTERN`: 18 / 20** — spatially coherent differences exist, but important methodological or phenological caveats remain (`optical_composite_2026` vs single-scene `2024`, `36`-day intra-window Rabi crop-emergence offset in `Dumri Khas, Bhatkaon, Chainpur, Sonbarsa`, `92.53% < 95%` strict coverage in `Sonbarsa`, high plot-level crop-rotation variance in `Tulsipur`, or `Mandawa` S1 exclusion).
- **`INVESTIGATION_REQUIRED`: 0** | **`INSUFFICIENT_EVIDENCE`: 0**.

**Scientific Scope Guardrail:** None of the observed `ΔNDVI`, `ΔNDWI`, `ΔVV`, `ΔVH`, `ΔCR`, or `ΔRVI` differences establish verified vegetation loss, water volume/groundwater change, agricultural land conversion, or LULC transitions.

---

## 2. Methodology & Deliverables

Strictly read-only audit executed via [phase4_6_scientific_audit.py](file:///C:/Users/bit/.gemini/antigravity/brain/c13cb25f-8199-406f-8a98-2bfa772c7f6f/scratch/phase4_6_scientific_audit.py):
- Source Comparability Table: [phase4_6_source_comparability.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_source_comparability.csv)
- Full Distribution Statistics (`116` product-village rows, `p05`–`p95`): [phase4_6_distribution_statistics.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_distribution_statistics.csv)
- Sensitivity Analysis (`20` villages): [phase4_6_sensitivity_analysis.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_sensitivity_analysis.csv)
- Village-Level Interpretation (`20` villages): [phase4_6_village_interpretation.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_village_interpretation.csv)
- Spatial Findings & Maps (`39` PNGs): [phase4_6_spatial_findings.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_spatial_findings.md) & [maps/](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_audit/maps)
- Complete Audit JSON: [phase4_6_audit_results.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_audit_results.json)

---

## 3. Source Comparability Findings

- **Sentinel-2 Method Asymmetry:** `3` villages (`Kothariya, Mandawa, Itaunja`) compare single-scene/consistent `2026` vs `2024`; `15` villages use `optical_composite_2026` vs single-date `2024`; `2` villages (`Bhadla, Gahmar`) use isolated canonicalized `per_scene_2026`.
- **Sentinel-1 Incidence Angle:** `view:incidence_angle` is unpopulated in Planetary Computer `sentinel-1-rtc` STAC metadata across all `19` villages (`NOT_VERIFIED`), though identical `relative_orbit`, `orbit_state`, `IW VV+VH`, and RTC terrain correction are verified. `18` `2026` DB rows retain legacy `'sentinel-1-grd'` labels for `*_rtc` items.

---

## 4. High-Priority Village Investigations

| Village (ID) | `ΔNDVI` Mean / Med / Std | `neighbor_corr` | `edge/int` | `2024` vs `2026` Dates | Scientific Interpretation & Evidence |
|---|---|---:|---:|---|---|
| **Chainpur (28)** | +0.4663 / +0.4940 / 0.1631 | 0.9076 | 0.967 | `2024-11-30` vs `2026-10-26` | Coherent agricultural fields (`+0.47`), built-up core near `0.0`. Driven by **36-day Rabi crop-phenology offset** (late Nov post-harvest vs late Oct standing crop), not permanent land-cover change. |
| **Dumri Khas (26)** | +0.3954 / +0.4322 / 0.1733 | 0.8637 | 0.879 | `2024-11-30` vs `2026-10-26` | Same `44RQQ` `36`-day crop-calendar offset (`97.53%` positive); `edge_shift = 0.0055`. |
| **Bhatkaon (27)** | +0.3643 / +0.4003 / 0.1692 | 0.7582 | 1.016 | `2024-11-30` vs `2026-10-26` | Same `44RQQ` `36`-day crop-calendar offset (`95.41%` positive, `99.90%` overlap); small `960 px` AOI. |
| **Sonbarsa (29)** | +0.3377 / +0.3687 / 0.1715 | 0.9382 | 1.055 | `2024-11-30` vs `2026-10-26` | Same `36`-day offset, **plus** northeast SCL cloud hole (`92.53%` overlap — **fails strict 95% threshold**). |
| **Parasana (32)** | -0.2970 / -0.3179 / 0.1826 | 0.9278 | 1.081 | `2024-10-22` vs `2026-11-26` | `34`-day reverse offset (`2024` late Oct vs `2026` late Nov): `95.80%` negative `ΔNDVI`, `96.21%` positive `ΔNDWI` (`+0.2576`), coherent field structure. |
| **Piplantri (1)** | -0.2272 / -0.2288 / 0.0697 | 0.8117 | 0.959 | `2024-10-28` vs `2026-11-04` | `6`-day DOY diff (`99.52%` overlap, `99.68%` negative `ΔNDVI`). Spatially uniform vegetation greenness decline between epochs; cannot distinguish rainfall/irrigation timing vs vegetation loss without multi-year baseline. |
| **Tulsipur (34)** | -0.0795 / -0.1078 / 0.2877 | 0.9229 | 0.879 | `2024-10-22` vs `2026-11-26` | Village mean (`-0.0795`) conceals strong opposing field parcels (`p10=-0.4648`, `p90=+0.3400`, `37.15%` pos / `62.85%` neg). Reflects plot-level crop-harvest heterogeneity, not noise. |

---

## 5. Sensitivity Analysis

- **Interior Erosion (1-Pixel Boundary & NoData-Adjacent Removal):** Shifts `ΔNDVI` mean by `0.0001` – `0.0055` across all `20` villages, proving results are **not** driven by boundary/edge artefacts.
- **Strict `95%` Coverage Gate:** `19 / 20` pass; **Sonbarsa (`92.53%`)** is the sole village failing strict `95%`.
- **Composite vs Single-Scene (`optical_composite_2026`):** `|mean_composite - mean_single_scene| = 0.0000` on `11` villages, `0.0083` on **Baidpura**, and `0.0103` on **Ujhiyani** (`<= 0.0103`), confirming minimal compositing bias.

---

## 6. Limitations & Recommended Next Steps

1. **Limitations:** Two-epoch (`2024` vs `2026`) comparisons remain sensitive to `±34–36` day Rabi sowing/harvest offsets (`Chainpur, Dumri Khas, Bhatkaon, Sonbarsa, Parasana`); `S1` incidence angles are `NOT_VERIFIED`; `0/20` villages have validated `2024` LULC predictions.
2. **Next Steps (For Review):** Do not expose raw `ΔNDVI`/`ΔNDWI` as "vegetation loss" or "water change" on dashboards; surface `scientific_interpretation_status` (`CREDIBLE_PATTERN` vs `CONDITIONAL_PATTERN`) and `DOY` offset warnings alongside any future API integration.
