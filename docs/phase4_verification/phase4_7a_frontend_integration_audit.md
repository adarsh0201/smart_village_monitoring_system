# Phase 4.7A — Frontend Integration Feasibility and Architecture Audit

**Status:** COMPLETE (Strictly Read-Only Audit & Integration Design)  
**Branch:** `feature/phase4-scientific-validation`  
**Stash Preserved:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Scope:** Architecture audit and integration design only. Zero frontend, backend, API, database, raster, or migration changes were made.

---

## 1. Executive Summary

The Smart Village Monitoring System already has a working React + Leaflet WebGIS frontend (`frontend/src/`) and Django REST Framework backend (`backend/`) that serve raster-derived LULC overlays as transparent PNGs (`GET /api/villages/<id>/predicted-map/`) paired with WGS 84 bounding boxes and analytical metadata (`GET /api/villages/<id>/analytics/`, `GET /api/change-detection/villages/<id>/`).

Integrating the validated **Phase 4.5** difference rasters (`116` GeoTIFFs across `20` Sentinel-2 villages and `19` Sentinel-1 villages, plus `4` isolated canonical 2026 inputs), **Phase 4.6** scientific interpretation classifications (`2` `CREDIBLE_PATTERN`, `18` `CONDITIONAL_PATTERN`, `39` multi-panel PNG maps), and **Phase 4.6.2** human-review records (`8` `AGREE` — `7` `AGREE_VISUALLY_INSPECTED`, `1` `Tulsipur ID 34` `AGREE_NOT_VISUALLY_INSPECTED`, `12` unreviewed) is **feasible with low architectural friction** by extending the existing server-side PNG overlay + JSON metadata pattern.

---

## 2. Preservation & Baseline Verification

Verified before and during this audit:
- **Git Branch:** `feature/phase4-scientific-validation`
- **Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development` (intact)
- **Phase 4.5 Outputs (`backend/media/satellite/change_detection/`):** `120` GeoTIFFs intact (`116` difference GeoTIFFs: `20` S2 `delta_ndvi.tif`/`delta_ndwi.tif` + `19` S1 `delta_vv_db.tif`/`delta_vh_db.tif`/`delta_cr_db.tif`/`delta_rvi.tif`; `Mandawa ID 3` S1 `EXCLUDED_WITH_REASON`; plus `4` isolated 2026 canonical inputs for `Bhadla ID 4` and `Gahmar ID 22`).
- **Phase 4.6 Outputs (`docs/phase4_verification/phase4_6_audit/maps/`):** `39` multi-panel PNG maps intact; `phase4_6_village_interpretation.csv` and `phase4_6_sensitivity_analysis.csv` untouched.
- **Phase 4.6.2 Outputs:** `phase4_6_human_review.{md,csv,json}` untouched.

---

## 3. Existing Frontend Architecture Audit

### 3.1 Core Stack (`frontend/package.json`)
- **UI Framework:** `react ^19.3.1`, `lucide-react ^1.70.0`, `@tailwindcss/vite ^4.3.5`, `vite ^8.3.6`, `oxlint ^1.90.0`
- **HTTP Client:** `axios ^1.21.0` (`frontend/src/services/api.js`, `baseURL: 'http://127.0.0.1:8001/api/'`, `timeout: 15000`)
- **Mapping:** `leaflet ^1.9.4`, `react-leaflet ^5.0.0`
- **Client-Side GeoTIFF Support:** **None installed** (no `geotiff`, `georaster`, or `georaster-layer-for-leaflet` in `package.json`).

### 3.2 Routing & Layout
- `frontend/src/App.jsx`: Mounts routes `landing` (`LandingPage`), `villages` (`VillageRegistry`), `gis` (`VillageMap`), `satellite` (`SatellitePage`), `analytics` (`EnvironmentalAnalytics`), `change` (`ChangeDetection`), and `reports` (`Reports`) inside `AppLayout`.
- `frontend/src/components/layout/AppLayout.jsx`: Renders `Sidebar`, `Topbar` (with global village selector, connection status, and refresh), `#main-workspace`, and institutional footer (`EPSG:4326 (WGS 84)`).
- **Responsive Breakpoints (`frontend/src/styles/layout.css` & `components.css`):**
  - `@media (max-width: 1024px)` (`layout.css:508`): reduces `.page-workspace` padding (`22px`).
  - `@media (max-width: 768px)` (`layout.css:514`): collapses `.app-sidebar` off-canvas with `.sidebar-overlay.active` drawer scrim and `.btn-mobile-menu`.
  - `@media (max-width: 980px)` (`components.css:540`): responsive component grid adjustments.

