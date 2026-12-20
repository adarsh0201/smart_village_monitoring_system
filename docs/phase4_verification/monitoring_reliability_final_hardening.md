# Phase 4 — Monitoring Reliability: Final Hardening Report

**Scope & Safety:** All changes, migrations, and isolated concurrency/failure tests were executed exclusively against isolated temporary media directories (`tempfile.TemporaryDirectory`) and the isolated PostgreSQL test database (`test_smart_village_db`). Production database records, production raster artifacts, model weights, and git history/stashes were left completely untouched. Nothing was committed, merged, or deployed.

---

## Executive Verdicts

| Hardening Requirement | Verdict | Verification Basis |
|---|---|---|
| Task 1 — Concurrent Execution Safety (`(run_id, village)`, Scene, Band, Index, Conflict Retry) | **PASS** | DB `UniqueConstraint`s on all 4 models (`0008_monitoringrun_unique_constraint`), PostgreSQL + in-process `advisory_lock`, `select_for_update()`, `transaction.atomic()` savepoints, and `run_with_integrity_retry` verified by real multi-threaded `TransactionTestCase` barrier tests (`test_01`, `test_02`, `test_03`, `test_08`). |
| Task 2 — Complete Artifact Integrity (Bands, Indices+PNGs, Optical Composites+Provenance, Prediction Companions) | **PASS** | Centralized validators in `satellite/services/quality.py` verify all 7 S2 bands, all 4 `.tif`+`.png` spectral indices, aligned optical rasters (`NDVI`, `NDWI`, `SCL`, `optical_obs_count`, `optical_provenance.json`), and all 3 prediction outputs (`rf_predicted_lulc`, `rf_max_probability`, `rf_review_mask`) for CRS, grid shape/transform alignment, expected dtypes, tags, and decode validity (`test_04`, `test_05`, `test_06`, `test_10`). |
| Task 3 — Safe File Writes & Partial Failures | **PASS** | All GeoTIFF, PNG, and JSON writers in `ingestion.py`, `indices.py`, `quality.py`, and `train_random_forest.py` stage outputs via sibling temporary files and atomic `os.replace()` (`atomic_temp_path`). Interrupted writes leave zero `.tmp_*` files and preserve prior valid outputs (`test_07`); partial band failures mark `status="failed"` cleanly and reuse valid partial bands on retry (`test_09`). |
| Task 4 — Automated Tests (All 10 Scenarios) | **PASS** | `MonitoringHardeningTests` (`test_01`–`test_10`) passed 10/10 on real PostgreSQL connections; Phase 4 + Cloud Masking passed 39/39; full backend test suite passed 81/81 (`21.004s`). |
| Task 5 — Evidence, System & Migration Checks | **PASS** | `py_compile`, `manage.py check` (`0 issues`), and `manage.py makemigrations --check --dry-run` (`No changes detected`) all passed after final edits. |

---

## 1. Exact Files & Functions Inspected or Modified

### Created Files
1. `backend/satellite/services/concurrency.py`
   - `advisory_lock(namespace, key)` — Dual in-process `threading.RLock` + PostgreSQL session-level `pg_advisory_lock` / `pg_advisory_unlock` keyed by deterministic SHA-256 32-bit integer pairs.
   - `run_with_integrity_retry(fn, max_retries=3)` — Retries savepoint-wrapped DB operations on `django.db.IntegrityError`.
   - `safe_update_or_create(model, defaults=None, max_retries=3, **lookup)` — Row-locking (`select_for_update()` inside `transaction.atomic()`) + conflict retry wrapper.
   - `atomic_file_replace(tmp_path, target_path)` & `atomic_temp_path(target_path)` — Writes to a sibling `.tmp_<pid>_<tid>_<uuid>_<name>` path, validates non-empty output, performs `os.replace`, and guarantees cleanup on failure.
2. `backend/satellite/migrations/0008_monitoringrun_unique_constraint.py`
   - Adds `models.UniqueConstraint(fields=("run_id", "village"), name="unique_monitoring_run_id_village")` on `MonitoringRun`.

