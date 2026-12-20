# Final Read-Only Review — Monitoring Idempotency, Failure Retry & Recovery Audit

**Review Scope:** Read-only audit of code, database schema, automated test suite, and raw JSON evidence in `backend/ml/reports/monitoring_idempotency_evidence.json` and `docs/phase4_verification/monitoring_idempotency_audit.md`. No source code, database records, artifacts, tests, or model files were modified or executed against production data.

**Files Inspected:**
- `docs/phase4_verification/monitoring_idempotency_audit.md` (lines 1–166)
- `backend/ml/reports/monitoring_idempotency_evidence.json` (lines 1–2456)
- `backend/satellite/models.py` (lines 90–179, 250–343)
- `backend/satellite/services/monitoring.py` (lines 1–229)
- `backend/satellite/services/ingestion.py` (lines 1–266)
- `backend/satellite/services/quality.py` (lines 43–85, 195–225)
- `backend/satellite/management/commands/acquire_sentinel2_optical.py` (lines 150–185, 250–309)
- `backend/ml/tests/test_phase4_scientific.py` (lines 1029–1393)

---

## Executive Verdicts Summary

| Requirement Area | Verdict | Key Rationale |
|---|---|---|
| 1. Evidence Completeness (Full SHA-256, DB Counts, Record IDs) | **PARTIAL → PASS (Corrected Here)** | `backend/ml/reports/monitoring_idempotency_evidence.json` captures full 64-char SHA-256 digests, sizes, dimensions, CRS, and DB counts/IDs across all 3 scenarios, whereas `docs/phase4_verification/monitoring_idempotency_audit.md` only displayed 16-char hash prefixes in its summary table. Full 64-char hashes are documented below. |
| 2. Scene & Band Uniqueness (Sequential Execution) | **PASS** | Enforced at database level via `UniqueConstraint` on `SatelliteScene(village, scene_id)`, `SatelliteBand(scene, band_name)`, and `SpectralIndex(scene, index_type)`. |
| 2b. Scene & Band Uniqueness (Concurrent Execution) | **INSUFFICIENT EVIDENCE** | No concurrency/threading tests exist in `MonitoringIdempotencyAuditTests`. `ingest_sentinel2_scene` calls `update_or_create` outside `transaction.atomic()` without `select_for_update()` or `IntegrityError` handling, and writes GeoTIFFs directly without atomic file replacement. |
| 3. Run Lifecycle Semantics | **PARTIAL** | Same `run_id` + same village, same `run_id` + different village, distinct `run_id`, retry after failure, recovery after interruption, and repair of corrupt `rf_predicted_lulc.tif` / `NDVI.tif` work cleanly. However, short-circuit logic in `monitoring.py` does not verify companion outputs (`rf_max_probability.tif`, `rf_review_mask.tif`), and `MonitoringRun` lacks a DB uniqueness constraint on `(run_id, village)`. |
| 4. Failure & Transaction Safety | **PARTIAL** | Failed ingestion marks `SatelliteScene.status = "failed"` and failed monitoring marks `MonitoringRun.status = "failed"`, and subsequent retries reuse persisted stages without duplicating DB rows. However, `ingest_sentinel2_scene` is not wrapped in `transaction.atomic()`, leaving partial `SatelliteBand` rows/files persisted until retry. |

---

## 1. Evidence Completeness Verification (`monitoring_idempotency_evidence.json`)

The raw evidence JSON records isolated fixture runs on test village ID `99990` covering Test 1 (two identical requests + distinct `run_id` execution), Test 2 (injected failure + retry), and Test 3 (interruption + repeated recovery + corrupt raster repair). Unlike `monitoring_idempotency_audit.md` (which truncated hashes to 16 characters), the raw JSON contains complete 64-character SHA-256 digests.

### 1.1 Pre-Existing Fixture Artifacts (Reused Across All 3 Scenarios)

These input DEM, SAR, and reference WorldCover fixtures remained untouched (reused) across every run in all three tests:

