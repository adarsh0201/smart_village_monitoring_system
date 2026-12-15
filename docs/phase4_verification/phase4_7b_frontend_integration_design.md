# Phase 4.7B — Detailed Frontend Integration Design

**Status:** COMPLETE (Strictly Design-Only — Zero Code, DB, Migration, or Raster Changes)  
**Branch:** `feature/phase4-scientific-validation`  
**Stash Preserved:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Source Audit:** [phase4_7a_frontend_integration_audit.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_7a_frontend_integration_audit.md)

---

## 1. Preservation & Baseline Verification

Verified prior to and throughout this design phase:
- **Git Branch:** `feature/phase4-scientific-validation`
- **Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development` (intact)
- **Phase 4.5 Outputs (`backend/media/satellite/change_detection/`):** `120` GeoTIFFs (`116` difference rasters across `20` S2 + `19` S1 villages, plus `4` isolated 2026 canonical inputs for `Bhadla ID 4` and `Gahmar ID 22`; `Mandawa ID 3` S1 `EXCLUDED_WITH_REASON`) — untouched.
- **Phase 4.6 & 4.6.2 Outputs:** `39` multi-panel PNGs, `phase4_6_village_interpretation.csv`, `phase4_6_sensitivity_analysis.csv`, and `phase4_6_human_review.{md,csv,json}` — untouched.

---

## 2. Raster Rendering Design

### 2.1 Source Raster Inventory & Properties

All Phase 4.5 difference rasters are stored on canonical `10 m × 10 m` WGS 84 / UTM grids (`EPSG:32642`, `EPSG:32643`, `EPSG:32644`, `EPSG:32645`) with `dtype = float32` and `nodata = -9999.0`. Bounding-box valid-data coverage is `55.51%` across all 20 S2 rasters (`883,825 / 1,592,051` px; exterior-to-polygon pixels are `-9999.0`) and `56.02%` across all 19 S1 rasters (`697,543 / 1,245,155` px).

| Layer Key | Relative Path Pattern (`backend/media/satellite/change_detection/`) | Files | Dimensions (`min` -> `max`) | Unit | Physical Interpretation (`Oct–Nov 2026 − Oct–Nov 2024`) |
|---|---|---|---|---|---|
| `delta_ndvi` | `village_<id>/s2_2024_2026/delta_ndvi.tif` | 20 | `(33, 61)` -> `(528, 657)` | index | Red/NIR normalized vegetation greenness difference |
| `delta_ndwi` | `village_<id>/s2_2024_2026/delta_ndwi.tif` | 20 | `(33, 61)` -> `(528, 657)` | index | Green/NIR normalized surface moisture & water index difference |
| `delta_vv_db` | `village_<id>/s1_2024_2026/delta_vv_db.tif` | 19 | `(33, 61)` -> `(408, 320)` | dB | Co-polarized SAR backscatter difference (surface roughness / moisture) |
| `delta_vh_db` | `village_<id>/s1_2024_2026/delta_vh_db.tif` | 19 | `(33, 61)` -> `(408, 320)` | dB | Cross-polarized SAR backscatter difference (volume scattering / canopy) |
| `delta_cr_db` | `village_<id>/s1_2024_2026/delta_cr_db.tif` | 19 | `(33, 61)` -> `(408, 320)` | dB | Cross-ratio `VH - VV` (dB) difference |
| `delta_rvi` | `village_<id>/s1_2024_2026/delta_rvi.tif` | 19 | `(33, 61)` -> `(408, 320)` | index | Radar Vegetation Index difference |

### 2.2 Empirical Raster Distributions & Color-Scale Selection

Across all `116` GeoTIFFs, empirical global distributions of valid pixels (`isfinite(val) & val != -9999.0`) were computed:

| Layer | Global Min | `p1` | `p2` | `p5` | `p50` | `p95` | `p98` | `p99` | Global Max | Proposed Symmetric Scale | Clipped Fraction |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `delta_ndvi` | `-0.7666` | `-0.5380` | `-0.4914` | `-0.3877` | `-0.0362` | `+0.2546` | `+0.4356` | `+0.5413` | `+0.8815` | **`[-0.50, +0.50]`** | `3.15%` |
| `delta_ndwi` | `-0.8308` | `-0.4098` | `-0.3351` | `-0.1896` | `+0.0411` | `+0.3165` | `+0.3961` | `+0.4341` | `+0.7580` | **`[-0.50, +0.50]`** | `0.61%` |
| `delta_vv_db` | `-23.0386` | `-7.9148` | `-6.8072` | `-5.2653` | `+0.1040` | `+5.3393` | `+6.8207` | `+7.9181` | `+33.1698` | **`[-7.00, +7.00]`** | `< 4.0%` (`p2/p98 ≈ ±6.82`) |
| `delta_vh_db` | `-18.7201` | `-7.9552` | `-6.9884` | `-5.5573` | `-0.3394` | `+4.8221` | `+6.2356` | `+7.2528` | `+28.2296` | **`[-7.00, +7.00]`** | `< 4.0%` (`p2 = -6.99, p98 = +6.24`) |
| `delta_cr_db` | `-22.6101` | `-9.2794` | `-8.1909` | `-6.5996` | `-0.4235` | `+5.7358` | `+7.3214` | `+8.4273` | `+20.1508` | **`[-8.00, +8.00]`** | `~4.0%` (`p2 = -8.19, p98 = +7.32`) |
| `delta_rvi` | `-1.4803` | `-1.0985` | `-1.0000` | `-0.8252` | `-0.0455` | `+0.7377` | `+0.9279` | `+1.0374` | `+1.4596` | **`[-1.00, +1.00]`** | `~3.0%` (`p2 = -1.00, p98 = +0.93`) |

> [!NOTE]
> Provisional limits of `±4.0 dB` (`ΔCR_dB`) and `±0.50` (`ΔRVI`) from Phase 4.7A were rejected after empirical distribution testing showed they would clip `28.50%` and `28.20%` of valid pixels respectively. Widening to `±8.00 dB` (`ΔCR_dB`) and `±1.00` (`ΔRVI`) keeps clipping near `~3–4%` while preserving visual contrast.

**Global vs. Village-Specific Scaling Decision:**
- **Chosen Policy:** **Fixed Global Symmetric Scale per Layer** (never per-village auto-stretching).
- **Consequences:**
  - *Global fixed scale (chosen):* A given color intensity (e.g., `+0.25` green in `ΔNDVI`) means the exact same physical magnitude in Kothariya as in Gahmar; zero (`0.0`) is always fixed at neutral `#f5f5f4`; prevents tiny noise fluctuations in low-variance villages from looking like major environmental shifts.
  - *Village-specific auto-scaling (rejected):* Would silently normalize each image independently, visually exaggerating noise in stable villages and making cross-village visual comparison invalid.