### 3.3 Map, Inspector, Change Detection & Reporting Components
- **`frontend/src/components/gis/VillageMap.jsx`:**
  - Uses `MapContainer`, `LayersControl` (OSM, Esri World Imagery, CartoDB Positron, and `AI LULC` `ImageOverlay` via `getVillagePredictedMapUrl`), PostGIS `GeoJSON` village boundaries, `Marker`/`Popup` with `areaSemantics.js`, and floating `.map-legend` / AI LULC legend.
- **`frontend/src/components/gis/SpatialInspector.jsx`:**
  - Right-side inspector showing coordinates (`EPSG:4326`), area semantics (`areaSemantics.js`), registry provenance (`registryStatus.js`, LGD code, boundary source/version), and exploratory 10 m LULC breakdown.
- **`frontend/src/components/change-detection/ChangeDetection.jsx`:**
  - Calls `getVillageChangeDetection(targetVillageId)` (`GET /api/change-detection/villages/<id>/`).
  - Displays three strictly separated sections:
    1. `Observed Temporal Change` (`observed_temporal_change` — bi-temporal S2 NDVI/NDWI comparison with `reliable_long_term_change`, `reliability_status`, overlap pixels, alignment, and masking checks).
    2. `LULC Transition Analysis` (`lulc_transition_analysis` — currently `single_period_only`).
    3. `Reference Classification Disagreement` (`reference_classification_disagreement` — ESA WorldCover 2021 vs ML prediction with explicit `NOT Temporal Change` badge).
  - Also contains a `Bi-Temporal Observation Granule Selection` panel (`T1` vs `T2` S2 scene selectors), formulas card (`Phase 5 Standby`), and `Rajasthan Environmental Change Typology` threshold table.
  - **Gap:** Currently has **no Leaflet map view**, **no Sentinel-1 SAR (`ΔVV_dB`, `ΔVH_dB`, `ΔCR_dB`, `ΔRVI`) display**, **no Phase 4.5 raster overlay**, and **no Phase 4.6 / 4.6.2 scientific classification or human-review badges**.
- **`frontend/src/components/analytics/LulcAnalyticsDashboard.jsx`:**
  - Uses `MapContainer` + `ImageOverlay` for predicted LULC raster and KPI cards.
- **`frontend/src/components/reports/Reports.jsx`:**
  - Village dossier view consuming `getVillageMonitoringReport` (`GET /api/reports/villages/<id>/`) and `getVillageReportCsvUrl` (`?export=csv`).

---

## 4. Backend & Artifact Readiness Audit

### 4.1 Django Configuration (`backend/config/settings.py` & `urls.py`)
- **CORS (`settings.py:171-174`):** `CORS_ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]` (handled via `corsheaders.middleware.CorsMiddleware`).
- **Media (`settings.py:163-164`, `urls.py:34-35`):** `MEDIA_URL = 'media/'`, `MEDIA_ROOT = BASE_DIR / 'media'`, served in `DEBUG = True` via `static(...)`.
- **Existing API Routes (`urls.py:25-32`):**
  - `api/` -> `villages.urls`
  - `api/satellite/` -> `satellite.urls`
  - `api/change-detection/villages/<int:pk>/` -> `VillageChangeDetectionView`
  - `api/reports/villages/<int:pk>/` -> `VillageMonitoringReportView`

### 4.2 Existing Raster-Serving & Change-Detection Patterns
- **`backend/villages/views.py` (`VillagePredictedMapView`, L122-175):**
  - Reads GeoTIFF via `rasterio`, maps values to an `RGBA` `uint8` array, supports `?opacity=`, encodes via `PIL.Image` to `image/png` with `Cache-Control: public, max-age=3600`, and streams directly for Leaflet `ImageOverlay`.
- **`backend/villages/views.py` (`VillageLulcAnalyticsView`, L465-553):**
  - Computes in-boundary EPSG:6933 areas, returns `bounds` in WGS 84 for Leaflet `ImageOverlay`, `predicted_map_url`, and `data_quality` / `spatial_coverage`.
