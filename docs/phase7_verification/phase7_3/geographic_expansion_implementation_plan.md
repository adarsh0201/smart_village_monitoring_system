# Geographic Expansion Implementation Plan (80 Experimental Analysis Sites)

## 1. Current Boundary & Separation Policy
- **20 Registered Pilot Villages (Rajasthan: 5, Uttar Pradesh: 15):** Stored in PostGIS `villages` table (`GET /api/villages/`), with `registry_status = unverified`, full Sentinel-1/2 scenes, Phase 4.8D temporal change products, HGB (`hist_gb_9feat_v2`), and corrected U-Net (`unet_dice_v1`) predictions.
- **80 Experimental Sites (30 Phase 5 + 50 Phase 6 across 10+ states):** Experimental `1.5 km` / project-defined analysis areas used for model training and evaluation, **not** registered in `villages` and **not** equipped with per-village `SatelliteScene` DB records, HGB rasters, or Phase 4.8D temporal change rasters.

## 2. Why Some Locations Are Unavailable on the Frontend
- Only the **20 registered pilot villages** are exposed by `GET /api/villages/` and selectable across Village Registry, GIS Explorer, Environment Analytics, Change Detection, and Reports.
- The **80 experimental training/evaluation sites** (e.g., sites in Madhya Pradesh, Punjab, Maharashtra, Assam, Odisha, Gujarat, etc.) were intentionally isolated in `backend/media/experimental_phase5_expansion/` and `backend/media/experimental_phase6_expansion/` so unverified experimental sites are not misrepresented as administrative villages.

## 3. Safe Future Integration Plan (Separate Phase)
1. **Schema & Provenance Separation:** Add an explicit `site_classification` field (`"pilot_village"` vs. `"experimental_analysis_site"`) or a separate read-only `/api/experimental-sites/` endpoint so experimental sites are never conflated with administrative villages.
2. **Evaluation Partition Protection:** Keep the **10 sealed independent evaluation sites** (`split == "independent_eval"`) excluded from any user-facing model-tuning or active-learning workflows.
3. **Raster & Inference Readiness:** Run corrected `stride = 32` Gaussian U-Net inference and `EPSG:6933` area calculation for eligible non-sealed sites only after boundary GeoJSONs and `SatelliteScene` metadata are indexed.
4. **UI Disclosure:** Display a prominent `"Experimental Analysis Area — Not an Administrative Village"` badge in GIS Explorer and Environment Analytics whenever an experimental site is viewed.