| Relative Path | Size (B) | Dims | CRS | Complete SHA-256 Hash | Action Across Runs |
|---|---:|---|---|---|---|
| `satellite/dem/village_99990/elevation_aligned.tif` | 954 | 12×12 | `EPSG:32645` | `081e9ec715a9360b796de80613f055767aed0a226007c58666aacbe061be2581` | Reused |
| `satellite/dem/village_99990/slope_aligned.tif` | 954 | 12×12 | `EPSG:32645` | `48f06a0b1e1e57a742ab449ee874dd5cb0ab551fe7599aaad936babc6c5c725` | Reused |
| `satellite/sar/village_99990/S1A_AUDIT_SAR/VH_db.tif` | 954 | 12×12 | `EPSG:32645` | `7fe6b320a6c533ee09c7765dc2da9f1e068da742b81dad2e108264097cfa929c` | Reused |
| `satellite/sar/village_99990/S1A_AUDIT_SAR/VV_db.tif` | 954 | 12×12 | `EPSG:32645` | `39bda33e9026082bc423ad8ae401264499730ca428ac929f6de2969fcd5d2c71` | Reused |
| `satellite/worldcover/village_99990/worldcover_aligned.tif` | 516 | 12×12 | `EPSG:32645` | `f7cb5cc7c0d5a96d0f20ff0b3ad264bd2a5bd67ffd63a726c2b8a2700da95afd` | Reused |

### 1.2 Produced Scene, Index, Optical Composite & LULC Artifacts (Complete 64-Char SHA-256 Hashes)

Except for `optical_provenance.json` (which embeds a `generated_at` timestamp when newly generated), all raster and image outputs produced deterministic, byte-identical 64-character SHA-256 digests across Test 1, Test 2 retry, and Test 3 recovery/repair:

