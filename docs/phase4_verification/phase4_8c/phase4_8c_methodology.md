# Phase 4.8C — Cross-Village Environmental Change Comparison & Regional Methodology

- **Generated (UTC):** `2026-12-14T16:24:53.647492+00:00`
- **Schema Version:** `1.0.0`
- **Villages Included:** `20` (`5` Rajasthan, `15` Uttar Pradesh)
- **Sentinel-1 SAR Included:** `19 / 20` villages (**Mandawa ID 3** excluded: `1.27%` orbit-136 boundary gap)

## 1. Statistical Definitions
- **Native GeoTIFF Source Rule:** All statistics are computed directly from native validated Phase 4 GeoTIFFs using `float64` accumulators (never from rendered PNGs).
- **Population Standard Deviation:** `ddof=0`.
- **Percentiles (`P10`, `P25`, `P75`, `P90`):** NumPy `method="linear"`.
- **Three-Category Change Distribution (`near_zero_threshold = 0.05`):**
  - Negative: `delta < -0.05`
  - Near-zero: `abs(delta) <= 0.05`
  - Positive: `delta > 0.05`
  - *Caveat:* The near-zero threshold is a descriptive display and summary convention, not a universal scientific threshold or proof of no environmental change.

## 2. Regional Aggregation Families (Strictly Separated)
1. **Equal-Village-Weighted (`equal_village_weighted`):** Every included village receives equal weight (`1 / N`). Reports mean, median, std (`ddof=0`), min, and max across village-level means. Not pooled-pixel statistics.
2. **Pooled-Pixel (`pooled_pixel`):** Concatenates all validated pixels across included villages in the region and computes exact pooled mean, median, std (`ddof=0`), min, max, percentiles, and 3-way counts/percentages.

| Region | Villages | S2 Valid Px | Equal-Village Mean `ΔNDVI` | Pooled-Pixel Mean `ΔNDVI` | Pooled-Pixel Median `ΔNDVI` | S1 Villages |
|---|---:|---:|---:|---:|---:|---:|
| Rajasthan | 5 | 383,056 | -0.123 | -0.076 | -0.0593 | 4 |
| Uttar Pradesh | 15 | 500,769 | 0.0602 | -0.0255 | -0.0111 | 15 |
| All Pilot Villages | 20 | 883,825 | 0.0144 | -0.0474 | -0.0362 | 19 |

## 3. Quality, Provenance & Exclusion Conventions
- **Bhadla (ID 4) & Gahmar (ID 22):** Native GeoTIFFs use isolated pure `Oct-Nov 2026` inputs (`inputs_2026/`). GeoTIFF tags omit `SOURCE_SCENE`, so GeoTIFF provenance records `NOT_AVAILABLE` while `manifest_provenance` preserves the Phase 4.4 manifest scene IDs (`S2A_42RYR_20261028_0_L2A`, `S2B_44RQP_20261026_0_L2A`).
- **`boa_add_offset_corrected`:** Explicitly `UNKNOWN` across all 20 villages.
- **Boundary & Coverage Caveats:** All 20 villages have `registry_status = unverified`; Kuldhara (ID 5) uses a project-defined mapped analysis area; Bhadla (ID 4) uses a synthetic analysis boundary; Sonbarsa (ID 29) has `92.53%` optical coverage (`< 95%`); Mandawa (ID 3) is excluded from SAR (`excluded_with_reason`).
- **Human Review Counts:** `2` `CREDIBLE_PATTERN` / `18` `CONDITIONAL_PATTERN`; `7` `AGREE_VISUALLY_INSPECTED`, `1` `AGREE_NOT_VISUALLY_INSPECTED` (Tulsipur ID 34), `12` `UNREVIEWED`.

## 4. Scientific Guardrails
- NDVI and NDWI differences are spectral index differences.
- They do not establish yield, biomass productivity or crop-health diagnosis.
- NDWI does not directly measure water volume or groundwater.
- These two epochs (October-November 2024 vs October-November 2026) do not establish a long-term trend.
- A spectral index difference is not a confirmed LULC transition.
- These are two-period comparisons (October-November 2024 vs October-November 2026), not a continuous time series.
- Positive NDVI delta does not prove increased crop yield or ecological improvement.
- Seasonal phenology and intra-window acquisition timing offsets (up to 34-36 days) affect interpretation.
- Spatially adjacent pixels are autocorrelated and are not independent statistical samples.
- Regional figures summarize selected pilot villages only, not statistically representative state-wide estimates.
- Pooled-pixel statistics can be dominated by large-area villages (e.g., Mandawa in Rajasthan; Juggaur/Gahmar/Parasana in Uttar Pradesh).
