# Phase 3.4A — Stored Area Reconciliation Safeguard Remediation

**Date:** 2026-12-13  
**Branch:** `feature/phase4-scientific-validation` (`stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development` preserved)  
**Production Database State (`smart_village_db`):** **UNMODIFIED** (`villages: 20`, `scenes: 48`, `bands: 236`, `indices: 140`, `monitoring_runs: 40`, `import_logs: 2`; Bhadla `id=4` remains `3500.0 ha`, Kuldhara `id=5` remains `1800.0 ha`, Gahmar `id=22` remains `822.83 ha`)  
**Final Verdict:** **`READY_FOR_PRODUCTION_BACKUP_AND_FINAL_PREFLIGHT`**

---

## 1. Implementation Changes

Hardened [reconcile_village_areas.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/reconcile_village_areas.py) to eliminate all safeguard gaps identified in [area_reconciliation_preflight_3_3.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/area_reconciliation_preflight_3_3.md):

1. **Selective Classification Filtering (`--classifications`):**
   - Dry-run defaults strictly to `["utm_projection_drift"]`; `legacy_seed_discrepancy` is **never** silently included by default.
   - Supported updatable classifications (`SUPPORTED_UPDATABLE_CLASSIFICATIONS`): `utm_projection_drift`, `legacy_seed_discrepancy`, `missing_stored_area`.
   - Non-updatable / protected classifications (`aligned_within_tolerance`, `boundary_authority_not_established`, `synthetic_buffer_boundary`, `missing_or_invalid_boundary`) and unknown classification names raise `CommandError` immediately (`parse_classifications_arg`).
   - `--apply` requires `--classifications` explicitly on the command line (never falls back silently).
   - Output reports `selected_count`, `skipped_count`, `protected_excluded_count`, and `updated_count`.

2. **Explicit Protected-Record Exclusions (`get_protected_record_exclusion`, `PROTECTED_VILLAGE_IDS`):**
   - **Kuldhara (`ID 5` / `is_boundary_authority_unestablished`)** -> classified `boundary_authority_not_established`, action `skip_preserve_abandoned_heritage_record`.
   - **Bhadla (`ID 4` / `"bhadla"` / synthetic 1.5 km 16-gon polygon or buffer provenance via `_is_synthetic_16gon_buffer`)** -> classified `synthetic_buffer_boundary`, action `skip_protected_synthetic_buffer`.
   - Exclusions are enforced both by ID/name and boundary metadata/geometry structure, cannot be bypassed via `--classifications`, and passing `--village-ids 4` or `--village-ids 5` (or any explicit ID resolving to a protected record) raises `CommandError`.

3. **Backup & Rollback Safeguards (`--backup-file`, `--rollback <backup_file>`):**
   - Running in default dry-run with `--backup-file <path>` writes a deterministic SHA-256-sealed JSON snapshot (schema `area_reconciliation_backup_v1`).
   - Running `--rollback <backup_file>` defaults to read-only `rollback_dry_run`, verifies checksum integrity, active DB identity, village ID/name match, boundary WKB SHA-256 fingerprint invariance, and that live `area_hectares` still matches `proposed_area_hectares`. Adding `--apply --confirm-db <db_name>` performs atomic `select_for_update()` restoration of `original_area_hectares` (plus `updated_at`) only.
   - Explicit disclosure: JSON backups provide field-level rollback only and **do not** replace a native PostgreSQL `pg_dump --format=custom` backup prior to production execution.

4. **Strict Write Protections & Static Write-Path Audit:**
   - `--apply` requires ALL five guards: `--apply`, `--confirm-db <active_db>`, explicit `--classifications`, valid pre-existing checksum-verified `--backup-file` matching active DB and classification filter, and `--expected-count <N>` matching selected record count and backup record count.
   - Inside `transaction.atomic()`, each row is locked via `select_for_update()` and re-checked immediately before write (protected status, boundary validity, geometry WKB SHA-256 match, recomputed classification inside selected classifications, unchanged stored `original_area_hectares`, and `proposed_area_hectares` match). Any validation failure aborts and rolls back the entire transaction.
   - Static audit of [reconcile_village_areas.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/reconcile_village_areas.py) confirms only two database write calls exist in the entire command—line 376 (rollback) and line 629 (apply)—both inside `transaction.atomic()`, updating solely `area_hectares` and `updated_at`.

---

## 2. Backup Format & Rollback Workflow

### Backup JSON Structure (`schema_version = "area_reconciliation_backup_v1"`)
Top-level keys written by `--dry-run --backup-file`:
- `schema_version`, `database`, `created_at_utc`, `area_calculation_method` (`"EPSG:6933 (calculate_geometry_area_hectares)"`), `area_crs` (`"EPSG:6933"`), `classifications_filter`, `counts` (`total_inspected`, `selected`, `skipped`, `protected_excluded`), `backup_note`, `checksum_sha256` (canonical SHA-256 over all fields excluding `checksum_sha256`), and `records[]` containing per-village:
  - `village_id`, `village_name`, `district`, `state`
  - `original_area_hectares`, `proposed_area_hectares`, `epsg6933_area_hectares`
  - `classification`, `boundary_area_method`, `boundary_crs`, `source_geometry_crs`
  - `geometry_wkb_sha256`

### Rollback Workflow
1. Preview rollback safely without writing:
   ```powershell
   backend\venv\Scripts\python.exe backend/manage.py reconcile_village_areas --rollback "<backup_json>"
   ```
2. Execute transactional rollback only with explicit confirmation:
   ```powershell
   backend\venv\Scripts\python.exe backend/manage.py reconcile_village_areas --rollback "<backup_json>" --apply --confirm-db smart_village_db
   ```
