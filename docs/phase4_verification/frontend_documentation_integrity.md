# Phase 4 Remediation 1.4 — Frontend and Documentation Scientific Integrity Report

**Date:** 2026-12-13  
**Branch:** `feature/phase4-scientific-validation` (uncommitted; `stash@{0}` preserved)  
**Assessment:** **PASS**  
**Production DB & Backend Pipeline Status:** Unmodified (`20` villages with `registry_status='unverified'`, `monitoring_status='completed'`, valid `EPSG:4326` MultiPolygon geometries; zero backend code or database edits applied).

---

## 1. Objective & Terminology Standard Enforced

Every frontend view and project documentation page was audited and updated so technical geometry validity, administrative provenance verification, satellite monitoring execution status, and pilot model performance are never conflated or overstated:

- **Valid Geometry:** PostGIS polygon passes geometric/topological validity checks (`Valid Geometry (MultiPolygon)` vs `Centroid Only`).
- **Registry Unverified:** Official village identity/boundary provenance (`lgd_code`, `subdistrict`, `boundary_source`, `boundary_version`) is incomplete (`Registry Unverified` / `Pending Review` / `Duplicate Flagged`).
- **Monitoring Completed / Pending / Failed:** Live operational status (`village.monitoring_status`), kept strictly separate from `registry_status` — unverified villages remain eligible for satellite monitoring and LULC inference.
- **Boundary Source & LGD Provenance:** Displayed verbatim when recorded (`Unavailable (Not Recorded)` / `Missing (Unrecorded)` when null/empty; never fabricated).

---

## 2. Changed Files & Before / After Examples

