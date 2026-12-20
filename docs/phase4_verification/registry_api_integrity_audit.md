# Phase 4 Remediation 1.2 — API Registry Verification Integrity Audit

**Date:** 2026-12-12  
**Branch:** `feature/phase4-scientific-validation` (working tree uncommitted; `stash@{0}` preserved)  
**Assessment:** **PASS**  
**Production DB Status:** Unmodified (`0` production records touched, migration `0004` not applied, `README.md` and frontend UI untouched).

---

## 1. Comprehensive Audit of Village Serializers & Endpoints

Inspected every serializer (`backend/villages/serializers.py`, `backend/satellite/serializers.py`), URL configuration (`backend/config/urls.py`, `backend/villages/urls.py`, `backend/satellite/urls.py`), API view (`backend/villages/views.py`, `backend/satellite/views.py`, `backend/change_detection/views.py`, `backend/reports/views.py`), and Django admin (`backend/villages/admin.py`).

### API Endpoints & Write-Path Inventory

| Endpoint / Surface | View / Class | Serializer / Entry Point | Write Methods | Pre-Remediation Status | Post-Remediation Status |
|---|---|---|---|---|---|
| `POST /api/villages/` | `VillageListCreateView` (`villages/views.py:95-102`) | `VillageSerializer` (`villages/serializers.py:69`) | `POST` | **VULNERABLE** — `'registry_status'` omitted from `read_only_fields`; client could create row with `registry_status="verified"`. | **HARDENED** — `'registry_status'` in `read_only_fields`; incoming value ignored cleanly, created rows receive model default `'unverified'`. |
| `PUT /api/villages/<pk>/` | `VillageDetailView` (`villages/views.py:105-115`) | `VillageSerializer` | `PUT` | **VULNERABLE** — client could overwrite `registry_status` to `'verified'` via full update. | **HARDENED** — incoming `registry_status` ignored; existing status preserved while unrelated updates succeed. |
| `PATCH /api/villages/<pk>/` | `VillageDetailView` (`villages/views.py:105-115`) | `VillageSerializer` | `PATCH` | **VULNERABLE** — client could promote `'unverified'`/`'pending_review'` village to `'verified'`. | **HARDENED** — incoming `registry_status` ignored; existing status preserved while unrelated edits succeed. |
| `GET /api/villages/`, `GET /api/villages/<pk>/` | `VillageListCreateView`, `VillageDetailView` | `VillageSerializer` | Read-only `GET` | Safe | Unchanged response schema (`registry_status` still returned in API responses). |
| `GET /api/villages/state-summary/` | `StateDashboardSummaryView` (`villages/views.py:339`) | N/A | Read-only `GET` | Safe | Unchanged |
| `GET /api/villages/<pk>/predicted-map/`, `/analytics/` | `VillagePredictedMapView`, `VillageLulcAnalyticsView` | N/A | Read-only `GET` | Safe | Unchanged |
| `/api/satellite/*`, `/api/change-detection/*`, `/api/reports/*` | `satellite/views.py`, `change_detection/views.py`, `reports/views.py` | `SatelliteSceneSerializer`, `SpectralIndexSerializer` | None modify `Village.registry_status` | Safe | Safe (only `monitoring_status`/`last_monitored_at` updated internally during monitoring jobs). |

---

## 2. Files and Functions Modified

