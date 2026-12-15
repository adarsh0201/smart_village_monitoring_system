# Phase 4 — Monitoring Idempotency, Failure Retry & Recovery Audit

**Date:** 2026-12-12  
**Isolation Guarantee:** All experiments ran against Django's isolated `test_smart_village_db` database and ephemeral `tempfile.TemporaryDirectory()` storage using synthetic UTM GeoTIFF fixtures for test village `__AuditIsolatedVillage__` (ID `99990`). Production database rows, existing village artifacts, and trained model files were untouched.

---

## Summary Verdicts

| Scenario | Verdict | Notes |
|---|---|---|
| **Test 1 — Identical monitoring request twice** | **PASS** | Same `run_id` is a strict no-op cache hit (`idempotent_reused=True`, 0 DB writes, all 23 artifact mtimes & SHA-256 untouched). Distinct `run_id` records 1 new execution-history `MonitoringRun` while reusing existing `SatelliteScene`/`SatelliteBand`/`SpectralIndex` and producing byte-identical deterministic LULC outputs without duplicates. |
| **Test 2 — Acquisition failure followed by retry** | **PASS** | Injected `compute_scene_indices` failure after `ingest_sentinel2_scene` succeeded leaves `MonitoringRun` marked `status="failed"` (`acquisition_status="failed"`, zero prediction files). Retry with same `run_id` reuses all 7 clipped S2 band GeoTIFFs (`reused_untouched`), updates `MonitoringRun` in place (`failed -> running -> completed`), creates 4 `SpectralIndex` + 3 prediction rasters, and creates zero duplicate scenes. |
| **Test 3 — Interrupted monitoring & recovery** | **PASS** | Interrupted `"running"` run with `acquisition_status="completed"` recovers without repeating optical acquisition; repeat recovery is a no-op; partial/corrupt 0-byte `NDVI.tif` and `rf_predicted_lulc.tif` are rejected by `is_valid_raster_file` / `has_valid_optical_artifacts` / `build_optical_temporal_composite`, never treated as complete, and repaired in place under the same `MonitoringRun` row with identical final SHA-256 hashes. |

---

## A. Actual Pipeline Lifecycle, Uniqueness Keys & Hardening Fixes Found

### 1. Execution & Task Orchestration
- **No Celery / external broker:** `backend/config/` contains only standard synchronous Django WSGI/ASGI modules (`asgi.py`, `settings.py`, `urls.py`, `wsgi.py`); batch execution runs synchronously via `manage.py monitor_villages` → `run_scheduled_monitoring` (`backend/satellite/services/monitoring.py#L197-L229`) → `monitor_single_village` (`monitoring.py#L46-L194`).
- **Stage flow inside `monitor_single_village`:**
  1. Resolve/create `MonitoringRun` checkpoint (`monitoring.py#L64-L110`).
  2. Set `Village.monitoring_status = "processing"` (`#L112-L113`).
  3. Run `acquire_sentinel2_optical` (`backend/satellite/management/commands/acquire_sentinel2_optical.py#L144-L313`):
     - Check existing aligned optical rasters + provenance (`#L159-L179`).
     - Search STAC → `ingest_sentinel2_scene` (`backend/satellite/services/ingestion.py#L49-L262`) → `SatelliteScene.objects.update_or_create` (`#L145-L160`) + `SatelliteBand.objects.update_or_create` (`#L230-L241`).
     - Compute 4 spectral indices via `compute_scene_indices` (`backend/satellite/services/indices.py#L430-L570`) → `SpectralIndex.objects.update_or_create` (`#L551-L565`).
     - Derive aligned 10 m UTM `NDVI.tif`, `NDWI.tif`, `SCL.tif`, `optical_obs_count.tif`, `optical_provenance.json` via `derive_and_align_optical_indices` (`backend/ml/train_random_forest.py#L213-L251`) → `build_optical_temporal_composite` (`backend/satellite/services/quality.py#L180-L470`).
  4. Checkpoint `MonitoringRun.acquisition_status = "completed"` (`monitoring.py#L142-L144`).
  5. Run `predict_village_lulc_raster` (`backend/ml/train_random_forest.py#L606-L800`), producing `rf_predicted_lulc.tif`, `rf_max_probability.tif`, and `rf_review_mask.tif`.
  6. Verify `rf_predicted_lulc.tif` exists and has non-zero valid AOI pixels (`monitoring.py#L148-L154`), save `output_artifacts` + `status = "completed"` + `Village.monitoring_status = "completed"`.
  7. On exception, transition `MonitoringRun.status = "failed"`, record `error_details`, mark incomplete stage `failed`, and mark `Village.monitoring_status = "failed"` (`monitoring.py#L178-L193`).
