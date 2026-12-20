# Phase 7.9E — GitHub Repository & Release Readiness Audit

**Timestamp:** 2026-12-20 13:15 IST
**Branch:** `feature/phase4-scientific-validation`
**Latest Commit:** `473b949`
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`

---

## 1. Git & Working Tree Inspection
- `git status --porcelain`: `65` modified/untracked entries.
- `git diff --check`: **`0` whitespace/conflict errors** (CRLF warnings only).
- **Local IDE file to exclude:** `.vscode/settings.json` (must not be committed).

## 2. Sensitive Information Audit
- `0` `.env`, `.pem`, `.key`, credential files, database backups, or temporary signed URLs appear in `git status`.
- `backend/.env` and `backend/backups/` are excluded by `.gitignore`.
- `backend/.env.example` contains placeholders only (`your_postgres_password_here`).
- *Note:* `backend/config/settings.py` retains Django's default `django-insecure-...` development `SECRET_KEY` fallback; production deployments must set `SECRET_KEY` via environment variables.

## 3. Large File Audit
- `backend/media/`, `backend/venv/`, `frontend/node_modules/`, `frontend/dist/`, `*.joblib`, `data/boundaries/vb_soi_*`, and `backend/backups/` are ignored by `.gitignore`.
- **Important Exclusion Finding:** Untracked `backend/ml/experiments/` contains isolated virtual environments and model artifacts exceeding 10 MB (`phase5/.exp_pkgs/xgboost/lib/xgboost.dll`, `phase5/artifacts/random_forest_phase5_2a.joblib` [93.02 MB], `phase6/.exp_torch/torch/lib/fbgemm.lib` [59.55 MB], `torch_cpu.dll`, `torch_python.dll`). **Never use `git add .` or `git add -A`.** Exclude `.exp_pkgs/`, `.exp_torch/`, `artifacts/`, and `checkpoints/` when staging.

## 4. Data Licensing & Attribution
- **Software vs. Data:** Application source code is distinct from third-party satellite and boundary datasets.
- **Boundaries (NWDP / Survey of India):** Authoritative Indian village boundaries carry publisher attribution and redistribution restrictions; raw shapefiles (`vb_soi_*`) remain excluded from Git.
- **Copernicus Sentinel-1, Sentinel-2, DEM GLO-30:** Open Copernicus license with ESA/Copernicus attribution; raw GeoTIFFs are excluded from Git and acquired reproducibly via STAC.
- **Reference Land Cover (ESA WorldCover 2021, Esri Land Cover, Google Dynamic World):** Subject to respective CC-BY / provider terms; not redistributed as raw rasters in Git.
