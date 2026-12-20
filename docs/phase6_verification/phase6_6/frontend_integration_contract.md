# Phase 6.6 / 7.3A-R — Frontend Integration Contract (Authoritative Backend API)

This document defines the implemented, verified backend API contract for multi-model Land Cover (`hist_gb_9feat_v2` and `unet_dice_v1`) integration in Gram Darpan.

## 1. Model Metadata Endpoint

- **Endpoint:** `GET /api/models/`
- **Behavior:** Read-only; returns `MODEL_REGISTRY` metadata and the 8 supported ESA WorldCover classes (`10, 20, 30, 40, 50, 60, 80, 90`). Never exposes filesystem paths, secrets, or unsupported confidence/uncertainty endpoints.
- **Example Response:**
```json
{
  "default_model_id": "hist_gb_9feat_v2",
  "supported_classes": [
    { "code": 10, "name": "Tree Cover" },
    { "code": 20, "name": "Shrubland" },
    { "code": 30, "name": "Grassland" },
    { "code": 40, "name": "Cropland" },
    { "code": 50, "name": "Built-up" },
    { "code": 60, "name": "Bare / Sparse" },
    { "code": 80, "name": "Water Bodies" },
    { "code": 90, "name": "Herbaceous Wetland" }
  ],
  "models": [
    {
      "model_id": "hist_gb_9feat_v2",
      "display_name": "HistGradientBoosting (9-Feature Production)",
      "architecture": "HistGradientBoostingClassifier (pixel-based)",
      "version": "2.0",
      "is_default": true,
      "is_experimental": false,
      "technical_readiness": "PASS",
      "scientific_validation": "BASELINE_PRODUCTION",
      "training_reference": "ESA WorldCover 2021",
      "features": 9,
      "limitations": "Pixel-based 9-feature production baseline; regional validation varies by state and boundary registry_status remains unverified."
    },
    {
      "model_id": "unet_dice_v1",
      "display_name": "LightweightUNet (41-Channel, CE + Dice)",
      "architecture": "LightweightUNet(in=41, out=8, base_width=32)",
      "version": "1.0-experimental",
      "is_default": false,
      "is_experimental": true,
      "technical_readiness": "PASS",
      "scientific_validation": "CONDITIONAL",
      "training_reference": "ESA WorldCover 2021 (86 dev sites)",
      "evaluation_scope": "10 independent geographic reference sites (Phase 6.4)",
      "features": 41,
      "independent_eval_metrics": {
        "accuracy": 0.7596,
        "supported_macro_f1": 0.5133,
        "supported_mean_iou": 0.3936,
        "reference_dataset": "ESA WorldCover 2021",
        "evaluation_sites": 10
      },
      "limitations": "Metrics measure agreement with ESA WorldCover 2021 on 10 independent sites, not independently verified human ground truth. Shadow inference completed for 20 pilot villages."
    }
  ]
}
```

## 2. Query Parameter & Error Semantics

All model-aware endpoints accept an optional `?model=<model_id>` query parameter:
- **Omitted or empty `?model=`:** Resolves to `hist_gb_9feat_v2` (preserves backward compatibility).
- **`?model=hist_gb_9feat_v2`:** Resolves to the existing production raster (`rf_predicted_lulc.tif` or aligned fallback).
- **`?model=unet_dice_v1`:** Resolves strictly to `unet_dice_v1_predicted_lulc.tif` (no silent fallback to `hist_gb_9feat_v2`).
- **Unknown `?model=<invalid>`:** Returns `HTTP 400 Bad Request` with `{"error": "...", "model_id": "<invalid>"}`.
- **Missing prediction for valid model:** Never falls back to another model; returns `HTTP 404` for raster endpoints or `HTTP 200` with `"available": false` for analytics/summary endpoints.

## 3. Predicted Map Endpoint

- **Endpoint:** `GET /api/villages/<pk>/predicted-map/?model=<model_id>&opacity=<0..1>`
- **Response:** `image/png` RGBA transparent overlay using `LULC_COLOR_PALETTE`.
- **Headers:** `X-Model-Id`, `X-Scientific-Validation`, `Cache-Control: public, max-age=3600`.
- **Errors:** `400` on unknown `model_id`; `404` if raster is missing.

## 4. Village LULC Analytics Endpoint

- **Endpoint:** `GET /api/villages/<pk>/analytics/?model=<model_id>`
- **Area Calculation Methodology:** Both models use `compute_in_boundary_lulc_breakdown` with **EPSG:6933** equal-area projection and village polygon clipping (`geometry_mask(..., all_touched=False)`). NoData (`0`) pixels are excluded from classified-area totals (`classified_in_boundary_ha`) and reported in `nodata_in_boundary_ha`.
- **Percentage Denominator:** `percentage_denominator = "classified_in_boundary_pixels"` (each class percentage is `class_pixels / valid_in_boundary_pixels * 100`).
- **Additive Model Fields:** `model_id`, `model_display_name`, `is_default`, `is_experimental`, `scientific_validation`, `area_methodology`, `percentage_denominator`, `predicted_map_url` (includes `?model=unet_dice_v1` when U-Net is requested).

## 5. Environment Analytics Layer & Raster Endpoints

- **Summary Endpoint:** `GET /api/satellite/villages/<village_id>/environment-layers/?model=<model_id>&scene_id=<id>`
  - `model` applies **strictly** to `layers.lulc`. `ndvi`, `ndwi`, `sar_vv`, and `sar_vh` remain model-independent.
  - `layers.lulc` includes `model_id`, `model_display_name`, `scientific_validation`, `raster_url` (`/api/satellite/villages/<id>/environment-raster/?layer=lulc&model=<model_id>`), `bounds_wgs84_leaflet`, and `stats`.
- **Raster Endpoint:** `GET /api/satellite/villages/<village_id>/environment-raster/?layer=lulc&model=<model_id>&opacity=<0..1>&class_id=<int>`
  - Server-side `_RENDER_CACHE` keys include `(village.id, layer_id, resolved_model_id, raster_path, mtime_ns, opacity_key, class_key)` so cached HGB and U-Net rasters can never collide.
  - Response headers include `X-Model-Id` (for `lulc`), `X-Leaflet-Bounds`, `X-Layer-Id`, `X-Source-CRS`, `X-Rendering-CRS`.

## 6. Deferred Capabilities

- **Phase 7.3D:** U-Net confidence (`max_prob`), uncertainty (`uncertainty`), and valid-data mask (`valid_mask`) raster endpoints and visualizations remain deferred.