- **`RegistryImportLog` (`backend/villages/models.py#L139-L166`):** Only written during village registry batch imports (`import_village_records`), not during monitoring runs (`RegistryImportLog` count stays `0` throughout).

### 2. Database Uniqueness Keys & Natural Scene Identity

| Model (Table) | Source Location | Natural Key / Constraint | Enforcement Level |
|---|---|---|---|
| `SatelliteScene` (`satellite_scenes`) | `backend/satellite/models.py#L97-L102` | `UniqueConstraint(fields=['village', 'scene_id'], name='unique_village_satellite_scene')` | **Database-enforced** (`(village_id, scene_id)`). Prevents duplicate scenes per village regardless of caller. |
| `SatelliteBand` (`satellite_bands`) | `backend/satellite/models.py#L170-L175` | `UniqueConstraint(fields=['scene', 'band_name'], name='unique_scene_band')` | **Database-enforced** (`(scene_id, band_name)`). |
| `SpectralIndex` (`satellite_spectral_indices`) | `backend/satellite/models.py#L303-L308` | `UniqueConstraint(fields=['scene', 'index_type'], name='unique_scene_index_type')` | **Database-enforced** (`(scene_id, index_type)`). |
| `MonitoringRun` (`satellite_monitoring_runs`) | `backend/satellite/models.py#L314-L343` | `run_id` (indexed) + `village` FK; **no DB unique constraint** | **Application-enforced (`monitoring.py#L58-L101`)**. Intentional design: `run_scheduled_monitoring` shares a `batch_run_id` across different villages (`1..N` rows per batch), while repeated independent monitoring invocations generate new `run_id` audit rows, and explicit-`run_id` retries update the existing `(run_id, village)` row in place. |
| `Village` (`villages`) | `backend/villages/models.py#L120-L125` | `UniqueConstraint(fields=['name', 'district', 'state'], name='unique_village_district_state')` | **Database-enforced**. |

### 3. Production Defects Identified & Fixed During This Audit
Running the initial isolated tests exposed **three** real gaps around partial/corrupt artifacts:
1. **`build_optical_temporal_composite` (`backend/satellite/services/quality.py#L204-L216`)** and **`acquire_sentinel2_optical` (`#L159-L165`)** previously checked only `os.path.isfile(...)`, so a 0-byte or truncated corrupt `NDVI.tif` triggered an early skip return instead of regeneration. Fixed by adding shared `is_valid_raster_file` / `is_valid_json_file` (`quality.py#L43-L68`) and `has_valid_optical_artifacts` (`monitoring.py#L25-L43`).
2. **`ingest_sentinel2_scene` (`backend/satellite/services/ingestion.py#L69-L81`)** previously checked only DB `existing_scene.bands.count() >= 6` without checking disk readability; hardened to verify `is_valid_raster_file` on every band file.
3. **`monitor_single_village` (`monitoring.py#L85-L101`)** previously reused `existing_run` only when `status in ("failed", "running")`, which caused corrupt-output repair on a `"completed"` run with the same `run_id` to fall through to `MonitoringRun.objects.create(...)` and insert a duplicate `MonitoringRun`. Fixed to reuse `existing_run` whenever `(run_id, village)` already exists.

---

## B. Test 1 — Identical Monitoring Request Twice (`MonitoringIdempotencyAuditTests.test_1_identical_monitoring_request_twice`)