- **`backend/change_detection/views.py` (`analyze_village_change_and_disagreement`, L231-469):**
  - Enforces projected CRS (`ValueError` -> `invalid_or_geographic_crs`), excludes `-9999.0` and non-finite pixels, checks alignment (`crs`, `shape`, `transform.almost_equals`), enforces `MINIMUM_VALID_OVERLAP_PCT` and `MINIMUM_MAPPING_UNIT_PIXELS`, and separates `observed_temporal_change`, `lulc_transition_analysis`, and `reference_classification_disagreement`.

### 4.3 Phase 4.5 / 4.6 / 4.6.2 Artifact Characteristics
- **Difference GeoTIFFs (`backend/media/satellite/change_detection/village_<id>/`):**
  - `s2_2024_2026/{delta_ndvi.tif, delta_ndwi.tif}` (`20` villages)
  - `s1_2024_2026/{delta_vv_db.tif, delta_vh_db.tif, delta_cr_db.tif, delta_rvi.tif}` (`19` villages; `Mandawa ID 3` excluded)
  - All are `float32` on canonical 10 m UTM grids (`EPSG:32642/32643/32644/32645`), `nodata = -9999.0`, dimensions `33×61` to `528×657` pixels.
- **Note on Raw Media Serving:** Direct client fetching of `float32` UTM GeoTIFFs from `/media/` would require client-side UTM-to-WGS84 reprojection and GeoTIFF parsing (`geotiff.js`/`georaster` + `proj4`), neither of which is installed.

---

## 5. Raster Rendering Architecture Recommendation

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **A. Server-Side PNG Streaming + Metadata/Probe API** (extending `VillagePredictedMapView`) | Zero new npm dependencies; consistent diverging colormaps & transparent NoData; exact server-side `-9999.0` masking; fast small PNGs (`33×61` to `528×657`); works directly with existing `react-leaflet` `ImageOverlay` | Pixel hover values require either a lightweight probe endpoint or quantized grid JSON | **Recommended** |
| **B. Client-Side GeoTIFF Parsing (`georaster` / `geotiff.js`)** | Native client-side pixel hover & dynamic colormap | Requires adding `geotiff`, `georaster`, `proj4`; heavy bundle; client-side UTM->WebMercator/WGS84 warping; exposes raw `-9999.0` handling to browser | Not recommended for Phase 4.7B |

**Recommended Architecture:** Use **Option A** — render transparent RGBA PNGs on the Django backend (warped or bounded in WGS 84 for `ImageOverlay`, with `nodata = -9999.0` and non-finite pixels rendered at `alpha = 0`), paired with a structured JSON summary endpoint and an optional lightweight `GET` pixel-probe endpoint (`?lat=&lng=&layer=`) for hover/click telemetry.

---

## 6. Proposed Illustrative API Contract (ILLUSTRATIVE ONLY — NOT IMPLEMENTED)

> [!NOTE]
> The endpoints and JSON schemas below are **illustrative design specifications only**. None of these endpoints exist in `backend/` today.

