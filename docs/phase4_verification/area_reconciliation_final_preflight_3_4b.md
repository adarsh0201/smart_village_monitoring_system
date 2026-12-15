# Phase 3.4B — Native PostgreSQL Backup and Final Production Reconciliation Preflight

**Date:** 2026-12-13  
**Branch:** `feature/phase4-scientific-validation` (`stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development` preserved)  
**Target Production DB:** `smart_village_db` (**UNMODIFIED** — `--apply` not run)  
**Final Verdict:** **`READY_FOR_EXPLICIT_PRODUCTION_RECONCILIATION_APPROVAL`**

---

## 1. Independent Phase 3.4A Code Review

Reviewed [reconcile_village_areas.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/reconcile_village_areas.py) (lines 1–658), [area.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/area.py), and `AreaReconciliationSafeguardTests` ([test_phase4_scientific.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/ml/tests/test_phase4_scientific.py)):

- **Default Mode & Scope:** `apply_changes = bool(options.get("apply")) and not bool(options.get("dry_run"))` enforces read-only dry-run by default; `parse_classifications_arg` defaults dry-run strictly to `["utm_projection_drift"]`. **PASS**
- **Classification Validation:** Invalid names, `aligned_within_tolerance`, `boundary_authority_not_established`, `synthetic_buffer_boundary`, and `missing_or_invalid_boundary` are rejected with `CommandError`. **PASS**
- **Protected Records:** `get_protected_record_exclusion` permanently excludes `ID 5` / Kuldhara (`boundary_authority_not_established`) and `ID 4` / Bhadla / synthetic 1.5 km 16-gon buffers (`_is_synthetic_16gon_buffer`), and `parse_village_ids_arg` rejects explicit CLI requests for IDs `4` or `5`. **PASS**
- **Five `--apply` Guards:** Enforces `--apply`, `--confirm-db == active_db`, explicit `--classifications`, pre-existing checksum-verified `--backup-file` matching active DB & classification filter, and `--expected-count == len(selected_records)`. **PASS**
- **Transaction & Row Revalidation:** Inside a single `transaction.atomic()`, each row is locked (`select_for_update()`), rechecked for protected exclusion, geometry WKB SHA-256 invariance, classification membership, unchanged `original_area_hectares`, and `proposed_area_hectares` match before updating solely `area_hectares` and `updated_at`. Any failure aborts and rolls back the entire transaction. **PASS**
- **Rollback Verification:** `_handle_rollback` checks backup SHA-256, DB identity, village ID/name, geometry WKB SHA-256, and confirms live `area_hectares` matches `proposed_area_hectares` before restoring `original_area_hectares`. **PASS**
- **Minor Non-Blocking Observations Noted:** `--backup-file` in `--dry-run` overwrites if an existing file path is reused (mitigated by using unique UTC timestamps), and `--expected-count` is optional during `--rollback --apply`. Neither compromises reconciliation safety.

---

## 2. Safeguard Test Results

- Command: `backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific.AreaReconciliationSafeguardTests --verbosity=2`
- Result: **`Ran 15 tests in 0.756s` — `OK`** (`test_01` through `test_15`, covering dry-run immutability, default `utm_projection_drift` selection, legacy/Kuldhara/Bhadla exclusions, invalid classification/DB/backup errors, checksum tampering detection, geometry/area-change rollback blocks, rollback dry-run, full apply+rollback roundtrip, and mid-transaction rollback).
- Django checks: `System check identified no issues (0 silenced).`

---

## 3. All-20-Village Refreshed Comparison Table (`smart_village_db`)

*(Recalculated at full precision directly via PostGIS `ST_Area(ST_Transform(boundary, 6933)) / 10000.0` and independently verified via Shapely/`pyproj`. All 20 records have `registry_status = "unverified"`, `geometry_valid = true`, `SRID = 4326`, `lgd_code = None`, `subdistrict = None`, `boundary_source = None`, `boundary_version = None`.)*

