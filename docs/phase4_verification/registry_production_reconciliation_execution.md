# Phase 4 Remediation 1.3 — Production Registry Reconciliation Execution Report

**Date:** 2026-12-13  
**Target Database:** `smart_village_db` (`PostgreSQL 18.6` / PostGIS, `127.0.0.1:5432`)  
**Branch:** `feature/phase4-scientific-validation` (uncommitted; `stash@{0}` preserved)  
**Final Assessment:** **PASS**

---

## 1. Final Pre-Execution Safety Checks

All read-only safety checks passed before modifying production state:

1. **Database & Backup Verification:**
   - **Command:**
     ```powershell
     backend\venv\Scripts\python.exe -c "import hashlib, json; p='backend/backups/registry/registry_reconciliation_backup_20261212T2108Z.json'; raw=open(p,'rb').read(); d=json.loads(raw.decode('utf-8')); recomp=hashlib.sha256(json.dumps(d['backup_records'],sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest(); print(json.dumps({'exists': True, 'bytes': len(raw), 'file_sha256': hashlib.sha256(raw).hexdigest(), 'checksum_match': recomp==d['checksum_sha256'], 'checksum_sha256': recomp, 'records': len(d['backup_records'])}, indent=2))"
     ```
   - **Output:** `exists: true`, `bytes: 26878`, `file_sha256: 1c90d6e3dbf71539779c196790884b7015fb8857ec1d275b2cd2d0cc54668d6a`, `checksum_match: true`, `checksum_sha256: d715dfd8dac82ab8f582e10e16e94463dc30a9110c077bd9b83b92542c2a2fd0`, `records: 20`.
   - **Database Identity & Baseline Fingerprint (`preflight_inspect.py`):**
     - `configured_db` & `pg_runtime`: `smart_village_db` on `127.0.0.1:5432`
     - `status_counts`: `{'verified': 20}`, `complete: 0`, `incomplete: 20`
     - `unchanged_baseline_fingerprint_sha256`: `baf5a19134542e7d4f3e5094650134cfc56e88d69e8f23bcaa028252a6980403`
     - Related counts: `SatelliteScene: 46`, `SatelliteBand: 222`, `SpectralIndex: 132`, `MonitoringRun: 40`, `RegistryImportLog: 2`.

2. **Migration Inspection (`showmigrations` & `migrate --plan`):**
   - **Command:** `backend\venv\Scripts\python.exe backend/manage.py showmigrations` & `backend\venv\Scripts\python.exe backend/manage.py migrate --plan`
   - **Observed Pending Migrations:**
     - `satellite.0008_monitoringrun_unique_constraint` (`Create constraint unique_monitoring_run_id_village on model monitoringrun`) — unrelated to Phase 4 Remediation 1.3; held unapplied.
     - `villages.0004_alter_village_registry_status` (`Alter field registry_status on village`) — target migration.
   - **Targeted Plan Check (`migrate villages 0004 --plan`):**
     ```text
     Planned operations:
     villages.0004_alter_village_registry_status
         Alter field registry_status on village
     ```

---

## 2. Targeted Migration Execution

- **Command Executed:**
  ```powershell
  backend\venv\Scripts\python.exe backend/manage.py migrate villages 0004
  ```
- **Output:**
  ```text
  Operations to perform:
    Target specific migration: 0004_alter_village_registry_status, from villages
  Running migrations:
    Applying villages.0004_alter_village_registry_status... OK
  ```
- **Post-Migration Verification (`showmigrations villages satellite`):**
  ```text
  villages
   [X] 0001_initial
   [X] 0002_village_boundary_source_village_boundary_version_and_more
   [X] 0003_registryimportlog
   [X] 0004_alter_village_registry_status
  satellite
   [X] 0001_initial
   [X] 0002_alter_satelliteband_crs
   [X] 0003_spectralindex
   [X] 0004_alter_spectralindex_crs
   [X] 0005_alter_satelliteband_band_name_and_more
   [X] 0006_alter_satelliteband_crs
   [X] 0007_monitoringrun
   [ ] 0008_monitoringrun_unique_constraint
  ```
  *(Unrelated `satellite.0008_monitoringrun_unique_constraint` remained intentionally unapplied.)*

---

## 3. Production Registry Status Reconciliation (`--apply`)

- **Command Executed:**
  ```powershell
  backend\venv\Scripts\python.exe backend/manage.py reconcile_registry_statuses --apply --confirm-db smart_village_db --backup-file "backend/backups/registry/registry_reconciliation_backup_20261212T2108Z.json"
  ```
