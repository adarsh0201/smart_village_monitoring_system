# Phase 4 Remediation 1 — Village Registry Provenance and Verification Integrity

**Date:** 2026-12-12  
**Branch:** `feature/phase4-scientific-validation` (working-tree remediation, uncommitted)  
**Scope:** Root-cause investigation and hardening of village registry verification semantics, LGD duplicate conflict matching, explicit CRS validation, `test_fixture` audit log origin analysis, and UI/documentation claim remediation plan.  
**Production DB Policy:** Strictly read-only during this task — zero production `Village`, `RegistryImportLog`, satellite, or migration state modifications were performed on PostgreSQL.

---

## Executive Summary & Requirement Verdicts

| Task | Scope | Outcome Summary | Verdict |
|---|---|---|---|
| **Task 1 — Existing Registry Audit** | Audit all 20 pilot villages & root cause of `registry_status='verified'` | Audited all 20 records read-only (`0/20` LGD, subdistrict, `boundary_source`, `boundary_version`; `20/20` `verified`); traced exact root cause to migration `0002` `default='verified'`, legacy loaders skipping provenance fields, and permissive importer rule. | **PASS** |
| **Task 2 — Registry Status Semantics** | Define statuses, transition rules, change default to `unverified`, prepare migration without modifying production rows | Defined `verified`, `pending_review`, `duplicate_flagged`, `unverified` + transition matrix; updated `models.py` default (`unverified`), created `0004_alter_village_registry_status.py`, enforced full-provenance check in `evaluate_registry_status()`. Production rows left untouched pending approved migration/backfill. | **PASS** |
| **Task 3 — Fix LGD Duplicate Matching** | Enforce state, district, identity & LGD conflict detection without auto-merging | Updated `detect_duplicate_candidate()` and conflict handling in `import_village_records()`; added isolated tests covering all 6 required scenarios. | **PASS** |
| **Task 4 — Enforce CRS Correctness** | Stop assuming `EPSG:4326` on unknown CRS; transform projected geometries safely | Rewrote `coerce_multipolygon()` with `pyproj.CRS` validation, domain checks, explicit CRS requirement, and UTM/projected transformation; all 6 CRS test modes pass. | **PASS** |
| **Task 5 — `test_fixture` Records Investigation** | Trace origin, impact, cleanup plan & rollback without deleting rows | Confirmed `id IN (1, 2)` originated from ad-hoc `TestOrg`/`test_fixture` run at `2026-12-12 14:49 UTC` immediately after migration `0003`; referenced test village is absent from `villages`; cleanup SQL + backup/rollback documented. | **PASS** |
| **Task 6 — Frontend & Documentation Claims** | Catalog misleading claims & exact replacement wording without modifying UI yet | Audited and cataloged exact file/line occurrences in `VillageTable.jsx`, `SpatialInspector.jsx`, `VillageMap.jsx`, `Reports.jsx`, `LandingPage.jsx`, `EnvironmentalAnalytics.jsx`, and `README.md`; replacement edits intentionally held as requested. | **PASS** |
| **Task 7 — Isolated Tests & Remediation Plan** | Add isolated tests, verify checks, document prod migration & rollback plan | Added `RegistryProvenanceHardeningTests` (`3` test methods covering `12+` sub-scenarios); `27/27` tests in targeted suite pass on `test_smart_village_db`, `py_compile` passes, `manage.py check` passes (`0 issues`), `makemigrations --check` passes (`No changes detected`). | **PASS** |

---

## Task 1 — Audit of Existing 20 Pilot Registry Records & Root Causes

### 1.1 Read-Only Inventory of All 20 Database Villages

All 20 rows currently in PostgreSQL (`villages` table) were queried read-only:

