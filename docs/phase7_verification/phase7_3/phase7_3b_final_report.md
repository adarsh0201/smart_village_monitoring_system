# Phase 7.3B — U-Net Integration into Environment Analytics Report

## 1. Modified & Created Files

### Created
- [lulcClassPalette.js](file:///c:/Users/bit/Desktop/smart-village-monitor/frontend/src/utils/lulcClassPalette.js): Authoritative 8-class WorldCover color palette (`10..90`, keeping Shrubland `20` and Grassland `30` separate) matching backend `LULC_COLOR_PALETTE`, plus `MODEL_DISPLAY_FALLBACK`, `resolveModelOptionMeta`, and `isLulcAnalyticsMatchingModel`.
- [lulcClassPalette.test.js](file:///c:/Users/bit/Desktop/smart-village-monitor/frontend/src/utils/lulcClassPalette.test.js): Focused unit tests for palette consistency, Phase 6.4 U-Net metrics, and stale model/village guards.

### Modified
- [api.js](file:///c:/Users/bit/Desktop/smart-village-monitor/frontend/src/services/api.js): Added `getAvailableModels`, updated `getVillageLulcAnalytics`, `getVillageEnvironmentLayers`, and `fetchVillageEnvironmentRaster` (`model` passed strictly for `layerId === 'lulc'`, reading `X-Model-Id` response header).
- [App.jsx](file:///c:/Users/bit/Desktop/smart-village-monitor/frontend/src/App.jsx): Added shared authoritative `selectedModelId` state (default `hist_gb_9feat_v2`), `availableModels` fetched from `GET /api/models/` with graceful fallback, and passed selection props to `EnvironmentalAnalytics` (reusable by `VillageMap` in Phase 7.3C).
- [environmentAnalyticsHelpers.js](file:///c:/Users/bit/Desktop/smart-village-monitor/frontend/src/utils/environmentAnalyticsHelpers.js): Updated `ENV_LAYERS.lulc.legend.items` to derive directly from `LULC_CLASS_PALETTE`.
- [EnvironmentalAnalytics.jsx](file:///c:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/analytics/EnvironmentalAnalytics.jsx): Integrated model-specific `lulcState`, `envLayersKey`, and `rasterContextKey` (model-isolated for `lulc` only, leaving `ndvi`, `ndwi`, `sar_vv`, and `sar_vh` unaffected), `AbortController` cancellation, `X-Model-Id` header verification, object URL revocation, and retry support.
- [LandCoverCompositionPanel.jsx](file:///c:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/analytics/LandCoverCompositionPanel.jsx): Added the **Classification Model** selector (`Histogram Gradient Boosting` default vs. `U-Net` experimental), the required U-Net scientific limitation notice, unified 8-class colors across donut chart and class list, explicit area/coverage/NoData breakdown, loading/error/retry states, and the expandable **Model information & limitations** section with verified Phase 6.4 metrics (`75.96%` accuracy, `0.5133` macro F1, `0.3936` mean IoU).

## 2. Actual API Contracts Used
- `GET /api/models/`
- `GET /api/villages/<pk>/analytics/?model=<model_id>`
- `GET /api/satellite/villages/<village_id>/environment-layers/?model=<model_id>`
- `GET /api/satellite/villages/<village_id>/environment-raster/?layer=lulc&model=<model_id>`

## 3. Request Lifecycle Safeguards
- `lulcState` is keyed by `${targetVillageId}:${selectedModelId}` and validated with `isLulcAnalyticsMatchingModel`, so previous-model statistics are never displayed alongside a newly selected model.
- `rasterContextKey` includes `selectedModelId` only when `effectiveLayerId === 'lulc'`, preventing unnecessary refetches of NDVI/NDWI/SAR rasters when switching models.
- `AbortController` cancels in-flight analytics, environment-layers, and raster requests on village or model change, `rasterReqSeqRef` discards out-of-order responses, and `URL.revokeObjectURL` cleans up obsolete blob URLs.
- Missing or unavailable U-Net predictions display an explicit error/unavailable state with a Retry button and never silently fall back to `hist_gb_9feat_v2`.

## 4. Test & Build Results
- **Frontend Helper Tests** (`node --test src/utils/lulcClassPalette.test.js`): **3/3 passed (`0` failed)**.
- **Production Build** (`npm run build`): **PASS** (`✓ built in 1.75s`).
- **Lint** (`npm run lint` / `oxlint`): **PASS** (`0` errors, 3 pre-existing warnings in `VillageMap.jsx`, `Phase4DeltaMap.jsx`, and `ChangeDetection.jsx`).
- **Browser Automation Limitation:** Automated browser verification (`chrome-devtools` MCP / Playwright) is unavailable in this environment; manual browser acceptance on `http://localhost:5173/` across Kothariya, Mandawa, Bhadla, Kuldhara, Chainpur, Parasana, Atirajpur, and Tulsipur is required before Phase 7.3C.

## 5. Deferred Features & Git Preservation
- **Deferred:** Phase 7.3C (GIS Explorer integration) and Phase 7.3D (U-Net confidence/uncertainty overlays).
- **Git & Data Preservation:** No backend modifications, no database migrations, no ML retraining or raster overwrites, and no Git staging, commits, pushes, or merges were performed. Both dev servers remain running.