### 6.1 `GET /api/change-detection/villages/<id>/phase4-summary/` (Illustrative)
Returns Phase 4.5 metrics, Phase 4.6 scientific interpretation, Phase 4.6.2 human review record, and available overlay metadata:
```json
{
  "village_id": 2,
  "village_name": "Kothariya",
  "comparison_design": {
    "epoch_t1": "Oct-Nov 2024",
    "epoch_t2": "Oct-Nov 2026",
    "two_period_only": true,
    "limitation": "Represents difference between two Oct-Nov snapshots only; not a continuous multi-year trend."
  },
  "bounds_wgs84": [[24.891, 73.792], [24.925, 73.835]],
  "layers": {
    "delta_ndvi": { "available": true, "unit": "index", "min": -0.42, "max": 0.48, "mean": 0.081, "valid_pct": 99.4, "map_url": "/api/change-detection/villages/2/delta-map/?layer=delta_ndvi" },
    "delta_ndwi": { "available": true, "unit": "index", "min": -0.35, "max": 0.31, "mean": 0.012, "valid_pct": 99.4, "map_url": "/api/change-detection/villages/2/delta-map/?layer=delta_ndwi" },
    "delta_vv_db": { "available": true, "unit": "dB", "min": -6.2, "max": 5.9, "mean": 0.45, "valid_pct": 100.0, "map_url": "/api/change-detection/villages/2/delta-map/?layer=delta_vv_db" },
    "delta_vh_db": { "available": true, "unit": "dB", "min": -7.1, "max": 6.4, "mean": 0.61, "valid_pct": 100.0, "map_url": "/api/change-detection/villages/2/delta-map/?layer=delta_vh_db" },
    "delta_cr_db": { "available": true, "unit": "dB", "min": -5.0, "max": 4.8, "mean": 0.16, "valid_pct": 100.0, "map_url": "/api/change-detection/villages/2/delta-map/?layer=delta_cr_db" },
    "delta_rvi": { "available": true, "unit": "index", "min": -0.55, "max": 0.58, "mean": 0.04, "valid_pct": 100.0, "map_url": "/api/change-detection/villages/2/delta-map/?layer=delta_rvi" }
  },
  "s1_status": { "available": true, "exclusion_reason": null },
  "scientific_interpretation": {
    "classification": "CREDIBLE_PATTERN",
    "evidence_source": "Phase 4.6 Automated Scientific Audit",
    "caveats": ["Single bi-temporal pair (Oct-Nov 2024 vs Oct-Nov 2026); field verification recommended for causal attribution."]
  },
  "human_review": {
    "reviewed": true,
    "decision": "AGREE",
    "inspection_status": "AGREE_VISUALLY_INSPECTED",
    "notes": "Confirmed coherent vegetation/backscatter pattern in priority visual review."
  }
}
```
For `Mandawa (ID 3)`, `s1_status` returns `{ "available": false, "exclusion_reason": "EXCLUDED_WITH_REASON" }` and the 4 S1 layers return `"available": false`.

### 6.2 `GET /api/change-detection/villages/<id>/delta-map/?layer=<layer>&opacity=0.85` (Illustrative)
- Streams transparent RGBA `image/png` (`nodata = -9999.0` -> `alpha = 0`), styled with the diverging symmetric colormap specified in Section 7.

### 6.3 `GET /api/change-detection/villages/<id>/delta-probe/?layer=<layer>&lat=<lat>&lng=<lng>` (Illustrative)
- Transforms `(lat, lng)` from `EPSG:4326` to the village's canonical UTM CRS, samples the single nearest pixel, and returns `{ "valid": true, "value": 0.142, "unit": "index" }` or `{ "valid": false, "status": "NoData" }` when `-9999.0` or out-of-bounds.

---

## 7. Scientific Legend, Color Scale, Zero/NoData, Hover & Warning Specs

All 6 difference layers MUST use **symmetric diverging colormaps centered strictly on `0`** (neutral off-white/light gray `#f5f5f4` at `0.0` so zero difference is never misread as positive or negative change) and **transparent NoData** (`-9999.0` / `NaN` never rendered as `0`):

| Layer | Formula (`2026 − 2024`) | Unit | Symmetric Display Range | Negative Pole Color | Zero Center | Positive Pole Color | Mandatory Warning / Caveat |
|---|---|---|---|---|---|---|---|
| `ΔNDVI` | `NDVI_2026 - NDVI_2024` | index | `[-0.50, +0.50]` | `#b45309` (Amber/Brown) | `#f5f5f4` | `#15803d` (Forest Green) | Spectral greenness shift ≠ verified crop/tree-cover conversion without ground truth. |
| `ΔNDWI` | `NDWI_2026 - NDWI_2024` | index | `[-0.50, +0.50]` | `#c2410c` (Burnt Orange) | `#f5f5f4` | `#0369a1` (Deep Blue) | Moisture/surface-water index shift ≠ verified water volume change. |
| `ΔVV_dB` | `VV_2026 - VV_2024` | dB | `[-5.0, +5.0]` | `#7c2d12` (Dark Sienna) | `#f5f5f4` | `#1d4ed8` (Cobalt Blue) | Sensitive to surface roughness, soil moisture & incidence angle; interpret with optical context. |
| `ΔVH_dB` | `VH_2026 - VH_2024` | dB | `[-5.0, +5.0]` | `#9a3412` (Rust) | `#f5f5f4` | `#0f766e` (Teal) | Volume-scattering shift; moisture & crop phenology can mimic structural change. |
| `ΔCR_dB` | `CR_2026 - CR_2024` | dB | `[-4.0, +4.0]` | `#991b1b` (Crimson) | `#f5f5f4` | `#047857` (Emerald) | Cross-ratio (`VH - VV` in dB); interpret alongside `ΔVV_dB` and `ΔVH_dB`. |
| `ΔRVI` | `RVI_2026 - RVI_2024` | index | `[-0.50, +0.50]` | `#a16207` (Ochre) | `#f5f5f4` | `#166534` (Dark Green) | Radar Vegetation Index shift; sensitive to soil moisture & canopy geometry. |