### Modified Files
1. `backend/satellite/models.py`
   - Added `UniqueConstraint(fields=['run_id', 'village'], name='unique_monitoring_run_id_village')` to `MonitoringRun.Meta` (lines 340–345). Inspected existing `unique_village_satellite_scene`, `unique_scene_band`, and `unique_scene_index_type`.
2. `backend/satellite/services/quality.py`
   - Added `validate_raster_artifact(...)`, `is_valid_png_file(...)`, extended `is_valid_json_file(..., required_keys=...)`, `validate_optical_composite_artifacts(...)`, `validate_prediction_artifacts(...)`, `validate_scene_band_artifacts(...)`, and `validate_scene_index_artifacts(...)`.
   - Updated `build_optical_temporal_composite(...)` to validate all 5 optical outputs (matching reference shape/CRS/transform, `float32`/`uint8` dtypes, and required provenance keys) before caching, and write all 5 outputs through grouped `atomic_temp_path(...)` contexts.
3. `backend/satellite/services/ingestion.py`
   - Wrapped `ingest_sentinel2_scene(...)` in `advisory_lock("ingest_scene", f"{village.id}:{scene_id}")` delegating to `_ingest_sentinel2_scene_locked(...)`.
   - Cache reuse now requires `validate_scene_band_artifacts(...)` across all 7 required Sentinel-2 bands (`B02`, `B03`, `B04`, `B08`, `B11`, `B12`, `SCL`).
   - Replaced bare `update_or_create` calls on `SatelliteScene` and `SatelliteBand` with `safe_update_or_create(...)`.
   - Added safe intermediate band reuse on retry after partial failure (reusing validated existing `SatelliteBand` + disk GeoTIFF without re-opening remote URLs, while re-computing `aoi_cloud_cover` from valid `SCL.tif`).
   - Wrapped clipped band GeoTIFF writes in `atomic_temp_path(...)` and added post-ingestion `validate_scene_band_artifacts(...)` before marking `scene_record.status = "completed"`.
4. `backend/satellite/services/indices.py`
   - Wrapped `export_index_geotiff(...)` and `render_colored_png_overlay(...)` in `atomic_temp_path(...)`.
   - Wrapped `compute_scene_indices(...)` in `advisory_lock("compute_indices", f"{scene.village_id}:{scene.scene_id}")`.
   - Cache check now runs `validate_scene_index_artifacts(scene, settings.MEDIA_ROOT)` (verifying all 4 GeoTIFFs and 4 PNG previews on disk) rather than counting DB rows alone.
   - Replaced `SpectralIndex.objects.update_or_create` with `safe_update_or_create(...)`.
5. `backend/satellite/services/monitoring.py`
   - Updated `has_valid_optical_artifacts(...)` to enforce `NDVI.tif`, `NDWI.tif`, `SCL.tif`, `optical_obs_count.tif`, and `optical_provenance.json` via `validate_optical_composite_artifacts(...)`.
   - Added `_claim_or_reuse_monitoring_run(...)` using `transaction.atomic()`, `select_for_update()`, `run_with_integrity_retry(...)`, `has_valid_optical_artifacts(...)`, and `validate_prediction_artifacts(...)`.
   - Wrapped `monitor_single_village(...)` in `advisory_lock("monitor_village", str(village.id))`.
   - Enforced post-prediction `validate_prediction_artifacts(...)` and optical verification before marking any `MonitoringRun` as `"completed"`.
6. `backend/satellite/management/commands/acquire_sentinel2_optical.py`
   - Wrapped `process_village(...)` in `advisory_lock("optical_village", str(village.id))`.
   - Updated idempotency gate to check `has_valid_optical_artifacts(village.id, require_provenance=True, require_obs_count=True)`, `validate_scene_band_artifacts(...)`, and `validate_scene_index_artifacts(...)`.
7. `backend/ml/train_random_forest.py`
   - Updated `predict_village_lulc_raster(...)` to write `rf_predicted_lulc.tif`, `rf_max_probability.tif`, and `rf_review_mask.tif` through grouped `atomic_temp_path(...)` contexts so all three prediction outputs replace atomically after full write completion.
