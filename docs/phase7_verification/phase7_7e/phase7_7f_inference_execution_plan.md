# Phase 7.7F — Inference Execution Plan (Awaiting Approval)

1. **Scope:** Execute `hist_gb_9feat_v2` (for the `87` HGB-ready villages, preserving existing `18` pilot HGB rasters) and `unet_dice_v1` (`stride = 32` Gaussian sliding-window with `unet_dice_86_norm_v1.json`, preserving existing `18` corrected U-Net rasters) across eligible newly registered administrative villages.
2. **DEM Remediation for 4 Partial-DEM Villages (`42, 52, 55, 115`):** Before running inference on those 4 villages, mosaic all intersecting `cop-dem-glo-30` STAC tiles (rather than `search_stac_first`) so `dem_interior_cov_pct` reaches `100%`.
3. **Post-Inference Clipping & Registration:** Clip final predictions to authoritative Survey of India polygons, compute `EPSG:6933` class-area breakdowns, and expose via `model_registry.py` without modifying Bhadla (`4`) or Kuldhara (`5`).
