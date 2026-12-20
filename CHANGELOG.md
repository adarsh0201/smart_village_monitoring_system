# Changelog

## [1.0.0] — 2026-12-20

### Added
- **100-Village Geographic Expansion (Phases 7.7A–7.7H):** Expanded monitoring from 20 pilot records to **102 locations** (**100 verified administrative villages** across 10 Indian states using Survey of India / NWDP boundaries + **2 retained special monitoring areas**, Bhadla ID 4 and Kuldhara ID 5).
- **Dual-Model Land-Cover Support (Phases 6.1–6.6, 7.3A–B, 7.7F–G):** Integrated selectable `hist_gb_9feat_v2` (production default) and `unet_dice_v1` (experimental, overlapping Gaussian inference) across all 100 administrative villages with `EPSG:6933` equal-area statistics.
- **Expanded Environmental Change Detection (Phase 7.8):** Extended October–November 2024 vs. October–November 2026 (`2026 minus 2024`) bi-temporal comparisons (`delta_ndvi`, `delta_ndwi`, `delta_vv_db`, `delta_vh_db`, `delta_cr_db`, `delta_rvi`) to all 82 newly registered villages (`101/102` Optical, `100/102` Radar, `99/102` Both).
- **Frontend Refinements (Phases 7.7H, 7.8E, 7.9C):** Updated Village Registry, GIS Explorer, Environment Analytics, Change Detection, Overview, and Reports for 10-state / 102-location support, removing internal phase labels from user-facing UI.

### Fixed
- **Test Migration Lifecycle (Phase 7.9D-R):** Fixed `Migration0004SchemaBehaviorTest` in `backend/ml/tests/test_phase4_scientific.py` to restore the latest `villages` migration leaf (`0006_village_census_village_code_and_namespace`) after testing historical `0003 -> 0004` behavior, resolving all 10 `UndefinedColumn` errors in `MonitoringHardeningTests`.
