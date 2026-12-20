# Authoritative Boundary Integration & U-Net Context Plan (Phase 7.7A)

## 1. U-Net Spatial Context Strategy (Stage 7)
For all 100 authoritative villages, future satellite acquisition and U-Net inference will follow this pipeline:
1. **Authoritative Village Polygon:** Survey of India `MultiPolygon` (`vlcode` provenance preserved, unsimplified for analytics).
2. **Surrounding Metric Context Buffer:** Proposed `320 m` buffer (half of the `64 × 64` training patch at `10 m` resolution) as an engineering configuration (not an independently validated optimal buffer).
3. **Canonical 10 m Grid:** Align all Sentinel-1, Sentinel-2, and DEM rasters to the buffered extent.
4. **41-Channel Feature Stack:** Construct identical 41 channels without masking pixels outside the administrative polygon prior to inference (keep sensor `valid_mask` separate from administrative boundary mask!).
5. **Frozen Normalization & Sliding-Window Inference:** Load `unet_dice_86_norm_v1.json` and run `stride = 32` 2D Gaussian probability blending.
6. **Post-Inference Clipping & Area Accounting:** Clip final prediction to the authoritative village polygon and compute `EPSG:6933` class areas.

## 2. Database & Registry Integration Plan (Pending Approval)
- **Existing 18 Verified Villages:** Update `boundary_source = "Survey of India (NWDP)"`, `boundary_version = "2025-05-02"`, `registry_status = "verified"`, and store `vlcode` / `dtcode` / `sdcode` metadata without breaking existing `id`s.
- **Bhadla (ID 4) & Kuldhara (ID 5):** Preserve as legacy pilot analysis areas (`registry_status = "unverified"` / `"special_analysis_area"`) rather than deleting them, while registering the 82 new administrative villages.
- **Scientific Dataset Protection:** Keep the 100-site ML dataset (`86` dev, `4` holdout, `10` independent eval) completely separate; the `82` new monitoring villages have `0%` overlap with the ML training/evaluation sites.
