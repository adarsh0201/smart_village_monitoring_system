# Phase 4 Remediation 1.3 — Production Registry Reconciliation Preflight Report

**Date:** 2026-12-13  
**Branch:** `feature/phase4-scientific-validation` (uncommitted remediation; `stash@{0}` preserved)  
**Assessment:** **PASS (Ready for Approved Execution)**  
**Production DB State:** Completely unmodified (`Villages: {'verified': 20}`, `0` updates applied, migration `[ ] 0004_alter_village_registry_status` unapplied).

---

## 1. Implementation Inspection & Resolved Defects (Task 1)

Inspected the live implementations of `backend/villages/services/registry.py`, `backend/villages/management/commands/reconcile_registry_statuses.py`, `backend/villages/models.py`, and migration `0004_alter_village_registry_status.py`.

### Verified Implementation Properties
- **Selection Criteria (`reconcile_registry_statuses`, `classify_verified_reconciliation_target`):** Scans `Village.objects.all().order_by("id")`. Only rows with `registry_status == 'verified'` lacking complete provenance (`has_complete_registry_provenance`) are candidates for transition (`'unverified'` if zero official provenance exists, `'pending_review'` if partial provenance exists). Non-`verified` records (`unverified`, `pending_review`, `duplicate_flagged`) are retained untouched and never promoted.
- **Transaction & Partial-Failure Safety:** Both `reconcile_registry_statuses(dry_run=False)` and `rollback_registry_statuses(dry_run=False)` execute saves inside `transaction.atomic()` updating **only** `["registry_status", "updated_at"]`, preventing partial updates or unintended changes to unrelated columns.
- **Dry-Run Read-Only Guarantee:** When `dry_run=True` (the command default unless `--apply` is passed), zero `save()` / SQL `UPDATE` / `INSERT` / `DELETE` statements execute.
- **Idempotency:** Repeated `reconcile_registry_statuses` returns `transition_candidates=0, updated_count=0`; repeated `rollback_registry_statuses` returns `restored_count=0, already_matching_count=20`.

### Defects Identified & Fixed During Preflight
1. **Pre-Commit Backup Ordering & Integrity Checksum (`reconcile_registry_statuses.py`, `registry.py`):** Previously, backup manifests lacked a SHA-256 verification digest, omitted per-row provenance/WKB fingerprint context (`subdistrict`, `lgd_code`, `boundary_source`, `boundary_version`, `boundary_wkb_sha256`), and wrote `--backup-file` after updates. **Fixed:** added deterministic `checksum_sha256` over canonical `backup_records`, embedded full provenance + WKB hashes + non-sensitive `database_identity`, and changed `reconcile_registry_statuses.py` to write the pre-state backup manifest **before** applying updates.
2. **Rollback Tamper & Identity Verification (`registry.py:rollback_registry_statuses`):** Previously, rollback matched rows only by primary key `id` without verifying checksum or identity consistency. **Fixed:** `rollback_registry_statuses()` now verifies `checksum_sha256` (when present) and asserts `(name, district, state)` match between DB row and backup entry before committing.
3. **Database Target Safety Guard (`reconcile_registry_statuses.py`):** Previously, nothing checked the target database name against operator intent. **Fixed:** added `--confirm-db <db_name>` (`CommandError` on mismatch) and non-sensitive `database_identity` output.

---

## 2. Production Database Identity & Baseline Preflight (Task 2)

Queried read-only through configured Django PostgreSQL connection (`backend/config/settings.py`):

| Property | Observed Value |
|---|---|
| **Vendor / Engine** | `postgresql` / `django.contrib.gis.db.backends.postgis` |
| **Configured & Runtime Database Name** | `smart_village_db` |
| **Host / Port** | `127.0.0.1` / `5432` |
| **Server Version** | PostgreSQL `18.6` on `x86_64-windows` (`64-bit`) |
| **Registry Status Counts** | `{'verified': 20}` (`20` total rows) |
| **Complete-Provenance Records** | `0` |
| **Incomplete-Provenance Records** | `20` |
| **Unchanged Baseline Fingerprint (`SHA-256`)** | `baf5a19134542e7d4f3e5094650134cfc56e88d69e8f23bcaa028252a6980403` |
| **Related Table Counts (Read-Only)** | `SatelliteScene: 46`, `SatelliteBand: 222`, `SpectralIndex: 132`, `MonitoringRun: 40`, `RegistryImportLog: 2` |

