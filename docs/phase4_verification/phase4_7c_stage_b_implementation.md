# Phase 4.7C — Stage B: Server-Side Difference Raster PNG Renderer

**Status:** COMPLETE  
**Branch:** `feature/phase4-scientific-validation`  
**Stash Preserved:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Scope:** Server-side in-memory `EPSG:3857` RGBA PNG renderer only. Zero public HTTP endpoints, pixel-probe APIs, database models, migrations, or frontend changes were made.

---

## 1. Files Created

| File | Purpose |
|---|---|
| [raster_renderer.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/services/raster_renderer.py) | Reusable PNG rendering service (`render_difference_layer_png`), structured `RenderedDifferenceMap` dataclass, explicit exception hierarchy (`LayerExcludedError`, `UnknownVillageOrLayerError`, `RasterUnavailableError`), and thread-safe bounded LRU cache. |
| [test_phase4_stage_b.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/tests/test_phase4_stage_b.py) | Automated Stage B test suite (`4` test methods covering synthetic color/alpha/error behavior, 9 representative villages across all 4 UTM zones and all 6 layers, Mandawa SAR exclusion, and cache hits). |

*(No existing files were modified; pre-existing `backend/change_detection/views.py` modification remains preserved.)*

---

## 2. Renderer Architecture & Reprojection

1. **Controlled Resolution:** Resolves raster paths exclusively via Stage A (`resolve_controlled_raster_path`, `inspect_raster_file`) and reads approved scale/metadata from `visualization_config.py` and `phase4_metadata_service.py`.
2. **In-Memory `EPSG:3857` Reprojection (Phase 4.7B.1 Approach B):**
   - Destination CRS: `EPSG:3857`
   - Resampling: `Resampling.nearest`
   - `src_nodata = -9999.0`, `dst_nodata = -9999.0`
   - `MAX_OUTPUT_DIMENSION = 4096` safety cap (no Phase 4.5 raster exceeds `~459 px`, so native `10 m` detail is preserved).
   - `bounds_epsg3857` and `bounds_wgs84_leaflet` are computed directly from the actual warped `dst_transform` via `rasterio.transform.array_bounds(dst_h, dst_w, dst_transform)`.
3. **Color Mapping & NoData Handling:**
   - Zero (`0.0`) maps strictly to `#f5f5f4` (`(245, 245, 244)`).
   - Negative/positive branches linearly interpolate toward the centralized Stage A endpoint colors and clamp visually at `min_val`/`max_val` without mutating original `float32` GeoTIFFs.
   - `-9999.0`, `NaN`, and non-finite pixels receive `alpha = 0`; valid pixels receive `alpha = round(255 * opacity)`.
   - `clamped_negative_pixels` and `clamped_positive_pixels` are exposed in `RenderedDifferenceMap`; `delta_ndvi` preserves the Phase 4.7B.2 audit clipping statistics (`0.09%` pooled, `0.22%` eq-mean, `Chainpur 2.92%`).
4. **Exclusion & Caching:**
   - `Mandawa (ID 3)` Sentinel-1 layers raise `LayerExcludedError` (`EXCLUDED_WITH_REASON`), while Sentinel-2 layers render normally.
   - Bounded LRU cache (`MAX_CACHE_ENTRIES = 128`) keyed by `(village_id, layer_id, source_sha256, config_sig, RENDERER_VERSION, opacity)`.

---

## 3. Spatial Validation & Performance Measurements

Measured on `delta_ndvi` across `9` representative villages spanning all `4` UTM zones (`EPSG:32642`, `32643`, `32644`, `32645`):

| Village ID & Name | Source CRS | Output `3857` Size | PNG Size | Cold Render | Cached Render | Peak Traced RAM | Max Spatial Displacement |
|---:|---|---:|---:|---:|---:|---:|---:|
| 2 (Kothariya) | `EPSG:32643` | `267×225` | `61.7 KB` | `138.1 ms` | `6.48 ms` | `2.22 MB` | `5.94 m` |
| 4 (Bhadla) | `EPSG:32643` | `308×309` | `125.4 KB` | `62.7 ms` | `6.65 ms` | `3.97 MB` | `5.55 m` |
| 5 (Kuldhara) | `EPSG:32642` | `304×306` | `121.1 KB` | `61.3 ms` | `7.04 ms` | `4.06 MB` | `6.02 m` |
| 22 (Gahmar) | `EPSG:32645` | `459×365` | `161.4 KB` | `74.9 ms` | `6.95 ms` | `5.73 MB` | `4.99 m` |
| 25 (Itaunja) | `EPSG:32644` | `205×212` | `57.2 KB` | `36.4 ms` | `6.10 ms` | `1.65 MB` | `6.03 m` |
| 27 (Bhatkaon) | `EPSG:32644` | `62×34` | `3.2 KB` | `20.1 ms` | `6.29 ms` | `0.19 MB` | `4.98 m` |
| 28 (Chainpur) | `EPSG:32645` | `220×125` | `33.3 KB` | `31.5 ms` | `7.13 ms` | `1.19 MB` | `5.63 m` |
| 29 (Sonbarsa) | `EPSG:32645` | `113×145` | `15.8 KB` | `25.9 ms` | `6.72 ms` | `0.65 MB` | `5.21 m` |
| 32 (Parasana) | `EPSG:32644` | `394×317` | `125.2 KB` | `55.3 ms` | `6.41 ms` | `4.44 MB` | `4.39 m` |

All `9` cases pass the `<= 10 m` spatial alignment target (`4.39 m – 6.03 m`).

---

## 4. Test & Integrity Verification

- `backend\venv\Scripts\python.exe backend\manage.py test change_detection.tests.test_phase4_stage_a change_detection.tests.test_phase4_stage_b -v 2`: **11 tests ran in 3.624s — OK**.
- `backend\venv\Scripts\python.exe backend\manage.py check`: **System check identified no issues (0 silenced).**
- **Phase 4.5 GeoTIFF Integrity:** All `116` GeoTIFFs verified unchanged (`aggregate SHA-256 = a71dbcd5bcdb673d180e2164aa51ce65468518cf7f01403d87cb47d42c1e52da`).
- **Known Limitations:** In-memory cache is per-worker process; HTTP endpoints (Stages C–D) and frontend integration (Stages E–G) are deferred.
