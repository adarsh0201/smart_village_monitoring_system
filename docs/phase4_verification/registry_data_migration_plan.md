# Phase 4 Remediation 1.1 — Existing Registry Data Migration Audit

**Date:** 2026-12-12  
**Branch:** `feature/phase4-scientific-validation` (working tree uncommitted; `stash@{0}` preserved)  
**Scope:** Audit how existing production `Village` records (`20` pilot rows) transition under the hardened registry verification rules, evaluate migration `0004`, inspect all status-assignment code paths, implement a dry-run/backup/rollback reconciliation workflow, and verify behaviour on an isolated test database.  
**Production DB Status:** Completely unmodified (`Villages: {'verified': 20}`, `ImportLogs: 2`, migration `[ ] 0004_alter_village_registry_status` unapplied).

---

## Executive Summary & Verdicts

| Task | Requirement | Audit & Verification Outcome | Verdict |
|---|---|---|---|
| **Task 1 — Inspect Migration 0004** | Inspect `0004_alter_village_registry_status.py` and effect on existing 20 records | Confirmed schema-only `AlterField` changing field `default` from `'verified'` to `'unverified'` with no `RunPython`/`RunSQL`. All 20 existing rows keep `'verified'` until explicitly reconciled. | **PASS** |
| **Task 2 — Verify Status Recalculation** | Trace `evaluate_registry_status`, `has_complete_registry_provenance`, serializers, importer, creation/update paths | Existing records are **not** auto-recalculated by migrations, ORM `save()`, or serializers. Identified all 5 paths able to assign `'verified'`, including a REST serializer gap where `VillageSerializer` does not mark `registry_status` read-only. | **PASS** |
| **Task 3 — Safe Data Migration Strategy** | Prepare dry-run, backup, rollback reconciliation without fabricating provenance or altering production | Added `reconcile_registry_statuses()` & `rollback_registry_statuses()` in `villages/services/registry.py` plus management command `reconcile_registry_statuses` (defaults to `--dry-run`). Captured live read-only `--dry-run` output for all 20 pilot rows. | **PASS** |
| **Task 4 — Review Status Semantics** | Confirm monitoring independence, geometry != official verification, LGD conflict safety | Verified in `monitoring.py` and `villages/views.py`: satellite acquisition, LULC prediction, and data-quality summaries never block on `registry_status != 'verified'`; LGD conflicts cannot overwrite existing records. | **PASS** |
| **Task 5 — Test Migration Behaviour** | Test schema `0004`, reconciliation, complete/incomplete retention, idempotency, rollback in isolated DB | Added `RegistryDataMigrationAuditTests` and `Migration0004SchemaBehaviorTest`; `30/30` tests pass on `test_smart_village_db` (`0` failures, `0` skipped). | **PASS** |

---

## Task 1 — Inspection of Migration `0004_alter_village_registry_status.py`

**Inspected file:** `backend/villages/migrations/0004_alter_village_registry_status.py` (`L1-L29`)

```python
    dependencies = [
        ('villages', '0003_registryimportlog'),
    ]

    operations = [
        migrations.AlterField(
            model_name='village',
            name='registry_status',
            field=models.CharField(
                choices=[
                    ('verified', 'Verified'),
                    ('pending_review', 'Pending Review'),
                    ('duplicate_flagged', 'Duplicate Flagged'),
                    ('unverified', 'Unverified'),
                ],
                db_index=True,
                default='unverified',
                help_text='Administrative registry verification status',
                max_length=32,
            ),
        ),
    ]
```

### Exact Findings

1. **Changes field default only:** `AlterField` modifies only Django's schema state and PostgreSQL column default (`default='verified'` -> `'unverified'`).
2. **Contains no `RunPython` or `RunSQL`:** There are zero row-level data operations in `0004`.
3. **Does not alter existing records:** Because `villages.registry_status` is already a `NOT NULL` column with existing values (`'verified'`), PostgreSQL retains `'verified'` on all **20 existing village rows** (`id=1..5` Rajasthan, `id=22..36` Uttar Pradesh) when `0004` is applied.
4. **Practical effect of applying `0004` alone:**
   - **New** `Village` rows created without an explicit `registry_status` value will now default to `'unverified'`.
   - **Existing** 20 pilot rows remain falsely marked `'verified'` until an explicit data reconciliation step updates them.
   - Proven by isolated test `Migration0004SchemaBehaviorTest.test_migration_0004_changes_default_only_without_mutating_existing_rows` (`test_smart_village_db`).

---

## Task 2 — Status Recalculation & All Paths Assigning `verified`

### 2.1 Are Existing Records Automatically Re-Evaluated?