| Relative Path | Size (B) | Dims | CRS | Complete SHA-256 Hash |
|---|---:|---|---|---|
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B02.tif` | 405 | 13×12 | `EPSG:32645` | `152fbf9d0951f01f74c8e095b584175b8289b844cc34d8bc4f23ab710178b8bf` |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B03.tif` | 404 | 13×12 | `EPSG:32645` | `0ef0900434e7ba02773757b4b2d631dd3f6e85dca832caa3d42af12b4158608c` |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B04.tif` | 404 | 13×12 | `EPSG:32645` | `c531cf706f771d6b264bec14f5c9e0f28916f1999de89fceca523e61ae33be35` |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B08.tif` | 404 | 13×12 | `EPSG:32645` | `9198d63e4b0da04f6d9ff62941b1cc4eafd65c1b067a2c467a7d6512de45c0c6` |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B11.tif` | 404 | 13×12 | `EPSG:32645` | `db1d9bbcb02ab38f8e8e10d40e6b1efe75af8da005cbaffcf1ecdf48bd35eff8` |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/B12.tif` | 404 | 13×12 | `EPSG:32645` | `974f818c350f1e6959210010bf810928434ad42e646c862a80ead914ad0b6356` |
| `satellite/villages/99990/S2A_AUDIT_20261110_0_L2A/SCL.tif` | 400 | 13×12 | `EPSG:32645` | `327e129d1d065b323a1766481bc621661ea24395d3116e8d36a8c0464d3dc88c` |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/ndvi.tif` | 422 | 13×12 | `EPSG:32645` | `b7f955aa35644d261c0836ab5375ec46d1db294dac004484295d09464b332ca8` |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/ndwi.tif` | 422 | 13×12 | `EPSG:32645` | `45011be46992d784f8260f075c74779cac775a8765548213db07ae7443932081` |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/savi.tif` | 422 | 13×12 | `EPSG:32645` | `6b3070a139124e5d3682ae22889d86286a514b6c10e0c3e42a10b2737a7e1858` |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/mndwi.tif` | 422 | 13×12 | `EPSG:32645` | `c5263476c3a712e38fdb47c6a3b1d63ff762eaf3136f8393b6a187f8b9169add` |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/ndvi.png` | 182 | N/A | N/A | `8c8b4bd712dbeda16d0e824b9556bc9c508e845cf6088ee81b001873b55a1d35` |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/ndwi.png` | 182 | N/A | N/A | `814f9b7a8cc78b9c2864f38a586a52e955a0b433563f9ade090dfbf53e4c75c7` |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/savi.png` | 182 | N/A | N/A | `f2fc943f93d20541a1ed2f541ea4459bbcef6596f6d032577109c0137599f1e9` |
| `satellite/indices/villages/99990/S2A_AUDIT_20261110_0_L2A/mndwi.png` | 182 | N/A | N/A | `433a7c7224fb4aa81bb7d685ccbfeb4da3e33107ba4d94c2b44b5c2fa3319934` |
| `satellite/optical/village_99990/NDVI.tif` | 954 | 12×12 | `EPSG:32645` | `ba637e35c10dd9ac0a14e7f192ef4579c602fdc458022b2e706abd652c2a445e` |
| `satellite/optical/village_99990/NDWI.tif` | 954 | 12×12 | `EPSG:32645` | `7e302397b74efee219f65dc63c612f5b793ab4711866632b53331ec5e9402e1d` |
| `satellite/optical/village_99990/SCL.tif` | 947 | 12×12 | `EPSG:32645` | `a76d4b1c974bc817a1747024178507db3296b65e90fb73afbc1b483be6f6919c` |
| `satellite/optical/village_99990/optical_obs_count.tif` | 961 | 12×12 | `EPSG:32645` | `fb232802a77b1c6de50a7aceacb4e9edd38ff61f92661c954ba0c674984eabc7` |
| `satellite/worldcover/village_99990/rf_max_probability.tif` | 986 | 12×12 | `EPSG:32645` | `2e978c6e6687104a493c8910a6cd21d6f709d73cba9a4199c6551b8cc719893e` |
| `satellite/worldcover/village_99990/rf_predicted_lulc.tif` | 1612 | 12×12 | `EPSG:32645` | `bcf2363a4075d07cf9235335d7af890c347dd77d701d23367d71976dd970618d` |
| `satellite/worldcover/village_99990/rf_review_mask.tif` | 991 | 12×12 | `EPSG:32645` | `de3e656bb996c6f7c2a5f6f1d576af9e092572a68b754975fd54854d890c7bfa` |

**Timestamped Provenance File (`satellite/optical/village_99990/optical_provenance.json`, 1269 B):**
- `test_1` (`after_run_1`, `after_run_2_same_id`, `after_run_2_distinct_id`): `a06af6238956e97d675885060931edb7f6efeed541858549a5f8b66f2a67e33a` (reused unchanged across both repeats)
- `test_2` (`after_retry`): `1b8a40a5c7e2f0563b2214d094812e9f505d19c88582606cf2fbb4145b45ff79` (created on retry after earlier index/composite failure)
- `test_3` (`after_interruption`, `after_recovery_1`, `after_recovery_2_repeat`): `6b1a23981ef3a41acb367e3abae32917a329c9bda16f4293f2b43eb0280d3514` (created before interruption; reused unchanged across both recovery runs)
- `test_3` (`after_corrupt_repair`): `55a84b6567472a2a4221e75fb58113ae04e647e45a65016e7a30bdb2e8b52630` (regenerated alongside repaired `NDVI.tif`, `NDWI.tif`, `SCL.tif`, `optical_obs_count.tif`, and `rf_*.tif`)

### 1.3 Scenario Database Counts, Record IDs & Artifact State Transitions

#### Scenario 1 — Identical Monitoring Request Twice (`test_1`)

| Stage | `Village` | `MonitoringRun` | `SatelliteScene` | `SatelliteBand` | `SpectralIndex` | `RegistryImportLog` | Artifact Lifecycle |
|---|---|---|---|---|---|---|---|
| `before` | 1 | 0 | 1 (`id=1`, `S1A_AUDIT_SAR`) | 2 (`id=1..2`) | 0 | 0 | 5 pre-existing DEM/SAR/WorldCover inputs |
| `after_run_1` | 1 | 1 (`id=1`, `run_id=t1_same_id`, `status=completed`) | 2 (`id=1`, `id=2` `S2A_AUDIT_20261110_0_L2A`) | 9 (`id=1..9`) | 4 (`id=1..4`) | 0 | 7 S2 bands, 4 indices + 4 PNGs, 4 optical rasters + provenance, 3 RF LULC rasters **created** |
| `after_run_2_same_id` | 1 | 1 (`id=1`, unchanged) | 2 (`id=1, 2`) | 9 (`id=1..9`) | 4 (`id=1..4`) | 0 | All artifacts **reused** (short-circuit; identical hashes) |
| `after_run_2_distinct_id` | 1 | 2 (`id=1 t1_same_id`, `id=2 t1_second_exec`) | 2 (`id=1, 2`) | 9 (`id=1..9`) | 4 (`id=1..4`) | 0 | Execution history recorded in `MonitoringRun id=2`; all scene/band/index/composite/LULC artifacts **reused** with identical hashes |

#### Scenario 2 — Acquisition Failure Followed by Retry (`test_2`)

| Stage | `MonitoringRun` | `SatelliteScene` | `SatelliteBand` | `SpectralIndex` | `RegistryImportLog` | Artifact Lifecycle |
|---|---|---|---|---|---|---|
| `before` | 0 | 1 (`id=3`, S1 SAR) | 2 (`id=10, 11`) | 0 | 0 | Pre-existing fixture inputs only |
| `after_failure` | 1 (`id=3`, `run_id=t2_fail_retry`, `status=failed`, `acquisition_status=failed`, `prediction_status=failed`) | 2 (`id=3` S1, `id=4` S2) | 9 (`id=10..18`) | 0 | 0 | 7 S2 band files persisted before injected `compute_scene_indices` failure; no index/composite/LULC outputs created |
| `after_retry` | 1 (`id=3`, updated in place to `status=completed`, `acquisition_status=completed`, `prediction_status=completed`) | 2 (`id=3, 4` — reused) | 9 (`id=10..18` — reused) | 4 (`id=5..8` — created) | 0 | S2 band GeoTIFFs **reused**; indices, aligned optical rasters, provenance, and 3 RF LULC rasters **created** with identical hashes |

#### Scenario 3 — Interrupted Monitoring, Repeated Recovery & Corrupt Artifact Repair (`test_3`)

| Stage | `MonitoringRun` | `SatelliteScene` | `SatelliteBand` | `SpectralIndex` | `RegistryImportLog` | Artifact Lifecycle |
|---|---|---|---|---|---|---|
| `before` | 0 | 1 (`id=5`, S1 SAR) | 2 (`id=19, 20`) | 0 | 0 | Pre-existing fixture inputs only |
| `after_interruption` | 1 (`id=4`, `run_id=t3_crash_01`, `status=running`, `acquisition_status=completed`, `prediction_status=failed`) | 2 (`id=5, 6`) | 9 (`id=19..27`) | 4 (`id=9..12`) | 0 | S2 bands, indices, aligned optical rasters, provenance written before simulated crash prior to LULC inference |
| `after_recovery_1` | 1 (`id=4`, transitioned in place to `status=completed`) | 2 (`id=5, 6`) | 9 (`id=19..27`) | 4 (`id=9..12`) | 0 | Optical/scene artifacts **reused** via checkpoint; 3 RF LULC rasters (`rf_*.tif`) **created** |
| `after_recovery_2_repeat` | 1 (`id=4`, `status=completed`) | 2 (`id=5, 6`) | 9 (`id=19..27`) | 4 (`id=9..12`) | 0 | All artifacts **reused** (short-circuit; identical hashes) |
| `after_corrupt_repair` | 1 (`id=4`, `status=completed`) | 2 (`id=5, 6`) | 9 (`id=19..27`) | 4 (`id=9..12`) | 0 | Test corrupted `rf_predicted_lulc.tif` & `NDVI.tif` to 0 bytes; recovery detected corruption, **recreated/repaired** `NDVI.tif`, `NDWI.tif`, `SCL.tif`, `optical_obs_count.tif`, `rf_*.tif` to exact original hashes, and regenerated `optical_provenance.json` (`55a84b65...`) |

---

## 2. Scene, Band & Index Uniqueness Verification

### 2.1 Database Constraints (`backend/satellite/models.py`)

- **`SatelliteScene`** (lines 98–101): `models.UniqueConstraint(fields=["village", "scene_id"], name="unique_village_satellite_scene")`. Enforces strict database-level uniqueness per `(village, scene_id)` natural key.
- **`SatelliteBand`** (lines 171–174): `models.UniqueConstraint(fields=["scene", "band_name"], name="unique_scene_band")`. Enforces uniqueness per `(scene, band_name)`.
- **`SpectralIndex`** (lines 304–307): `models.UniqueConstraint(fields=["scene", "index_type"], name="unique_scene_index_type")`. Enforces uniqueness per `(scene, index_type)`.
- **`MonitoringRun`** (lines 314–343): Indexes `run_id` (`db_index=True`), with foreign key `village`, but defines **no** database-level `UniqueConstraint` on `(run_id, village)`. Duplicate `MonitoringRun` prevention for an explicit `run_id` relies solely on application-level lookup (`monitoring.py` lines 58–62).

### 2.2 Application Ingestion Logic (`backend/satellite/services/ingestion.py`)

- `ingest_sentinel2_scene` (lines 65–81) checks for an existing `SatelliteScene` with `village=village, scene_id=scene_id, status='completed'`, then verifies `len(existing_bands) >= 6` and validates every cached band file via `is_valid_raster_file(...)`. Note: checking `>= 6` bands permits reuse if a 7th band were missing when 6 exist, and `is_valid_raster_file` (lines 43–58 of `quality.py`) validates readability/dimensions/non-empty data rather than CRS/transform consistency.
- Scene and band persistence uses `SatelliteScene.objects.update_or_create(village=village, scene_id=scene_id, ...)` (lines 149–164) and `SatelliteBand.objects.update_or_create(scene=scene_record, band_name=band_key, ...)` (lines 234–245).

### 2.3 Concurrency & Race Condition Assessment (**INSUFFICIENT EVIDENCE**)

- `MonitoringIdempotencyAuditTests` in `backend/ml/tests/test_phase4_scientific.py` (lines 1029–1393) executes exclusively single-threaded sequential calls; concurrent multi-worker invocations are **not tested**.
- At the database tier, `unique_village_satellite_scene`, `unique_scene_band`, and `unique_scene_index_type` prevent duplicate `SatelliteScene`, `SatelliteBand`, and `SpectralIndex` rows from being committed under concurrency.
- However, at the application tier:
  1. `ingest_sentinel2_scene` calls `update_or_create` outside `transaction.atomic()`, without `select_for_update()`, and without catching/retrying `IntegrityError` if two concurrent workers race between the `SELECT` and `INSERT` steps of `update_or_create`.
  2. `MonitoringRun` has no DB `UniqueConstraint(fields=["run_id", "village"])`, so concurrent calls with the same explicit `run_id` for the same village could race past `monitoring.py` lines 58–62 and insert two `MonitoringRun` rows.
  3. GeoTIFF band/raster writes write directly to target paths (`rasterio.open(..., "w")`) rather than staging to a temporary file and atomically swapping via `os.replace`, risking torn reads/writes under concurrent execution on the same village.

---

## 3. Run Lifecycle Semantics Verification

Inspection of `backend/satellite/services/monitoring.py` (lines 27–229) confirms:

| Lifecycle Case | Code Location | Observed Behaviour | Verdict |
|---|---|---|---|
| Same `run_id` + same village (`explicit_run_id=True`) | `monitoring.py` L58–67, `test_phase4_scientific.py` `test_1` | Looks up `MonitoringRun.objects.filter(run_id=run_id, village=village)`. When `status == "completed"` and `not force` and `predicted_lulc_tif` passes `is_valid_raster_file(..., require_nonzero=True)`, returns idempotent short-circuit response (`idempotent_reuse`) without modifying DB or files. | **PASS** |
| Same `run_id` + different village | `monitoring.py` L59, L199, L213–219 | `run_scheduled_monitoring` shares one batch `run_id` across villages; filtering by `(run_id, village)` keeps each village's `MonitoringRun` independent. | **PASS** |
| New `run_id` (or omitted `run_id`) with identical inputs | `monitoring.py` L58–62, `test_phase4_scientific.py` `test_1` | Creates a new `MonitoringRun` record (`id=2` in `test_1`) to preserve audit history while `ingest_sentinel2_scene`, `acquire_sentinel2_optical`, and `derive_and_align_optical_indices` reuse existing scene/band/index/composite rasters with zero duplicates. | **PASS** |
| Retry after failure | `monitoring.py` L85–139, `test_phase4_scientific.py` `test_2` | Updates existing `failed` `MonitoringRun` (`id=3`) in place, checks `has_valid_optical_artifacts` before skipping optical checkpoint, preserves failed status cleanly on exception, and completes on retry with 0 duplicate scenes/bands. | **PASS** |
| Recovery after interruption (`status=running`) | `monitoring.py` L85–158, `test_phase4_scientific.py` `test_3` | Detects `existing_run` (`id=4`, `status="running"`), checks `has_valid_optical_artifacts(village.id, require_provenance=False)` (L85–99) to skip redundant optical recomputation (`acquisition_status="completed"` checkpoint L138–139), completes LULC inference, and transitions cleanly to `completed`. Repeated recovery short-circuits deterministically. | **PASS** |
| Repair after completed run loses/corrupts artifacts | `monitoring.py` L65–67, `quality.py` L43–69 & L217–223, `acquire_sentinel2_optical.py` L160–175, `test_phase4_scientific.py` `test_3` | Corrupt `rf_predicted_lulc.tif` (0-byte) fails `is_valid_raster_file(..., require_nonzero=True)` at `monitoring.py` L67, bypassing short-circuit; corrupt `NDVI.tif` fails `has_valid_optical_artifacts` / `derive_and_align_optical_indices` L219 and is regenerated. **Limitation:** `monitoring.py` L66–67 checks `predicted_lulc_tif` only and does **not** verify `max_probability_tif` or `review_mask_tif`; `quality.py` L217–223 does not check `optical_obs_count.tif`; and `acquire_sentinel2_optical.py` L167–168 checks `SpectralIndex` DB row count (`>= 2`) rather than disk integrity of `ndvi.tif`/`ndwi.tif`. | **PARTIAL** |

---

## 4. Failure Handling & Transaction Safety Verification

1. **Acquisition Failure Consistency (`ingestion.py` L149–266):**
   - `SatelliteScene` transitions from `"downloading"` to `"completed"` only after the band loop finishes, or to `"failed"` in the `except` block (L262–266).
   - Because `ingest_sentinel2_scene` does not wrap band acquisition in `transaction.atomic()`, any `SatelliteBand` rows and GeoTIFF files written before an error remain persisted on disk/DB even while `scene_record.status == "failed"`. On retry, `update_or_create` updates those rows in place under `unique_scene_band` without producing duplicate rows, so eventual consistency holds sequentially, though intermediate failed state contains partial bands.
2. **Monitoring Checkpoint & Exception Handling (`monitoring.py` L138–194):**
   - `run_rec.acquisition_status = "completed"` is saved immediately upon successful `acquire_sentinel2_optical` (L138–139).
   - If inference (`predict_village_lulc_raster`) or optical acquisition raises, `run_rec.status` is saved as `"failed"` with `prediction_status = "failed"` and `acquisition_status` accurately reflecting whether optical acquisition completed before the crash.
   - A completed run is never falsely reported `completed` when `rf_predicted_lulc.tif` is missing or all-zero (`monitoring.py` L67, L143–158). Companion outputs (`rf_max_probability.tif`, `rf_review_mask.tif`) remain an unverified edge case on short-circuit if independently corrupted while `rf_predicted_lulc.tif` remains valid.

---

## 5. Recommended Non-Urgent Hardening Backlog (For Future Phase)

No code edits were performed during this read-only review. If concurrency or companion-artifact resilience is targeted later:
1. Validate `max_probability_tif`, `review_mask_tif` (in `monitoring.py` L66–67) and `optical_obs_count.tif` (in `quality.py` L217–223) before short-circuiting.
2. Add `UniqueConstraint(fields=["run_id", "village"], condition=Q(run_id__gt=""), ...)` or atomic upsert + `IntegrityError` handling in `monitoring.py` and `ingestion.py`, plus atomic temp-file + `os.replace` writes for GeoTIFFs and a multi-threaded concurrency regression test.