### Shared Helper Created
- **[frontend/src/utils/registryStatus.js](file:///C:/Users/bit/Desktop/smart-village-monitor/frontend/src/utils/registryStatus.js):** Centralized UI mapping functions `getRegistryStatusDisplay()`, `getGeometryValidityDisplay()`, `getMonitoringStatusDisplay()`, and `getProvenanceDetails()` covering all registry, geometry, monitoring, and provenance labels consistently.

### Frontend Components Updated

| File | Before | After |
|---|---|---|
| `frontend/src/components/villages/VillageTable.jsx` | Column `Boundary Type` rendered `'Official Polygon'`; column `Monitoring` hardcoded `'Active'`; state fell back to `'Rajasthan'`; LGD/subdistrict omitted. | `Boundary Geometry` shows `'Valid Geometry'`; dedicated `Registry Verification` column renders `'Registry Unverified'` / `'Pending Review'` / `'Duplicate Flagged'` / `'Registry Verified'`; `Monitoring Status` renders live `village.monitoring_status` (`Monitoring Completed`, `Monitoring Pending`, `Monitoring Failed`, etc.); displays recorded LGD/subdistrict or `LGD: Missing` / `Subdistrict: Missing`. |
| `frontend/src/components/villages/VillageRegistry.jsx` | State cards omitted `verified_registry`; subtitle implied general units. | State cards show `Registry Verified: {st.verified_registry}/{st.total_villages}` beside `Boundaries`; subtitle notes Rajasthan & UP pilot units with separate provenance and satellite tracking. |
| `frontend/src/components/gis/SpatialInspector.jsx` | Rendered `'Official Polygon'` and hardcoded `'83% Acc'` badge on AI LULC card; lacked provenance/monitoring rows. | Shows separate `Boundary Geometry`, `Registry Verification`, `Boundary Source`, `Boundary Version`, `LGD / Subdistrict`, and live `Monitoring Status` rows; replaces `'83% Acc'` with `'Exploratory'`. |
| `frontend/src/components/gis/VillageMap.jsx` | Popup displayed `'Official boundary loaded'` and fell back to `'Rajasthan'`. | Popup displays `{shortLabel} • {Registry Status} • {Monitoring Status}` (`Valid Geometry • Registry Unverified • Monitoring Completed`), removing `'Official boundary loaded'`. |
| `frontend/src/components/reports/Reports.jsx` | Unconditionally rendered `'Government of Rajasthan • Smart Village Monitoring System'`, hardcoded `'Active GIS Entity'`, `'MultiPolygon Verified'`, and `'Generate official spatial coordinates...'`. | Header renders `{state} Pilot Jurisdiction • Smart Village Monitoring System`; header badges render live monitoring & registry badges; dossier cards display `Subdistrict / Block`, `LGD Code`, `Boundary Geometry Validity`, `Registry Verification Status`, and `Boundary Source & Version` without fabrication. |
| `frontend/src/components/landing/LandingPage.jsx` | Claimed `"Official Spatial Intelligence Portal"`, `"deliver verified 10-meter land use classification"`, `"verified village field assessments"`, and `"Institutional Verification Portal"`. | Updated to describe Gram Darpan honestly as a **20-village pilot across Rajasthan and Uttar Pradesh** generating exploratory 10m LULC estimates (`holdout Macro F1: 0.3636`, flagged for review), spectral indices, and WorldCover 2021 disagreement separated from temporal change. |
| `frontend/src/components/analytics/EnvironmentalAnalytics.jsx` | Banner said `'Verified Operational Status'`, KPI badge said `'Verified Mean'`, subtitle said `'verified local input rasters'`. | Updated to `'Optical Index Processing Ready (L2A + SCL Cloud Masking Active)'`, `'Computed Mean'`, and `'local input rasters'`. |
| `frontend/src/components/change-detection/ChangeDetection.jsx` | Table row claimed `'Groundwater recharge estimation; reservoir volume assessment'` and `'Baseline environmental equilibrium verified'`. | Updated to `'Potential surface water inundation change (requires hydrological & field confirmation)'` and `'Baseline spectral variation within ±0.15 tolerance'`. |
| `frontend/src/components/VillageSection.jsx`, `components/VillageMap.jsx`, `StatsOverview.jsx`, `Overview.jsx` | Legacy/secondary components contained `'Rajasthan'` fallbacks, hardcoded `'Active'`, `'Active Monitoring Units'`, port `8000`, `'Active & Ready'`. | Updated consistently to use `registryStatus.js`, live monitoring status, 20-village Rajasthan + Uttar Pradesh scope, and backend port `8001`. |

### Documentation Updated

| File | Before | After |
|---|---|---|
| `README.md` | Described `"official Survey of India administrative village boundaries"`, `"across rural India"`, `"Currently verified and loaded in PostGIS with official Survey of India boundaries"`, `"Ground Truth Labels"`, `"Ingest Official Survey of India Boundaries"`, `"All 35 tests..."`, and omitted port `8001`. | Added explicit **Pilot Scope & Scientific Caveats** stating: `20`-village pilot (`5` Rajasthan, `15` UP; not nationwide); `20/20` carry valid `EPSG:4326` MultiPolygons and `monitoring_status='completed'` while `registry_status='unverified'` pending official provenance; promoted LULC model `hist_gb_9feat_v2` 4-village holdout **Macro F1 = `0.3636`**; long-term bi-temporal change not yet established; ESA WorldCover 2021 vs model disagreement (`reference_classification_disagreement`) is not observed temporal change; labeled WorldCover 2021 accurately as **Reference Land-Cover Labels**; documented `runserver 8001` & actual test command. |
| `docs/DATA_PROVENANCE.md` | Line 3 described `"Official PostGIS MultiPolygons"`. | Clarified as `"PostGIS MultiPolygons (EPSG:4326)"` noting that all `20` pilot villages currently carry `registry_status='unverified'` pending official LGD and source/version linkage. |

---

## 3. Automated Verification Results

1. **Frontend Lint (`npm run lint` via `oxlint`):**
   - Result: **Exit code `0`** — `Found 3 warnings and 0 errors` (`464ms` across `33` files). All `3` warnings are pre-existing (`loadingLulc` unused and two `setState` in `useEffect` notices in `VillageMap.jsx`); zero errors or new warnings introduced.
2. **Frontend Production Build (`npm run build` via `vite build`):**
   - Result: **Exit code `0`** — `✓ 2183 modules transformed.`, `dist/assets/index-Cm_BuSLp.js 622.58 kB │ gzip: 181.95 kB`, `✓ built in 2.82s`.
3. **Helper Unit Verification (`node` ESM check on `frontend/src/utils/registryStatus.js`):**
   - Result: **`registryStatus.js unit assertions: 11/11 PASSED`** — verified `unverified`, `pending_review`, `duplicate_flagged`, `verified`, geometry validity separation, live monitoring statuses (`completed`, `failed`, `idle`), and missing vs present provenance display.
4. **Search-Based Audit for Unsupported Claims:**
   - Audited `frontend/src`, `README.md`, `docs/DATA_PROVENANCE.md`, `docs/SCIENTIFIC_METHODS.md`, and `docs/VALIDATION_GUIDE.md` for `"Official Polygon"`, `"Official boundary"`, `"Verified Village"`, `"Government of Rajasthan"`, `"MultiPolygon Verified"`, `"across rural India"`, `"83% Acc"`, `"Active GIS Entity"`, `"Verified Operational Status"`, `"Verified Mean"`, `"environmental equilibrium verified"`, and `"Ground Truth Labels"`: **0 unsupported occurrences remain.**

*(Backend serializers required zero modifications because `VillageSerializer` already returns `registry_status`, `monitoring_status`, `lgd_code`, `subdistrict`, `boundary_source`, and `boundary_version` directly in `GET /api/villages/`.)*

---

## 4. Remaining Limitations

1. **Dossier Endpoint Integration (`Reports.jsx`):** `Reports.jsx` currently displays village metadata from `GET /api/villages/` and satellite scenes from `GET /api/satellite/scenes/` in Tab 1 rather than directly fetching `/api/reports/villages/<id>/` (the full backend provenance JSON endpoint).
2. **Pre-existing `VillageMap.jsx` Lint Warnings:** Three pre-existing `oxlint` warnings in `gis/VillageMap.jsx` / `VillageMap.jsx` were left untouched because they are unrelated to terminology/provenance integrity.
3. **Frontend Component DOM Test Runner:** `frontend/package.json` configures `oxlint` and `vite build` without Jest/Vitest/React Testing Library; logic coverage was verified cleanly with `node` assertions plus full `vite` bundling.

---

## Final Assessment

**PASS** — Frontend UI views and project documentation now strictly separate valid boundary geometry, incomplete registry provenance (`Registry Unverified`), live monitoring status (`Monitoring Completed`), pilot geographic scope (`20` villages in Rajasthan and Uttar Pradesh), exploratory LULC performance (`Macro F1 = 0.3636`), and non-temporal WorldCover reference disagreement, with clean lint (`0 errors`), production build (`built in 2.82s`), helper unit checks (`11/11 PASSED`), and search audit verification.