**No.** Neither `has_complete_registry_provenance()` nor `evaluate_registry_status()` (`backend/villages/services/registry.py`) hooks into `Village.save()`, Django signals, migrations, or REST API views:

- **`has_complete_registry_provenance()` / `evaluate_registry_status()`** are invoked **only** inside `import_village_records()`.
- **`VillageListCreateView` / `VillageDetailView`** (`backend/villages/views.py:95-116`) save through `VillageSerializer` directly without calling `evaluate_registry_status()`.
- **Existing seeding & loader commands** (`seed_villages.py`, `seed_up_villages.py`, `seed_bulk_villages.py`, `load_village_shapefile.py`, `update_village_boundaries.py`) call `.update_or_create()` or `.save(update_fields=[...])` and never recalculate `registry_status`.

### 2.2 Inventory of Every Path That Can Assign `registry_status = 'verified'`

| # | Code Path | Location | Current Behavior | Assessment |
|---:|---|---|---|---|
| 1 | **Model / Migration Column Default** | `villages/models.py:52-63`, `villages/migrations/0002`, `0004` | Historically `'verified'` in `0002` (backfilled all 20 pilot rows); changed to `'unverified'` in `models.py:54` & `0004` (unapplied). | **Hardened in code** (pending `0004` + data reconciliation). |
| 2 | **Batch Registry Importer (`import_village_records`)** | `villages/services/registry.py:487-534` | Calls `evaluate_registry_status()`; sets `'verified'` **only** if all of `name`, `district`, `subdistrict`, `state`, `lgd_code`, `boundary`, `boundary_source`, and `boundary_version` are non-empty and `duplicate_conflict=False`. Re-importing an existing village via `exact_name_match` / `exact_lgd_match` re-evaluates its status (`'pending_review'` if still incomplete). | **Hardened.** |
| 3 | **REST API Serializer (`VillageSerializer`)** | `villages/serializers.py:97, 103` | `'registry_status'` is listed in `Meta.fields` (`L97`) and omitted from `read_only_fields = ['id', 'created_at', 'updated_at']` (`L103`), with no provenance check in `validate()` (`L115-L158`). On omitted field post-`0004`, DB defaults to `'unverified'`, **but an API client sending `"registry_status": "verified"` in `POST`/`PUT`/`PATCH` could bypass provenance checks.** | **Identified API Gap** — make `'registry_status'` read-only (or validate provenance in `VillageSerializer`) in a follow-up hardening change. |
| 4 | **Legacy Management Seeders & Boundary Loaders** | `seed_villages.py:72`, `seed_up_villages.py:236`, `seed_bulk_villages.py:242`, `load_village_shapefile.py:404`, `update_village_boundaries.py:153` | None set `registry_status` explicitly; new inserts post-`0004` get `'unverified'`, whereas existing rows retain their stored `'verified'` status on re-run. | **Needs deprecation or reconciliation** if legacy seeders are retained. |
| 5 | **Direct Django Admin / ORM / SQL** | Any caller of `Village.objects.create(registry_status='verified')` or `UPDATE villages` | Permitted at DB/ORM layer (choices check is application-level; no PostgreSQL check constraint on provenance columns). | Governed by admin permissions / audit procedures. |

---

## Task 3 — Safe Data Migration Strategy (`reconcile_registry_statuses`)

### 3.1 Implementation Overview

Implemented in `backend/villages/services/registry.py` and exposed via `backend/villages/management/commands/reconcile_registry_statuses.py`:

- **Helper Rules (`classify_verified_reconciliation_target`):**
  1. Inspects every `Village` row in `id` order (`determine_missing_provenance_fields`).
  2. Never fabricates `lgd_code`, `subdistrict`, `boundary_source`, or `boundary_version`.
  3. Never modifies geometry (`location`, `boundary`), `area_hectares`, `population`, administrative names, or `monitoring_status`.
  4. Never promotes `unverified`, `pending_review`, or `duplicate_flagged` rows to `verified`.
  5. For rows currently marked `registry_status == 'verified'`:
     - If `has_complete_registry_provenance(...)` is `True` -> retains `'verified'`.
     - If missing provenance under `--mode auto` (default):
       - **Partial provenance** (has any of `lgd_code`, `subdistrict`, `boundary_source`, `boundary_version`) -> transitions to `'pending_review'`.
       - **Zero official provenance** (all of `lgd_code`, `subdistrict`, `boundary_source`, `boundary_version` missing — true for all `20/20` pilot rows) -> transitions to `'unverified'`.
     - Supports `--mode unverified` or `--mode pending_review` override if administrators wish to route all incomplete records into a single review queue.
  6. Records full JSON before/after `backup_records` manifest (`--backup-file <path>`), executes DB updates atomically (`update_fields=["registry_status", "updated_at"]`), defaults to **read-only `--dry-run`** unless `--apply` is explicitly supplied, and supports atomic `--rollback <backup_file> --apply`.

