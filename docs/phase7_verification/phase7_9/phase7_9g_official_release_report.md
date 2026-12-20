# Phase 7.9G — Official Gram Darpan v1.0.0 Release Report

**Release Timestamp:** 2026-12-20 13:26 IST (ahead of 2026-12-21 00:00 IST deadline)
**Repository:** `https://github.com/adarsh0201/smart_village_monitoring_system.git`
**Publication Verdict:** **PUBLISHED & VERIFIED — Gram Darpan v1.0.0 Official Release Complete**

---

## 1. Pull Request, Merge, Tag & Release Details

- **Pull Request URL:** `https://github.com/adarsh0201/smart_village_monitoring_system/pull/1`
- **Pull Request Title:** `Gram Darpan v1.0 — Authoritative Village Monitoring, Dual-Model Classification and Environmental Change Detection`
- **Feature Branch Merged:** `feature/phase4-scientific-validation` (`711d12f80173cca39305e5ef2017c5a5bc486bb3`)
- **Merge Method:** Normal merge commit (`merge_method: "merge"`, preserving all feature commits)
- **Merge Commit SHA / Final `origin/main` SHA:** `d07a19e5f26ce8439e273c886c33cb79155203a5`
- **Release Tag:** `v1.0.0` (annotated tag object `409732616fc30e97182094d70dd97ea7850638ee` pointing to `d07a19e5f26ce8439e273c886c33cb79155203a5`)
- **GitHub Release URL:** `https://github.com/adarsh0201/smart_village_monitoring_system/releases/tag/v1.0.0` (`draft: false`, `prerelease: false`)

---

## 2. Final Verification Results

- **Ancestry & Default Branch Check:** `git merge-base --is-ancestor 711d12f80173cca39305e5ef2017c5a5bc486bb3 origin/main` passed (`0` behind, `25` commits merged); `README.md`, `CHANGELOG.md`, `docs/README.md`, and `backend/.env.example` verified on `origin/main`.
- **Clean `origin/main` Worktree Checks:**
  - `git diff --check`: `0` issues
  - `node --test frontend/src/utils/lulcClassPalette.test.js`: **`3 / 3` passed**
  - `manage.py check`: **`0` issues**
  - `manage.py makemigrations --check --dry-run`: **`No changes detected`**
- **Full Regression Suite (Committed State `711d12f` with local `rf_lulc.joblib`):**
  - `manage.py test villages.tests satellite.tests change_detection.tests ml.tests --noinput`: **`169 / 169` passed** (`0` failed, `0` skipped, `0` errored)
  - `npm run build`: **PASS** (`vite v8.3.6`, `2201` modules, `1.80s`)
  - `npm run lint`: **`0` errors** (`3` pre-existing `react(set-state-in-effect)` warnings)
  - Manual browser acceptance: **`11 / 11`** checks passed

---

## 3. Preserved Local Files & Stash

- **Stash Preserved:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`
- **Local Uncommitted Files Preserved:** `.vscode/settings.json` and `backend/ml/experiments/` (including `.exp_pkgs/`, `.exp_torch/`, and `artifacts/`).
- **Local Datasets & Models Preserved:** All `backend/media/`, `backend/ml/models/`, and `data/boundaries/` artifacts remain intact locally and excluded from Git.

---

## 4. Known Scientific Limitations & Noncritical Improvements

- Prediction availability (`100/100`) does not establish classification accuracy across the 100 administrative villages; `hist_gb_9feat_v2` (57.45% 4-village holdout) and `unet_dice_v1` (75.96% reference-agreement, 0.5133 Macro F1, 0.3936 Mean IoU on 10 independent sites) were evaluated on different datasets against ESA WorldCover 2021 (not field-verified ground truth).
- `unet_dice_v1` retains a documented `-9999` training normalization limitation; corrected Gaussian U-Net inference requires independent evaluation, and model confidence values are uncalibrated.
- Sensor-specific Change Detection exclusions apply to **Mandawa (ID 3)** and **Sodvadar (ID 84)** (radar excluded) and **Sipur (ID 87)** (optical excluded); all **82** newly added Change Detection assessments remain **`UNREVIEWED`** by humans.
- **Future Noncritical Improvements:** NoData-aware U-Net retraining, expanded human visual review, and multi-year time-series trend support.