### Before-State Inventory & Unchanged Baseline Fingerprints (All 20 Pilot Villages)

All 20 rows currently have `registry_status='verified'`, `monitoring_status='completed'`, `lgd_code=NULL`, `subdistrict=""`, `boundary_source=""`, `boundary_version=""`, and valid `EPSG:4326` `MultiPolygon` geometry (`valid=True`):

| ID | Village | District | State | Area (ha) | Pop. | Location (`EPSG:4326`) | Boundary WKB `SHA-256` |
|---:|---|---|---|---:|---:|---|---|
| 1 | Piplantri | Rajsamand | Rajasthan | 1050.0 | 5120 | `POINT (73.7887 25.0847)` | `db56d09e10e82617c414fb449a571cf6aa80e64278d2104c0b5c5524a82dd13d` |
| 2 | Kothariya | Rajsamand | Rajasthan | 1420.0 | 4230 | `POINT (73.8708 24.9265)` | `5c7b7d5f15498ec335cc1e566a935cc9761aff03a95bd285fa1e502ac60db44b` |
| 3 | Mandawa | Jhunjhunu | Rajasthan | 2100.0 | 6500 | `POINT (75.1416 28.0518)` | `857139931eebadda4a213283d8470b1ba72d6939e786c732a2e9cf1533d9fb4f` |
| 4 | Bhadla | Phalodi | Rajasthan | 3500.0 | 1800 | `POINT (71.9167 27.5389)` | `ce6f98dd7d145d08467686ede835036c4a50c647a680b05371a16feb853518a8` |
| 5 | Kuldhara | Jaisalmer | Rajasthan | 1800.0 | `NULL` | `POINT (70.7833 26.8667)` | `76221e8eaebece566c4697ae44e230e4a1743e3af9fe35a291740b0b96a69893` |
| 22 | Gahmar | Ghazipur | Uttar Pradesh | 822.83 | 25994 | `POINT (83.80838077205628 25.498012144282452)` | `18771fd2e4d47e71c67d54fe0ba8637c7b5774bca356da8fa1079216b880f6e8` |
| 23 | Saifai | Etawah | Uttar Pradesh | 509.95 | 7141 | `POINT (78.96255388046247 26.959108320433398)` | `66ca0bf06980abef0cf8579d3cc6156484a0de92d5ace7cab8f8be7edc913aff` |
| 24 | Juggaur | Lucknow | Uttar Pradesh | 856.22 | 6200 | `POINT (81.08372574488955 26.873073583905853)` | `2153fb910ad6b1d56d7d528e1f737974458b13ff757918332ee58c7dd2b5faf1` |
| 25 | Itaunja | Lucknow | Uttar Pradesh | 241.91 | 7800 | `POINT (80.90217759106498 27.083003369748486)` | `824fcdb27517d4fdd2be83f14d313e91ba0e60b56b34f66ac0ee41e249323a02` |
| 26 | Dumri Khas | Gorakhpur | Uttar Pradesh | 20.16 | 5400 | `POINT (83.14351572257394 26.855090839014103)` | `eb7787302ce9e7b88df9b2103023ae3455c6a5078d7f1b01c6a985c1328e80ab` |
| 27 | Bhatkaon | Gorakhpur | Uttar Pradesh | 9.6 | 4300 | `POINT (83.46494931833969 26.417868211065837)` | `567e6bfad3a7b2bea5ed30db145b04b4b4d91bda7a808058afd5835426c3444a` |
| 28 | Chainpur | Deoria | Uttar Pradesh | 160.3 | 3900 | `POINT (83.75288742120946 26.688847116112548)` | `503510d364323550af22b656678fa3ed28c32e1bfe42238f4836112f30fc24e4` |
| 29 | Sonbarsa | Deoria | Uttar Pradesh | 77.94 | 4600 | `POINT (83.5876645339274 26.409625658275843)` | `ffc30abe8228ac64512b0330ff8e8c6e8a3506e16e9e79c3e30cba9dfdb08f7f` |
| 30 | Atirajpur | Etawah | Uttar Pradesh | 312.09 | 2800 | `POINT (78.97264070496192 26.970894614348406)` | `b4d49ca2ccf4d922033c184dd35679a6e43553a55dfe06115085bdb89653fc31` |
| 31 | Baidpura | Etawah | Uttar Pradesh | 270.39 | 4200 | `POINT (78.99396287725735 26.86806852515304)` | `320d03f8a7a5109ede7b5173a3d4bf72871d48df64544edb195f0df839bb6d76` |
| 32 | Parasana | Etawah | Uttar Pradesh | 611.82 | 3100 | `POINT (79.09894342389929 26.97240114409752)` | `94eb14b4237070a579d0577460fbf11d7f9ddb6bcafdc77c54240a4995d1b9df` |
| 33 | Phoolpur | Etawah | Uttar Pradesh | 233.0 | 2600 | `POINT (79.01461027971233 26.846052996669126)` | `16bbcdbf7e7b726fd093f2b2811e10e8f6a6aacd3779b9c484cea9cdceeadeb3` |
| 34 | Tulsipur | Etawah | Uttar Pradesh | 169.06 | 3400 | `POINT (79.05969996979387 26.894971129130145)` | `c8022926495156a532ae3c7f8d4c9aa795da1786f8c5eed3bccea45f7cded1c5` |
| 35 | Ujhiyani | Etawah | Uttar Pradesh | 307.34 | 3700 | `POINT (78.99072522555102 26.951982688866902)` | `27e06fc77e922cfb6b69578d2ff8f946f6a88cba87b9c341be600d97aad6d488` |
| 36 | Haswapara | Barabanki | Uttar Pradesh | 424.81 | 2950 | `POINT (81.07400945522228 27.198595531880056)` | `ae28eb68a92717f732c89b7fdee24ad132f9632a999adedbf298a0d19d184fbe` |

