# Validation Guide — Gram Darpan Phase 4

## 1. Reproduce Model Validation & Calibration
Run from `backend\` (with `venv` activated):
```powershell
python ml/scientific_audit.py
```
Outputs:
- `backend/ml/reports/phase4_model_validation_report.json`
- `backend/ml/reports/phase4_model_validation_report.md`

Includes:
- Strict 4-village geographic holdout (`Kothariya`, `Bhadla`, `Saifai`, `Atirajpur`, zero training pixel overlap).
- 4-fold `GroupKFold` grouped by village across the 16 training villages.
- Per-class precision, recall, F1, omission/commission error, confusion matrices, and Rajasthan vs UP regional splits.
- Multiclass Brier score, log loss, and 10-bin Expected Calibration Error (ECE).

## 2. Inspect Multi-Village Coverage & Raster Alignment
```powershell
python ml/audit_villages.py data/village_coverage_audit_check.json
```

## 3. Verify Area & Change Detection Logic
```powershell
python manage.py test ml.tests.test_phase4_scientific
```
