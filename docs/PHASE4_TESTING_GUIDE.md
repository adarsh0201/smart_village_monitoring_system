# Phase 4 Testing & Verification Guide (Windows PowerShell)

## 1. Backend Checks & Automated Tests
From `C:\Users\bit\Desktop\smart-village-monitor\backend`:
```powershell
.\venv\Scripts\Activate.ps1
python manage.py check
python manage.py test ml.tests.test_cloud_masking ml.tests.test_phase3_pipeline ml.tests.test_phase4_scientific
```
Expected: `System check identified no issues (0 silenced)` and all tests `OK`.

## 2. Reproduce Scientific Model Audit
```powershell
python ml/scientific_audit.py
```

## 3. Frontend Lint & Build
From `C:\Users\bit\Desktop\smart-village-monitor\frontend`:
```powershell
npx oxlint src/services/api.js src/components/villages/VillageRegistry.jsx src/components/analytics/LulcAnalyticsDashboard.jsx
npm run build
```

## 4. Run Application
Backend (`backend\`): `python manage.py runserver 127.0.0.1:8001`
Frontend (`frontend\`): `npm run dev`