- **Observed Output Summary:**
  ```json
  {
    "dry_run": false,
    "generated_at_utc": "2026-12-13T06:15:03.642517+00:00",
    "database_identity": {
      "vendor": "postgresql",
      "engine": "django.contrib.gis.db.backends.postgis",
      "name": "smart_village_db",
      "host": "127.0.0.1",
      "port": "5432"
    },
    "missing_provenance_mode": "auto",
    "total_inspected": 20,
    "verified_retained": 0,
    "transition_candidates": 20,
    "updated_count": 20,
    "to_unverified": 20,
    "to_pending_review": 0,
    "already_non_verified_retained": 0,
    "checksum_sha256": "d715dfd8dac82ab8f582e10e16e94463dc30a9110c077bd9b83b92542c2a2fd0"
  }
  ```

---

## 4. Immediate Post-Execution Production Verification

### 4.1 Before / After Summary Table

| Metric / Verification Check | Before Execution | After Execution | Status |
|---|---|---|---|
| **Active Database** | `smart_village_db` (`127.0.0.1:5432`) | `smart_village_db` (`127.0.0.1:5432`) | **MATCH** |
| **`villages.0004` Migration** | `[ ]` (Pending) | `[X]` (Applied) | **APPLIED** |
| **`satellite.0008` Migration** | `[ ]` (Unapplied) | `[ ]` (Untouched) | **PRESERVED** |
| **`registry_status == 'verified'`** | `20` | `0` | **CORRECTED** |
| **`registry_status == 'unverified'`** | `0` | `20` | **CORRECTED** |
| **Incomplete Villages Marked `'verified'`** | `20` | `0` | **VERIFIED** |
| **Unchanged-Fields Fingerprint (`SHA-256`)** | `baf5a19134542e7d4f3e5094650134cfc56e88d69e8f23bcaa028252a6980403` | `baf5a19134542e7d4f3e5094650134cfc56e88d69e8f23bcaa028252a6980403` | **IDENTICAL** |
| **Monitoring Statuses (`all 20`)** | `completed` | `completed` | **UNCHANGED** |
| **Valid Geometries (`EPSG:4326 MultiPolygon`)** | `20 / 20` valid | `20 / 20` valid | **UNCHANGED** |
| **Provenance Fields (`lgd_code`, `subdistrict`, `boundary_source`, `boundary_version`)** | `0 / 20` populated | `0 / 20` populated | **UNCHANGED** |

### 4.2 Related Database Table Record Counts

| Table / Model | Before Count | After Count | Status |
|---|---:|---:|---|
| `Village` | `20` | `20` | **UNCHANGED** |
| `SatelliteScene` | `46` | `46` | **UNCHANGED** |
| `SatelliteBand` | `222` | `222` | **UNCHANGED** |
| `SpectralIndex` | `132` | `132` | **UNCHANGED** |
| `MonitoringRun` | `40` | `40` | **UNCHANGED** |
| `RegistryImportLog` | `2` | `2` | **UNCHANGED** |

### 4.3 Post-Execution Dry-Run & Backup Manifest Integrity Check

1. **Idempotent Post-Apply Dry-Run (`reconcile_registry_statuses --dry-run --confirm-db smart_village_db`):**
   - `total_inspected: 20`, `verified_retained: 0`, `transition_candidates: 0`, `updated_count: 0`, `to_unverified: 0`, `to_pending_review: 0`, `already_non_verified_retained: 20`.
2. **Backup File Integrity (`backend/backups/registry/registry_reconciliation_backup_20261212T2108Z.json`):**
   - Size: `26,878` bytes
   - Current File `SHA-256` (updated pre-commit timestamp `2026-12-13T06:15:03.642517+00:00` by `--backup-file` before DB commit): `30d05fbee7d0513d250ee371e9d0fe8f03eee0d31631b2f0f55b99c9cbb173be`
   - Canonical `backup_records` `checksum_sha256`: `d715dfd8dac82ab8f582e10e16e94463dc30a9110c077bd9b83b92542c2a2fd0` (`checksum_match: true`, `20` rollback records).

*(Frontend files, `README.md`, unrelated migrations, Git history/branch, and `stash@{0}` were untouched, and no commits or merges were performed.)*

---

## Final Assessment

**PASS** — `villages.0004_alter_village_registry_status` was applied cleanly without applying unrelated pending migrations, all `20/20` incomplete pilot villages transitioned atomically from `'verified'` to `'unverified'`, zero incomplete records remain `'verified'`, backup checksum integrity verified cleanly, and all boundaries, identities, provenance attributes, monitoring statuses, baseline fingerprints, and satellite/audit tables remain identically preserved.
