# Phase 4.7B.1 — Raster Rendering and Metadata Architecture Decision Validation

**Status:** COMPLETE (Strictly Read-Only Technical Validation — Zero Code, DB, Migration, or Raster Changes)  
**Branch:** `feature/phase4-scientific-validation`  
**Stash Preserved:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Prior Design:** [phase4_7b_frontend_integration_design.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_7b_frontend_integration_design.md)

---

## 1. Preservation Baseline

Verified prior to and after validation:
- **Git Branch:** `feature/phase4-scientific-validation`
- **Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development` (intact)
- **Artifacts Untouched:** All Phase 4.5 (`120` GeoTIFFs), Phase 4.6 (`39` PNGs + CSVs), Phase 4.6.2 (`phase4_6_human_review.{md,csv,json}`), Phase 4.7A, and Phase 4.7B deliverables remain unchanged. No experimental images were written to disk.

---

## 2. UTM-to-Leaflet Rendering Validation

### 2.1 Methodology & Test Datasets
To resolve whether native UTM PNGs can be overlaid directly in Leaflet `ImageOverlay` (`L.CRS.EPSG3857`) or must be warped server-side, an **in-memory** geometric validation was executed using `rasterio` and `pyproj` (with `PROJ_LIB`/`PROJ_DATA` pinned to `rasterio/proj_data`, matching `backend/config/settings.py`) across `8` representative Phase 4.5 `delta_ndvi.tif` rasters spanning all `4` UTM zones present in the dataset:

- `EPSG:32642` (UTM 42N): Village `5` (Kuldhara, `301×301`)
- `EPSG:32643` (UTM 43N): Village `1` (`204×212`), Village `2` (Kothariya, `222×266`), Village `4` (Bhadla, `301×301`)
- `EPSG:32644` (UTM 44N): Village `23` (`339×344`), Village `25` (Itaunja, `211×205`), Village `34` (Tulsipur, `225×143`)
- `EPSG:32645` (UTM 45N): Village `22` (Gahmar, `353×452`)

For each raster, `9` true pixel-center coordinates `(row, col)` (4 corners, 4 edge midpoints, center) were transformed from native UTM to `EPSG:3857` and compared against:
- **Approach A (Direct native-UTM PNG in `ImageOverlay`):** Linear interpolation of `(col + 0.5, row + 0.5)` inside the `EPSG:3857` rectangle defined by transformed `(SW, NE)` raster corners (exact behavior of Leaflet `ImageOverlay` in `L.CRS.EPSG3857`).
- **Approach B (In-memory `rasterio.warp.reproject` to `EPSG:3857`, `Resampling.nearest`):** Warped with `src_nodata=-9999.0`, `dst_nodata=-9999.0`, measuring nearest `EPSG:3857` pixel-center displacement back in native UTM metres.
- **Approach C (In-memory warp to `EPSG:4326`):** Evaluated for `L.CRS.EPSG3857` `ImageOverlay` compatibility.

### 2.2 Measured Geometric Errors & NoData Findings

| Village ID | Native CRS | Native Shape | Warped `3857` Shape | Approach A Max Error (m) | Approach B (`3857` NN) Max Error (m) | `<= 10 m` Target (A / B) | Valid % (Src -> `3857` NN -> `3857` Bilinear) |
|---:|---|---|---|---:|---:|:---:|---|
| 1 | `EPSG:32643` | `204×212` | `206×213` | `26.36` | `6.55` | FAIL / **PASS** | `62.85% -> 61.91% -> 61.91%` |
| 2 (Kothariya) | `EPSG:32643` | `222×266` | `225×267` | `28.86` | `5.94` | FAIL / **PASS** | `50.19% -> 49.42% -> 49.42%` |
| 4 (Bhadla) | `EPSG:32643` | `301×301` | `309×308` | `105.92` | `5.55` | FAIL / **PASS** | `75.88% -> 72.25% -> 72.25%` |
| 5 (Kuldhara) | `EPSG:32642` | `301×301` | `306×304` | `59.93` | `6.02` | FAIL / **PASS** | `75.85% -> 73.87% -> 73.87%` |
| 22 (Gahmar) | `EPSG:32645` | `353×452` | `365×459` | `137.65` | `6.26` | FAIL / **PASS** | `51.07% -> 48.72% -> 48.72%` |
| 23 | `EPSG:32644` | `339×344` | `345×349` | `78.00` | `6.69` | FAIL / **PASS** | `43.63% -> 42.27% -> 42.27%` |
| 25 (Itaunja) | `EPSG:32644` | `211×205` | `212×205` | `2.41` | `6.03` | PASS / **PASS** | `55.92% -> 55.92% -> 55.92%` |
| 34 (Tulsipur) | `EPSG:32644` | `225×143` | `228×146` | `40.75` | `6.50` | FAIL / **PASS** | `52.45% -> 50.60% -> 50.60%` |

**Key Geometric & Interpolation Findings:**
1. **Approach A fails `<= 10 m` on 7 of 8 villages** (up to **`137.65 m`** in Gahmar and **`105.92 m`** in Bhadla). Meridian convergence rotates the UTM grid relative to Web Mercator North/East, so placing an un-warped UTM PNG inside an axis-aligned `ImageOverlay` bounding box shears/rotates pixels away from the PostGIS boundary by up to `~14` pixels.
2. **Approach B (`EPSG:3857` + `Resampling.nearest`) passes `<= 10 m` on 8 of 8 villages (`5.55 m – 6.69 m`)**, bounded by the theoretical half-pixel diagonal (`~7.07 m` at `10 m` resolution).
3. **NoData & Transparency:** Explicit `src_nodata=-9999.0`, `dst_nodata=-9999.0` with `Resampling.nearest` preserves exact un-interpolated `float32` values and crisp polygon boundaries; exterior rotated wedge pixels in the `EPSG:3857` bounding box are filled with `-9999.0` (accounting for the slight bounding-box valid-% dilution from `75.88%` to `72.25%` in Bhadla) and rendered at `alpha = 0` (fully transparent). `Resampling.bilinear` is **rejected** because it alters original numerical values and introduces edge smoothing.
4. **Approach C (`EPSG:4326`)** is inferior to `EPSG:3857` because Leaflet's default map CRS (`L.CRS.EPSG3857`) stretches `ImageOverlay` linearly in Web Mercator metres, not geographic degrees.

**Rendering Recommendation:** **Adopt Approach B — server-side in-memory `rasterio.warp.reproject` to `EPSG:3857` using `Resampling.nearest`** (and `src_nodata=-9999.0`, `dst_nodata=-9999.0`), returning `EPSG:4326` bounds transformed from the **warped `EPSG:3857` `dst_transform` bounds** for `ImageOverlay`. Pixel-probe (`delta-probe/`) continues to query the **original native-UTM GeoTIFF** directly so probe values are never resampled.

---

## 3. Metadata Packaging Decision

| Criterion | Option 1: Read `docs/phase4_verification/` at Runtime | Option 2: Hand-Maintained Fixture in `backend/` | Option 3: Generated & Validated Backend Artifact from Audit Deliverables |
|---|---|---|---|
| **Deployment Reliability** | **Low** — breaks if `docs/` is excluded from Docker/server deploy | **High** — self-contained in `backend/` | **High** — self-contained in `backend/` |
| **Source-of-Truth Clarity** | High (single file), but couples runtime to docs | **Low** — manual edits risk silent drift | **High** — `docs/` deliverables remain canonical; backend artifact is deterministically built |
| **Validation & Malformed Handling** | Fails late at runtime if doc format shifts | Manual review only | **Strong** — build-time schema + checksum validation guarantees exact counts (`2 CREDIBLE`, `18 CONDITIONAL`, `7 AGREE_VISUALLY_INSPECTED`, `1 AGREE_NOT_VISUALLY_INSPECTED`, `12` unreviewed) |
| **Traceability** | Direct | Weak without manual provenance | **Full** — embeds source file paths, SHA-256 checksums, and audit IDs per record |

**Metadata Architecture Recommendation:** **Adopt Option 3** — generate a version-controlled, schema-validated JSON artifact under `backend/change_detection/data/phase4_metadata.json` from `phase4_6_village_interpretation.csv` and `phase4_6_human_review.json` during an explicit pre-implementation preparation step. This preserves `docs/phase4_verification/` as the scientific source of truth, avoids runtime coupling to `docs/`, and enforces strict separation between `phase4_6_classification`, `human_decision`, and `visual_inspection_completed` / `review_status`.

---

## 4. Additional Color-Scale Validation

All 6 proposed fixed global symmetric scales were re-validated across all `116` Phase 4.5 GeoTIFFs (`883,825` valid S2 pixels across 20 villages; `697,543` valid S1 pixels across 19 villages). Percentiles and clipping rates were computed over **valid pixels only** (`isfinite(val) & val != -9999.0`), comparing **pixel-pooled** (proportional to village valid-pixel count) vs **village-equal-weighted** statistics:

| Layer | Scale | Pixel-Pooled Clipping % | Village Equal-Weighted Mean Clip % | Village Equal-Weighted Median Clip % | Min Village Clip % (ID) | Max Village Clip % (ID) | Top-3 Largest Villages' Share of All Valid Pixels |
|---|---|---:|---:|---:|---|---|---:|
| `delta_ndvi` | `[-0.50, +0.50]` | `3.15%` | **`8.10%`** | `2.81%` | `0.01%` (ID 3) | **`48.61%`** (ID 28, Chainpur) | `40.3%` (largest: ID 3 `188,772` px; smallest: ID 27 `959` px) |
| `delta_ndwi` | `[-0.50, +0.50]` | `0.61%` | `1.14%` | `0.14%` | `0.00%` (ID 1) | `14.35%` (ID 28, Chainpur) | `40.3%` |
| `delta_vv_db` | `[-7.00, +7.00]` | `3.56%` | `3.50%` | `3.63%` | `0.89%` (ID 1) | `5.52%` (ID 31) | `34.0%` (largest: ID 24 `85,614` px; smallest: ID 27 `960` px) |
| `delta_vh_db` | `[-7.00, +7.00]` | `3.18%` | `3.51%` | `3.13%` | `0.94%` (ID 1) | `11.63%` (ID 29) | `34.0%` |
| `delta_cr_db` | `[-8.00, +8.00]` | `3.56%` | `3.42%` | `3.16%` | `2.28%` (ID 26) | `6.56%` (ID 5) | `34.0%` |
| `delta_rvi` | `[-1.00, +1.00]` | `3.28%` | `3.22%` | `3.27%` | `2.26%` (ID 31) | `4.41%` (ID 5) | `34.0%` |

**Color-Scale Findings:**
1. **Pixel-count dominance exists:** The 3 largest villages account for `40.3%` of S2 pixels (`Mandawa ID 3` = `188,772` px vs `Bhatkaon ID 27` = `959` px) and `34.0%` of S1 pixels.
2. **SAR scales (`±7.00 dB`, `±8.00 dB`, `±1.00`) and `delta_ndwi` (`±0.50`)** behave uniformly across both pixel-pooled (`0.61%–3.56%`) and village-equal-weighted (`1.14%–3.51%`) metrics — fixed global scales are well-justified.
3. **`delta_ndvi` (`±0.50`) outlier:** `Chainpur (ID 28)` has `48.61%` of its valid pixels outside `[-0.50, +0.50]`, pulling the village-equal-weighted mean to `8.10%` even though the pooled rate is `3.15%` and median is `2.81%`.
4. **Legend Disclosure:** Every legend MUST explicitly state `Values beyond ±L are visually clamped at pole color; hover for exact unclipped value` (e.g., `<= -0.50` and `>= +0.50` pole labels).

---

## 5. Remaining Limitations & Explicit Decisions Required Before Implementation

1. **Decision 1 — Rendering:** Approve **Approach B (`EPSG:3857` `Resampling.nearest` server-side warp)** for `delta-map/`, accepting the `<= 6.69 m` half-pixel quantization while keeping `delta-probe/` on native UTM GeoTIFFs.
2. **Decision 2 — Metadata Packaging:** Approve **Option 3** (explicitly generated, checksum-traced `backend/change_detection/data/phase4_metadata.json` built from `docs/phase4_verification/`).
3. **Decision 3 — `delta_ndvi` Scale (`±0.50` vs `±0.65`/`±0.75`):** Confirm whether to retain `[-0.50, +0.50]` (maximizing contrast for 18+ villages while clamping `48.61%` of Chainpur pixels at the `>= +0.50` pole) or widen `delta_ndvi` globally to `[-0.75, +0.75]` before Stage B implementation.
