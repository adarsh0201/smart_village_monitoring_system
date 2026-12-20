# Phase 7.3B-R — U-Net Spatial Prediction Quality Audit

## 1. Affected Village & Raster Verification (Stage 1)
- **Reported Coordinates:** `25.53222° N, 83.77237° E`
- **Identified Village:** **Gahmar** (`village_id = 22`, Ghazipur, Uttar Pradesh; nearest village centroid `5.247 km` from the Ganga river edge coordinate).
- **Source Raster Inspection:** The rectangular built-up, water, and grassland blocks exist directly inside the original GeoTIFF (`backend/media/experimental_phase6_unet/shadow_predictions/village_22/unet_dice_v1_predicted_lulc.tif`, shape `353 × 452`), **not** introduced by API rendering (`environment_raster_renderer.py`) or frontend Leaflet display.

## 2. Patch Inference & Reconstruction Audit (Stage 2)
Inspecting [unet_inference_service.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/ml/experiments/phase6/unet_inference_service.py#L40-L76) and [run_phase6_4.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/ml/experiments/phase6/run_phase6_4.py):
- **Training Patch Size / Stride:** `64 × 64` patches with `stride = 32` (`50%` overlap).
- **Shadow Inference Patch Size / Stride:** `64 × 64` **non-overlapping** tiles (`stride = 64`, `0%` overlap) with `np.pad(..., constant_values=np.nan)` on right/bottom edges (`NaN` converted to `0.0` after normalization).
- **Patch-Grid Alignment (Gahmar, ID 22):**
  - Tile-boundary class discontinuity rate: **38.22%** (`1,808 / 4,731` tile-edge pairs).
  - Interior class discontinuity rate: **3.09%** (`9,691 / 313,576` interior pairs).
  - **Edge-to-Interior Discontinuity Ratio: `12.37×`**.
  - Diagnostic overlay: [gahmar_unet_patch_grid_64x64.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_unet_patch_grid_64x64.png) shows every rectangular Built-up (red), Water (blue), and Grassland (yellow) block aligns directly with the `64 × 64` inference tile grid.

## 3. Training vs. Shadow Inference Feature & Normalization Parity (Stage 3)
Comparing [run_phase6_4.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/ml/experiments/phase6/run_phase6_4.py#L105-L128) against [run_phase6_5.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/ml/experiments/phase6/run_phase6_5.py#L44-L68):
- **CRITICAL Normalization Mismatch:** `fit_frozen_unet` in `run_phase6_4.py` trained `unet_dice_86.pt` using per-channel z-score normalization (`(x - mean) / std`) computed across the 86 development sites, **but saved only `model.state_dict()`** (`unet_dice_86.pt`) without saving `mean` and `std`.
- `run_phase6_5.py` then ran shadow inference with **`mean = np.zeros(41)` and `std = np.ones(41)`**, feeding unnormalized raw values into a network trained on standardized inputs:
  - Example channel discrepancies (`train_mean` / `train_std` vs. `0.0` / `1.0` used in shadow inference):
    - `VV_db`: `-578.4734` / `2315.0779`
    - `VH_db`: `-584.5407` / `2313.5854`
    - `SAR_CR`: `-6.0673` / `3.4161`
    - `rel_elev`: `-1542.9235` / `4205.1035`
    - `slope`: `-1937.9022` / `3955.3740`
    - `NDVI`: `0.3216` / `0.2749`
    - `NDWI`: `-0.3461` / `0.2709`
    - `B02`: `0.0757` / `0.0358`
  - *(Secondary observation: large negative `train_mean` / `train_std` on `VV_db`, `VH_db`, `rel_elev`, and `slope` indicate some 86-site rasters contained finite `-9999.0` sentinel NoData values during `fit_frozen_unet`.)*
- **Feature Parity:** All 41 channel names and ordering match (`[vv, vh, cr, re, tp, sl, ndvi, ndwi, opt_v] + SPECTRAL_BAND_ORDER + ADDITIONAL_INDEX_ORDER + TEMPORAL_FEATURE_NAMES`), with `tp = 0.0` for the 20 pilot villages in both `load_86_dev_sites` and `run_phase6_5.py`.

## 4. Class Decoding Verification (Stage 4)
- **Verified Consistent:** `WORLDCOVER_TO_SEG` (`{10:0, 20:1, 30:2, 40:3, 50:4, 60:5, 80:6, 90:7}`) in `unet_dataset.py`, `SEG_TO_WORLDCOVER` in `unet_inference_service.py`, `LULC_COLOR_PALETTE` in `villages/views.py`, and `LULC_CLASS_PALETTE` in `lulcClassPalette.js` are 100% aligned. **No class decoding or color-mapping defect exists.**

## 5. Spatial Diagnostic Visualizations (Stage 5)
Generated for Gahmar (ID 22) under [diagnostics_gahmar/](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/):
- [gahmar_s2_rgb.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_s2_rgb.png), [gahmar_ndvi.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_ndvi.png), [gahmar_ndwi.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_ndwi.png)
- [gahmar_hgb_pred.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_hgb_pred.png), [gahmar_worldcover_ref.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_worldcover_ref.png)
- [gahmar_unet_pred.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_unet_pred.png), [gahmar_unet_patch_grid_64x64.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_unet_patch_grid_64x64.png)
- [gahmar_unet_max_prob.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_unet_max_prob.png), [gahmar_unet_uncertainty.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_unet_uncertainty.png), [gahmar_unet_valid_mask.png](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_3/diagnostics_gahmar/gahmar_unet_valid_mask.png)

In Gahmar's northern Ganga river channel (clearly visible as Permanent Water in `gahmar_worldcover_ref.png` and `gahmar_hgb_pred.png`), the unnormalized U-Net shadow prediction misclassified the river into rectangular Built-up, Shrubland, Cropland, and Grassland tiles.

## 6. All-20-Village Screening (Stage 6)
The issue is **systematic across all 18 villages larger than a single `64 × 64` tile** (Dumri Khas `56×64` and Bhatkaon `33×61` fit inside 1 tile and therefore have `0` tile edges):

| ID | Village | State | Cropland % | Built-up % | Water % | Mean Max Prob | HGB Agree % | Edge/Interior Ratio |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 1 | Piplantri | Rajasthan | 38.46 | 24.35 | 8.61 | 0.4844 | 1.22 | **7.80×** |
| 2 | Kothariya | Rajasthan | 30.56 | 20.02 | 19.49 | 0.4451 | 0.61 | **10.34×** |
| 3 | Mandawa | Rajasthan | 90.20 | 9.67 | 0.00 | 0.8128 | 13.28 | **15.24×** |
| 4 | Bhadla | Rajasthan | 62.61 | 8.91 | 0.57 | 0.5800 | 11.90 | **4.07×** |
| 5 | Kuldhara | Rajasthan | 62.36 | 11.82 | 0.52 | 0.5852 | 3.70 | **3.41×** |
| 22 | Gahmar | Uttar Pradesh | 36.80 | 12.90 | 19.95 | 0.4733 | 22.22 | **12.37×** |
| 23 | Saifai | Uttar Pradesh | 37.66 | 2.95 | 44.53 | 0.6769 | 35.49 | **17.13×** |
| 24 | Juggaur | Uttar Pradesh | 60.11 | 5.34 | 14.50 | 0.5777 | 20.13 | **11.52×** |
| 25 | Itaunja | Uttar Pradesh | 44.90 | 10.41 | 8.94 | 0.4627 | 24.29 | **7.15×** |
| 26 | Dumri Khas | Uttar Pradesh | 55.25 | 0.00 | 0.03 | 0.4804 | 40.58 | N/A (1 tile) |
| 27 | Bhatkaon | Uttar Pradesh | 40.54 | 0.55 | 0.00 | 0.4541 | 33.59 | N/A (1 tile) |
| 28 | Chainpur | Uttar Pradesh | 46.81 | 12.81 | 0.05 | 0.4236 | 51.48 | **2.41×** |
| 29 | Sonbarsa | Uttar Pradesh | 38.91 | 0.76 | 0.03 | 0.4751 | 46.30 | **5.11×** |
| 30 | Atirajpur | Uttar Pradesh | 28.73 | 1.25 | 26.62 | 0.5878 | 45.89 | **13.58×** |
| 31 | Baidpura | Uttar Pradesh | 39.06 | 3.04 | 37.05 | 0.6418 | 61.31 | **15.06×** |
| 32 | Parasana | Uttar Pradesh | 39.90 | 11.38 | 17.15 | 0.4918 | 58.61 | **11.78×** |
| 33 | Phoolpur | Uttar Pradesh | 39.70 | 10.73 | 14.06 | 0.4697 | 38.98 | **3.42×** |
| 34 | Tulsipur | Uttar Pradesh | 39.18 | 12.39 | 12.12 | 0.4777 | 57.93 | **8.48×** |
| 35 | Ujhiyani | Uttar Pradesh | 37.01 | 0.50 | 32.60 | 0.6340 | 57.41 | **14.58×** |
| 36 | Haswapara | Uttar Pradesh | 40.35 | 12.24 | 23.73 | 0.4831 | 44.97 | **16.96×** |

## 7. Root Cause Assessment & Recommended Remediation (Stage 7)

### Classifications
1. **Confirmed Preprocessing Mismatch (Primary Root Cause):** `run_phase6_5.py` passed `mean = zeros(41), std = ones(41)` instead of the 86-site training `mean` and `std` used by `fit_frozen_unet` in `run_phase6_4.py` (which were never persisted alongside `unet_dice_86.pt`). This caused severe distribution shift, river/settlement misclassification, and erratic per-tile predictions.
2. **Confirmed Inference Implementation Defect (Primary Spatial Seam Cause):** `predict_full_raster_tiled` in `unet_inference_service.py` uses non-overlapping `64 × 64` tiles (`stride = 64`) with zero-padding at edges and no probability blending, producing `2.41×–17.13×` discontinuity spikes along tile boundaries.
3. **Class Decoding Defect:** **Ruled out** — `WORLDCOVER_TO_SEG`, `SEG_TO_WORLDCOVER`, `LULC_COLOR_PALETTE`, and `LULC_CLASS_PALETTE` are consistent.
4. **Rendering / Frontend Defect:** **Ruled out** — artifacts are present in the raw GeoTIFFs on disk.

### Recommended Remediation (Priority Order — Awaiting Approval)
1. **Persist & Restore Exact Training Normalization (`mean`, `std`):** Extract and save the exact 41-channel `mean` and `std` from the frozen 86-dev-site training pipeline (`run_phase6_4.py`) into a companion metadata JSON (`unet_dice_86_norm.json`) and load it in `run_phase6_5.py` / `unet_inference_service.py` (without retraining the model!).
2. **Overlapping Sliding-Window Inference with Probability Blending:** Replace non-overlapping `stride = 64` tiling in `predict_full_raster_tiled` with overlapping sliding-window inference (e.g. `tile_size = 64`, `stride = 16` or `32`) and 2D cosine/Hann or Gaussian spatial window weighting on the softmax probabilities before `argmax`, plus reflection padding at raster edges.
3. **Regenerate Shadow Predictions & Re-verify:** Re-run Phase 6.5 shadow inference for all 20 pilot villages, verify that Gahmar's Ganga river and settlements are cleanly resolved and `edge_to_interior_ratio` drops near `1.0×`, before resuming Phase 7.3C.
