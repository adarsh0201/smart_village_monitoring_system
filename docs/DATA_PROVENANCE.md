# Data Provenance — Gram Darpan

- **Village Boundaries**: PostGIS MultiPolygons (`EPSG:4326`), stored with `boundary_source`, `boundary_version`, `lgd_code` (nullable; never fabricated), and `registry_status` (`verified`, `pending_review`, `duplicate_flagged`, `unverified`). Import batches are logged in `RegistryImportLog`. At present all `20` pilot villages have valid `EPSG:4326` MultiPolygons and `registry_status='unverified'` pending official LGD and boundary source/version linkage.
- **Sentinel-2 Level-2A**: AWS Earth Search / Microsoft Planetary Computer STAC; per-village provenance stored in `media/satellite/optical/village_<id>/optical_provenance.json`.
- **Sentinel-1 SAR & Copernicus DEM**: Microsoft Planetary Computer STAC (`sentinel-1-grd`, `cop-dem-glo-30`), clipped to village boundaries.
- **LULC Model Artifacts**:
  - `backend/ml/models/rf_lulc.joblib` (`hist_gb_9feat_v2`, 9-feature generalized model)
  - `backend/ml/models/rf_lulc_7feat_baseline.joblib` (preserved 7-feature baseline)
  - `backend/ml/models/model_card.json` and `backend/ml/reports/phase4_model_validation_report.json`
- **Monitoring Execution Logs**: Persisted per run in `satellite_monitoring_runs` (`MonitoringRun`).