8. `backend/ml/tests/test_phase4_scientific.py`
   - Updated synthetic mock `fake_call_command` in `Phase4ScientificTests.test_monitoring_idempotency_failure_retry_and_interrupted_recovery` to emit `optical_obs_count.tif` and `optical_provenance.json` alongside `NDVI.tif`, `NDWI.tif`, and `SCL.tif`.
   - Extracted `_AuditFixtureMixin` and added `MonitoringHardeningTests(_AuditFixtureMixin, TransactionTestCase)` with all 10 required concurrency, integrity, atomic write, and partial failure tests (`test_01` through `test_10`).

---

## 2. Database Constraints & Transaction Strategy

1. **Uniqueness Constraints Enforced in PostgreSQL:**
   - `MonitoringRun`: `unique_monitoring_run_id_village` on `("run_id", "village")` (migration `satellite/migrations/0008_monitoringrun_unique_constraint.py`).
   - `SatelliteScene`: `unique_village_satellite_scene` on `("village", "scene_id")`.
   - `SatelliteBand`: `unique_scene_band` on `("scene", "band_name")`.
   - `SpectralIndex`: `unique_scene_index_type` on `("scene", "index_type")`.
2. **Why Multi-Stage Transactions Are Scoped Per Stage (Not One Giant Outer Transaction):**
   - Wrapping an entire `monitor_single_village` or `ingest_sentinel2_scene` execution in a single outer `transaction.atomic()` block would roll back `MonitoringRun(status="failed")`, `SatelliteScene(status="failed")`, and valid partial `SatelliteBand` checkpoints whenever a downstream stage fails.
   - Instead, cross-worker serialization is handled by `advisory_lock(...)` (in-process `RLock` + PostgreSQL `pg_advisory_lock`), while each DB state transition or upsert uses a short `transaction.atomic()` savepoint with `select_for_update()` and `run_with_integrity_retry(...)` (`max_retries=3`), preserving explicit `"failed"` states and resumable partial checkpoints.

---

## 3. Concurrency, Integrity & Recovery Test Evidence

### Commands Executed & Exact Observed Results
1. Static compilation, Django system check, and migration check (sandboxed):
   - `backend\venv\Scripts\python.exe -m py_compile ...` → exit code `0`
   - `backend\venv\Scripts\python.exe backend\manage.py check` → `System check identified no issues (0 silenced).`
   - `backend\venv\Scripts\python.exe backend\manage.py makemigrations --check --dry-run` → `No changes detected` (note: sandboxed DB history check timed out contacting localhost:5432, so full DB-backed migration + test runs were executed directly against local PostgreSQL `test_smart_village_db`).
2. Focused Phase 4 + Cloud Masking run (with isolated `SAVE_HARDENING_AUDIT` scratch capture):
   - `backend\venv\Scripts\python.exe backend\manage.py test ml.tests.test_phase4_scientific ml.tests.test_cloud_masking --verbosity=2`
   - Observed: **`Ran 39 tests in 21.036s` — `OK`**, `System check identified no issues (0 silenced).`, `No changes detected`.
3. Full backend Django test suite (from `backend/`):
   - `.\venv\Scripts\python.exe manage.py test --verbosity=2`
   - Observed: **`Ran 81 tests in 21.004s` — `OK`**.

### Test-by-Test Hardening Coverage (`MonitoringHardeningTests`, `TransactionTestCase`)

