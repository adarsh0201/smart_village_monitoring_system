# Phase 7.7A — Authoritative Village Boundary Acquisition & 100-Village Expansion Report

## 1. Boundary Source & Acquisition Summary (Stages 1–2)
- **Source:** Survey of India Village Boundaries via National Water Data Portal (`https://nwdp.nwic.gov.in/dataset/village-boundary`), published by Geological Survey of India, License: `Other (Open)`, modified `2025-05-02`, zero authentication required.
- **Downloaded States (10/10):** Rajasthan (`45,012`), Uttar Pradesh (`107,816`), Madhya Pradesh (`55,937`), Punjab (`12,860`), Maharashtra (`44,468`), Gujarat (`18,838`), Odisha (`53,320`), Karnataka (`29,789`), Bihar (`45,063`), Assam (`26,662`) — **439,765 total features** in `EPSG:7755` (`MultiPolygon`), stored unchanged in `backend/media/authoritative_village_boundaries/nwdp/`.
- **Manifest:** [nwdp_boundary_source_manifest.json](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_7a/nwdp_boundary_source_manifest.json).

## 2. Existing 20-Village Boundary Reconciliation (Stage 3)
- **Output:** [existing_20_village_boundary_reconciliation.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_7a/existing_20_village_boundary_reconciliation.csv).
- **Verified (18/20):** All 15 UP villages + Piplantri, Kothariya, and Mandawa (RJ) matched Survey of India boundaries with `IoU = 1.000` and `100.0%` existing interior raster coverage.
- **Unresolved (2/20):** **Bhadla (ID 4)** (`IoU = 0.055` vs. `10,784.1 ha` `Bhadlachuhron Ki Basti`, `7.1%` raster coverage) and **Kuldhara (ID 5)** (`IoU = 0.116` vs. `3,771.9 ha` `Ganeshdas Ki Dhani`, `14.7%` coverage). Both are preserved in DB without deletion; 2 replacement Rajasthan administrative villages were selected.

## 3. Proposed 100-Village Registry & Geometry Validation (Stages 4, 6)
- **Outputs:** [proposed_100_village_registry.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_7a/proposed_100_village_registry.csv), [proposed_100_village_boundaries.geojson](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_7a/proposed_100_village_boundaries.geojson), [geographic_selection_methodology.md](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_7a/geographic_selection_methodology.md).
- **Distribution:** Rajasthan `10`, Uttar Pradesh `15`, Madhya Pradesh `10`, Punjab `10`, Maharashtra `10`, Gujarat `10`, Odisha `10`, Karnataka `10`, Bihar `10`, Assam `5` (**100 unique `vlcode`s**).
- **Total Analysis Area:** **`55,052.24 ha`** (`550.52 km²`, `EPSG:6933`).
- **Geometry Validation:** `100/100` valid `Polygon`/`MultiPolygon` geometries (`0` repairs needed, `0` duplicate identifiers).

## 4. Satellite Reuse, Overlap & Acquisition Requirements (Stages 5, 7, 8)
- **Reuse Matrix:** [existing_satellite_coverage_reuse_matrix.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_7a/existing_satellite_coverage_reuse_matrix.csv) — `18` `PARTIAL_REUSE_POSSIBLE` (100% interior coverage, lacking `320 m` exterior U-Net context buffer), `82` `NEW_ACQUISITION_REQUIRED`.
- **ML Dataset Overlap Audit:** [geographic_training_overlap_audit.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_7a/geographic_training_overlap_audit.csv) — Only the `18` existing pilot villages overlap the ML dataset; all `82` new villages are `100%` geographically independent of the 86 dev / 4 holdout / 10 independent eval sites.
- **Acquisition & Storage Estimate:** [satellite_acquisition_requirements.csv](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_7a/satellite_acquisition_requirements.csv) — Estimated `2.20 GB` for 41-channel `float32` buffered stacks (`320 m` context buffer) across all 100 villages (`94.88 GB` free on `C:\`).
- **Integration Plan:** [authoritative_boundary_integration_plan.md](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_7a/authoritative_boundary_integration_plan.md).

## 5. Licensing & Provenance Limitations
- NWDP dataset is published under `Other (Open)` (Survey of India boundary authority via GSI/NWDP); redistribution terms should be attributed to Survey of India / NWDP. No database modifications, boundary replacements, satellite acquisitions, or model inferences were performed.