### 3.2 Actual Read-Only Dry-Run Output Against Current 20 Pilot Villages

Executed read-only against the current local PostgreSQL state (zero writes performed):

- Command 1: `backend\venv\Scripts\python.exe backend/manage.py showmigrations villages`
```text
villages
 [X] 0001_initial
 [X] 0002_village_boundary_source_village_boundary_version_and_more
 [X] 0003_registryimportlog
 [ ] 0004_alter_village_registry_status
```

- Command 2: `backend\venv\Scripts\python.exe backend/manage.py reconcile_registry_statuses --dry-run` (summary excerpt + representative rows):
```json
{
  "dry_run": true,
  "missing_provenance_mode": "auto",
  "total_inspected": 20,
  "verified_retained": 0,
  "transition_candidates": 20,
  "updated_count": 0,
  "to_unverified": 20,
  "to_pending_review": 0,
  "already_non_verified_retained": 0,
  "backup_records": [
    {
      "id": 1,
      "name": "Piplantri",
      "district": "Rajsamand",
      "state": "Rajasthan",
      "previous_status": "verified",
      "new_status": "unverified",
      "missing_provenance": ["subdistrict", "lgd_code", "boundary_source", "boundary_version"],
      "has_boundary": true,
      "monitoring_status_preserved": "completed"
    },
    {
      "id": 22,
      "name": "Gahmar",
      "district": "Ghazipur",
      "state": "Uttar Pradesh",
      "previous_status": "verified",
      "new_status": "unverified",
      "missing_provenance": ["subdistrict", "lgd_code", "boundary_source", "boundary_version"],
      "has_boundary": true,
      "monitoring_status_preserved": "completed"
    }
  ],
  "retained_verified": []
}
```
*(All 20 rows — IDs `1..5` Rajasthan and IDs `22..36` Uttar Pradesh — exhibited identical missing fields `["subdistrict", "lgd_code", "boundary_source", "boundary_version"]`, `has_boundary: true`, and `monitoring_status_preserved: "completed"`.)*

### 3.3 Affected Record Counts & Before-and-After Examples

| Cohort / Scenario | Count | Previous Status | Target Status (`--mode auto`) | Missing / Preserved Attributes |
|---|---:|---|---|---|
| **Existing Rajasthan pilot villages** (`id=1..5`) | `5` | `verified` | `unverified` | Missing LGD/subdistrict/source/version; geometry & `monitoring_status` preserved untouched. |
| **Existing Uttar Pradesh pilot villages** (`id=22..36`) | `15` | `verified` | `unverified` | Missing LGD/subdistrict/source/version; geometry & `monitoring_status` preserved untouched. |
| **Total existing production transitions** | **`20`** | `verified` | **`unverified`** (`20`) | `0` verified retained; `0` rows mutated during audit. |
| *Simulated partial provenance (`__LegacyPartial__`, test DB)* | `1` | `verified` | `pending_review` | Has `lgd_code="205999"` + boundary; lacks `subdistrict`, `boundary_source`, `boundary_version`. |
| *Simulated complete provenance (`__VerifiedComplete__`, test DB)* | `1` | `verified` | `verified` (retained) | All provenance complete; untouched on apply, repeat, and rollback. |

---

## Task 4 — Verification of Status Semantics & Operational Separation

Inspected `backend/satellite/services/monitoring.py` (`L119-L284`), `backend/villages/views.py` (`L173-L384`), and `backend/villages/services/registry.py`:

1. **Registry verification is separate from monitoring eligibility:**
   - `monitor_single_village()` and `run_scheduled_monitoring()` query `Village.objects.all()` and check only spatial rasters (`worldcover_aligned.tif`, `elevation_aligned.tif`, `slope_aligned.tif`, `VV_db.tif`, `VH_db.tif`, optical composites). Neither filters or blocks on `registry_status`.
   - Verified in isolated test `test_monitoring_and_data_quality_independent_of_registry_status`: `'unverified'`, `'pending_review'`, and `'duplicate_flagged'` villages proceed cleanly into monitoring (`error` relates only to missing raster inputs, never `registry_status`) and return accurate `build_village_data_quality_summary()` telemetry (`satellite_status='acquisition_pending'`).
2. **Valid geometry does not establish official verification:**
   - All 20 pilot villages hold valid `MultiPolygon` geometries yet cleanly classify as `to_unverified` in `reconcile_registry_statuses`, and partial/valid boundaries without official provenance in `import_village_records()` evaluate to `'pending_review'`.