- **Clipping & Numerical Preservation:** Values outside `[-L, +L]` are clamped **only** in the RGBA color-mapping step (`np.clip(val, -L, +L)`). Underlying GeoTIFFs and pixel-probe/statistics responses always preserve exact unclipped `float32` values.

### 2.3 Diverging Color Ramp & Rendering Algorithm

1. **Zero-Centered Diverging Ramp:** Piecewise linear RGB interpolation across 3 stops:
   - `-L` (Negative Pole) -> `0.0` (`#f5f5f4` neutral warm off-white) -> `+L` (Positive Pole):
     - `delta_ndvi`: `#b45309` -> `#f5f5f4` -> `#15803d`
     - `delta_ndwi`: `#c2410c` -> `#f5f5f4` -> `#0369a1`
     - `delta_vv_db`: `#7c2d12` -> `#f5f5f4` -> `#1d4ed8`
     - `delta_vh_db`: `#9a3412` -> `#f5f5f4` -> `#0f766e`
     - `delta_cr_db`: `#991b1b` -> `#f5f5f4` -> `#047857`
     - `delta_rvi`: `#a16207` -> `#f5f5f4` -> `#166534`
2. **Alpha / Transparency:**
   - `valid = np.isfinite(arr) & (arr != -9999.0)` (also checking `src.nodata` if defined).
   - Invalid pixels receive `alpha = 0` (fully transparent).
   - Valid pixels receive `alpha = int(255 * opacity)` where `opacity` defaults to `0.85` (clamped `[0.0, 1.0]`).