| ID | Village | District | Subdistrict | State | LGD Code | Boundary Source | Boundary Version | Geometry / CRS / Valid | `registry_status` | Created At (UTC) | Updated At (UTC) |
|---:|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Piplantri | Rajsamand | `""` | Rajasthan | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-07 00:33:01.850510` | `2026-12-12 17:20:59.064174` |
| 2 | Kothariya | Rajsamand | `""` | Rajasthan | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-07 00:33:01.870686` | `2026-12-12 17:20:59.360558` |
| 3 | Mandawa | Jhunjhunu | `""` | Rajasthan | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-07 00:33:01.876111` | `2026-12-12 17:21:01.307691` |
| 4 | Bhadla | Phalodi | `""` | Rajasthan | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-07 00:33:01.879109` | `2026-12-12 17:21:01.984602` |
| 5 | Kuldhara | Jaisalmer | `""` | Rajasthan | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-07 00:33:01.881620` | `2026-12-12 17:21:02.547978` |
| 22 | Gahmar | Ghazipur | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.596824` | `2026-12-12 17:21:03.622832` |
| 23 | Saifai | Etawah | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.621033` | `2026-12-12 17:21:04.373440` |
| 24 | Juggaur | Lucknow | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.623246` | `2026-12-12 17:21:05.170720` |
| 25 | Itaunja | Lucknow | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.624723` | `2026-12-12 17:21:05.427693` |
| 26 | Dumri Khas | Gorakhpur | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.628093` | `2026-12-12 17:21:05.667721` |
| 27 | Bhatkaon | Gorakhpur | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.630113` | `2026-12-12 17:21:05.795797` |
| 28 | Chainpur | Deoria | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.633495` | `2026-12-12 17:21:06.038861` |
| 29 | Sonbarsa | Deoria | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.635792` | `2026-12-12 17:21:06.200397` |
| 30 | Atirajpur | Etawah | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.637237` | `2026-12-12 17:21:06.522193` |
| 31 | Baidpura | Etawah | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.638421` | `2026-12-12 17:21:06.686978` |
| 32 | Parasana | Etawah | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.641005` | `2026-12-12 17:21:07.327036` |
| 33 | Phoolpur | Etawah | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.641800` | `2026-12-12 17:21:07.575478` |
| 34 | Tulsipur | Etawah | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.644238` | `2026-12-12 17:21:07.785343` |
| 35 | Ujhiyani | Etawah | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.645238` | `2026-12-12 17:21:07.906568` |
| 36 | Haswapara | Barabanki | `""` | Uttar Pradesh | `NULL` | `""` | `""` | `MultiPolygon` / EPSG:4326 / `valid=True` | `verified` | `2026-11-22 22:58:39.649556` | `2026-12-12 17:21:08.305895` |

### 1.2 Exact Root Causes Why All 20 Records Show `registry_status = 'verified'`

1. **Historical seeding with centroid-only metadata (`2026-11-07` & `2026-11-22`):**
   - `backend/villages/management/commands/seed_villages.py` created IDs `1..5` (Rajasthan) on `2026-11-07 00:33:01Z` with `name`, `district`, `state`, `location`, `area_hectares`, and `population` only.
   - `backend/villages/management/commands/seed_up_villages.py` created IDs `22..36` (Uttar Pradesh) on `2026-11-22 22:58:39Z` with the same fields only. At the time `0001_initial` had no `lgd_code`, `subdistrict`, `boundary_source`, `boundary_version`, or `registry_status` columns.
2. **Backfill bug in migration `0002` (`2026-12-12 14:11`):**
   - `backend/villages/migrations/0002_village_boundary_source_village_boundary_version_and_more.py` (`L38-L42`, generated from `backend/villages/models.py:52-63`) added `registry_status` as a non-null `CharField` with **`default='verified'`**.
   - PostgreSQL automatically populated `registry_status='verified'` across all 20 existing rows during migration while leaving `lgd_code=NULL`, `subdistrict=''`, `boundary_source=''`, and `boundary_version=''`.
3. **Legacy boundary loaders omit provenance fields:**
   - `backend/villages/management/commands/load_village_shapefile.py` (`L404-L409`) only persists `["boundary", "area_hectares", "location", "updated_at"]`, and `L224-L226` silently assumes `EPSG:4326` if `gdf.crs is None`.
   - `backend/villages/management/commands/update_village_boundaries.py` (`L114, L153-L159`) assigns `srid=4326` directly and never writes `lgd_code`, `subdistrict`, `boundary_source`, or `boundary_version`.
   - Notably, local source boundary files `data/boundaries/vb_soi_rj.GeoJSON` (`45,012` features) and `data/boundaries/vb_soi_up.GeoJSON` (`107,816` features) **do** carry `vlcode`, `subdistric`, `sdcode`, `district`, `dtcode`, `state`, `stcode`, and `src_agency` properties, whereas `data/boundaries/rajasthan_pilot_villages.geojson` (`5` features) lacks `lgd_code` and `subdistrict`.
4. **Permissive verification check in `registry.py` (`L176`, now fixed):**
   - Previously, `import_village_records()` set `registry_status='verified'` whenever `lgd_code and boundary is not None`, ignoring missing `subdistrict`, `boundary_source`, and `boundary_version`, and never promoted/re-evaluated provenance accurately on updates.

---

## Task 2 — Registry Status Semantics & Transition Rules

### 2.1 Status Definitions

| Status Value | Authoritative Definition | Requirements |
|---|---|---|
| **`verified`** | Village administrative identity and boundary geometry are backed by verifiable official identifiers and documented dataset provenance with zero unresolved conflicts. | All required: non-empty `name`, `state`, `district`, `subdistrict`, non-empty `lgd_code`, valid EPSG:4326 `MultiPolygon` `boundary`, non-empty `boundary_source`, non-empty `boundary_version`, and no active duplicate/conflict flag. |
| **`pending_review`** | Village record entered via a controlled registry import or partial update but lacks one or more provenance requirements (e.g., missing `lgd_code`, missing `subdistrict`, missing `boundary`, or missing `boundary_source`/`boundary_version`). | Valid coordinates/hierarchy imported cleanly; awaiting official LGD linkage or boundary source verification before promotion to `verified`. |
| **`duplicate_flagged`** | Candidate or record exhibits spatial overlap (`IoU >= 0.70`) or identifier conflict (same LGD in different state/district/name, or same `(name, district, state)` with conflicting LGD codes). | Never auto-merged and never eligible for `verified` until an administrator resolves the ambiguity. |
| **`unverified`** | Default state for raw/legacy/manual database rows created outside a verified import workflow or backfilled before provenance tracking existed. | Assigned by default (`Village.registry_status` default changed from `'verified'` to `'unverified'`). |

### 2.2 Status Transition Matrix

```text
  [direct ORM/seed/legacy] ──▶ unverified
                                  │
    (partial batch import)        ├──▶ pending_review
                                  │       │
    (conflict: LGD/name/IoU>=0.7) ├──▶ duplicate_flagged ◀── (conflict detected during update)
                                  │       │ (manual adjudication removes conflict)
                                  ▼       ▼
    (all provenance complete) ──▶ verified
