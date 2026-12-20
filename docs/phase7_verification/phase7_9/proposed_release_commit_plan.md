# Gram Darpan v1.0 — Proposed Release Commit Plan

**Branch:** `feature/phase4-scientific-validation`
**Rule:** Do **NOT** use `git add .` or `git add -A`. Exclude `.vscode/settings.json`, `backend/ml/experiments/phase5/.exp_pkgs/`, `backend/ml/experiments/phase6/.exp_torch/`, `backend/ml/experiments/phase5/artifacts/`, and any `.pt`/`.joblib`/`.tif` binaries.

---

### Commit 1: Authoritative Village Registry & Database Migrations
```powershell
git add backend/villages/models.py backend/villages/serializers.py backend/villages/urls.py backend/villages/views.py backend/villages/migrations/0005_village_monitoring_area_category_and_lgd_unique.py backend/villages/migrations/0006_village_census_village_code_and_namespace.py backend/villages/management/commands/import_authoritative_villages.py
git commit -m "feat(villages): add authoritative 100-village schema, migrations, and importer"
```

### Commit 2: Expanded Satellite Acquisition & Environmental Feature Generation
```powershell
git add backend/ml/phase7_7d_acquisition.py backend/ml/phase7_7e_features.py backend/satellite/services/environment_raster_renderer.py backend/satellite/views.py
git commit -m "feat(satellite): add 82-village acquisition, feature engineering, and raster rendering"
```

### Commit 3: Model Registry & Expanded HGB/U-Net Inference
```powershell
git add backend/ml/model_registry.py backend/ml/phase7_7f_inference.py
git commit -m "feat(ml): add model registry and 100-village HGB/U-Net inference"
```

### Commit 4: Expanded Environmental Change Detection (Backend)
```powershell
git add backend/ml/phase7_8a_temporal_acquisition.py backend/ml/phase7_8b_c_difference_and_validation.py backend/change_detection/data/expanded_change_detection_metadata.json backend/change_detection/phase4_views.py backend/change_detection/services/phase4_metadata_service.py backend/change_detection/services/pixel_probe.py backend/change_detection/services/raster_inventory.py backend/change_detection/services/raster_renderer.py
git commit -m "feat(change-detection): extend 2024-vs-2026 comparisons and APIs to 102 locations"
```

### Commit 5: Frontend Integration, UI Helpers & Refinement
```powershell
git add frontend/public/images/landing-satellite.jpg frontend/src/App.jsx frontend/src/styles/components.css frontend/src/services/api.js frontend/src/components/analytics/EnvironmentalAnalytics.jsx frontend/src/components/analytics/LandCoverCompositionPanel.jsx frontend/src/components/change-detection/ frontend/src/components/dashboard/Overview.jsx frontend/src/components/gis/VillageMap.jsx frontend/src/components/reports/Reports.jsx frontend/src/components/villages/VillageRegistry.jsx frontend/src/utils/changeDetectionUiHelpers.js frontend/src/utils/environmentAnalyticsHelpers.js frontend/src/utils/lulcClassPalette.js frontend/src/utils/lulcClassPalette.test.js frontend/src/utils/phase4ComparisonHelpers.js frontend/src/utils/phase4DownloadsHelpers.js frontend/src/utils/villageRegistryHelpers.js
git commit -m "feat(frontend): integrate 102-location analytics, U-Net switching, and change detection UI"
```

### Commit 6: Regression Tests & Scientific Verification Reports
```powershell
git add backend/ml/tests/test_phase4_scientific.py backend/villages/test_phase7_3a_r_model_api.py backend/villages/test_phase7_3b_r2_inference.py backend/villages/test_phase7_7c_d_e.py docs/phase4_verification/phase4_6_audit/ docs/phase5_verification/ docs/phase6_verification/ docs/phase7_verification/
git commit -m "test,docs(verification): fix migration test lifecycle and add phase 5-7 verification reports"
```

### Commit 7: Final v1.0 Documentation & Changelog
```powershell
git add README.md CHANGELOG.md docs/README.md
git add -f backend/.env.example
git commit -m "docs(release): finalize v1.0 README, CHANGELOG, docs index, and env template"
```