| ID | Village | State (District) | Stored (ha) | Full-Precision EPSG:6933 (ha) | Diff Full (ha) | Geometry WKB SHA-256 (prefix / full in baseline JSON) | Classification | Boundary Authority |
|---:|---|---|---:|---:|---:|---|---|---|
| 1 | Piplantri | RJ (Rajsamand) | 1050.00 | 273.30319666684574 | +776.69680333 | `db56d09e10e82617c414fb449a571cf6aa80e64278d2104c0b5c5524a82dd13d` | `legacy_seed_discrepancy` | `registry_unverified` |
| 2 | Kothariya | RJ (Rajsamand) | 1420.00 | 296.84104757177164 | +1123.15895243 | `5c7b7d5f15498ec335cc1e566a935cc9761aff03a95bd285fa1e502ac60db44b` | `legacy_seed_discrepancy` | `registry_unverified` |
| 3 | Mandawa | RJ (Jhunjhunu) | 2100.00 | 1889.4152808147855 | +210.58471919 | `857139931eebadda4a213283d8470b1ba72d6939e786c732a2e9cf1533d9fb4f` | `legacy_seed_discrepancy` | `registry_unverified` |
| 4 | Bhadla | RJ (Phalodi) | 3500.00 | 687.9707620359674 | +2812.02923796 | `ce6f98dd7d145d08467686ede835036c4a50c647a680b05371a16feb853518a8` | `synthetic_buffer_boundary` | `registry_unverified` |
| 5 | Kuldhara | RJ (Jaisalmer) | 1800.00 | 688.8474502877492 | +1111.15254971 | `76221e8eaebece566c4697ae44e230e4a1743e3af9fe35a291740b0b96a69893` | `boundary_authority_not_established` | `boundary_authority_not_established` |
| 22 | Gahmar | UP (Ghazipur) | 822.83 | 821.8673505712031 | +0.96264943 | `18771fd2e4d47e71c67d54fe0ba8637c7b5774bca356da8fa1079216b880f6e8` | `utm_projection_drift` | `registry_unverified` |
| 23 | Saifai | UP (Etawah) | 509.95 | 509.8467888597244 | +0.10321114 | `66ca0bf06980abef0cf8579d3cc6156484a0de92d5ace7cab8f8be7edc913aff` | `utm_projection_drift` | `registry_unverified` |
| 24 | Juggaur | UP (Lucknow) | 856.22 | 856.9035059312785 | -0.68350593 | `2153fb910ad6b1d56d7d528e1f737974458b13ff757918332ee58c7dd2b5faf1` | `utm_projection_drift` | `registry_unverified` |
| 25 | Itaunja | UP (Lucknow) | 241.91 | 242.10247157336642 | -0.19247157 | `824fcdb27517d4fdd2be83f14d313e91ba0e60b56b34f66ac0ee41e249323a02` | `utm_projection_drift` | `registry_unverified` |
| 26 | Dumri Khas | UP (Gorakhpur) | 20.16 | 20.151662961221295 | +0.00833704 | `eb7787302ce9e7b88df9b2103023ae3455c6a5078d7f1b01c6a985c1328e80ab` | `aligned_within_tolerance` | `registry_unverified` |
| 27 | Bhatkaon | UP (Gorakhpur) | 9.60 | 9.596614223336514 | +0.00338578 | `567e6bfad3a7b2bea5ed30db145b04b4b4d91bda7a808058afd5835426c3444a` | `aligned_within_tolerance` | `registry_unverified` |
| 28 | Chainpur | UP (Deoria) | 160.30 | 160.13495301834297 | +0.16504698 | `503510d364323550af22b656678fa3ed28c32e1bfe42238f4836112f30fc24e4` | `utm_projection_drift` | `registry_unverified` |
| 29 | Sonbarsa | UP (Deoria) | 77.94 | 77.87822853858766 | +0.06177146 | `ffc30abe8228ac64512b0330ff8e8c6e8a3506e16e9e79c3e30cba9dfdb08f7f` | `utm_projection_drift` | `registry_unverified` |
| 30 | Atirajpur | UP (Etawah) | 312.09 | 312.0240029479031 | +0.06599705 | `b4d49ca2ccf4d922033c184dd35679a6e43553a55dfe06115085bdb89653fc31` | `utm_projection_drift` | `registry_unverified` |
| 31 | Baidpura | UP (Etawah) | 270.39 | 270.3451570537696 | +0.04484295 | `320d03f8a7a5109ede7b5173a3d4bf72871d48df64544edb195f0df839bb6d76` | `aligned_within_tolerance` | `registry_unverified` |
| 32 | Parasana | UP (Etawah) | 611.82 | 611.7750813134755 | +0.04491869 | `94eb14b4237070a579d0577460fbf11d7f9ddb6bcafdc77c54240a4995d1b9df` | `aligned_within_tolerance` | `registry_unverified` |
| 33 | Phoolpur | UP (Etawah) | 233.00 | 232.9650862291186 | +0.03491377 | `16bbcdbf7e7b726fd093f2b2811e10e8f6a6aacd3779b9c484cea9cdceeadeb3` | `aligned_within_tolerance` | `registry_unverified` |
| 34 | Tulsipur | UP (Etawah) | 169.06 | 169.04227570102472 | +0.01772430 | `c8022926495156a532ae3c7f8d4c9aa795da1786f8c5eed3bccea45f7cded1c5` | `aligned_within_tolerance` | `registry_unverified` |
| 35 | Ujhiyani | UP (Etawah) | 307.34 | 307.2794108295091 | +0.06058917 | `27e06fc77e922cfb6b69578d2ff8f946f6a88cba87b9c341be600d97aad6d488` | `utm_projection_drift` | `registry_unverified` |
| 36 | Haswapara | UP (Barabanki) | 424.81 | 425.1495515935541 | -0.33955159 | `ae28eb68a92717f732c89b7fdee24ad132f9632a999adedbf298a0d19d184fbe` | `utm_projection_drift` | `registry_unverified` |

