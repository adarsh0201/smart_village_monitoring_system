# Phase 3.3 — Stored Village Area Reconciliation Preflight

**Date:** 2026-12-13  
**Audit Type:** Strictly Read-Only Preflight (zero DB writes, zero `--apply` execution, zero backups created/altered, zero code/frontend/model/raster changes)  
**Branch:** `feature/phase4-scientific-validation` (`stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development` preserved)  
**Production Database Audited:** `smart_village_db` (`villages: 20`, `scenes: 48`, `bands: 236`, `indices: 140`, `monitoring_runs: 40`, `import_logs: 2`)  
**Final Verdict:** **`PARTIAL — ADDITIONAL INVESTIGATION REQUIRED`**

---

## 1. Executive Summary

This read-only preflight audited `Village.area_hectares` across all 20 pilot villages in `smart_village_db` against independent PostGIS `ST_Area(ST_Transform(boundary, 6933))` and UTM zone area computations, historical seed scripts, boundary GeoJSON sources, reconciliation safeguards in [reconcile_village_areas.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/reconcile_village_areas.py), PostgreSQL 18.6 backup readiness, and API/frontend impacts.

**Key Preflight Findings:**
1. **9 `utm_projection_drift` villages (Uttar Pradesh):** Every stored `area_hectares` matches `round(ST_Area(ST_Transform(boundary, 32644)) / 10000.0, 2)` of its existing PostGIS polygon to within `<= 0.0046 ha`. The discrepancy vs. `EPSG:6933` (`0.0606 ha` to `0.9626 ha`, `-0.08%` to `+0.12%`) is 100% caused by hardcoded `EPSG:32644` UTM planar scale distortion during initial shapefile import. Reconciling these 9 records to `EPSG:6933` is scientifically justified.
2. **6 `aligned_within_tolerance` villages (Uttar Pradesh):** Also originated from `EPSG:32644` polygon calculation (`|stored − 32644| <= 0.0040 ha`), already within `<= 0.05 ha` of `EPSG:6933`. Recommended: **preserve untouched**.
3. **1 Mandatory Exception — Kuldhara (`ID 5`, Rajasthan):** Abandoned settlement with a synthetic `1.5 km` 16-gon monitoring polygon (`688.8475 ha`, `boundary_authority_not_established`, `area_scope = mapped_analysis_area`). Stored heritage figure (`1800.0 ha`) MUST be **preserved**.
4. **4 `legacy_seed_discrepancy` villages (Rajasthan — `Piplantri`, `Kothariya`, `Mandawa`, `Bhadla`):** Stored values (`1050.0`, `1420.0`, `2100.0`, `3500.0 ha`) originated as heuristic `# Approximate revenue area` estimates in [seed_villages.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/seed_villages.py) with **unknown official Census/LGD provenance**. Crucially, independent inspection of [rajasthan_pilot_villages.geojson](file:///C:/Users/bit/Desktop/smart-village-monitor/data/boundaries/rajasthan_pilot_villages.geojson) shows **Bhadla (`ID 4`) carries a synthetic `1.5 km` 16-gon buffer (`687.9708 ha`)**, NOT a village boundary, and `Piplantri`/`Kothariya` polygons (`273.30` / `296.84 ha`) are far smaller than their seeded areas while lacking DB boundary provenance.
5. **Command & Backup Gaps Block Unconditional `--apply` Today:** [reconcile_village_areas.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/reconcile_village_areas.py) currently lacks a `--classifications` filter (so `--apply` would blindly overwrite `Bhadla` with its `687.97 ha` synthetic circle and overwrite all 3 other Rajasthan seed values), has no built-in `--backup-file` / `--rollback` parity with [reconcile_registry_statuses.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/reconcile_registry_statuses.py), and zero native PostgreSQL `pg_dump` `.dump` backups exist yet in [backend/backups](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups).

---

## 2. Complete 20-Village Stored Area & Provenance Comparison

*(All 20 rows read-only from `smart_village_db`. Every village currently has `registry_status = "unverified"`, `lgd_code = None`, `subdistrict = None`, `boundary_source = None`, `boundary_version = None`, `monitoring_status = "completed"`, `SRID = 4326`, `ST_GeometryType = ST_MultiPolygon`, and `ST_IsValid = true`.)*

| ID | Village | State | District | Stored (ha) | EPSG:6933 (ha) | Diff (Stored − 6933, ha) | % Diff | Registry / Boundary Authority | Official vs Mapped Area Scope | Classification |
|---:|---|---|---|---:|---:|---:|---:|---|---|---|
| 1 | Piplantri | Rajasthan | Rajsamand | 1050.00 | 273.3032 | +776.6968 | +284.19% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `legacy_seed_discrepancy` |
| 2 | Kothariya | Rajasthan | Rajsamand | 1420.00 | 296.8410 | +1123.1590 | +378.37% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `legacy_seed_discrepancy` |
| 3 | Mandawa | Rajasthan | Jhunjhunu | 2100.00 | 1889.4153 | +210.5847 | +11.15% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `legacy_seed_discrepancy` |
| 4 | Bhadla | Rajasthan | Phalodi | 3500.00 | 687.9708 | +2812.0292 | +408.74% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) *(16-gon buffer)* | `legacy_seed_discrepancy` |
| 5 | Kuldhara | Rajasthan | Jaisalmer | 1800.00 | 688.8475 | +1111.1525 | +161.31% | `unverified` / `boundary_authority_not_established` | `mapped_analysis_area` (`official = null`) *(16-gon buffer)* | `boundary_authority_not_established` |
| 22 | Gahmar | Uttar Pradesh | Ghazipur | 822.83 | 821.8674 | +0.9626 | +0.12% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `utm_projection_drift` |
| 23 | Saifai | Uttar Pradesh | Etawah | 509.95 | 509.8468 | +0.1032 | +0.02% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `utm_projection_drift` |
| 24 | Juggaur | Uttar Pradesh | Lucknow | 856.22 | 856.9035 | -0.6835 | -0.08% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `utm_projection_drift` |
| 25 | Itaunja | Uttar Pradesh | Lucknow | 241.91 | 242.1025 | -0.1925 | -0.08% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `utm_projection_drift` |
| 26 | Dumri Khas | Uttar Pradesh | Gorakhpur | 20.16 | 20.1517 | +0.0083 | +0.04% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `aligned_within_tolerance` |
| 27 | Bhatkaon | Uttar Pradesh | Gorakhpur | 9.60 | 9.5966 | +0.0034 | +0.04% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `aligned_within_tolerance` |
| 28 | Chainpur | Uttar Pradesh | Deoria | 160.30 | 160.1350 | +0.1650 | +0.10% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `utm_projection_drift` |
| 29 | Sonbarsa | Uttar Pradesh | Deoria | 77.94 | 77.8782 | +0.0618 | +0.08% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `utm_projection_drift` |
| 30 | Atirajpur | Uttar Pradesh | Etawah | 312.09 | 312.0240 | +0.0660 | +0.02% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `utm_projection_drift` |
| 31 | Baidpura | Uttar Pradesh | Etawah | 270.39 | 270.3452 | +0.0448 | +0.02% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `aligned_within_tolerance` |
| 32 | Parasana | Uttar Pradesh | Etawah | 611.82 | 611.7751 | +0.0449 | +0.01% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `aligned_within_tolerance` |
| 33 | Phoolpur | Uttar Pradesh | Etawah | 233.00 | 232.9651 | +0.0349 | +0.01% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `aligned_within_tolerance` |
| 34 | Tulsipur | Uttar Pradesh | Etawah | 169.06 | 169.0423 | +0.0177 | +0.01% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `aligned_within_tolerance` |
| 35 | Ujhiyani | Uttar Pradesh | Etawah | 307.34 | 307.2794 | +0.0606 | +0.02% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `utm_projection_drift` |
| 36 | Haswapara | Uttar Pradesh | Barabanki | 424.81 | 425.1496 | -0.3396 | -0.08% | `unverified` / `registry_unverified` | `mapped_boundary` (`official = null`) | `utm_projection_drift` |