3. **Output Image Dimensions & Geographic Bounds:**
   - Native pixel grid dimensions (`33×61` to `528×657`) are preserved (nearest-pixel crispness for 10 m pixels; no lossy JPEG compression).
   - Geographic bounds for Leaflet `ImageOverlay` (`[[south, west], [north, east]]`) are computed using `pyproj.Transformer.from_crs(src.crs, "EPSG:4326", always_xy=True)` on `(bounds.left, bounds.bottom)` and `(bounds.right, bounds.top)`, matching the existing pattern in [backend/villages/services/area.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/area.py#L227-L230).

---

## 3. Hover and Pixel-Probe Design

All hover/click values MUST come from the **original `float32` GeoTIFF**, never from inverse-mapping rendered PNG RGB colors.

1. **Coordinate & Pixel Resolution Pipeline:**
   - Input: `lat` (`[-90, 90]`), `lng` (`[-180, 180]`) in `EPSG:4326`, plus `layer` key (or `all` to return all available layers at that coordinate).
   - Transform `(lng, lat)` from `EPSG:4326` to `src.crs` (`always_xy=True`) -> `(x_utm, y_utm)`.
   - Compute pixel indices via `row, col = src.index(x_utm, y_utm)` (Rasterio's affine inverse uses `floor`, mapping any point inside `[pixel_left, pixel_right) × (pixel_bottom, pixel_top]` to its exact pixel `(row, col)` — avoiding pixel-edge off-by-one ambiguity).
   - **Out-of-bounds:** If `row < 0 or row >= src.height or col < 0 or col >= src.width`, return `status: "out_of_bounds"`, `valid: false`, `value: null`.
   - **NoData detection:** Read only the 1×1 window `Window(col, row, 1, 1)` (`O(1)` disk read). If `not np.isfinite(val)` or `val == -9999.0`, return `status: "nodata"`, `valid: false`, `value: null`.
   - **Excluded layer / village (`Mandawa ID 3` S1):** Return HTTP `200` with `status: "excluded_with_reason"`, `valid: false`, `reason: "Sentinel-1 excluded for Mandawa (ID 3): valid overlap below 99% gate."` (never `500` or `0.0`).
2. **Latency & Caching:**
   - Frontend debounces `mousemove` events (`120 ms` debounce + abort previous in-flight `AbortController` request) or triggers on map `click` + debounced hover.
   - Server uses `Window(col, row, 1, 1)` windowed reads (sub-5 ms per local GeoTIFF) with `Cache-Control: public, max-age=3600` (static Phase 4.5 artifacts).

**Illustrative Probe Response:**
```json
{
  "village_id": 2,
  "coordinates": { "lat": 24.90821, "lng": 73.81245, "crs": "EPSG:4326" },
  "pixel": { "row": 142, "col": 218, "native_crs": "EPSG:32643" },
  "comparison_dates": { "t1": "Oct-Nov 2024", "t2": "Oct-Nov 2026" },
  "values": {
    "delta_ndvi": { "valid": true, "value": -0.1842, "unit": "index", "status": "ok" },
    "delta_ndwi": { "valid": true, "value": 0.0415, "unit": "index", "status": "ok" },
    "delta_vv_db": { "valid": true, "value": -1.32, "unit": "dB", "status": "ok" },
    "delta_vh_db": { "valid": true, "value": -2.05, "unit": "dB", "status": "ok" },
    "delta_cr_db": { "valid": true, "value": -0.73, "unit": "dB", "status": "ok" },
    "delta_rvi": { "valid": true, "value": -0.19, "unit": "index", "status": "ok" }
  }
}
```

---

## 4. Proposed Illustrative API Contract (PROPOSED — NOT IMPLEMENTED)

> [!IMPORTANT]
> All endpoints below are **proposed designs only** and are **not implemented**. Existing `GET /api/change-detection/villages/<pk>/` remains untouched for `observed_temporal_change`, `lulc_transition_analysis`, and `reference_classification_disagreement`.

| # | Method & URL | Purpose | Key Params | Caching & Permissions |
|---|---|---|---|---|
| 1 | `GET /api/change-detection/villages/<pk>/phase4-summary/` | Comparison summary, layer availability, scale metadata, Phase 4.6 audit & Phase 4.6.2 human review | `pk` (int) | `AllowAny` (matches existing DRF views); `Cache-Control: public, max-age=300` |
| 2 | `GET /api/change-detection/villages/<pk>/delta-map/` | Diverging RGBA PNG overlay for Leaflet `ImageOverlay` | `layer` (required enum), `opacity` (`0.0–1.0`, default `0.85`) | `AllowAny`; `Cache-Control: public, max-age=3600`, `ETag` based on file mtime/SHA-256 |
| 3 | `GET /api/change-detection/villages/<pk>/delta-probe/` | Exact `float32` pixel query at WGS 84 `(lat, lng)` | `lat` (float), `lng` (float), `layer` (enum or `all`) | `AllowAny`; `Cache-Control: public, max-age=3600` |

*Note:* Endpoints 1, 2, 3 consolidate the 5 logical contracts cleanly without duplicating `GET /api/change-detection/villages/<pk>/`: Endpoint 1 carries comparison summary, layer metadata, scientific audit, and human-review metadata in one payload (avoiding N+1 waterfall fetches on village selection).

**Error & Edge-Case Behavior:**
- Unknown `pk` -> `404 Not Found`.
- Invalid `layer` or non-numeric/out-of-range `lat`/`lng`/`opacity` -> `400 Bad Request` (`{"error": "..."}`).
- Excluded layer (`Mandawa ID 3` + S1 layer):
  - `phase4-summary/`: returns `available: false, status: "EXCLUDED_WITH_REASON"`.
  - `delta-map/`: returns `409 Conflict` (`{"status": "EXCLUDED_WITH_REASON", "reason": "..."}`).
  - `delta-probe/`: returns `200 OK` with `valid: false, status: "excluded_with_reason"`.
- Missing/corrupted raster on disk -> logged server-side, returns `503 Service Unavailable` (`{"error": "Raster artifact unavailable or unreadable"}`), never silently returns zeros.

---

## 5. Frontend Component Design (Evolving `ChangeDetection.jsx`)

```text
ChangeDetection (owns targetVillageId, activeLayer, opacity, probeResult, summaryState)
├── PageHeader + VillageSelector (reuses global selectedVillage / onSelectVillage)
├── TemporalScopeBanner ("Two-Period Comparison: October–November 2024 vs October–November 2026")
├── ScientificAndReviewRow (2-column grid)
│   ├── ScientificAuditCard (Phase 4.6: CREDIBLE_PATTERN vs CONDITIONAL_PATTERN + caveats)
│   └── HumanReviewCard (Phase 4.6.2: AGREE_VISUALLY_INSPECTED / AGREE_NOT_VISUALLY_INSPECTED / Unreviewed + Chainpur caveat)
├── InteractiveDeltaExplorer (2-column desktop, stacked <= 980px)
│   ├── DeltaMapPanel (react-leaflet MapContainer, PostGIS GeoJSON boundary, ImageOverlay, click/debounced hover)
│   │   ├── LayerSelector (6 layers + Mandawa S1 disabled state + opacity slider)
│   │   └── DivergingLegend (fixed global scale [-L, 0, +L], "0 = No Change", "NoData = Transparent")
│   └── SideTelemetryColumn
│       ├── PixelInspectionPanel (lat/lng, row/col, exact float values or "NoData / Excluded")
│       └── LayerStatisticsPanel (valid px %, min/mean/max/std, units, comparison dates)
├── Existing Bi-Temporal Cards (preserved from ChangeDetection.jsx)
│   ├── ObservedTemporalChangeCard
│   ├── LulcTransitionCard (single_period_only)
│   └── ReferenceClassificationDisagreementCard (ESA WorldCover 2021 — "NOT Temporal Change")
└── DataProvenanceAndLimitationsPanel (two-period caveat, Mandawa S1 exclusion, unreviewed villages notice)
```

- **State & Fetching:** `ChangeDetection` fetches `phase4-summary/` alongside `getVillageChangeDetection(targetVillageId)` using `AbortController` on `targetVillageId` change; loading skeletons shown per card; errors isolated so existing cards still render if `phase4-summary/` fails.
- **Responsive Behavior:** Reuses `.data-table` / `.card` / `@media (max-width: 980px)` patterns from `components.css` and `layout.css` so map + telemetry stack cleanly on tablet/mobile.

---

## 6. Scientific Audit & Human-Review Presentation

1. **Automated Phase 4.6 Classification (never overwritten by human review):**
   - `CREDIBLE_PATTERN` (`2` villages: `Kothariya ID 2`, `Itaunja ID 25`) — informational blue/teal badge.
   - `CONDITIONAL_PATTERN` (`18` villages) — amber caution badge displaying exact Phase 4.6 caveats.
2. **Phase 4.6.2 Human Review (separate badge):**
   - `AGREE_VISUALLY_INSPECTED` (`7` priority villages) — green badge: `Human Review: AGREE (Visually Inspected)`.
   - `AGREE_NOT_VISUALLY_INSPECTED` (`1` village: `Tulsipur ID 34`) — distinct amber-outlined badge: `Human Review: AGREE (Not Visually Inspected)` with tooltip/note that the map pair was not visually inspected.
   - `UNREVIEWED` (`12` villages) — neutral gray badge: `Human Review: Not Yet Reviewed (Automated Audit Only)`.
3. **Reviewer Observations & Chainpur Caveat:**
   - Render `reviewer_observations` under a `"Reviewer Visual Notes (Non-Causal)"` sub-panel.
   - For `Chainpur (ID 28)`, display the `Vill.co.in` historical context (`95.72 ha` net sown, `94.52 ha` canal-irrigated, `98.75%`, sugarcane/paddy/wheat) inside a dedicated `"Historical Contextual Reference"` box **with the mandatory caveat**: *"Historical contextual information only — not verified irrigation or crop-distribution data for the 2024 and 2026 satellite acquisition dates; do not use to establish causation."*

---

## 7. Temporal Presentation & Mandawa (ID 3) Handling

- **Exact Comparison Label:** `October–November 2024 vs October–November 2026` (explicitly described as a **two-period comparison**).
- **Prohibited UI Elements:** No multi-year trend lines, no annual vegetation trajectories, no long-term change indicators, and no causal attribution claims.
- **Mandawa (ID 3):** Sentinel-1 layer buttons (`ΔVV_dB`, `ΔVH_dB`, `ΔCR_dB`, `ΔRVI`) are rendered disabled with an `EXCLUDED_WITH_REASON` badge and banner explaining that Sentinel-1 failed the `>=99%` valid-overlap gate; Sentinel-2 (`ΔNDVI`, `ΔNDWI`) remains interactive.

---

## 8. Performance & Security

- **Raster Path Validation:** Resolve paths exclusively via an allowlisted `{village_id: int}` + `{layer: enum}` lookup against `settings.MEDIA_ROOT / "satellite" / "change_detection" / f"village_{int(pk)}" / ...` and verify `os.path.realpath(path).startswith(os.path.realpath(base_dir))` to prevent path traversal. Never accept raw file paths from query parameters.
- **Memory & Image Generation Cost:** Largest difference raster is `528×657` `float32` (`~1.39 MB` uncompressed); PNG encoding takes `< 15 ms` and `< 5 MB` peak RAM per request.
- **Performance Targets & Testing:**
  - `phase4-summary/`: `< 50 ms` p95 (cached static metadata).
  - `delta-map/` PNG: `< 100 ms` p95 cold, `< 10 ms` cached (`304` / `Cache-Control`).
  - `delta-probe/` (`Window(col, row, 1, 1)`): `< 20 ms` p95 under `120 ms` frontend hover debounce.
  - Concurrency & fault tests: `ThreadPoolExecutor` burst test + missing/corrupted GeoTIFF test returning `503` without stack trace leaks.

---

## 9. Implementation Sequence & Acceptance Criteria (Deferred)

| Stage | Scope | Acceptance Criteria |
|---|---|---|
| **A** | Backend raster inventory & metadata service | Discovers all 20 S2 + 19 S1 rasters; marks Mandawa S1 `EXCLUDED_WITH_REASON`; loads Phase 4.6 & 4.6.2 JSON/CSV faithfully. |
| **B** | Server-side difference-layer PNG renderer | Renders all 6 layers with fixed global symmetric scales; `-9999.0`/`NaN` -> `alpha=0`; zero -> `#f5f5f4`; `409` on Mandawa S1. |
| **C** | Comparison summary & metadata API | Returns `phase4-summary/` with WGS 84 bounds, empirical stats, Phase 4.6 & 4.6.2 separation, and `Tulsipur`/`Chainpur` caveats. |
| **D** | Pixel-probe API | Returns exact unclipped `float32` values via `Window(col, row, 1, 1)`; `nodata` & `out_of_bounds` never return `0.0`. |
| **E** | Frontend raster overlay & layer selector | `ChangeDetection.jsx` renders Leaflet `ImageOverlay`, 6-layer toggle, Mandawa S1 disabled state, and symmetric legend. |
| **F** | Statistics & scientific audit presentation | Displays valid-pixel stats, `CREDIBLE_PATTERN`/`CONDITIONAL_PATTERN` badges, and two-period limitation banner. |
| **G** | Human-review presentation | Displays `AGREE_VISUALLY_INSPECTED` (7), `AGREE_NOT_VISUALLY_INSPECTED` (Tulsipur), `Unreviewed` (12), and Chainpur caveat. |
| **H** | End-to-end integration validation | Automated backend `APITestCase` + frontend `oxlint`/build + Playwright/manual visual check across Kothariya, Mandawa, Tulsipur, Chainpur. |

---

## 10. Unresolved Technical Questions & Risks

1. **UTM-to-WGS84 ImageOverlay Skew:** `ImageOverlay` places an axis-aligned rectangle in Web Mercator/WGS 84, whereas UTM grids have slight meridian convergence (`~0.1°–0.5°`). Should `delta-map/` stream native UTM PNGs (like `VillagePredictedMapView`) or warp the small PNG to `EPSG:3857`/`EPSG:4326` on the server for sub-pixel boundary alignment? (Recommended: test alignment against PostGIS `GeoJSON` boundary in Stage B/H and warp in-memory with `rasterio.warp.reproject` if edge offset > 10 m).
2. **Data Source for Phase 4.6 / 4.6.2 Metadata:** Decide in Stage A whether the backend reads directly from the versioned JSON/CSV artifacts in `docs/phase4_verification/` (read-only) or copies them into a dedicated `backend/change_detection/data/` fixture so production deployments don't depend on `docs/`.
