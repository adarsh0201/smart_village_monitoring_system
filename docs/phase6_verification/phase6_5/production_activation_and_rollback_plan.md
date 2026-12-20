# Phase 6.5 — Production Activation & Rollback Plan

- **Activation:** Requires explicit user approval after reviewing shadow predictions (`backend/media/experimental_phase6_unet/shadow_predictions/`) and completing independent human reference validation.
- **Rollback:** Instantaneous — `hist_gb_9feat_v2` and `rf_predicted_lulc.tif` remain intact and active; reverting the default model flag restores `hist_gb_9feat_v2` with zero downtime.