- **Fixture (`__AuditIsolatedVillage__`, ID `99990`, Uttar Pradesh):** Pre-staged `1` SAR `SatelliteScene` (`id=1`, `S1A_AUDIT_SAR`), `2` SAR `SatelliteBand`s (`VV`, `VH`), DEM/Slope/WorldCover `12x12` `EPSG:32645` rasters, and a local offline STAC L2A granule (`S2A_AUDIT_20261110_0_L2A`).
- **Execution sequence:**
  1. **Run 1 (`run_id="t1_same_id"`):** Full acquisition + compositing + inference.
  2. **Run 2a (`run_id="t1_same_id"`, identical ID):** Strict retry / duplicate request -> short-circuits (`idempotent_reused=True`).
  3. **Run 2b (`run_id="t1_second_exec"`, new execution ID, identical inputs):** Distinguishes legitimate execution history (`MonitoringRun` #2) while verifying zero duplicate scenes/artifacts and deterministic identical outputs.

### Database Counts & Record IDs

| Model | Before | After Run 1 (`t1_same_id`) | After Run 2a (`t1_same_id` repeat) | After Run 2b (`t1_second_exec`) | Duplicate Data Products? |
|---|---:|---:|---:|---:|---|
| `Village` | 1 | 1 (`id=99990`) | 1 (`id=99990`) | 1 (`id=99990`) | None |
| `MonitoringRun` | 0 | 1 (`id=1`, `t1_same_id`, `completed`) | 1 (`id=1`, no new row) | 2 (`id=1`, `id=2` `t1_second_exec`) | `id=2` is legitimate execution audit history |
| `SatelliteScene` | 1 (`id=1`) | 2 (`id=1` S1, `id=2` S2) | 2 (`id=1, 2`) | 2 (`id=1, 2`) | **0 duplicates** |
| `SatelliteBand` | 2 | 9 (+7 S2 bands `id=3..9`) | 9 | 9 | **0 duplicates** |
| `SpectralIndex` | 0 | 4 (`NDVI,NDWI,SAVI,MNDWI`) | 4 | 4 | **0 duplicates** |
| `RegistryImportLog` | 0 | 0 | 0 | 0 | N/A |

### Artifact Identities (after Run 1 → Run 2a → Run 2b)

| Relative Path (under `MEDIA_ROOT`) | Size (B) | Dims & CRS | SHA-256 (16-hex prefix) | Run 2a (`same_id`) | Run 2b (`distinct_id`) |
|---|---:|---|---|---|---|
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B02.tif` | 405 | `13x12 EPSG:32645` | `152fbf9d0951f01f` | Reused untouched | Reused untouched |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B03.tif` | 404 | `13x12 EPSG:32645` | `0ef0900434e7ba02` | Reused untouched | Reused untouched |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B04.tif` | 404 | `13x12 EPSG:32645` | `c531cf706f771d6b` | Reused untouched | Reused untouched |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B08.tif` | 404 | `13x12 EPSG:32645` | `9198d63e4b0da04f` | Reused untouched | Reused untouched |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B11.tif` | 404 | `13x12 EPSG:32645` | `db1d9bbcb02ab38f` | Reused untouched | Reused untouched |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B12.tif` | 404 | `13x12 EPSG:32645` | `974f818c350f1e69` | Reused untouched | Reused untouched |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/SCL.tif` | 400 | `13x12 EPSG:32645` | `327e129d1d065b32` | Reused untouched | Reused untouched |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/ndvi.tif` | 422 | `13x12 EPSG:32645` | `b7f955aa35644d26` | Reused untouched | Reused untouched |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/ndwi.tif` | 422 | `13x12 EPSG:32645` | `45011be46992d784` | Reused untouched | Reused untouched |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/savi.tif` | 422 | `13x12 EPSG:32645` | `6b3070a139124e5d` | Reused untouched | Reused untouched |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/mndwi.tif` | 422 | `13x12 EPSG:32645` | `c5263476c3a712e3` | Reused untouched | Reused untouched |
| `satellite/optical/village_99990/NDVI.tif` | 954 | `12x12 EPSG:32645` | `ba637e35c10dd9ac` | Reused untouched | Reused untouched |
| `satellite/optical/village_99990/NDWI.tif` | 954 | `12x12 EPSG:32645` | `7e302397b74efee2` | Reused untouched | Reused untouched |
| `satellite/optical/village_99990/SCL.tif` | 947 | `12x12 EPSG:32645` | `a76d4b1c974bc817` | Reused untouched | Reused untouched |
| `satellite/optical/village_99990/optical_obs_count.tif` | 961 | `12x12 EPSG:32645` | `fb232802a77b1c6d` | Reused untouched | Reused untouched |
| `satellite/optical/village_99990/optical_provenance.json` | 1269 | JSON | `a06af6238956e97d` | Reused untouched | Reused untouched |
| `satellite/worldcover/village_99990/rf_predicted_lulc.tif` | 1612 | `12x12 EPSG:32645` | `bcf2363a4075d07c` | Reused untouched | Overwritten in-place (identical SHA-256) |
| `satellite/worldcover/village_99990/rf_max_probability.tif` | 986 | `12x12 EPSG:32645` | `2e978c6e6687104a` | Reused untouched | Overwritten in-place (identical SHA-256) |
| `satellite/worldcover/village_99990/rf_review_mask.tif` | 991 | `12x12 EPSG:32645` | `de3e656bb996c6f7` | Reused untouched | Overwritten in-place (identical SHA-256) |

*(4 preview PNGs `ndvi.png`, `ndwi.png`, `savi.png`, `mndwi.png`, each `182` bytes, were likewise `reused_untouched` across both runs.)*

---

## C. Test 2 — Acquisition Failure Followed by Retry (`test_2_acquisition_failure_after_partial_stage_and_retry`)

- **Injected fault:** `compute_scene_indices` raises `RuntimeError("Injected SpectralIndex failure after band download")` **after** `ingest_sentinel2_scene` has already clipped and saved all 7 bands (`B02..B12, SCL`) and committed `SatelliteScene` + 7 `SatelliteBand` rows.
- **Retry:** Clear the injected failure and retry `monitor_single_village(v, run_id="t2_fail_retry")`.

### Database Counts & Transition Evidence

| Model | Before | After Failed Run | After Retry (`t2_fail_retry`) |
|---|---:|---:|---:|
| `MonitoringRun` | 0 | 1 (`id=3`, `status="failed"`, `acquisition_status="failed"`, `prediction_status="failed"`) | 1 (`id=3`, `status="completed"`, `recovered_from_status="failed"`, `acquisition_status="completed"`, `prediction_status="completed"`) |
| `SatelliteScene` | 1 (`id=3`) | 2 (`id=3` S1, `id=4` S2) | 2 (`id=3, 4` — **0 duplicates**) |
| `SatelliteBand` | 2 | 9 (+7 clipped S2 bands) | 9 (**0 duplicates**) |
| `SpectralIndex` | 0 | 0 | 4 (`NDVI, NDWI, SAVI, MNDWI`) |

### Artifact Comparison (`after_failure` → `after_retry`)

- All 7 clipped S2 band GeoTIFFs (`B02.tif`..`SCL.tif`, `13x12 EPSG:32645`) written before failure were **reused untouched** on retry (`mtime_ns` and SHA-256 unchanged).
- Missing downstream artifacts (`ndvi/ndwi/savi/mndwi` indices, aligned `NDVI/NDWI/SCL/optical_obs_count/optical_provenance.json`, and `rf_predicted_lulc.tif` / `rf_max_probability.tif` / `rf_review_mask.tif`) were **not present** after failure (no false completion) and **created** cleanly on retry with exact deterministic hashes matching Test 1 (`rf_predicted_lulc.tif` SHA-256 `bcf2363a4075d07c...`).

---

## D. Test 3 — Interrupted Monitoring, Recovery & Corrupt-Artifact Rejection (`test_3_interrupted_monitoring_and_corrupt_artifact_recovery`)

1. **Interruption:** Prediction fails mid-execution after optical compositing completes; `MonitoringRun` (`id=4`, `run_id="t3_crash_01"`) is left in `status="running"`, `acquisition_status="completed"`, `prediction_status="failed"`. Valid `NDVI.tif` (`954` B, `ba637e35c10dd9ac`), `NDWI.tif`, `SCL.tif`, `optical_provenance.json` exist on disk.
2. **Recovery Run 1:** Verifies `has_valid_optical_artifacts == True`, skips `acquire_sentinel2_optical` (asserted via `AssertionError` poison patch), creates prediction artifacts once, transitions `MonitoringRun id=4` from `running` → `completed`.
3. **Recovery Run 2 (Repeat):** Strict no-op (`idempotent_reused=True`, all 23 files untouched).
4. **Corrupt / Partial Artifact Injection:**
   - Truncated `rf_predicted_lulc.tif` to 0 bytes → `is_valid_raster_file` returns `False` → recovery refuses cache hit (`idempotent_reused=False`) and regenerates valid `rf_predicted_lulc.tif` (`1612` B, `bcf2363a4075d07c`) in place under the same `MonitoringRun id=4`.
   - Replaced `NDVI.tif` with 7-byte invalid payload `b"corrupt"` on an interrupted run → `has_valid_optical_artifacts` returns `False` and `build_optical_temporal_composite` refuses to short-circuit → repairs `NDVI.tif` (`954` B, `ba637e35c10dd9ac`), overwrites deterministic prediction (`bcf2363a4075d07c`), keeps `MonitoringRun` = `1` (`id=4`), `SatelliteScene` = `2` (`id=5, 6`), `SatelliteBand` = `9`, `SpectralIndex` = `4`.

| Model | Before | After Interruption | Recovery 1 | Recovery 2 (Repeat) | After Corrupt-File Repair |
|---|---:|---:|---:|---:|---:|
| `MonitoringRun` | 0 | 1 (`id=4`, `running`) | 1 (`id=4`, `completed`) | 1 (`id=4`, `completed`) | 1 (`id=4`, `completed`) |
| `SatelliteScene` | 1 (`id=5`) | 2 (`id=5, 6`) | 2 (`id=5, 6`) | 2 (`id=5, 6`) | 2 (`id=5, 6`) |
| `SatelliteBand` | 2 | 9 | 9 | 9 | 9 |
| `SpectralIndex` | 0 | 4 | 4 | 4 | 4 |

---

## E. Commands Executed & Observed Test Outputs

```powershell
# Isolated Phase 4 monitoring idempotency audit suite (from backend/)
.\venv\Scripts\python.exe manage.py test ml.tests.test_phase4_scientific.MonitoringIdempotencyAuditTests -v 2

# Full backend regression suite (from backend/)
.\venv\Scripts\python.exe manage.py test ml.tests.test_cloud_masking ml.tests.test_phase3_pipeline ml.tests.test_phase4_scientific villages.tests -v 2
```

**Observed Output:**
```text
test_1_identical_monitoring_request_twice (ml.tests.test_phase4_scientific.MonitoringIdempotencyAuditTests.test_1_identical_monitoring_request_twice)
Test 1: Identical monitoring request twice (same run_id reuse + distinct execution history). ... ok
test_2_acquisition_failure_after_partial_stage_and_retry (ml.tests.test_phase4_scientific.MonitoringIdempotencyAuditTests.test_2_acquisition_failure_after_partial_stage_and_retry)
Test 2: Earlier ingestion stage succeeds (scene+bands saved), index computation fails, retry completes with zero duplicates. ... ok
test_3_interrupted_monitoring_and_corrupt_artifact_recovery (ml.tests.test_phase4_scientific.MonitoringIdempotencyAuditTests.test_3_interrupted_monitoring_and_corrupt_artifact_recovery)
Test 3: Interrupted run recovery detects valid intermediates, rejects corrupt/0-byte artifacts, and avoids duplicates. ... ok
...
----------------------------------------------------------------------
Ran 46 tests in 7.625s

OK
Destroying test database for alias 'default' ('test_smart_village_db')...
 OK
System check identified no issues (0 silenced).
```