**Hover & Legend Rules:**
- **Zero Anchor:** Legend tick labels must explicitly mark `0` (`No Change`) at the exact midpoint.
- **NoData Handling:** Legend must include a distinct swatch for `NoData / Masked (Transparent)` and hover probe must display `NoData / Excluded` rather than `0.00`.
- **Clamping Disclosure:** Values beyond symmetric display bounds are clamped visually at the poles while hover telemetry reports the exact unclipped float value.

---

## 8. Human-Review & Scientific Classification Integration Plan

Automated Phase 4.6 scientific classifications and Phase 4.6.2 human-review decisions must be displayed in **separate, clearly labeled UI badges** so human review never overwrites automated evidence:

1. **Automated Scientific Classification Badge (Phase 4.6):**
   - `CREDIBLE_PATTERN` (`2` villages: `Kothariya ID 2`, `Itaunja ID 25`) -> Blue/Teal informational badge with supporting metrics.
   - `CONDITIONAL_PATTERN` (`18` villages) -> Amber caution badge linking to the specific caveats (e.g., spatial heterogeneity, phenological sensitivity, or partial S1/S2 nuance).
2. **Human Review Badge (Phase 4.6.2):**
   - **Visually Inspected & Agreed (`7` priority villages):** `AGREE (Visually Inspected)` (`AGREE_VISUALLY_INSPECTED`).
   - **Agreed Without Visual Inspection (`1` village — `Tulsipur ID 34`):** Must explicitly display `AGREE (Not Visually Inspected)` (`AGREE_NOT_VISUALLY_INSPECTED`) — never conflate with visually inspected villages.
   - **Not Yet Reviewed (`12` villages):** Must explicitly display `Unreviewed (Automated Audit Only)` — never infer `AGREE` or `DISAGREE`.

---

## 9. Temporal Limitations & UI Safeguards

1. **Two-Epoch Comparison Only (`Oct–Nov 2024` vs `Oct–Nov 2026`):**
   - UI must label all Phase 4.5 layers as **Bi-Temporal Comparison: Oct–Nov 2024 vs Oct–Nov 2026**.
   - **Do NOT render multi-year line/trend charts**, annual rates, or interpolated trajectories from two snapshots.
2. **Mandawa (ID 3) Sentinel-1 Exclusion:**
   - When `Mandawa` is selected, Sentinel-1 layer toggles (`ΔVV_dB`, `ΔVH_dB`, `ΔCR_dB`, `ΔRVI`) must be disabled with an explicit `EXCLUDED_WITH_REASON` notice explaining that Sentinel-1 temporal coverage did not meet the >=99% valid-overlap gate, while Sentinel-2 (`ΔNDVI`, `ΔNDWI`) remains viewable.
3. **Separation from ESA WorldCover 2021:**
   - Keep `reference_classification_disagreement` isolated in its own card with `NOT Temporal Change` styling, as already established in `ChangeDetection.jsx`.

---

## 10. Phased Implementation Roadmap (Deferred)

- **Phase 4.7B (Backend API):** Implement read-only Phase 4.5/4.6/4.6.2 serialization, diverging PNG renderer (`delta-map`), and single-pixel probe (`delta-probe`), with automated unit tests for NoData transparency, `Mandawa` S1 exclusion, and `Tulsipur` review status fidelity.
- **Phase 4.7C (Frontend Integration):** Add interactive Leaflet `ImageOverlay` map + 6-layer selector, symmetric diverging legends, hover probe, `CREDIBLE_PATTERN`/`CONDITIONAL_PATTERN` badges, and `Phase 4.6.2` human-review badges inside `ChangeDetection.jsx`.
