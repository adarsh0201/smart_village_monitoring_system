# Phase 7.3A-R — Backend API Wiring and Scientific Consistency Verification Report

## 1. Modified & Created Files

### Modified
- [model_registry.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/ml/model_registry.py): Added `DEFAULT_MODEL_ID`, `resolve_village_model_raster(village_id, model_id=None)`, `list_public_models()`, and updated `compute_unet_equal_area_stats(village_id)` to delegate to `compute_in_boundary_lulc_breakdown` (`EPSG:6933` equal-area polygon clipping).
- [views.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/villages/views.py): Updated `get_village_lulc_raster_path`, `VillagePredictedMapView`, and `VillageLulcAnalyticsView` to accept `?model=`, return HTTP `400` on unknown models, HTTP `404` / `available: False` on missing predictions without silent fallback, and added `ModelRegistryListView` (`GET /api/models/`).
- [urls.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/villages/urls.py): Registered `path('models/', views.ModelRegistryListView.as_view(), name='model-registry-list')`.
- [environment_raster_renderer.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/satellite/services/environment_raster_renderer.py): Added `InvalidEnvironmentModelError`, `model_id` resolution strictly for `layer_id == "lulc"`, `model_id` isolation in `_RENDER_CACHE` keys, and `model_id` / `raster_url` metadata in `get_village_environment_layers_summary`.
- [views.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/satellite/views.py): Wired `?model=` into `VillageEnvironmentLayersView` and `VillageEnvironmentRasterView` (`400` on unknown model IDs, `X-Model-Id` header on `lulc` PNG responses).
- [frontend_integration_contract.md](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase6_verification/phase6_6/frontend_integration_contract.md): Updated with exact implemented API contracts, schemas, headers, error codes, and caching behavior.

### Created
- [test_phase7_3a_r_model_api.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/villages/test_phase7_3a_r_model_api.py): Automated `APITestCase` suite with synthetic GeoTIFF fixtures.
- [verify_phase7_3a_r_live.py](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/verify_phase7_3a_r_live.py) & [live_verification_results.json](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/live_verification_results.json): Read-only 20-village live `APIClient` verification.

## 2. Exact API Contracts

- `GET /api/models/` — Returns `default_model_id: "hist_gb_9feat_v2"`, `supported_classes` (8 WorldCover classes `10..90`), and `models` (`hist_gb_9feat_v2` as default `BASELINE_PRODUCTION`, `unet_dice_v1` as experimental `CONDITIONAL` with verified Phase 6.4 independent metrics: `accuracy: 0.7596`, `supported_macro_f1: 0.5133`, `supported_mean_iou: 0.3936`).
- `GET /api/villages/<pk>/predicted-map/?model=<model_id>` — Streams RGBA PNG (`X-Model-Id`, `X-Scientific-Validation`); `400` on unknown model; `404` on missing prediction.
- `GET /api/villages/<pk>/analytics/?model=<model_id>` — Computes `EPSG:6933` polygon-clipped equal-area breakdown via `compute_in_boundary_lulc_breakdown`; preserves all existing fields and adds `model_id`, `model_display_name`, `is_default`, `is_experimental`, `scientific_validation`, `area_methodology`, `percentage_denominator`.
- `GET /api/satellite/villages/<village_id>/environment-layers/?model=<model_id>` — Applies `model` strictly to `layers.lulc`; `ndvi`, `ndwi`, `sar_vv`, and `sar_vh` remain model-independent.
- `GET /api/satellite/villages/<village_id>/environment-raster/?layer=lulc&model=<model_id>` — Renders clipped `EPSG:3857` PNG with model-isolated `_RENDER_CACHE` keys and `X-Model-Id` header.

## 3. Automated Test & 20-Village Verification Results

- **`manage.py check`**: `System check identified no issues (0 silenced).`
- **Django Test Suite** (`villages.test_phase7_3a_r_model_api`, `villages.tests`, `satellite.tests`): **37 tests ran, 37 passed (`OK` in `1.319s`)**, 0 failures, 0 errors.
- **Live 20-Village Read-Only Verification** (`verify_phase7_3a_r_live.py`):
  - **20 / 20 pilot villages** returned `available: true` for both `hist_gb_9feat_v2` and `unet_dice_v1`, both using `area_crs: "EPSG:6933"`.
  - Omitted `?model=` matched `?model=hist_gb_9feat_v2` across all 20 villages.
  - Class-wise `hectares` sums reconciled with `classified_in_boundary_ha` within rounding tolerance (`<= 0.01 ha`) across all 20 villages.
  - All 8 detailed check villages (**Kothariya, Mandawa, Bhadla, Kuldhara, Chainpur, Parasana, Atirajpur, Tulsipur**) returned distinct model-specific PNGs, `X-Model-Id: unet_dice_v1`, and identical `ndvi` / `sar_vv` stats across models.
  - Representative `classified_in_boundary_ha` (HGB vs. U-Net): Kothariya `296.8047` vs `296.841` ha; Mandawa `1863.8192` vs `1889.4153` ha; Chainpur `160.1117` vs `160.135` ha; Tulsipur `169.04` vs `169.0423` ha.

## 4. Limitations, Scientific Status & Git Preservation

- **Scientific Validation Status:** `hist_gb_9feat_v2` remains `BASELINE_PRODUCTION` (default); `unet_dice_v1` remains `CONDITIONAL` (metrics measure agreement with ESA WorldCover 2021 on 10 independent sites, not human-verified ground truth).
- **Deferred:** Confidence (`max_prob`), uncertainty, and valid-mask raster endpoints remain deferred to Phase 7.3D; frontend integration remains deferred to Phase 7.3B pending acceptance of this backend contract.
- **Git & Data Safety:** No database migrations, no model retraining, no prediction regeneration, no production raster overwrites, and no Git staging/commits/pushes were performed. Both dev servers remain running.
