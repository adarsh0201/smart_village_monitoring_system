# Phase 4.7C — Stage A: Backend Raster Inventory and Metadata Service

**Status:** COMPLETE  
**Branch:** `feature/phase4-scientific-validation`  
**Stash Preserved:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Scope:** Backend raster inventory, centralized visualization config, derived metadata generation & validation, and internal metadata retrieval service. Zero public APIs, PNG rendering, database migrations, or frontend changes were made.

---

## 1. Files Created

| File | Purpose |
|---|---|
| [visualization_config.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/visualization_config.py) | Centralized, validated configuration for all 6 approved global symmetric scales, `#f5f5f4` neutral color, NoData behavior, pole-clamping disclosures, and `October–November 2024 vs October–November 2026` comparison metadata. |
| [services/__init__.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/services/__init__.py) | Services package initializer. |
| [raster_inventory.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/services/raster_inventory.py) | Read-only Phase 4.5 GeoTIFF discovery & integrity inspection (CRS, dimensions, resolution, dtype, NoData, WGS 84 bounds, SHA-256, path-traversal protection, `Mandawa ID 3` S1 `EXCLUDED_WITH_REASON`, safe missing/corrupted handling). |
| [metadata_builder.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/services/metadata_builder.py) | Cross-validates canonical Phase 4.5 / 4.6 / 4.6.2 files under `docs/phase4_verification/`, verifies counts and SHA-256 checksums, and atomically writes `phase4_metadata.json`. |
| [generate_phase4_metadata.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/management/commands/generate_phase4_metadata.py) | Explicit Django management command (`python manage.py generate_phase4_metadata`) to regenerate and validate the runtime metadata artifact. |
| [phase4_metadata.json](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/data/phase4_metadata.json) | Generated, schema-validated derived runtime metadata artifact (`schema_version = 1.0.0`, `validation_status = VALID`). |
| [phase4_metadata_service.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/services/phase4_metadata_service.py) | Request-independent internal service reading strictly from `phase4_metadata.json` + `raster_inventory.py` (no runtime dependency on `docs/`). |
| [test_phase4_stage_a.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/change_detection/tests/test_phase4_stage_a.py) | Isolated `SimpleTestCase` suite (`7` tests) covering config, inventory, Mandawa exclusion, path traversal, metadata schema/checksums, Tulsipur/unreviewed preservation, and failure handling. |

---

## 2. Service Architecture & Raster Inventory

- **Controlled Media Resolution:** `resolve_controlled_raster_path()` accepts only positive integer `village_id` and allowlisted `layer_id` enums, resolving strictly under `<MEDIA_ROOT>/satellite/change_detection/` and enforcing `Path.relative_to()` to block path traversal.
- **Verified Production Inventory (`get_all_villages_phase4_inventory()`):**
  - `delta_ndvi`: `20` available, `0` excluded, `0` missing, `0` corrupted
  - `delta_ndwi`: `20` available, `0` excluded, `0` missing, `0` corrupted
  - `delta_vv_db`, `delta_vh_db`, `delta_cr_db`, `delta_rvi`: `19` available, `1` excluded (`Mandawa ID 3` -> `excluded_with_reason`), `0` missing, `0` corrupted.

---

## 3. Metadata Generation Workflow, Schema & Provenance

- **Canonical Sources (never mutated):**
  - `docs/phase4_verification/phase4_6_village_interpretation.csv`
  - `docs/phase4_verification/phase4_6_human_review.json`
  - `docs/phase4_verification/change_detection_village_metrics_4_5.csv`
- **Validated Accounting (`record_counts`):**
  - `total_villages`: `20` (`credible_pattern`: `2`, `conditional_pattern`: `18`)
  - `human_reviewed`: `8` (`agree_visually_inspected`: `7`, `agree_not_visually_inspected`: `1` — `Tulsipur ID 34`)
  - `unreviewed`: `12` (`human_decision = null`, `visual_inspection_completed = false`, `review_status = "UNREVIEWED"`).
- **Regeneration Command:**
  ```powershell
  backend\venv\Scripts\python.exe backend\manage.py generate_phase4_metadata
  ```
  Run this command explicitly after any future audited update to `docs/phase4_verification/`; never auto-generate during API requests or startup.

---

## 4. Visualization Configuration

| Layer | Min | Max | Neutral (`#f5f5f4`) | Unit |
|---|---:|---:|---:|---|
| `delta_ndvi` | `-0.70` | `+0.70` | `0.0` | `index` |
| `delta_ndwi` | `-0.50` | `+0.50` | `0.0` | `index` |
| `delta_vv_db` | `-7.00` | `+7.00` | `0.0` | `dB` |
| `delta_vh_db` | `-7.00` | `+7.00` | `0.0` | `dB` |
| `delta_cr_db` | `-8.00` | `+8.00` | `0.0` | `dB` |
| `delta_rvi` | `-1.00` | `+1.00` | `0.0` | `index` |

`delta_ndvi` records visualization clipping statistics (`0.09%` pooled, `0.22%` village-equal-weighted, `2.92%` worst-village `Chainpur ID 28`) explicitly labeled as display statistics, not environmental accuracy metrics.

---

## 5. Validation, Tests & Known Limitations

- `backend\venv\Scripts\python.exe backend\manage.py test change_detection.tests.test_phase4_stage_a -v 2`: **7 tests ran in 0.792s — OK** (`Skipping setup of unused database(s): default`).
- `backend\venv\Scripts\python.exe backend\manage.py check`: **System check identified no issues (0 silenced).**
- **Known Limitations:** Public HTTP APIs, server-side `EPSG:3857` PNG rendering (Stage B), pixel-probe endpoint (Stage D), and frontend integration (Stages E–G) are intentionally deferred.