---

## 3. Individual Investigation of All 4 `legacy_seed_discrepancy` Records (Rajasthan)

Every stored value in Rajasthan (`IDs 1–4`) traces verbatim to [seed_villages.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/seed_villages.py#L16-L54), where each is commented `# Approximate revenue area`, and was also echoed into [sample_villages.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/data/sample_villages.csv) and [rajasthan_pilot_villages.geojson](file:///C:/Users/bit/Desktop/smart-village-monitor/data/boundaries/rajasthan_pilot_villages.geojson). None was derived from its PostGIS geometry or carries an authoritative Census 2011 / LGD citation in the DB:

1. **`Piplantri` (ID 1, Rajsamand):**
   - **Stored:** `1050.00 ha` (commented `# Approximate revenue area` in `seed_villages.py`, copied as property in `rajasthan_pilot_villages.geojson`).
   - **Polygon:** Irregular 24-vertex MultiPolygon (`EPSG:6933 = 273.3032 ha`, `EPSG:32643 = 273.1855 ha`; centroid `73.78866°E, 25.08469°N`), labeled in `rajasthan_pilot_villages.geojson` as `"Survey Cadastral Revenue Polygon (Derived from Centroid & Census Area)"` despite being ~4× smaller than `1050.0 ha` and missing in DB `boundary_source`.
   - **Assessment:** Both the stored area (unreferenced seed estimate) and the DB polygon (unverified boundary source covering only 26% of seeded area) lack official provenance. **Hold / do not overwrite automatically** until checked against official Rajasthan LGD / DCHB revenue records (`vb_soi_rj.GeoJSON` has no `Piplantri` entry).
2. **`Kothariya` (ID 2, Rajsamand):**
   - **Stored:** `1420.00 ha` (`# Approximate revenue area` in `seed_villages.py`).
   - **Polygon:** Irregular 37-vertex MultiPolygon (`EPSG:6933 = 296.8410 ha`, `EPSG:32643 = 296.6989 ha`).
   - **Assessment:** Same as Piplantri — unverified seed figure (`1420.0 ha`) vs. unverified DB polygon (`296.84 ha`, +378.37% diff); `vb_soi_rj.GeoJSON` contains a `Kothariya` in Banswara (`733 ha`), not Rajsamand. **Hold pending authoritative Rajsamand LGD/cadastral verification.**
3. **`Mandawa` (ID 3, Jhunjhunu):**
   - **Stored:** `2100.00 ha` (`# Approximate revenue area` in `seed_villages.py`).
   - **Polygon:** 101-vertex MultiPolygon (`EPSG:6933 = 1889.4153 ha`, `EPSG:32643 = 1887.9143 ha`).
   - **Assessment:** Unlike Piplantri/Kothariya, [vb_soi_rj.GeoJSON](file:///C:/Users/bit/Desktop/smart-village-monitor/data/boundaries/vb_soi_rj.GeoJSON) contains a Survey of India feature (`village="Mandawa"`, `district="Jhunjhunu"`, `subdistric="Jhunjhunun"`, `vlcode="248682"`, `total_geographical_area=0.0`, `shape_area=18,257,597 m²`), indicating the 101-vertex boundary likely reflects a genuine ~18.3–18.9 km² administrative boundary while `2100.0 ha` is a rough rounded estimate (`+11.15%`). Still, `boundary_source` and `lgd_code` are not populated in `smart_village_db`. **Hold pending LGD/SOI boundary provenance import (`Mandawa` should be verified alongside official boundary metadata rather than overwritten without provenance).**
4. **`Bhadla` (ID 4, Phalodi):**
   - **Stored:** `3500.00 ha` (`# Approximate revenue area` in `seed_villages.py`).
   - **Polygon:** Regular closed **16-sided (`17`-vertex) MultiPolygon** (`EPSG:6933 = 687.9708 ha`, `EPSG:32642 = 688.8302 ha`), explicitly authored in [rajasthan_pilot_villages.geojson](file:///C:/Users/bit/Desktop/smart-village-monitor/data/boundaries/rajasthan_pilot_villages.geojson#L85-L94) with `"source": "Synthetic Monitoring Buffer (1.5 km, 16-gon)"`, `"is_official": false`, and `area_hectares = 688.83`.
   - **Critical Finding:** **Bhadla's polygon is NOT a village administrative boundary** — it is a synthetic 1.5 km circular monitoring buffer (`area = 16/2 × 1.5² × sin(2π/16) = 688.83 ha`), identical in geometry class to Kuldhara! Overwriting `3500.0 ha` with `687.97 ha` would falsely store an artificial 1.5 km buffer area as `Bhadla`'s village area. **MUST NOT be reconciled against this synthetic polygon.**

---

## 4. Individual Investigation of All 9 `utm_projection_drift` Records (Uttar Pradesh)

Unlike Rajasthan, **all 15 Uttar Pradesh villages** originally had placeholder estimates in [seed_up_villages.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/seed_up_villages.py) (e.g., `Gahmar = 3450.0`, `Saifai = 1250.0`), which were **already replaced** by [load_village_shapefile.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/load_village_shapefile.py) when importing SOI polygons (`vb_soi_up.GeoJSON`) using a hardcoded **`EPSG:32644` (UTM Zone 44N)** projection!

Direct PostGIS verification (`ST_Area(ST_Transform(boundary, 32644)) / 10000.0`) proves **every single one** of the 9 `utm_projection_drift` stored values equals its `EPSG:32644` polygon area rounded to 2 decimal places (`|stored − EPSG:32644| <= 0.0046 ha`), and every single difference vs. `EPSG:6933` is purely UTM Zone 44N conformal scale-factor physics (`central meridian = 81°E`, where `k₀ = 0.9996`, area scale `k₀² = 0.9992` -> `-0.08%`, rising symmetrically to `+0.02%` near `79°E` and `+0.08%–+0.12%` near `83.5–83.8°E`):

| ID | Village (District) | Centroid Lon | Stored (ha) | PostGIS `EPSG:32644` (ha) | `Stored − 32644` (ha) | PostGIS `EPSG:6933` (ha) | `Stored − 6933` (ha) | UTM Conformal Cause & Recommendation |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| 22 | Gahmar (Ghazipur) | 83.80838°E | 822.83 | 822.8282 | +0.0018 | 821.8674 | +0.9626 (+0.12%) | `+2.81°` east of `81°E` (`k > 1`, Zone 44/45 edge expansion). **Reconcile -> `821.87`** |
| 23 | Saifai (Etawah) | 78.96255°E | 509.95 | 509.9539 | -0.0039 | 509.8468 | +0.1032 (+0.02%) | `−2.04°` west of `81°E` (slight UTM expansion). **Reconcile -> `509.85`** |
| 24 | Juggaur (Lucknow) | 81.08373°E | 856.22 | 856.2196 | +0.0004 | 856.9035 | -0.6835 (-0.08%) | On `81°E` central meridian (`k₀² = 0.9992` compression). **Reconcile -> `856.90`** |
| 25 | Itaunja (Lucknow) | 80.90218°E | 241.91 | 241.9094 | +0.0006 | 242.1025 | -0.1925 (-0.08%) | On `81°E` central meridian (`k₀² = 0.9992` compression). **Reconcile -> `242.10`** |
| 28 | Chainpur (Deoria) | 83.75289°E | 160.30 | 160.3037 | -0.0037 | 160.1350 | +0.1650 (+0.10%) | `+2.75°` east of `81°E` (`k > 1` expansion). **Reconcile -> `160.13`** |
| 29 | Sonbarsa (Deoria) | 83.58766°E | 77.94 | 77.9440 | -0.0040 | 77.8782 | +0.0618 (+0.08%) | `+2.59°` east of `81°E` (`k > 1` expansion). **Reconcile -> `77.88`** |
| 30 | Atirajpur (Etawah) | 78.97264°E | 312.09 | 312.0863 | +0.0037 | 312.0240 | +0.0660 (+0.02%) | `−2.03°` west of `81°E` (slight UTM expansion). **Reconcile -> `312.02`** |
| 35 | Ujhiyani (Etawah) | 78.99073°E | 307.34 | 307.3354 | +0.0046 | 307.2794 | +0.0606 (+0.02%) | `−2.01°` west of `81°E` (slight UTM expansion). **Reconcile -> `307.28`** |
| 36 | Haswapara (Barabanki) | 81.07401°E | 424.81 | 424.8101 | -0.0001 | 425.1496 | -0.3396 (-0.08%) | On `81°E` central meridian (`k₀² = 0.9992` compression). **Reconcile -> `425.15`** |

Similarly, the 6 `aligned_within_tolerance` UP villages (`IDs 26, 27, 31, 32, 33, 34`) also satisfy `|stored − EPSG:32644| <= 0.0040 ha` and lie within `0.0034–0.0449 ha` (`<= 0.05 ha`) of `EPSG:6933`.

---

## 5. Explicit Mandatory Exception — Kuldhara (`ID 5`)

Verified read-only on `smart_village_db` and APIs:
- **Database record (`Village.objects.get(pk=5)`):** `area_hectares = 1800.0`, `registry_status = "unverified"`, `17`-vertex `Synthetic Monitoring Buffer (1.5 km, 16-gon)`.
- **API metadata (`/api/villages/5/`, `/analytics/`, `/reports/`):**
  - `boundary_authority = "boundary_authority_not_established"`
  - `is_official_administrative_boundary = false`
  - `area_scope = "mapped_analysis_area"`
  - `analysis_area_hectares = 688.8475`
  - `official_village_area_hectares = null`
- **Action:** Explicitly excluded (`skip_preserve_abandoned_heritage_record`). Stored `area_hectares = 1800.0` MUST NOT be overwritten.

---

## 6. Proposed Update List vs. Records Recommended for Preservation

### 6.1 Proposed Updates (9 Records — Pending Safeguard Patch & Explicit Approval)

| ID | Village | State | Old `area_hectares` | Proposed `area_hectares` (`EPSG:6933`) | Delta (ha) | Scientific Justification |
|---:|---|---|---:|---:|---:|---|
| 22 | Gahmar | UP | 822.83 | 821.87 | -0.96 | Pure UTM Zone 44N expansion (`32644 = 822.8282`); align to equal-area `EPSG:6933` (`821.8674`). |
| 23 | Saifai | UP | 509.95 | 509.85 | -0.10 | Pure UTM Zone 44N expansion (`32644 = 509.9539`); align to equal-area `EPSG:6933` (`509.8468`). |
| 24 | Juggaur | UP | 856.22 | 856.90 | +0.68 | Pure UTM Zone 44N `81°E` central-meridian compression (`32644 = 856.2196`); align to `856.9035`. |
| 25 | Itaunja | UP | 241.91 | 242.10 | +0.19 | Pure UTM Zone 44N `81°E` compression (`32644 = 241.9094`); align to `242.1025`. |
| 28 | Chainpur | UP | 160.30 | 160.13 | -0.17 | Pure UTM Zone 44N expansion (`32644 = 160.3037`); align to `160.1350`. |
| 29 | Sonbarsa | UP | 77.94 | 77.88 | -0.06 | Pure UTM Zone 44N expansion (`32644 = 77.9440`); align to `77.8782`. |
| 30 | Atirajpur | UP | 312.09 | 312.02 | -0.07 | Pure UTM Zone 44N expansion (`32644 = 312.0863`); align to `312.0240`. |
| 35 | Ujhiyani | UP | 307.34 | 307.28 | -0.06 | Pure UTM Zone 44N expansion (`32644 = 307.3354`); align to `307.2794`. |
| 36 | Haswapara | UP | 424.81 | 425.15 | +0.34 | Pure UTM Zone 44N `81°E` compression (`32644 = 424.8101`); align to `425.1496`. |

### 6.2 Records Recommended for Preservation (11 Records Total)

- **Mandatory Heritage Preservation (1 record):** `Kuldhara` (`ID 5`, preserve `1800.00 ha`).
- **Aligned Within `<= 0.05 ha` Tolerance (6 records):** `Dumri Khas` (`20.16 ha`), `Bhatkaon` (`9.60 ha`), `Baidpura` (`270.39 ha`), `Parasana` (`611.82 ha`), `Phoolpur` (`233.00 ha`), `Tulsipur` (`169.06 ha`) — no change required (`<= 0.02–0.04%` difference).
- **Held Pending Provenance / Official Boundary Investigation (4 records):**
  - `Bhadla` (`ID 4`, `3500.00 ha` preserved): current DB geometry is a synthetic `1.5 km` 16-gon buffer (`687.9708 ha`), NOT an official village boundary.
  - `Piplantri` (`ID 1`, `1050.00 ha`), `Kothariya` (`ID 2`, `1420.00 ha`), `Mandawa` (`ID 3`, `2100.00 ha`): seed estimates and DB boundaries lack verified LGD/Census provenance; do not overwrite automatically until verified against official revenue/SOI records.

---

## 7. Reconciliation Command Safeguard Audit

Audited [reconcile_village_areas.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/reconcile_village_areas.py) (lines 1–144):

| Requirement | Current Implementation Status | Finding / Gap |
|---|---|---|
| Dry-run is default | **PASS** | `apply_changes = bool(options.get("apply")) and not bool(options.get("dry_run"))`. Default call runs read-only. |
| `--apply` requires `--confirm-db` | **PASS** | Raises `CommandError` unless `confirm_db == connection.settings_dict.get("NAME")`. |
| Kuldhara explicitly excluded | **PASS** | `is_boundary_authority_unestablished(v)` assigns `skip_preserve_abandoned_heritage_record`. |
| Updates limited to `area_hectares` | **PASS** | Executes `Village.objects.filter(pk=row["village_id"]).update(area_hectares=...)` inside `transaction.atomic()`. |
| Geometry & provenance untouched | **PASS** | Only `area_hectares` appears in `.update(...)`. |
| **Only approved classifications updated** | **GAP / FAIL** | **No `--classifications` filter exists.** Lines 103–105 assign `propose_update_to_epsg6933` to *all* non-Kuldhara discrepancies (`legacy_seed_discrepancy`, `utm_projection_drift`, and even `missing_stored_area`), including **Bhadla**'s synthetic 16-gon buffer! |
| **Before/after & rollback mechanism** | **GAP / PARTIAL** | Unlike [reconcile_registry_statuses.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/management/commands/reconcile_registry_statuses.py), has **no `--backup-file` enforcement** (before/after JSON with SHA-256), **no `--rollback` mode**, and uses `.update()` (so `updated_at` is not refreshed and no audit log is persisted). |

---

## 8. Backup and Recovery Preflight

- **Existing Backups Inspected ([backend/backups](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/backups)):**
  - `registry/registry_reconciliation_backup_20261212T2108Z.json` — JSON snapshot of `registry_status` fields only (`SHA-256` verified).
  - `remediation_2_3_backup_20261213T125323Z/` and `remediation_2_3_backup_20261213T125400Z/` — media/GeoTIFF raster backups with `backup_and_preflight_manifest.json`.
  - **Gap:** **Zero native PostgreSQL database dumps exist** on disk.
- **PostgreSQL Tooling Verified:** `"C:\Program Files\PostgreSQL\18\bin\pg_dump.exe"` (`pg_dump (PostgreSQL) 18.6`) is present locally (note: `pg_dump` is not on the default system `PATH`, so the full path must be invoked).
- **Mandatory Pre-Change Procedure (Not Executed Here):**
  1. Take a custom-format PostgreSQL backup before any future production `--apply`:
     ```powershell
     & "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" --host=127.0.0.1 --port=5432 --username=postgres --dbname=smart_village_db --format=custom --file="backend\backups\area_reconciliation_pre_3_3_<UTC_TS>.dump"
     ```
  2. Compute & record `Get-FileHash -Algorithm SHA256` on both the `.dump` file and the command's `--json-output` / before-state snapshot.
  3. Keep per-row JSON rollback values (`id`, `name`, `old_area_hectares`, `new_area_hectares`) so surgical field-level restoration or full `pg_restore --clean --if-exists -d smart_village_db` is immediately available on anomaly.

---

## 9. API & Frontend Impact Assessment

- **Zero Impact on Analytical/Geospatial Pipelines:** Exhaustive search of `backend/` confirms `Village.area_hectares` is **never read** by:
  - PostGIS `Village.boundary` storage or `compute_geometry_iou`
  - `compute_in_boundary_lulc_breakdown` (`VillageLulcAnalyticsView`, `VillageMonitoringReportView` LULC breakdown & NoData)
  - `assess_village_spatial_coverage` (`coverage.py`)
  - `analyze_village_change_and_disagreement` (`change_detection/views.py`)
  - Registry provenance (`registry_status`, `lgd_code`, `subdistrict`, `boundary_source`, `boundary_version`)
  - `SatelliteScene`, `SatelliteBand`, `SpectralIndex`, `MonitoringRun`, or `get_village_boundary_authority_meta` (Kuldhara metadata).
- **API Fields That Change When `Village.area_hectares` Changes:**
  - `VillageSerializer` (`area_hectares`) on `/api/villages/` and `/api/villages/<id>/`
  - `VillageMonitoringReportView` (`village_profile.area_hectares`) on `/api/reports/villages/<id>/`.
- **Frontend Components Displaying Raw `village.area_hectares` Instead of `analysis_area_hectares`:**
  - Mounted components: [VillageTable.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/villages/VillageTable.jsx#L86), [SpatialInspector.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/gis/SpatialInspector.jsx#L109), and [gis/VillageMap.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/gis/VillageMap.jsx#L347).
  - Unmounted legacy components (if ever imported): [VillageSection.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/VillageSection.jsx#L95), [VillageMap.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/VillageMap.jsx#L338), [Overview.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/dashboard/Overview.jsx#L201).
  - *(Already transparent in UI: [Reports.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/reports/Reports.jsx#L217-L221) and [LulcAnalyticsDashboard.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/analytics/LulcAnalyticsDashboard.jsx#L293) prominently display `analysis_area_hectares`.)*

---

## 10. Final Recommendation & Verdict

### Verdict: **`PARTIAL — ADDITIONAL INVESTIGATION REQUIRED`**

1. **Do NOT run `reconcile_village_areas --apply` as currently implemented.** Executing `--apply` without safeguards would overwrite **Bhadla (`ID 4`)** from `3500.0 ha` to `687.97 ha` (the area of a synthetic `1.5 km` 16-gon buffer) and overwrite `Piplantri`, `Kothariya`, and `Mandawa` without official LGD/Census verification or an integrated backup/rollback file.
2. **Required Prerequisites Before Production Execution:**
   - **Code hardening (small patch for review):** Add `--classifications` filtering (defaulting to or allowing `--classifications utm_projection_drift`), detect/exclude synthetic `1.5 km` monitoring buffers (`Bhadla` alongside `Kuldhara`), add mandatory `--backup-file` + SHA-256 checksum & `--rollback` support, and update `updated_at`.
   - **Database backup:** Create and verify a native PostgreSQL 18.6 `pg_dump --format=custom` backup prior to running `--apply` on `smart_village_db`.
   - **Rajasthan provenance follow-up:** Decide explicitly whether to (a) import official Survey of India / revenue boundaries + Census geographical areas for `Piplantri`, `Kothariya`, `Mandawa`, `Bhadla` (note `Mandawa` exists in `vb_soi_rj.GeoJSON`), or (b) keep their stored seed figures untouched until official provenance is obtained while updating frontend UI display to prefer `analysis_area_hectares` with clear tooltips.
   - **Immediate safe scope once hardened & approved:** Reconcile ONLY the **9 UP `utm_projection_drift` villages** (`IDs 22, 23, 24, 25, 28, 29, 30, 35, 36`) listed in Section 6.1.