```

### 2.3 Schema & Service Updates Implemented

- **`backend/villages/models.py` (L54):** Changed `Village.registry_status` `default` from `'verified'` to `'unverified'`.
- **`backend/villages/migrations/0004_alter_village_registry_status.py`:** Added schema migration aligning DB field metadata cleanly (`makemigrations --check --dry-run` passes; **not applied to production yet** per constraint).
- **`backend/villages/services/registry.py` (`has_complete_registry_provenance`, `evaluate_registry_status`):** Replaced permissive `lgd_code and boundary is not None` check so topology validity alone can never grant `'verified'`.

---

## Task 3 — LGD Duplicate Matching & Conflict Prevention (`backend/villages/services/registry.py`)

Updated `detect_duplicate_candidate()` and conflict-handling branches in `import_village_records()`:

1. **LGD Code Lookup (`if clean_lgd:`):**
   - Queries `Village.objects.filter(lgd_code=clean_lgd).order_by("id").first()`.
   - Verifies **normalized state consistency** (`normalize_admin_name(by_code.state) == norm_state`). On mismatch -> returns `(by_code, "duplicate_flagged", ...)`.
   - Verifies **normalized district consistency** (`normalize_admin_name(by_code.district) == norm_dist`). On mismatch -> returns `(by_code, "duplicate_flagged", ...)`.
   - Verifies **normalized village name consistency** (`normalize_admin_name(by_code.name) == norm_name`). On mismatch -> returns `(by_code, "duplicate_flagged", ...)`.
   - Only when LGD, state, district, and name all align does it return `"exact_lgd_match"`.
2. **Name + District + State Lookup:**
   - Matches normalized `(name, district)` scoped by normalized `state`.
   - Checks LGD consistency: if both existing and incoming have non-empty LGD codes and they disagree -> returns `(cand, "duplicate_flagged", ...)` rather than merging or overwriting `cand.lgd_code`.
   - Identical village names across different districts do **not** match and remain separate `new_record` entries cleanly.
3. **Non-Destructive Conflict Handling (`_can_insert_flagged_candidate`):**
   - When `match_type == "duplicate_flagged"` collides on unique database keys (`lgd_code` or `(name, district, state)`), `import_village_records()` logs `action="flagged_conflict"`, increments `flagged_for_review` and `skipped`, leaves the existing village untouched, and avoids `IntegrityError`.
   - Distinct-name high-overlap (`IoU >= 0.70`) records without key collisions are still persisted with `registry_status="duplicate_flagged"` for manual spatial review.

---

## Task 4 — Explicit CRS Enforcement (`backend/villages/services/registry.py`)

Rewrote `coerce_multipolygon(geom, crs=None)` with `pyproj.CRS`, `pyproj.Transformer(..., always_xy=True)`, and `shapely.ops.transform`:

1. **No Silent `EPSG:4326` Fallback:**
   - WKT without `SRID=...;`, `GEOSGeometry` with `srid` in `(None, 0)`, and GeoJSON dicts without `"crs"` now raise `ValueError("Missing explicit CRS/SRID; refusing to assume EPSG:4326.")` unless an explicit `crs=` argument is supplied.
2. **CRS Resolution & Conflict Rejection:**
   - Resolves user input via `pyproj.CRS.from_user_input()` and raises `ValueError("Invalid CRS ...")` on malformed/non-existent codes (e.g. `EPSG:999999`).
   - Rejects conflicting CRS when geometry carries one SRID and `crs=` passes a different CRS.
3. **Coordinate Plausibility & Projected Transformation:**
   - Geographic CRSs (`src_crs.is_geographic`) reject coordinates outside `[-180..180, -90..90]` (catches UTM meters mislabelled as `EPSG:4326`).
   - Projected CRSs (`src_crs.is_projected`) reject small degree-scale values (`max |x| <= 180 and max |y| <= 90`, catching WGS84 degrees mislabelled as projected meters), transform to `EPSG:4326` using `always_xy=True`, validate finite WGS84 coordinates, and check that the transformed centroid stays within `12.0°` of `src_crs.area_of_use` (catching far out-of-domain mislabelling).
4. **Point Bounds Enforcement in `import_village_records()`:**
   - Rejects non-numeric, non-finite, or out-of-range WGS84 point coordinates outside `[-180..180, -90..90]`.

---

## Task 5 — Investigation of `test_fixture` Records in `RegistryImportLog`

### 5.1 Observed Production Database Rows

| ID | Imported At (UTC) | Source Org | Dataset Name | Target State | Total | Imported | Updated | Pending | Duplicates | Rejected | Missing Geom | Missing LGD |
|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `1` | `2026-12-12 14:49:02.729549` | `TestOrg` | `test_fixture` | `Uttar Pradesh` | `2` | `1` | `0` | `1` | `0` | `1` | `1` | `2` |
| `2` | `2026-12-12 14:49:44.378552` | `TestOrg` | `test_fixture` | `Uttar Pradesh` | `2` | `0` | `1` | `0` | `0` | `1` | `1` | `2` |

### 5.2 Origin & Impact Assessment

- **Origin:** Both rows were inserted approximately 2 minutes after migration `0003_registryimportlog.py` (`2026-12-12 14:47 UTC`) by an ad-hoc verification snippet invoking `import_village_records(..., source_organization="TestOrg", dataset_name="test_fixture", target_state="Uttar Pradesh")` directly against the live database rather than Django's rolled-back `TestCase` database.
- **Village References:** Zero existing rows in `villages` have `created_at` on `2026-12-12` (all 20 pilot rows retain their `2026-11-07` and `2026-11-22` creation timestamps). The synthetic test village created in run `id=1` and updated in run `id=2` is no longer present in `villages`, leaving `id=1` and `id=2` as orphaned audit log rows in `village_registry_import_logs`.
- **Effect on Monitoring & Analytics:** **None** for spatial geometries, LULC predictions, raster products, or the 20-village count. However, audit endpoints or future UI views querying `RegistryImportLog` would misreport `TestOrg` / `test_fixture` runs unless removed.

### 5.3 Proposed Cleanup Procedure (Not Yet Executed)

```powershell
# 1. Backup existing rows prior to cleanup
backend\venv\Scripts\python.exe backend/manage.py dumpdata villages.RegistryImportLog --pks=1,2 --indent=2 -o C:/Users/bit/Desktop/smart-village-monitor/scratch_backup_importlogs_1_2.json