---

## 4. Exact Nine Proposed Values (`utm_projection_drift`)

All 9 full-precision recalculations match Phase 3.3 identically when rounded to 2 decimal places (`zero drift, zero rounding ambiguity`):

| ID | Village | Current Stored (ha) | Full-Precision EPSG:6933 (ha) | Proposed Value (ha) | Delta (ha) |
|---:|---|---:|---:|---:|---:|
| 22 | Gahmar | 822.83 | 821.8673505712031 | **821.87** | -0.96 |
| 23 | Saifai | 509.95 | 509.8467888597244 | **509.85** | -0.10 |
| 24 | Juggaur | 856.22 | 856.9035059312785 | **856.90** | +0.68 |
| 25 | Itaunja | 241.91 | 242.10247157336642 | **242.10** | +0.19 |
| 28 | Chainpur | 160.30 | 160.13495301834297 | **160.13** | -0.17 |
| 29 | Sonbarsa | 77.94 | 77.87822853858766 | **77.88** | -0.06 |
| 30 | Atirajpur | 312.09 | 312.0240029479031 | **312.02** | -0.07 |
| 35 | Ujhiyani | 307.34 | 307.2794108295091 | **307.28** | -0.06 |
| 36 | Haswapara | 424.81 | 425.1495515935541 | **425.15** | +0.34 |

---

## 5. Protected & Excluded Records (11 Villages Total)

- **Protected ID `5` — Kuldhara:** Stored area `1800.0 ha` unchanged (`boundary_authority_not_established`, permanently skipped).
- **Protected ID `4` — Bhadla:** Stored area `3500.0 ha` unchanged (`synthetic_buffer_boundary`, permanently skipped because geometry is a synthetic `1.5 km` 16-gon buffer).
- **Remaining 3 Rajasthan `legacy_seed_discrepancy` Records:** `Piplantri` (`1050.0 ha`), `Kothariya` (`1420.0 ha`), `Mandawa` (`2100.0 ha`) excluded by `utm_projection_drift` filter.
- **6 UP `aligned_within_tolerance` Records:** `Dumri Khas` (`20.16 ha`), `Bhatkaon` (`9.60 ha`), `Baidpura` (`270.39 ha`), `Parasana` (`611.82 ha`), `Phoolpur` (`233.00 ha`), `Tulsipur` (`169.06 ha`) unchanged.

---

## 6. Production Database Baseline

- **Database:** `smart_village_db` (`host=127.0.0.1`, `port=5432`, PostgreSQL `18.6`)
- **Related Table Counts:** `villages = 20`, `satellite_scenes = 48`, `satellite_bands = 236`, `spectral_indices = 140`, `monitoring_runs = 40`, `registry_import_logs = 2`.
- **Immutable Baseline Artifact:** [area_reconciliation_baseline_3_4b_20261213T180248Z.json](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups/area_reconciliation/area_reconciliation_baseline_3_4b_20261213T180248Z.json)
  - **File SHA-256:** `b7a24db227b9a237614d639feea157ed1941bbc36faa1586949f2663d36f8b0b`

---

## 7. Native PostgreSQL Backup Metadata & SHA-256

- **Disk Space Available on `C:`:** `87.87 GB` free
- **Database Name:** `smart_village_db`
- **PostgreSQL Server Version:** `18.6` (`PostgreSQL 18.6 on x86_64-windows, compiled by msvc-19.44.35229, 64-bit`)
- **`pg_dump` / `pg_restore` Client Versions:** `pg_dump (PostgreSQL) 18.6`, `pg_restore (PostgreSQL) 18.6`
- **Backup Timestamp (UTC):** `20261213T180248Z`
- **Backup Path:** [smart_village_db_pre_area_reconcile_20261213T180248Z.dump](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups/area_reconciliation/smart_village_db_pre_area_reconcile_20261213T180248Z.dump)
- **File Size:** `134,142 bytes` (`0.128 MB`)
- **SHA-256 Checksum:** `1ccb769019b4e791af9401d49b6f1a85aa48de542aceeaefa63d4d7ae8c54956`
- **`pg_dump` Exit Code:** `0`
- **No passwords exposed** in CLI arguments, command history, scripts, logs, or reports.