3. Note: If geometries changed or `area_hectares` was independently modified after reconciliation, rollback refuses to overwrite (`CommandError`). Full DB restore remains backed by `pg_restore` from native PostgreSQL `.dump`.

---

## 3. CLI Usage Examples

```powershell
# 1. Default read-only dry-run (selects only utm_projection_drift; excludes Kuldhara ID 5 & Bhadla ID 4; skips legacy & aligned)
backend\venv\Scripts\python.exe backend/manage.py reconcile_village_areas --dry-run

# 2. Dry-run generating pre-reconciliation checksum-sealed backup JSON (when ready & authorized)
backend\venv\Scripts\python.exe backend/manage.py reconcile_village_areas --dry-run --classifications utm_projection_drift --backup-file "backend\backups\area\area_reconcile_utm_pre_<UTC>.json"

# 3. Guarded production apply (requires all 5 safeguards + prior native pg_dump)
backend\venv\Scripts\python.exe backend/manage.py reconcile_village_areas --apply --confirm-db smart_village_db --classifications utm_projection_drift --backup-file "backend\backups\area\area_reconcile_utm_pre_<UTC>.json" --expected-count 9
```

---

## 4. Protected Records Verified on Live Production DB (`--dry-run`)

Live read-only `--dry-run` against `smart_village_db` (zero writes, zero backup files created):
```text
[DRY-RUN] Inspected 20 villages on 'smart_village_db' (classifications=utm_projection_drift | selected=9, skipped=9, protected_excluded=2, updated=0):
{'legacy_seed_discrepancy': 3, 'synthetic_buffer_boundary': 1, 'boundary_authority_not_established': 1, 'utm_projection_drift': 9, 'aligned_within_tolerance': 6}
```
- **`protected_excluded = 2`:**
  - `ID 4` (**Bhadla**, Phalodi, Rajasthan): `synthetic_buffer_boundary` (`skip_protected_synthetic_buffer`, `3500.0 ha` preserved).
  - `ID 5` (**Kuldhara**, Jaisalmer, Rajasthan): `boundary_authority_not_established` (`skip_preserve_abandoned_heritage_record`, `1800.0 ha` preserved).
- **`skipped = 9`:** `3 legacy_seed_discrepancy` (`Piplantri`, `Kothariya`, `Mandawa`) + `6 aligned_within_tolerance` (UP).
- **`selected = 9`:** Only the 9 UP `utm_projection_drift` records (`IDs 22, 23, 24, 25, 28, 29, 30, 35, 36`).

---

## 5. Automated & System Verification Results

All tests executed against isolated temporary test database `test_smart_village_db`:

1. **Focused Reconciliation Safeguard Suite (15 new + 4 Phase 3.1 tests):**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific.AreaReconciliationSafeguardTests ml.tests.test_phase4_scientific.AreaCalculationRemediation31Tests --verbosity=2`
   - Result: **`Ran 19 tests in 2.027s` — `OK`** (0 failures, 0 skipped).
   - Verified tests `test_01` through `test_15` in `AreaReconciliationSafeguardTests` ([test_phase4_scientific.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/ml/tests/test_phase4_scientific.py)):
     - `test_01_dry_run_never_writes`
     - `test_02_only_utm_projection_drift_records_selected`
     - `test_03_legacy_discrepancies_cannot_be_updated_accidentally`
     - `test_04_kuldhara_cannot_be_updated`
     - `test_05_bhadla_cannot_be_updated`
     - `test_06_invalid_classification_names_rejected`
     - `test_07_missing_backup_prevents_apply`
     - `test_08_wrong_database_confirmation_prevents_apply`
     - `test_09_backup_checksum_tampering_detected`
     - `test_10_wrong_database_rollback_rejected`
     - `test_11_geometry_changes_invalidate_rollback`
     - `test_12_changed_stored_values_invalidate_rollback`
     - `test_13_rollback_dry_run_does_not_write`
     - `test_14_successful_isolated_apply_and_rollback_restore_exact_originals`
     - `test_15_transaction_rolls_back_all_when_one_selected_record_fails`
2. **Full Backend Test Suite:**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific ml.tests.test_cloud_masking ml.tests.test_phase3_pipeline villages.tests satellite reports change_detection --verbosity=2`
   - Result: **`Ran 123 tests in 24.963s` — `OK`** (0 failures, 0 skipped).
3. **Django System Check:** `backend\venv\Scripts\python.exe backend/manage.py check` -> `System check identified no issues (0 silenced).`
4. **Django Migration Check:** `backend\venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run` -> `No changes detected`

---

## 6. Remaining Limitations & Production Execution Prerequisites

- **Limitations:**
  - The 3 remaining `legacy_seed_discrepancy` records (`Piplantri`, `Kothariya`, `Mandawa`) still lack authoritative LGD/Census revenue area citations and should remain excluded from automatic reconciliation (`--classifications utm_projection_drift` leaves them skipped).
  - JSON rollback restores only `Village.area_hectares` (and refreshes `updated_at`); full database point-in-time recovery requires `pg_dump`.
- **Mandatory Prerequisites Before Future Production `--apply`:**
  1. Take a native PostgreSQL 18.6 custom-format backup (`pg_dump --format=custom`) and record its SHA-256 hash.
  2. Run `--dry-run --classifications utm_projection_drift --backup-file <path>` and inspect the 9 selected records.
  3. Obtain explicit human authorization to run `--apply --confirm-db smart_village_db --classifications utm_projection_drift --backup-file <path> --expected-count 9`.

---

## 7. Final Verdict

**`READY_FOR_PRODUCTION_BACKUP_AND_FINAL_PREFLIGHT`** — All Phase 3.4A safeguard requirements and all 15 isolated safeguard/rollback tests passed (`123/123` full backend tests passing), while `smart_village_db` remains completely unchanged.