# 2. Verify only test_fixture rows are targeted (read-only count check)
# SELECT id, source_organization, dataset_name, imported_at FROM village_registry_import_logs WHERE dataset_name = 'test_fixture' AND source_organization = 'TestOrg';

# 3. Execute scoped deletion inside an explicit transaction (only when approved)
# DELETE FROM village_registry_import_logs WHERE id IN (1, 2) AND source_organization = 'TestOrg' AND dataset_name = 'test_fixture';
```

**Rollback:** `backend\venv\Scripts\python.exe backend/manage.py loaddata scratch_backup_importlogs_1_2.json` restores exact primary keys `1` and `2` atomically.

---

## Task 6 — Audit of Misleading Frontend & Documentation Claims (Catalog Only — No Edits Applied)

As instructed (*"Replace nothing yet"*), no frontend or `README.md` text was altered during this task. Exact observed claims requiring revision:

| Location | Current Claim / Code | Why Misleading Against Current Evidence | Recommended Replacement Wording |
|---|---|---|---|
| `frontend/src/components/villages/VillageTable.jsx:69` | `{village.boundary ? 'Official Polygon' : 'Provisional Point'}` | `0/20` pilot villages have LGD codes or documented official `boundary_source`/`boundary_version`. | Check `village.registry_status === 'verified' && village.boundary_source`: show `'Verified Boundary'` only then; otherwise `'Boundary Loaded (Unverified Provenance)'` or `'Provisional Point'`. |
| `frontend/src/components/villages/VillageTable.jsx:80` | Hardcoded literal `'Active'` in Monitoring Status column | Ignores `village.monitoring_status` (`idle`, `failed`, `running`, `completed`). | Render live `village.monitoring_status` badge instead of hardcoded `'Active'`. |
| `frontend/src/components/gis/SpatialInspector.jsx:124` | `{selectedVillage.boundary ? 'Official Polygon' : 'Centroid (Boundary Pending)'}` | Attributes unverified/unsourced boundaries as official. | `{selectedVillage.registry_status === 'verified' ? 'Verified Boundary' : selectedVillage.boundary ? 'Polygon Loaded (Provenance Pending)' : 'Centroid Only'}` plus display `selectedVillage.boundary_source || 'Unrecorded'`. |
| `frontend/src/components/gis/VillageMap.jsx:277, 360` | `{/* Official Boundaries (when available) */}` and `'Official boundary loaded'` | Boundary layer provenance is blank in DB for all 20 villages. | `'Village boundary loaded'` + badge/note showing `village.registry_status` and `village.boundary_source`. |
| `frontend/src/components/reports/Reports.jsx:136` | `Government of Rajasthan • Smart Village Monitoring System` (unconditional) | Displays `"Government of Rajasthan"` header even for all 15 Uttar Pradesh villages (e.g., Gahmar, Saifai). | `{activeVillageObj.state ? `${activeVillageObj.state} • Village Monitoring Report` : 'Smart Village Monitoring System'}` (without implying official government endorsement). |
| `frontend/src/components/reports/Reports.jsx:144` | `Active GIS Entity` | Hardcoded status independent of `registry_status` and `monitoring_status`. | Display actual `monitoring_status` and `registry_status` pills. |
| `frontend/src/components/reports/Reports.jsx:183` | `{activeVillageObj.boundary ? 'MultiPolygon Verified' : ...}` | Geometry presence does not mean registry verification. | Display `village.boundary ? 'MultiPolygon Geometry Loaded' : 'Centroid Window'` separately from `registry_status` & `boundary_source`. |
| `frontend/src/components/reports/Reports.jsx:91` | `Generate official spatial coordinates and satellite observation summary` | Overstates provenance and field verification level of research prototype outputs. | `Inspect recorded spatial metadata and satellite observation summary` (wired to `/api/reports/villages/<id>/`). |
| `frontend/src/components/landing/LandingPage.jsx:24, 230, 387` | `"Official Spatial Intelligence Portal"`, `"deliver verified 10-meter land use classification"`, `"verified village field assessments"` | Holdout Macro F1 is `0.3636`, predictions are uncalibrated (`ECE=0.0778`), and zero field-ground-truthed assessments exist. | `"Satellite-Based Spatial Monitoring Portal"`, `"deliver exploratory 10-meter land cover estimates (flagged for review where uncertain)"`, `"traceable satellite-derived village monitoring summaries"`. |
| `frontend/src/components/analytics/EnvironmentalAnalytics.jsx:409` | `Environmental Analytics Engine: Verified Operational Status` | Can be misread as ground-verified environmental accuracy rather than service availability. | `Optical Index Processing Active (Sentinel-2 L2A + SCL Cloud Masking)`. |
| `README.md:11, 72, 112` | `"official Survey of India administrative village boundaries"`, `"Currently verified and loaded in PostGIS with official Survey of India boundaries"` | Local DB lacks recorded `boundary_source`/`boundary_version`/`lgd_code` for all 20 pilot rows, and Rajasthan pilot GeoJSON (`5` rows) came without LGD/SOI provenance fields. | Document boundaries as pilot polygons pending LGD/provenance backfill (`vb_soi_*.GeoJSON` linkage documented separately). |

---

## Task 7 — Isolated Test Results, Production Migration Plan & Rollback Strategy

### 7.1 Checks & Automated Test Execution (Post-Final-Edit)

All tests ran cleanly in an isolated temporary PostgreSQL test database (`test_smart_village_db`), leaving production rows completely untouched:

1. **Bytecode Compilation (`py_compile`):**
   - Command: `backend\venv\Scripts\python.exe -m py_compile backend/villages/models.py backend/villages/migrations/0004_alter_village_registry_status.py backend/villages/services/registry.py backend/ml/tests/test_phase4_scientific.py`
   - Result: Exit code `0` (clean).
2. **Django Migration & System Checks:**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run; backend\venv\Scripts\python.exe backend/manage.py check`
   - Result: `No changes detected` and `System check identified no issues (0 silenced)`.