3. **Conflicting LGD identities cannot overwrite existing villages:**
   - Verified both in `RegistryProvenanceHardeningTests.test_lgd_duplicate_matching_scenarios` and `RegistryDataMigrationAuditTests.test_reconcile_dry_run_apply_idempotency_and_rollback`: attempting to re-import `"205884"` under conflicting state `'Rajasthan'` yields `flagged_for_review=1`, `skipped=1`, leaving the existing Uttar Pradesh village intact.

---

## Task 5 — Isolated Test Suite & Reproducible Production Execution / Rollback Plan

### 5.1 Executed Verification Commands (Post-Final-Edit)

1. **Bytecode Compilation:**
   - Command: `backend\venv\Scripts\python.exe -m py_compile backend/villages/services/registry.py backend/villages/management/commands/reconcile_registry_statuses.py backend/ml/tests/test_phase4_scientific.py`
   - Result: Exit code `0`.
2. **Django Migration Check:**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run`
   - Result: `No changes detected`.
3. **Isolated Test Execution (`test_smart_village_db`):**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific.RegistryDataMigrationAuditTests ml.tests.test_phase4_scientific.Migration0004SchemaBehaviorTest ml.tests.test_phase4_scientific.RegistryProvenanceHardeningTests ml.tests.test_phase4_scientific.Phase4ScientificTests villages.tests --verbosity=2`
   - Result: **`Ran 30 tests in 2.979s — OK`** (`0` failures, `0` skipped).
   - Verified behaviors in isolated DB:
     - `Migration0004SchemaBehaviorTest`: migrating `0003 -> 0004` changes DB default `'verified' -> 'unverified'` while preserving pre-existing rows unchanged and defaulting new rows to `'unverified'`.
     - `RegistryDataMigrationAuditTests`: dry-run makes zero mutations; `--apply` converts missing-provenance rows (`unverified` / `pending_review`) without modifying geometries/admin fields; complete-provenance records retain `'verified'`; incomplete records are never promoted; repeated reconciliation (`updated_count=0`) and repeated import are idempotent and conflict-safe; `--rollback <backup> --apply` restores previous statuses atomically.
4. **Post-Test Production DB Safety Verification:**
   - Query: `Villages: {'verified': 20}`, `ImportLogs: 2` — identical to pre-audit counts.

### 5.2 Approved Production Execution & Rollback Procedure (Pending Approval)

Do **not** execute until explicit user authorization is granted:

```powershell
# Step 1: Full PostgreSQL binary backup + JSON table snapshot
pg_dump -U postgres -d smart_village_db -F c -f backup_pre_registry_migration.dump
backend\venv\Scripts\python.exe backend/manage.py dumpdata villages.Village villages.RegistryImportLog --indent=2 -o backup_villages_pre_reconciliation.json

# Step 2: Apply pending schema migrations (0004 + satellite 0008 if pending)
backend\venv\Scripts\python.exe backend/manage.py migrate

# Step 3: Dry-run review & write explicit before/after backup manifest
backend\venv\Scripts\python.exe backend/manage.py reconcile_registry_statuses --dry-run --backup-file registry_reconciliation_backup.json

# Step 4: Apply status reconciliation atomically inside transaction.atomic()
backend\venv\Scripts\python.exe backend/manage.py reconcile_registry_statuses --apply --backup-file registry_reconciliation_backup.json
```

**Rollback Procedure:**
1. **Restore exact prior `registry_status` values atomically:**
   ```powershell
   backend\venv\Scripts\python.exe backend/manage.py reconcile_registry_statuses --rollback registry_reconciliation_backup.json --apply
   ```
2. **Optional schema default rollback (`0004 -> 0003`):**
   ```powershell
   backend\venv\Scripts\python.exe backend/manage.py migrate villages 0003
   ```
3. **Full snapshot fallback if ever required:** `manage.py loaddata backup_villages_pre_reconciliation.json` or `pg_restore`.

---

## Remaining Follow-Up Items (Out of Scope for Read-Only Audit)

1. Harden `VillageSerializer` ([serializers.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/serializers.py#L97-L103)) by adding `'registry_status'` to `read_only_fields` (or requiring complete provenance validation) so `POST/PUT/PATCH /api/villages/` cannot accept unverified `'verified'` values directly.
2. Execute the approved Step 1–4 production migration & reconciliation plan above.
3. Subsequently run a separate approved provenance backfill (linking verified LGD / Survey of India attributes from `vb_soi_*.GeoJSON` where IoU & admin identity match cleanly) and apply UI label updates from Phase 4 Remediation 1.