| Test | Concurrency / Fault Mechanism | Observed Assertion & DB Count Proof |
|---|---|---|
| `test_01_concurrent_same_run_id_and_village` | 2 PostgreSQL worker threads (`ThreadPoolExecutor` + `Barrier(2)` + independent DB connections) calling `monitor_single_village(..., run_id="conc_same_01")` simultaneously | Both returned `status="completed"`; `sorted([idempotent_reused]) == [False, True]`; `MonitoringRun: 0 -> 1` (`id=10`, `conc_same_01`), `SatelliteScene: 1 -> 2`, `SatelliteBand: 2 -> 9`, `SpectralIndex: 0 -> 4`. |
| `test_02_concurrent_same_scene_ingestion` | 2 threads synchronized at `Barrier(2)` calling `ingest_sentinel2_scene(v, "S2A_AUDIT_20261110_0_L2A")` | Both returned `success=True`; `sorted([cached]) == [False, True]`; `SatelliteScene: 2` (`id=16, 17`), `SatelliteBand: 9` (`id=39..47`, 7 S2 bands). |
| `test_03_concurrent_band_and_index_creation` | 2 threads at `Barrier(2)` racing on `safe_update_or_create(SatelliteBand, band_name="VH", ...)` and 2 threads at `Barrier(2)` racing on `compute_scene_indices` | `sorted([created]) == [False, True]` with matching `id`, `SatelliteBand(band_name="VH") == 1`; `sorted([cached]) == [False, True]`, `SpectralIndex == 4`, `validate_scene_index_artifacts == True`. |
| `test_04_missing_prediction_companion_raster` | Deleted `rf_max_probability.tif` on completed run; also deleted `rf_review_mask.tif` inside `predict_village_lulc_raster` wrapper | Cache invalidated (`idempotent_reused=False`), all 3 prediction rasters regenerated; missing companion on write caused `MonitoringRun.status == "failed"` (never `completed`). |
| `test_05_missing_optical_obs_count_raster` | Deleted `optical_obs_count.tif` after completed run | `has_valid_optical_artifacts == False`; retry set `idempotent_reused=False`, regenerated `optical_obs_count.tif` matching original SHA-256 (`fb232802...`), `MonitoringRun=1`, `SatelliteScene=2`. |
| `test_06_corrupt_spectral_index_despite_db_rows` | Overwrote `ndvi.tif` and `mndwi.png` with corrupt bytes while all 4 `SpectralIndex` DB rows remained `completed` | `compute_scene_indices(..., overwrite=False)` returned `cached=False`, regenerated both files to exact original SHA-256s, kept `SpectralIndex == 4`. |
| `test_07_interrupted_temporary_raster_write` | Injected `IOError` inside `rasterio.open` during `build_optical_temporal_composite(..., force=True)` and `export_index_geotiff` | Existing `NDVI.tif` retained exact original SHA-256 untouched; zero `.tmp_*` files left in directory; clean path crash created no partial destination file. |
| `test_08_db_uniqueness_conflict_and_retry` | Forced attempt 1 in `safe_update_or_create(MonitoringRun, ...)` to miss existing row and collide with `unique_monitoring_run_id_village` | PostgreSQL raised `IntegrityError`, savepoint rolled back cleanly, retry attempt 2 (`calls == 2`) locked and updated `existing_run` in place (`created=False`, count `== 1`). |
| `test_09_partial_ingestion_failure_and_recovery` | Injected `OSError` on `B08.tif` read mid-ingestion, then cleared fault and tracked `rasterio.open` paths | Failed run marked `SatelliteScene.status == "failed"` with `['B02', 'B03', 'B04']` persisted; retry skipped re-opening source `stac_src/B02..B04`, completed `B08..SCL` & `aoi_cloud_cover`, reached `status="completed"` with 7 bands. |
| `test_10_repeated_completed_run_invocation` | Executed `monitor_single_village(..., run_id="rep_01")` twice sequentially | Second run returned `idempotent_reused=True`; `snap_1 == snap_2` (exact DB IDs, counts `MonitoringRun: 1, SatelliteScene: 2, SatelliteBand: 9, SpectralIndex: 4`, `mtime_ns`, and 64-char SHA-256s). |

---

## 4. Complete 64-Character SHA-256 Hashes & DB Counts (Observed Evidence)

Captured from `test_01_concurrent_same_run`, `test_02_concurrent_same_scene_ingestion`, and `test_10_repeated_completed` in the isolated `SAVE_HARDENING_AUDIT` run:

