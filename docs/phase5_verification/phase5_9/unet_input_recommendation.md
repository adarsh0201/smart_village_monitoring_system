# Phase 5.9 — U-Net Input Recommendation

- **Recommended Input Channels (41 Channels):**
  - **9 Base Channels:** `VV_db`, `VH_db`, `SAR_CR`, `RelElev`, `TPI`, `Slope`, `NDVI`, `NDWI`, `OpticalValid` (unscaled).
  - **10 Sentinel-2 Bands + 7 Additional Indices:** `B02–B12`, `EVI`, `SAVI`, `NDBI`, `MNDWI`, `BSI`, `NDRE`, `NDMI`.
  - **15 Multi-Season Temporal Channels:** `ndvi_min`, `ndvi_max`, `ndvi_amp`, `ndvi_std`, `ndwi_std`, `evi_std`, `savi_std`, `bsi_mean`, `ndre_mean`, `vv_std`, `vh_std`, `sar_cr_std`, `ndvi_monsoon_minus_pre`, `ndvi_post_minus_monsoon`, `valid_season_count`.
- **Omit 20 Manual Spatial Channels:** U-Net `3×3` encoder convolutions learn spatial context directly.
- **Patch Size & Architecture:** `64×64` patches, lightweight 4-stage U-Net (base width 32), `ignore_index = 255`, `combined` (`moderated_inv_sqrt * temporal_ref`) weighting.
