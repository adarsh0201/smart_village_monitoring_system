# Phase 6.5 — API & Frontend Compatibility Plan

- **Versioned Model Selection:** Add optional `?model=unet_dice_v1` query parameter to land-cover raster/statistics endpoints while keeping `hist_gb_9feat_v2` as the active default.
- **Backward Compatibility:** Preserve existing `rf_predicted_lulc.tif`, `hist_gb_9feat_v2` metadata, and Phase 4 change-detection contracts unchanged.
- **Frontend:** No frontend changes made in Phase 6.5; `ChangeDetection.jsx` remains untouched.