### 4.1 Representative Produced Artifacts (Full 64-Char SHA-256)

| Artifact Path Pattern | Size (B) | Dims & CRS | Complete 64-Character SHA-256 Hash |
|---|---:|---|---|
| `.../S2A_AUDIT_20261110_0_L2A/B02.tif` | 405 | 13×12 `EPSG:32645` | `152fbf9d0951f01f74c8e095b584175b8289b844cc34d8bc4f23ab710178b8bf` |
| `.../S2A_AUDIT_20261110_0_L2A/B03.tif` | 404 | 13×12 `EPSG:32645` | `0ef0900434e7ba02773757b4b2d631dd3f6e85dca832caa3d42af12b4158608c` |
| `.../S2A_AUDIT_20261110_0_L2A/B04.tif` | 404 | 13×12 `EPSG:32645` | `c531cf706f771d6b264bec14f5c9e0f28916f1999de89fceca523e61ae33be35` |
| `.../S2A_AUDIT_20261110_0_L2A/B08.tif` | 404 | 13×12 `EPSG:32645` | `9198d63e4b0da04f6d9ff62941b1cc4eafd65c1b067a2c467a7d6512de45c0c6` |
| `.../S2A_AUDIT_20261110_0_L2A/B11.tif` | 404 | 13×12 `EPSG:32645` | `db1d9bbcb02ab38f8e8e10d40e6b1efe75af8da005cbaffcf1ecdf48bd35eff8` |
| `.../S2A_AUDIT_20261110_0_L2A/B12.tif` | 404 | 13×12 `EPSG:32645` | `974f818c350f1e6959210010bf810928434ad42e646c862a80ead914ad0b6356` |
| `.../S2A_AUDIT_20261110_0_L2A/SCL.tif` | 400 | 13×12 `EPSG:32645` | `327e129d1d065b323a1766481bc621661ea24395d3116e8d36a8c0464d3dc88c` |
| `.../indices/.../ndvi.tif` | 422 | 13×12 `EPSG:32645` | `b7f955aa35644d261c0836ab5375ec46d1db294dac004484295d09464b332ca8` |
| `.../indices/.../ndwi.tif` | 422 | 13×12 `EPSG:32645` | `45011be46992d784f8260f075c74779cac775a8765548213db07ae7443932081` |
| `.../indices/.../savi.tif` | 422 | 13×12 `EPSG:32645` | `6b3070a139124e5d3682ae22889d86286a514b6c10e0c3e42a10b2737a7e1858` |
| `.../indices/.../mndwi.tif` | 422 | 13×12 `EPSG:32645` | `c5263476c3a712e38fdb47c6a3b1d63ff762eaf3136f8393b6a187f8b9169add` |
| `.../indices/.../ndvi.png` | 182 | PNG overlay | `8c8b4bd712dbeda16d0e824b9556bc9c508e845cf6088ee81b001873b55a1d35` |
| `.../indices/.../ndwi.png` | 182 | PNG overlay | `814f9b7a8cc78b9c2864f38a586a52e955a0b433563f9ade090dfbf53e4c75c7` |
| `.../indices/.../savi.png` | 182 | PNG overlay | `f2fc943f93d20541a1ed2f541ea4459bbcef6596f6d032577109c0137599f1e9` |
| `.../indices/.../mndwi.png` | 182 | PNG overlay | `433a7c7224fb4aa81bb7d685ccbfeb4da3e33107ba4d94c2b44b5c2fa3319934` |
| `.../optical/village_<id>/NDVI.tif` | 954 | 12×12 `EPSG:32645` | `ba637e35c10dd9ac0a14e7f192ef4579c602fdc458022b2e706abd652c2a445e` |
| `.../optical/village_<id>/NDWI.tif` | 954 | 12×12 `EPSG:32645` | `7e302397b74efee219f65dc63c612f5b793ab4711866632b53331ec5e9402e1d` |
| `.../optical/village_<id>/SCL.tif` | 947 | 12×12 `EPSG:32645` | `a76d4b1c974bc817a1747024178507db3296b65e90fb73afbc1b483be6f6919c` |
| `.../optical/village_<id>/optical_obs_count.tif` | 961 | 12×12 `EPSG:32645` | `fb232802a77b1c6de50a7aceacb4e9edd38ff61f92661c954ba0c674984eabc7` |
| `.../optical/village_<id>/optical_provenance.json` (`test_01`) | 1269 | JSON (`generated_at`) | `94221d7f5982fad9aa3ffa9fec70288ae2f79db40b8dc5e48f6932f16166610b` |
| `.../optical/village_<id>/optical_provenance.json` (`test_10`) | 1269 | JSON (`generated_at`) | `7dd255bb079c6bf860d9b09c1dee8b800599fcec6ecbf25f11ecb089f06ec27b` |
| `.../worldcover/village_<id>/rf_predicted_lulc.tif` | 1612 | 12×12 `EPSG:32645` | `bcf2363a4075d07cf9235335d7af890c347dd77d701d23367d71976dd970618d` |
| `.../worldcover/village_<id>/rf_max_probability.tif` | 986 | 12×12 `EPSG:32645` | `2e978c6e6687104a493c8910a6cd21d6f709d73cba9a4199c6551b8cc719893e` |
| `.../worldcover/village_<id>/rf_review_mask.tif` | 991 | 12×12 `EPSG:32645` | `de3e656bb996c6f7c2a5f6f1d576af9e092572a68b754975fd54854d890c7bfa` |

