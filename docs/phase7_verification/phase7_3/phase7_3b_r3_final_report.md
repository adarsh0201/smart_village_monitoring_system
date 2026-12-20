# Phase 7.3B-R3 — Corrected U-Net Activation and Frontend Verification Report

## 1. Model Registry Activation & Cache Invalidation
- **Activated Source:** Updated `get_unet_shadow_dir` in [model_registry.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/ml/model_registry.py) to resolve `backend/media/experimental_phase6_unet/corrected_shadow_predictions/village_<id>/`, with `_verify_corrected_provenance` verifying `corrected_prediction_provenance.json` and `unet_dice_86.pt` SHA-256.
- **Preserved Contracts:** `hist_gb_9feat_v2` remains the default model; `unet_dice_v1` remains explicitly experimental (`CONDITIONAL`), with no silent fallback to `shadow_predictions/`.
- **Cache Invalidation:** Restarted the Django backend server (`task-11344` on `127.0.0.1:8001`), clearing `_RENDER_CACHE` and ensuring all cache keys reference the `corrected_shadow_predictions` paths.
- **Rollback Plan:** Revert `get_unet_shadow_dir` in `model_registry.py` to `shadow_predictions` and restart the backend server; the original `shadow_predictions/` directory remains intact.

## 2. Backend Live API Verification (20/20 Pilot Villages)
- **Verification Output:** [corrected_model_activation_verification.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/corrected_model_activation_verification.csv)
- All **20 registered pilot villages** passed live HTTP checks (`http://127.0.0.1:8001/api/`) for `/api/models/`, `/api/villages/<id>/analytics/?model=...`, `/api/villages/<id>/predicted-map/?model=...` (`X-Model-Id: unet_dice_v1`), `EPSG:6933` area reconciliation (`<= 0.01 ha`), and `corrected_shadow_predictions` provenance.
- For all 7 focus villages (**Gahmar, Kothariya, Mandawa, Chainpur, Parasana, Atirajpur, Tulsipur**), `/api/satellite/villages/<id>/environment-raster/?layer=lulc&model=unet_dice_v1` returned `X-Model-Id: unet_dice_v1`, and `ndvi` / `sar_vv` stats remained invariant across models.

## 3. Village Availability Audit & 80-Site Expansion Inventory
- **20 Registered Pilot Villages:** [frontend_village_availability_audit.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/frontend_village_availability_audit.csv) — DB count = `20`, `GET /api/villages/` count = `20` (Rajasthan: `5`, Uttar Pradesh: `15`), all `20` have valid boundaries (`registry_status = unverified`) and both HGB and corrected U-Net predictions.
- **80 Experimental Sites:** [experimental_site_inventory.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/experimental_site_inventory.csv) — 30 Phase 5 expansion sites + 50 Phase 6 expansion sites are isolated experimental analysis areas (not registered in PostGIS `villages` and without frontend exposure).
- **Future Plan:** [geographic_expansion_implementation_plan.md](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/geographic_expansion_implementation_plan.md).

## 4. Scientific Transparency & Deferred Improvement
- **Evaluation Scope:** The Phase 6.4 metrics (`75.96%` accuracy, `0.5133` macro F1, `0.3936` mean IoU) remain the original patch-evaluation agreement metrics against ESA WorldCover 2021; actual full-raster accuracy under corrected `stride = 32` Gaussian inference has not yet been established.
- **Deferred Scientific Recommendation (NoData-Aware Training):** 16 of 86 development sites contained finite `-9999.0` sentinel values in `VV_db`, `VH_db`, `rel_elev`, or `slope` during Phase 6.4 training. In a future retraining phase, sanitize `-9999.0` to `NaN` prior to z-score fitting so normalization statistics reflect valid physical ranges only.

## 5. Automated Test & Build Results
- `manage.py check`: `System check identified no issues (0 silenced).`
- **Backend Regression Suite** (`villages.test_phase7_3b_r2_inference`, `villages.test_phase7_3a_r_model_api`, `villages.tests`, `satellite.tests`): **41/41 passed (`OK` in `2.060s`)**.
- **Frontend Helper Tests** (`node --test src/utils/lulcClassPalette.test.js`): **3/3 passed**.
- **Frontend Build & Lint:** `vite build` **PASS** (`✓ built in 1.90s`); `oxlint` **PASS** (`0` errors, 3 pre-existing warnings).
- **Browser Automation Limitation:** Automated browser tooling (`chrome-devtools` MCP / Playwright) is unavailable in this environment.

## 6. Manual Frontend Verification Checklist (http://localhost:5173/)
Please verify in Environment Analytics → **Land Cover** across **Gahmar, Kothariya, Mandawa, Chainpur, Parasana, Atirajpur, Tulsipur**:
1. Default selection opens with **Histogram Gradient Boosting** (`hist_gb_9feat_v2`).
2. Switching to **U-Net** (`unet_dice_v1`) displays the experimental scientific limitation banner and loads the corrected `stride = 32` raster (for **Gahmar**, verify the artificial 64×64 blocks are gone and the northern Ganga river and central settlement are cleanly resolved).
3. Donut chart, class percentages, and hectares update together with matching 8-class colors.
4. Switching villages preserves the selected model without stale rasters or statistics.
5. Switching back to **NDVI**, **NDWI**, **VV**, or **VH** shows identical measurements regardless of classification model.