1. **[backend/villages/serializers.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/serializers.py#L103) (`VillageSerializer.Meta`):**
   - Changed line `103`:
     ```python
     # Before:
     read_only_fields = ['id', 'created_at', 'updated_at']
     # After:
     read_only_fields = ['id', 'registry_status', 'created_at', 'updated_at']
     ```
2. **[backend/ml/tests/test_phase4_scientific.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/ml/tests/test_phase4_scientific.py) (`VillageAPIRegistryIntegrityTests`):**
   - Added `7` isolated DRF API & workflow verification tests (`test_1_...` through `test_7_...`) using Django's isolated `test_smart_village_db` and temporary `MEDIA_ROOT`.

---

## 3. Before / After API Behavior

- **Before:** Any external HTTP client calling `POST /api/villages/` or `PATCH`/`PUT /api/villages/<id>/` with `"registry_status": "verified"` could mint or promote an unverified village directly in PostgreSQL without an official `lgd_code`, `subdistrict`, valid `boundary`, `boundary_source`, or `boundary_version`.
- **After:**
  - `VillageSerializer` treats `'registry_status'` strictly as read-only (`read_only=True`).
  - **Response compatibility preserved:** All GET/POST/PUT/PATCH responses continue returning `'registry_status'` cleanly, and edits to unrelated fields (`name`, `population`, `area_hectares`, `latitude`, `longitude`) succeed (`200 OK` / `201 CREATED`) without breaking existing API clients.
  - **`POST /api/villages/`** with `"registry_status": "verified"` creates the village with `'unverified'` instead of `'verified'`.
  - **`PATCH` and `PUT /api/villages/<id>/`** ignore client-supplied `'registry_status'`, preventing both false promotion (`unverified`/`pending_review` -> `verified`) and accidental demotion (`verified` -> `unverified`).
  - **Controlled internal workflows (`import_village_records()`, `reconcile_registry_statuses()`, `rollback_registry_statuses()`)** continue updating `Village.registry_status` cleanly via verified provenance evaluation (`evaluate_registry_status()`).

---

## 4. Automated Test Execution & Exact Outputs (Isolated `test_smart_village_db`)

### 4.1 Bytecode Compilation & Django System / Migration Checks
- `backend\venv\Scripts\python.exe -m py_compile backend/villages/serializers.py backend/ml/tests/test_phase4_scientific.py` -> **Exit code `0`**
- `backend\venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run` -> **`No changes detected`**
- `backend\venv\Scripts\python.exe backend/manage.py check` -> **`System check identified no issues (0 silenced).`**

### 4.2 Focused API Integrity + Village API Test Run (`21/21 OK`)
Command:
```powershell
backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests villages.tests --verbosity=2
```
Verbatim test outcomes (`Ran 21 tests in 0.949s — OK`):
```text
test_1_post_with_verified_registry_status_cannot_bypass (ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests.test_1_post_with_verified_registry_status_cannot_bypass) ... ok
test_2_patch_cannot_promote_incomplete_village (ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests.test_2_patch_cannot_promote_incomplete_village) ... ok
test_3_put_cannot_bypass_restriction (ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests.test_3_put_cannot_bypass_restriction) ... ok
test_4_complete_verified_village_retains_status_across_api_updates (ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests.test_4_complete_verified_village_retains_status_across_api_updates) ... ok
test_5_incomplete_village_remains_unverified_after_ordinary_api_updates (ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests.test_5_incomplete_village_remains_unverified_after_ordinary_api_updates) ... ok
test_6_internal_reconciliation_and_import_workflows_still_work (ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests.test_6_internal_reconciliation_and_import_workflows_still_work) ... ok
test_7_monitoring_and_lulc_prediction_independent_of_registry_status (ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests.test_7_monitoring_and_lulc_prediction_independent_of_registry_status) ... ok
test_api_home_endpoint (villages.tests.VillageAPITests.test_api_home_endpoint) ... ok
test_create_village_with_coordinates (villages.tests.VillageAPITests.test_create_village_with_coordinates) ... ok
test_create_village_with_geojson_location (villages.tests.VillageAPITests.test_create_village_with_geojson_location) ... ok
test_delete_village (villages.tests.VillageAPITests.test_delete_village) ... ok
test_get_single_village (villages.tests.VillageAPITests.test_get_single_village) ... ok
test_get_village_list (villages.tests.VillageAPITests.test_get_village_list) ... ok
test_reject_invalid_coordinates (villages.tests.VillageAPITests.test_reject_invalid_coordinates) ... ok
test_update_village (villages.tests.VillageAPITests.test_update_village) ... ok
test_lulc_analytics_endpoint_returns_data (villages.tests.VillageLulcEndpointsTests.test_lulc_analytics_endpoint_returns_data) ... ok
test_lulc_analytics_graceful_unavailable_state (villages.tests.VillageLulcEndpointsTests.test_lulc_analytics_graceful_unavailable_state) ... ok
test_predicted_map_404_for_nonexistent_village (villages.tests.VillageLulcEndpointsTests.test_predicted_map_404_for_nonexistent_village) ... ok
test_predicted_map_endpoint_returns_png (villages.tests.VillageLulcEndpointsTests.test_predicted_map_endpoint_returns_png) ... ok
test_latitude_longitude_properties (villages.tests.VillageModelTests.test_latitude_longitude_properties) ... ok
test_village_str (villages.tests.VillageModelTests.test_village_str) ... ok

----------------------------------------------------------------------
Ran 21 tests in 0.949s

OK
```

### 4.3 Combined Registry, Migration & Phase 4 Suite (`37/37 OK`)
Command:
```powershell
backend\venv\Scripts\python.exe backend/manage.py test ml.tests.test_phase4_scientific.VillageAPIRegistryIntegrityTests villages.tests ml.tests.test_phase4_scientific.RegistryDataMigrationAuditTests ml.tests.test_phase4_scientific.Migration0004SchemaBehaviorTest ml.tests.test_phase4_scientific.RegistryProvenanceHardeningTests ml.tests.test_phase4_scientific.Phase4ScientificTests --verbosity=2
```
Result: **`Ran 37 tests in 3.129s — OK`** (`0` failures, `0` skipped).

---

## 5. Remaining Bypass Routes & Security Notes

1. **Django Admin (`backend/villages/admin.py`):** Authenticated staff/superuser accounts logging into `/admin/` can edit `Village.registry_status` via `VillageAdmin` (appropriate for manual administrative adjudication, though adding `readonly_fields` or provenance validation in `VillageAdmin` is optional if stricter admin auditing is desired).
2. **Direct ORM / CLI / Raw SQL:** Internal scripts (`manage.py shell`, `psql`) retain direct DB write capability (required by controlled internal management commands like `reconcile_registry_statuses`).
3. **Production DB Pending Migration Note:** Migration `0004_alter_village_registry_status` and `reconcile_registry_statuses --apply` have **not** yet been run against the live PostgreSQL instance (existing `20` rows remain `'verified'` until approved execution). However, new `POST /api/villages/` rows created through `VillageSerializer` use Django's updated Python default `'unverified'` immediately.
4. **Related Fields (`monitoring_status`, `last_monitored_at`, provenance edits on `verified` rows):** Out of scope for `registry_status` read-only remediation, but worth noting that `VillageSerializer` still allows modifying `monitoring_status`, `last_monitored_at`, `lgd_code`, or `boundary` directly on API updates (`PUT`/`PATCH`); future API hardening may make `monitoring_status`/`last_monitored_at` read-only and re-evaluate `verified` rows if provenance fields are altered via API.

---

## Final Assessment

**PASS** — All 7 required automated safeguards and tests are implemented and passing (`21/21` focused API tests; `37/37` combined suite), Django checks and `makemigrations --check` pass cleanly, and production DB/UI/`README.md`/Git state remain untouched.
