# Phase 4.7C — Stage D: Difference Raster and Native Pixel-Probe API

**Status:** COMPLETE  
**Branch:** `feature/phase4-scientific-validation`  
**Stash Preserved:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Scope:** Read-only PNG difference-map endpoint and native `float32` 1×1 windowed pixel-probe endpoint. Zero database migrations, production DB writes, or frontend changes.

---

## 1. Files Created & Modified

| Action | File | Purpose |
|---|---|---|
| Created | [pixel_probe.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/services/pixel_probe.py) | Native `float32` 1×1 windowed pixel-probe service (`probe_difference_pixel`, `validate_coordinates`). |
| Modified | [phase4_views.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/phase4_views.py) | Added `VillageDeltaMapView` (`GET .../delta-map/`) and `VillageDeltaProbeView` (`GET .../delta-probe/`). |
| Modified | [urls.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/urls.py) | Added `delta-map/` and `delta-probe/` URL routes. |
| Created | [test_phase4_stage_d.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/tests/test_phase4_stage_d.py) | Automated Stage D tests covering PNG rendering, bounds headers, ETag/304, NoData/NaN/outside-raster probe, 1×1 windowing, handle closing, and Mandawa exclusion. |

*(Pre-existing uncommitted modifications in `backend/change_detection/views.py` remain untouched.)*

---

## 2. Endpoint Specifications

### A. Difference Raster PNG Endpoint
- **URL:** `GET /api/change-detection/villages/<int:village_id>/delta-map/?layer=<layer_id>&opacity=<0.0..1.0>`
- **Response:** `200 OK`, `Content-Type: image/png` (lossless RGBA PNG rendered via Stage B `render_difference_layer_png` in `EPSG:3857` with `Resampling.nearest`).
- **Bounds & Caching Headers (exposed via `Access-Control-Expose-Headers`):**
  - `X-Rendering-CRS`: `EPSG:3857`
  - `X-Bounds-EPSG3857`: `[left, bottom, right, top]` in `EPSG:3857`
  - `X-Bounds-WGS84-Leaflet`: `[[south, west], [north, east]]` in `EPSG:4326` (ready for Leaflet `ImageOverlay`)
  - `X-Image-Width`, `X-Image-Height`, `X-Display-Scale`, `X-Renderer-Version`
  - `ETag` (derived from `source_sha256`, display scale, `RENDERER_VERSION`, and `opacity`; supports `If-None-Match` -> `304 Not Modified`) and `Cache-Control: public, max-age=3600`.

### B. Native Pixel-Probe Endpoint
- **URL:** `GET /api/change-detection/villages/<int:village_id>/delta-probe/?layer=<layer_id>&lat=<lat>&lon=<lon>`
- **Methodology:** Validates finite `EPSG:4326` `(lat, lon)`, transforms to native source GeoTIFF CRS (`EPSG:32642/32643/32644/32645`), computes `(row, col)` via `src.index()`, checks bounds, and reads only `Window(col, row, 1, 1)` from the original `float32` GeoTIFF without display clamping.
- **Units:** `unitless index difference` (`delta_ndvi`, `delta_ndwi`, `delta_rvi`) and `dB difference` (`delta_vv_db`, `delta_vh_db`, `delta_cr_db`).
- **NoData / Outside-Raster:** Returns `200 OK` with `source_pixel.valid = false`, `value = null`, and `status = "nodata"` or `"outside_raster"` (never `-9999.0` as a measurement, never samples a neighbor).

---

## 3. Real Tested Examples

1. **Chainpur (ID 28, `delta_ndvi` PNG):**
   - `GET /api/change-detection/villages/28/delta-map/?layer=delta_ndvi` -> `200 OK`, `image/png`, `34,101 bytes`, `X-Rendering-CRS: EPSG:3857`, `X-Bounds-WGS84-Leaflet: [[26.684029, 83.742464], [26.695253, 83.764574]]`, `X-Bounds-EPSG3857: [9322168.445302024, 3084050.481368346, 9324629.738842897, 3085448.9436074784]`.
2. **Parasana (ID 32, `delta_ndwi` PNG):**
   - `GET /api/change-detection/villages/32/delta-map/?layer=delta_ndwi` -> `200 OK`, `image/png`, `133,844 bytes`, `X-Bounds-WGS84-Leaflet: [[26.956792, 79.078589], [26.985305, 79.118352]]`.
3. **Mandawa (ID 3, `delta_vv_db` Exclusion):**
   - `GET /api/change-detection/villages/3/delta-map/?layer=delta_vv_db` -> `409 Conflict`, `{"status": "EXCLUDED_WITH_REASON", "exclusion_reason": "EXCLUDED_WITH_REASON: Sentinel-1 SAR excluded due to 1.27% orbit-136 boundary gap (below >=99% valid-overlap gate)."}` (same `409` on `delta-probe/`).
4. **Chainpur (ID 28, `delta_ndvi` Pixel Probe):**
   - `GET /api/change-detection/villages/28/delta-probe/?layer=delta_ndvi&lat=26.688741&lon=83.753631` -> `200 OK`:
   ```json
   {
     "village_id": 28,
     "layer": "delta_ndvi",
     "coordinates": { "latitude": 26.688741, "longitude": 83.753631, "crs": "EPSG:4326" },
     "source_pixel": {
       "valid": true,
       "status": "ok",
       "value": 0.28532376885414124,
       "row": 69,
       "col": 109,
       "dtype": "float32",
       "crs": "EPSG:32645",
       "nodata": -9999.0
     },
     "interpretation": {
       "comparison": "2026 minus 2024",
       "unit": "unitless index difference",
       "note": "Single-pixel difference between October–November 2026 and October–November 2024 observations; does not represent the entire village or establish environmental causation."
     }
   }
   ```

---

## 4. Error Responses & Validation

- Invalid/missing `layer`, `opacity`, `lat`, or `lon` -> `400 Bad Request`.
- Unknown `village_id` -> `404 Not Found`.
- Excluded Mandawa S1 layer -> `409 Conflict` (`EXCLUDED_WITH_REASON`).
- Missing/corrupt raster -> `503 Service Unavailable` (no stack trace or filesystem paths).
- **Test Results:** `backend\venv\Scripts\python.exe backend\manage.py test change_detection.tests.test_phase4_stage_a change_detection.tests.test_phase4_stage_b change_detection.tests.test_phase4_stage_c change_detection.tests.test_phase4_stage_d -v 2` -> **26 tests ran in 4.630s — OK**; `manage.py check` -> **0 issues**.
- **Phase 4.5 GeoTIFF Integrity:** All `116` GeoTIFFs verified unchanged (`aggregate SHA-256 = a71dbcd5bcdb673d180e2164aa51ce65468518cf7f01403d87cb47d42c1e52da`).