---

## 8. Isolated Restore Verification Results (`verify_restore_3_4b_tmp`)

- **`pg_restore --list`:** Succeeded cleanly (`155` TOC items, `17` `TABLE DATA` sections).
- **Full Restore into Newly Created Temporary DB (`verify_restore_3_4b_tmp`):**
  - `pg_restore` exit code: **`0`**, stderr lines: **`0`** (zero errors or warnings).
  - **Restored Table Counts Match Production (`counts_match = true`):** `villages = 20`, `satellite_scenes = 48`, `satellite_bands = 236`, `spectral_indices = 140`, `monitoring_runs = 40`, `registry_import_logs = 2`.
  - **All 20 Restored Villages Verified (`village_diffs = []`):** `area_hectares`, `ST_AsBinary(boundary)` SHA-256 fingerprints, and PostGIS `ST_Area(ST_Transform(boundary, 6933))` values matched `smart_village_db` identically with `0` discrepancies.
  - Temporary DB `verify_restore_3_4b_tmp` was cleanly dropped afterward (`tmp_db_exists = false`). The native `.dump` archive remains preserved in `backend/backups/area_reconciliation/`.

---

## 9. Reconciliation JSON Backup & Rollback Readiness

- **JSON Backup Path:** [area_reconcile_utm_pre_20261213T180248Z.json](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups/area_reconciliation/area_reconcile_utm_pre_20261213T180248Z.json)
  - **File SHA-256:** `48d3952a64683f94f894fde47edcd3a2c8150df53d7cde97c2e6866c6ccc2ad7`
  - **Internal `checksum_sha256`:** `702384a2d95b07e00df623b5ee05f0f8e02d5cbe2957290d664fbc69eca399df`
  - Verified `database = "smart_village_db"`, `selected_count = 9`, `wrong_db_rejected = true`.
- Rollback in dry-run and apply modes (`--rollback`) was verified cleanly in `AreaReconciliationSafeguardTests` (`test_13` & `test_14`) against `test_smart_village_db`, confirming geometry fingerprint checks and invariance enforcement.
- **Distinction:** [area_reconcile_utm_pre_20261213T180248Z.json](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups/area_reconciliation/area_reconcile_utm_pre_20261213T180248Z.json) supports surgical `area_hectares` rollback only; [smart_village_db_pre_area_reconcile_20261213T180248Z.dump](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups/area_reconciliation/smart_village_db_pre_area_reconcile_20261213T180248Z.dump) is the primary disaster-recovery artifact.

---

## 10. Dry-Run Output on `smart_village_db`

```powershell
backend\venv\Scripts\python.exe backend/manage.py reconcile_village_areas --dry-run --classifications utm_projection_drift --backup-file "backend\backups\area_reconciliation\area_reconcile_utm_pre_20261213T180248Z.json"
```
Observed output:
```text
[DRY-RUN] Inspected 20 villages on 'smart_village_db' (classifications=utm_projection_drift | selected=9, skipped=9, protected_excluded=2, updated=0): {'legacy_seed_discrepancy': 3, 'synthetic_buffer_boundary': 1, 'boundary_authority_not_established': 1, 'utm_projection_drift': 9, 'aligned_within_tolerance': 6}
```

---

## 11. Remaining Risks

- **Legacy Seed Records Remain Unreconciled:** `Piplantri` (`1050.0`), `Kothariya` (`1420.0`), `Mandawa` (`2100.0`), and `Bhadla` (`3500.0`) remain in their seeded state and should stay excluded until official LGD/Census revenue citations and verified SOI polygons are imported.
- **UI Column Display:** As documented in Phase 3.2/3.3, `VillageTable.jsx`, `SpatialInspector.jsx`, and `gis/VillageMap.jsx` still display stored `area_hectares` rather than dynamic `analysis_area_hectares`; updating those 9 UP rows will immediately align their stored values with `EPSG:6933` (`±0.01 ha`), while Kuldhara (`1800.0`) and Rajasthan rows remain intentionally untouched in DB.

---

## 12. Exact Proposed Phase 3.4C Approval Command & Verdict

### Verdict: **`READY_FOR_EXPLICIT_PRODUCTION_RECONCILIATION_APPROVAL`**

Awaiting explicit human approval to execute **Phase 3.4C** against `smart_village_db`:

```powershell
backend\venv\Scripts\python.exe backend/manage.py reconcile_village_areas --apply --confirm-db smart_village_db --classifications utm_projection_drift --backup-file "C:\Users\bit\Desktop\smart-village-monitor\backend\backups\area_reconciliation\area_reconcile_utm_pre_20261213T180248Z.json" --expected-count 9
```