---

## 3. Production Backup Verification (Task 3)

- **Backup File Location:** `backend/backups/registry/registry_reconciliation_backup_20261212T2108Z.json` (stored strictly outside `frontend/` and static/public directories)
- **File Size:** `26,878` bytes
- **Whole-File `SHA-256`:** `1c90d6e3dbf71539779c196790884b7015fb8857ec1d275b2cd2d0cc54668d6a`
- **Canonical Records `checksum_sha256`:** `d715dfd8dac82ab8f582e10e16e94463dc30a9110c077bd9b83b92542c2a2fd0`
- **Record Count:** `20` (`[1, 2, 3, 4, 5, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36]`)
- **Integrity & Credential Check:** JSON parsed cleanly, canonical `checksum_sha256` verified byte-for-byte, zero credentials/passwords/secrets present, all `20` `boundary_wkb_sha256` hashes match production baseline.

---

## 4. Dry-Run Command & Observed Output (Task 4)

Command executed:
```powershell
backend\venv\Scripts\python.exe backend/manage.py reconcile_registry_statuses --dry-run --confirm-db smart_village_db --backup-file backend/backups/registry/registry_reconciliation_backup_20261212T2108Z.json
```

Observed output summary:
```json
{
  "dry_run": true,
  "database_identity": {
    "vendor": "postgresql",
    "engine": "django.contrib.gis.db.backends.postgis",
    "name": "smart_village_db",
    "host": "127.0.0.1",
    "port": "5432"
  },
  "total_inspected": 20,
  "verified_retained": 0,
  "transition_candidates": 20,
  "updated_count": 0,
  "to_unverified": 20,
  "to_pending_review": 0,
  "checksum_sha256": "d715dfd8dac82ab8f582e10e16e94463dc30a9110c077bd9b83b92542c2a2fd0"
}
```
Post-dry-run production verification confirmed `status_counts={'verified': 20}`, `incomplete=20`, and identical baseline fingerprint `baf5a19134542e7d4f3e5094650134cfc56e88d69e8f23bcaa028252a6980403` (`0` DB writes).

---

## 5. Exact Proposed Village-by-Village Changes

Every one of the 20 pilot villages (`id=1..5` Rajasthan; `id=22..36` Uttar Pradesh) transitions strictly as follows when `--apply` is later approved:

| Field | Before Value (All 20 Villages) | Proposed Value (All 20 Villages) | Reason |
|---|---|---|---|
| `registry_status` | `'verified'` | `'unverified'` | Missing `subdistrict`, `lgd_code`, `boundary_source`, and `boundary_version` (all 4 required official provenance attributes absent). |
| `updated_at` | Current timestamp | Reconciliation commit timestamp | `save(update_fields=["registry_status", "updated_at"])` |

---

## 6. Fields & Tables Guaranteed to Remain Unchanged