3. **Isolated Test Suite (`RegistryProvenanceHardeningTests`, `Phase4ScientificTests`, `villages.tests`):**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific.RegistryProvenanceHardeningTests ml.tests.test_phase4_scientific.Phase4ScientificTests villages.tests --verbosity=2`
   - Result: **`Ran 27 tests in 3.393s — OK` (`0` failures, `0` skipped)**.
   - New hardening test coverage in `backend/ml/tests/test_phase4_scientific.py`:
     - `test_default_registry_status_and_strict_verified_gating`: verifies raw creation defaults to `'unverified'`, partial provenance (`lgd_code` + `boundary` without `subdistrict`/`boundary_source`/`boundary_version`) stays `'pending_review'`, and full provenance transitions to `'verified'`.
     - `test_lgd_duplicate_matching_scenarios`: verifies all 6 required scenarios — same LGD+state+district (`exact_lgd_match`), same LGD+different state (`duplicate_flagged`), same LGD+different district (`duplicate_flagged`), different LGD+identical `(name, district, state)` (`duplicate_flagged`), identical name in different district (`new_record`), and end-to-end repeated/conflicting imports (`updated=1, created=1, flagged_for_review=2, skipped=2`) without overwriting verified target row.
     - `test_coerce_multipolygon_crs_enforcement`: verifies valid `EPSG:4326` geometries, GeoJSON dict requiring explicit CRS, valid projected `EPSG:32645` -> `EPSG:4326` reprojection, missing CRS rejection (WKT / Polygon / GeoJSON), invalid CRS rejection (`EPSG:999999`, `NOT_A_VALID_CRS`), invalid bowtie geometry rejection, and 4 mislabelled CRS failure modes (UTM meters as `EPSG:4326`, WGS84 degrees as `EPSG:32645`, out-of-domain easting as `EPSG:32645`, and conflicting explicit `crs` vs geometry `srid`).

### 7.2 Production Migration & Controlled Data Remediation Plan (Pending Approval)

Do **not** apply blindly without backing up PostgreSQL first:

1. **Full Pre-Change Backup:**
   - `pg_dump -U postgres -d smart_village_db -F c -f backup_pre_registry_remediation.dump`
   - Export current `Village` statuses and `RegistryImportLog` (`1, 2`) to JSON via `manage.py dumpdata villages.Village villages.RegistryImportLog --indent=2 -o backup_villages_pre_remediation.json`.
2. **Apply Schema Migrations (includes pending `0008_monitoringrun_unique_constraint` and new `0004_alter_village_registry_status`):**
   - `backend\venv\Scripts\python.exe backend/manage.py migrate`
3. **Reset False `'verified'` Status on Existing 20 Pilot Rows:**
   - Update only rows missing provenance (`lgd_code IS NULL OR boundary_source = '' OR boundary_version = '' OR subdistrict = ''`) from `'verified'` to `'unverified'` (or `'pending_review'`).
4. **Optional Provenance Backfill (Separate Approved Script):**
   - Match UP (`15` villages) and Rajasthan (`Mandawa`, `Bhadla`, `Kuldhara`, `Piplantri`, `Kothariya`) cleanly against verified `vb_soi_up.GeoJSON` / `vb_soi_rj.GeoJSON` (`vlcode`, `subdistric`, `src_agency`) **or** official LGD export, inspecting district/spatial IoU >= `0.85` per match manually before promoting any village to `'verified'`. Do **not** fabricate missing fields if a pilot boundary differs from Survey of India or lacks official LGD verification.
5. **Remove Orphaned `test_fixture` Audit Rows (`id IN (1, 2)`):**
   - Run the scoped `DELETE` in Section 5.3 after verifying JSON backup.

### 7.3 Rollback Strategy

- **Schema Rollback:** `backend\venv\Scripts\python.exe backend/manage.py migrate villages 0003` restores the previous schema state for `registry_status`.
- **Row-Level Data Rollback:** Restore exact pre-remediation `Village` and `RegistryImportLog` records from `backup_villages_pre_remediation.json` via `manage.py loaddata` (or full `pg_restore` from `backup_pre_registry_remediation.dump`).

### 7.4 Remaining Limitations

1. **Production database rows remain unchanged (`20/20` still `'verified'` in live DB; migration `0004` unapplied)** until explicit approval is given to migrate and backfill.
2. **Frontend UI & `README.md` labels remain unchanged** per Task 6 instruction (*"Replace nothing yet"*).
3. **`load_village_shapefile.py` & `update_village_boundaries.py`** still contain legacy `EPSG:4326` fallback assumptions when run manually via CLI; those management commands were outside `registry.py` edits and should either delegate to `import_village_records()`/`coerce_multipolygon()` or be deprecated in favor of the hardened registry importer.
4. **Geometry serializer (`backend/villages/serializers.py:33-45`):** DRF `GeometryJSONField` still sets `srid=4326` on API GeoJSON/WKT inputs (valid for RFC 7946 GeoJSON objects, though raw WKT strings sent to REST API could be restricted in a follow-up if external clients send non-4326 WKT).