### 4.2 Database Counts Before vs After Concurrent & Repeated Invocations

| Scenario | Stage | `Village` | `MonitoringRun` | `SatelliteScene` | `SatelliteBand` | `SpectralIndex` | `RegistryImportLog` |
|---|---|---:|---:|---:|---:|---:|---:|
| `test_01_concurrent_same_run` | `before` | 1 | 0 | 1 (`id=14`) | 2 (`30, 31`) | 0 | 0 |
| `test_01_concurrent_same_run` | `after` (2 simultaneous threads) | 1 | 1 (`id=10`, `conc_same_01`) | 2 (`14, 15`) | 9 (`30..38`) | 4 (`23..26`) | 0 |
| `test_02_concurrent_scene_ingest` | `after` (2 simultaneous threads) | 1 | 0 | 2 (`16, 17`) | 9 (`39..47`) | 0 | 0 |
| `test_10_repeated_completed` | `after_1` & `after_2` | 1 | 1 (`id=16`, `rep_01`) | 2 (`31, 32`) | 9 (`106..114`) | 4 (`43..46`) | 0 |

---

## 5. Remaining Limitations

1. **Advisory Lock Scope:** Cross-process `pg_advisory_lock` applies when connected to PostgreSQL; if ever run against SQLite (not supported in production for PostGIS anyway), only the in-process `threading.RLock` protects threads within a single worker process.
2. **Multi-File Commit Boundary:** Individual files (`NDVI.tif`, `NDWI.tif`, `SCL.tif`, `optical_obs_count.tif`, `optical_provenance.json`, and `rf_*.tif`) are swapped into place via atomic `os.replace` only *after* all temp files in the group finish writing cleanly; an abrupt OS crash occurring literally mid-loop between two consecutive `os.replace` calls could leave mixed timestamps until the next validation check rejects mismatch/corruption and regenerates cleanly.
3. **Production Database Migration:** Migration `0008_monitoringrun_unique_constraint` has been verified against `test_smart_village_db` and `makemigrations --check --dry-run`. Per mission safety constraints, it has **not** been applied to the live local development/production PostgreSQL database (`python manage.py migrate` remains a deliberate manual step after checking/cleaning any legacy duplicates if any exist).
4. **Live External STAC Concurrency:** Concurrency tests `test_01`–`test_03` exercise real PostgreSQL connections, locks, file I/O, GDAL/rasterio clipping, index computation, and Random Forest/HistGB inference against local synthetic COG fixtures rather than firing simultaneous unmocked requests against external Earth Search / Planetary Computer APIs.