Reconciliation passes `update_fields=["registry_status", "updated_at"]` exclusively, guaranteeing zero modification to:
- Geometry & location: `boundary` (`MultiPolygon`, SRID `4326`), `location` (`Point`)
- Identity & attributes: `id`, `name`, `district`, `subdistrict`, `state`, `lgd_code`, `boundary_source`, `boundary_version`, `area_hectares`, `population`, `created_at`
- Monitoring state & tables: `monitoring_status` (`completed` on all 20), `last_monitored_at`, `SatelliteScene` (`46`), `SatelliteBand` (`222`), `SpectralIndex` (`132`), `MonitoringRun` (`40`), and `RegistryImportLog` (`2`)

---

## 7. Isolated Rollback Validation Evidence (Task 5)

Executed on Django's isolated `test_smart_village_db` without modifying production:

1. **`py_compile`:** `backend/villages/services/registry.py`, `backend/villages/management/commands/reconcile_registry_statuses.py`, `backend/ml/tests/test_phase4_scientific.py` exited `0`.
2. **Django checks:** `makemigrations --check --dry-run` reported `No changes detected`; `manage.py check` reported `System check identified no issues (0 silenced).`
3. **Full Test Run (`39/39 OK`):**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific.ProductionPreflightRollbackTests ml.tests.test_phase4_scientific.RegistryDataMigrationAuditTests ml.tests.test_phase4_scientific.Migration0004SchemaBehaviorTest ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests ml.tests.test_phase4_scientific.RegistryProvenanceHardeningTests ml.tests.test_phase4_scientific.Phase4ScientificTests villages.tests --verbosity=2`
   - Result: **`Ran 39 tests in 3.911s — OK`** (`0` failures, `0` skipped).
   - `test_rollback_from_prepared_production_backup_manifest_in_isolated_db`: loaded `registry_reconciliation_backup_20261212T2108Z.json` (`20` records), reconciled all 20 isolated rows (`to_unverified=20`), executed `--rollback <backup> --apply`, verified `checksum_verified=True`, `restored_count=20`, all statuses restored to `'verified'`, original provenance & `monitoring_status` & boundary WKTs & `area_hectares`/`population` preserved, and repeated `--rollback` returned idempotent `restored_count=0, already_matching_count=20`.
   - `test_backup_checksum_identity_mismatch_and_confirm_db_guards`: verified tampered `checksum_sha256` raises `ValueError("Backup checksum mismatch")` with 0 mutations, wrong `(name/district/state)` raises `ValueError("Identity mismatch")` with 0 mutations, wrong `--confirm-db` raises `CommandError`, and partial provenance (`lgd_code`, `subdistrict`) restores cleanly without alteration.

---

## 8. Risks, Unresolved Issues & Pending Human-Approved Execution

1. **Migration `0004_alter_village_registry_status` & `0008_monitoringrun_unique_constraint` remain unapplied in PostgreSQL** (per task safety rules). Applying `manage.py migrate` alongside reconciliation requires explicit human approval.
2. **Legacy CLI importers (`load_village_shapefile.py`, `update_village_boundaries.py`) and UI/README wording** (`Official Polygon`, `MultiPolygon Verified`, `Active`, etc.) remain unchanged pending dedicated follow-up tasks.
3. **Orphaned `RegistryImportLog` `id IN (1, 2)` (`test_fixture`)** remain untouched in PostgreSQL per safety rules.
4. **Approved Production Execution Commands (Hold Until Explicitly Approved):**
   ```powershell
   # Optional full binary DB backup first:
   # pg_dump -U postgres -d smart_village_db -F c -f backend/backups/registry/pre_reconcile_20261212.dump

   # Step 1 (when approved): apply pending schema migrations
   backend\venv\Scripts\python.exe backend/manage.py migrate

   # Step 2 (when approved): apply status reconciliation guarded by DB confirmation & fresh pre-commit backup
   backend\venv\Scripts\python.exe backend/manage.py reconcile_registry_statuses --apply --confirm-db smart_village_db --backup-file backend/backups/registry/registry_reconciliation_backup_20261212T2108Z.json
   ```

---

## 9. Final Preflight Assessment

**PASS** — Production database identity (`smart_village_db`), `20/20` baseline inventory & geometry fingerprints, checksummed external JSON backup (`registry_reconciliation_backup_20261212T2108Z.json`), explicit read-only dry-run, and isolated rollback tests (`39/39 OK`) are verified. **Awaiting explicit human approval before executing any schema migration or status update against production.**
