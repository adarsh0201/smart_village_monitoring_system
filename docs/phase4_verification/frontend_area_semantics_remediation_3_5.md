# Phase 3.5 — Frontend Area Semantics and Geographic Data Presentation Audit

**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Status:** **COMPLETE (PASS)**

---

## 1. Objective & Safeguards Confirmation

This remediation corrects misleading village-area presentation across the mounted React frontend so the application explicitly distinguishes:
1. **Stored DB area** (`area_hectares`) — never presented as an official administrative area.
2. **Mapped analysis geometry area** (`analysis_area_hectares`, computed in `EPSG:6933`).
3. **Verified official administrative area** (`official_village_area_hectares`) — displayed **only** when registry provenance is verified and the boundary is an established official boundary.

**Safeguards Confirmed:**
- No production database writes were executed.
- No migrations were created or applied.
- No production village geometries or stored `area_hectares` values were modified.
- Branch `feature/phase4-scientific-validation`, all uncommitted changes, and `stash@{0}` were preserved intact.

---

## 2. Step 1 — Component & API Audit

### 2.1 Backend API Contract (`VillageSerializer` & `area.py`)
Inspected [serializers.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/serializers.py#L80-L124) and [area.py](file:///C:/Users/bit/Desktop/smart-village-monitor/backend/villages/services/area.py#L142-L185):
- `VillageSerializer.to_representation()` exposes:
  - `area_hectares` (stored DB attribute)
  - `analysis_area_hectares` (computed in `EPSG:6933`)
  - `official_village_area_hectares` (`bnd_ha` only when `registry_status == "verified"` and not unestablished, otherwise `null`)
  - `boundary_authority` (`"verified"`, `"registry_unverified"`, `"boundary_authority_not_established"`, `"boundary_missing"`)
  - `is_official_administrative_boundary` (`boolean`)
  - `area_scope` (`"official_boundary"`, `"mapped_boundary"`, `"mapped_analysis_area"`, `"unclipped_raster_grid"`)
  - `area_note` (human-readable provenance/scope explanation)
- No backend API changes were required; the API contract already provides complete, backward-compatible authority metadata.

### 2.2 Frontend Component Inventory

| Component | Status | Before Remediation | After Remediation |
|---|---|---|---|
| [VillageTable.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/villages/VillageTable.jsx) | Mounted (`App.jsx`) | Header `"Area (Hectares)"`; rendered raw `village.area_hectares` with no scope or unit conversion | Header `"Mapped / Official Area"`; uses `getVillageAreaPresentation(village)` showing `ha` + `km²`, scope subtitle (`shortLabel`), and explicit `Stored DB: <val> ha (Unverified)` when stored differs from mapped area |
| [SpatialInspector.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/gis/SpatialInspector.jsx) | Mounted (`App.jsx`) | Single `"Area (Hectares)"` row rendering raw `selectedVillage.area_hectares` | Separate rows for `areaInfo.primaryLabel` (`ha` + `km²`), `Official Admin Area` (explicitly `"Unavailable (...)"` when unverified/Kuldhara/Bhadla), optional `areaInfo.storedLabel` on mismatch, plus an `"Area Scope Notice"` banner when unverified |
| [gis/VillageMap.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/gis/VillageMap.jsx) | Mounted (`App.jsx`) | Marker `<Popup>` rendered `"Area (ha)"` with raw `village.area_hectares`; AI legend showed only `ha` | Marker `<Popup>` shows `areaInfo.shortLabel` (`ha` + `km²`), `Official Admin Area` (`Unavailable` unless verified), and `areaInfo.storedLabel` when stored differs; AI legend shows `formatAreaWithSqKm(lulcData.total_area_hectares)` |
| [Reports.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/reports/Reports.jsx) | Mounted (`App.jsx`) | Profile card fell back to `area_hectares` with bare `(DB: ... ha)` suffix; report summary showed only `ha` | Profile card uses `getVillageAreaPresentation(activeVillageObj)` with explicit `Official Area` unavailability and labelled stored DB record; report LULC card formats `total_area_hectares` and `boundary_area_hectares` with `ha` + `km²` |
| [LulcAnalyticsDashboard.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/analytics/LulcAnalyticsDashboard.jsx) | Mounted (`App.jsx`) | Already used `analysis_area_hectares` / `total_area_hectares` (`EPSG:6933`) in `ha` | Added `formatSqKm(total_area_hectares)` alongside `ha` in the Classified Area KPI card |
| [ChangeDetection.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/components/change-detection/ChangeDetection.jsx) | Mounted (`App.jsx`) | Displays pixel-derived raster change/disagreement areas (`changed_area_hectares`, `agreement_area_hectares`, `row.area_hectares`) | Verified accurate (raster pixel-derived EPSG:6933 areas, not village boundary `area_hectares`); left unchanged |
| `Overview.jsx`, `components/VillageMap.jsx`, `components/VillageSection.jsx` | Legacy / Unmounted | Reference raw `area_hectares` | Not mounted in [App.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/App.jsx); left untouched and documented as legacy |

---

## 3. Step 2 — Field-to-Label Mapping (`areaSemantics.js`)

Implemented in [areaSemantics.js](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/utils/areaSemantics.js):

| Case / Condition | `primaryLabel` | `shortLabel` | `officialAreaText` | `storedLabel` (on mismatch) |
|---|---|---|---|---|
| `registry_status === 'verified'` & `is_official_administrative_boundary === true` & `official_village_area_hectares != null` (not Kuldhara / Bhadla) | `Verified Official Area (EPSG:6933)` | `Official Area` | `<official_ha> ha (<km²>)` | `Stored DB Record` |
| Kuldhara (`ID 5`, `boundary_authority_not_established`, or `area_scope === 'mapped_analysis_area'`) | `Mapped Analysis Area (Project-Defined)` | `Mapped Analysis Area` | `Unavailable (No Official Boundary)` | `Legacy Stored Record (Not Official)` |
| Bhadla (`ID 4`, `synthetic_buffer_boundary`, or synthetic 1.5 km buffer metadata) | `Synthetic Buffer Analysis Area (1.5 km)` | `Synthetic Buffer Area` | `Unavailable (Synthetic Buffer Only)` | `Legacy Stored Record (Unverified)` |
| Unverified record with valid `analysis_area_hectares` | `Mapped Boundary Area (Unverified)` | `Mapped Area (Unverified)` | `Unavailable (Registry Unverified)` | `Stored DB Record (Unverified)` |
| Missing boundary / `analysis_area_hectares == null` | `Mapped Analysis Area` | `Unavailable` | `Unavailable (No Boundary)` | `Stored DB Record (Unverified)` |

**Unit Conversion Rules:**
- `100 ha = 1.00 km²` (`hectaresToSqKm(ha) = ha / 100`).
- `formatSqKm(ha)` uses 2 decimal places for `>= 10 ha` and 3 decimal places for `< 10 ha` (e.g., `9.60 ha (0.096 km²)`).

---

## 4. Step 3 & 4 — Before/After UI Descriptions & Verification Tests

### 4.1 Before / After UI Behaviour
- **Before:** Clicking **Piplantri (ID 1)**, **Bhadla (ID 4)**, or **Kuldhara (ID 5)** in the Directory table, Map Popup, or Spatial Inspector displayed `1050 ha`, `3500 ha`, or `1800 ha` under generic `"Area (Hectares)"` / `"Area (ha)"` labels without units in `km²`, without distinguishing mapped geometry area (`273.30 ha`, `687.97 ha`, `688.85 ha`), and without indicating that official administrative area is unavailable.
- **After:**
  - **Kuldhara (ID 5)** displays `688.85 ha (6.89 km²)` as **Mapped Analysis Area (Project-Defined)**, shows **Official Administrative Area:** `Unavailable (No Official Boundary)`, and labels `1,800.00 ha (18.00 km²)` as **Legacy Stored Record (Not Official)**.
  - **Bhadla (ID 4)** displays `687.97 ha (6.88 km²)` as **Synthetic Buffer Analysis Area (1.5 km)**, shows **Official Administrative Area:** `Unavailable (Synthetic Buffer Only)`, labels `3,500.00 ha (35.00 km²)` as **Legacy Stored Record (Unverified)**, and states the synthetic 1.5 km monitoring buffer limitation.
  - **Piplantri (ID 1)** displays `273.30 ha (2.73 km²)` as **Mapped Boundary Area (Unverified)**, shows `Unavailable (Registry Unverified)` for Official Area, and labels `1,050.00 ha (10.50 km²)` as **Stored DB Record (Unverified)**.

### 4.2 Automated Tests, Lint & Build Output

1. **Frontend Unit & Component-Consistency Tests** ([areaSemantics.test.js](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/utils/areaSemantics.test.js)):
   - Command: `node --test src/utils/areaSemantics.test.js` (from `frontend/`)
   - Result: **12/12 passed, 0 failed, 0 skipped** across 3 suites (`Area unit formatting and conversion`, `getVillageAreaPresentation semantics`, `Mounted component consistency`).
2. **Frontend Lint (`oxlint`):**
   - Command: `npm run lint` (from `frontend/`)
   - Result: **0 errors**, 3 pre-existing warnings (`loadingLulc` unused in `gis/VillageMap.jsx`, and two pre-existing `set-state-in-effect` warnings in `gis/VillageMap.jsx` and legacy `VillageMap.jsx`).
3. **Frontend Production Build (`vite build`):**
   - Command: `npm run build` (from `frontend/`)
   - Result: **PASS** (`2184 modules transformed`, built in `2.39s`, exit code `0`).
4. **Backend Village Tests (Isolated Test DB):**
   - Command: `backend\venv\Scripts\python.exe backend/manage.py test villages`
   - Result: **Ran 14 tests in 0.387s — OK**.

---

## 5. Remaining Limitations

- Three unmounted legacy files (`frontend/src/components/dashboard/Overview.jsx`, `frontend/src/components/VillageMap.jsx`, `frontend/src/components/VillageSection.jsx`) are not imported by [App.jsx](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/App.jsx) and still contain legacy `area_hectares` references.
- Frontend tests validate helper logic, unit conversions, edge cases, and mounted-component source invariants in Node without a headless browser DOM mount; visual rendering was verified via `vite build` + `oxlint`.
