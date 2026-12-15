# Phase 4 — Final Scientific Validation and Remaining Concerns Audit

**Audit Date:** 2026-12-13 IST  
**Repository:** `smart-village-monitor`  
**Branch:** `feature/phase4-scientific-validation` (`fbdf5d7`)  
**Mode:** Strictly read-only audit on source code, production DB, rasters, models, and Git state.  
**Overall Phase 4 Verdict:** **PARTIAL** — Engineering hardening, automated test isolation, equal-area geospatial math, and monitoring concurrency controls are solid (`PASS` on monitoring reliability and schema tests), but **scientific generalization across biomes, minority/water classes, temporal multi-epoch availability (0/20 villages reliable), partial DEM coverage on 3 UP villages, and administrative/registry provenance (20/20 marked `verified` with null LGD/source)** require targeted remediation before operational deployment or Phase 5 expansion.

---

## 1. Executive Summary & Verdicts

| Audit Area | Verdict | Key Evidence & Primary Blocker |
|---|---|---|
| 0. Git State & Working-Tree Hygiene | **PASS** | Branch `feature/phase4-scientific-validation` at `fbdf5d7`; `stash@{0}` intact; uncommitted hardening/Phase 4 files preserved; 0 production DB/raster mutations. |
| 1. Model Generalization & Scientific Validity | **PARTIAL** | 9-feature schema matches across training and inference (`n_features_in_=9`), median imputation comes strictly from training pixels, and GroupKFold has zero village overlap. **Gaps:** `evaluate_models.py` selected `hist_gb_9feat` directly using the 4-village holdout macro F1 (`0.3636`) rather than CV-only (`GroupKFold` mean macro F1 = `0.2299`); Grassland F1 = `0.1689`, Permanent Water F1 = `0.0` (only 3 holdout px, 864 FPs); Rajasthan holdout macro F1 = `0.2455` (Cropland `0.1197`, Built-up `0.1184`); uncalibrated softmax scores (holdout ECE = `0.0778`); review threshold mismatch (`0.60` vs `0.55`). **Suitable for exploratory monitoring only — NOT operational decision support.** |
| 2. Temporal Comparability & Change Detection | **PARTIAL** | API strictly separates `observed_temporal_change`, `lulc_transition_analysis` (`single_period_only`), and `reference_classification_disagreement` (`is_confirmed_temporal_change=False`). **Gaps:** **0 / 20 villages** currently have `reliable_long_term_change=True` (16 single-scene, 2 `misaligned_rasters`, 1 `season_mismatch` at `141` days, 1 missing endpoint indices in DB/disk); Gahmar & Bhadla fuse March 2024 optical composites with Oct/Nov 2026 S1 SAR; `change_detection/views.py` falls back silently to `px_ha = 0.01` on geographic CRS errors and lacks CRS/transform validation in `compare_categorical_lulc_rasters`. |
| 3. Village Registry & Boundary Provenance | **FAIL** | Geometries are valid (`20/20` EPSG:4326 `MultiPolygon`), and missing LGD/provenance fields remain `null`/empty in DB rather than fabricated. **Gaps:** **All 20 / 20 pilot villages** are marked `registry_status='verified'` despite missing `lgd_code`, `subdistrict`, `boundary_source`, and `boundary_version`; `detect_duplicate_candidate` matches `lgd_code` globally without validating `state`/`district`; `coerce_multipolygon` silently assigns SRID 4326 if missing; prod `RegistryImportLog` holds 2 leftover `test_fixture` rows (`TestOrg`). **Does NOT support official or nationwide coverage claims.** |
| 4. Area Calculation & Geospatial Correctness | **PARTIAL** | `villages/services/area.py` rejects `EPSG:4326`/`EPSG:4269`/`None`, computes EPSG:6933 equal-area for vectors, and exact projected pixel areas (`100 px = 1.0 ha`, `500 px = 5.0 ha`, `1 ha = 0.01 km²`). **Gaps:** **3 UP villages** have severe partial DEM/LULC footprint clipping relative to WorldCover/polygon area (**Ujhiyani**: `11.95 ha` predicted vs `307.28 ha` polygon = **3.82%**; **Baidpura**: `56.37 ha` vs `270.35 ha` = **20.44%**; **Bhatkaon**: `2.88 ha` vs `9.60 ha` = **27.30%**), unreported by analytics/reports APIs; `change_detection/views.py` catches `ValueError` and defaults to `0.01 ha`. |
| 5. Monitoring Reliability Cross-Check | **PASS** | Hardening verified against live source & tests: 4 DB `UniqueConstraint`s, DAG-ordered PostgreSQL `pg_advisory_lock` + `RLock`, `select_for_update()` savepoints + `IntegrityError` retry, sibling `os.replace()` temp writes, full 7-band/4-index+PNG/5-optical/3-prediction validation. Limitation: migration `0008` is tested on `test_smart_village_db` and intentionally not applied to live prod DB yet (live DB verified to have 0 `(run_id, village)` duplicates across all 40 runs). |
| 6. Report & API Consistency | **PARTIAL** | JSON & CSV agree on metrics/disclaimers when run on Gahmar (`832.52 ha`, `hist_gb_9feat_v2`, `0.60`), and missing LGD/provenance fields export as `null` / `"Unavailable"`. **Gaps:** Gahmar has `50.21%` low-confidence pixels (`< 0.60`), yet `prediction_status` reports `prediction_generated` instead of `prediction_requires_review`; `/api/villages/<id>/analytics/` omits `uncertainty`; `Reports.jsx` never calls `/api/reports/villages/<id>/`; CSV omits temporal change & reference disagreement sections; `data_cutoff_date` (`2026-11-23`) obscures that Gahmar optical NDVI came from March 2024. |
| 7. Scientific Claims Audit | **PARTIAL** | Several frontend/README statements overstate boundaries ("Official Polygon", "Survey of India boundaries", "verified 10-meter land use classification"), hydrology ("water volume depletion", "Groundwater recharge estimation; reservoir volume assessment", unmatched `ΔNDWI > +0.20` vs backend `0.15`), jurisdiction (`Reports.jsx` shows "Government of Rajasthan" for UP villages), and monitoring state (`VillageTable.jsx` hardcodes `Active`). |

---

## 2. Scope, Git Status & Exact Files Inspected

### 2.1 Recorded Working-Tree State (`feature/phase4-scientific-validation`, commit `fbdf5d7`)
- **Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`
- **Modified (17):** `.vscode/settings.json`, `backend/change_detection/views.py`, `backend/ml/scientific_audit.py`, `backend/ml/tests/test_phase4_scientific.py`, `backend/ml/train_random_forest.py`, `backend/reports/views.py`, `backend/satellite/management/commands/acquire_sentinel2_optical.py`, `backend/satellite/models.py`, `backend/satellite/services/indices.py`, `backend/satellite/services/ingestion.py`, `backend/satellite/services/monitoring.py`, `backend/satellite/services/quality.py`, `backend/villages/services/area.py`, `backend/villages/services/registry.py`, `backend/villages/views.py`, `frontend/src/App.jsx`, `frontend/src/components/change-detection/ChangeDetection.jsx`.
- **Untracked:** `backend/ml/{calibration_analysis,raster_quality_audit,regional_reports}.py`, `backend/ml/reports/*` (19 files), `backend/satellite/migrations/0008_monitoringrun_unique_constraint.py`, `backend/satellite/services/concurrency.py`, `docs/phase4_verification/*`.

### 2.2 Inspected Files & Reports
- Verification docs: `docs/phase4_verification/{monitoring_idempotency_audit,monitoring_idempotency_final_review,monitoring_reliability_final_hardening}.md`, `backend/ml/reports/monitoring_idempotency_evidence.json`.
- ML pipeline & reports: `backend/ml/{evaluate_models,train_random_forest,scientific_audit,calibration_analysis,raster_quality_audit}.py`, `backend/ml/models/{rf_lulc.joblib,rf_lulc_metadata.json,model_card.json}`, `backend/ml/reports/{phase4_model_validation_report,calibration_report,holdout_test_metrics,holdout_rajasthan_metrics,holdout_uttar_pradesh_metrics,raster_quality_audit}.json`.
- Backend geospatial & APIs: `backend/change_detection/views.py`, `backend/villages/{models,serializers,views}.py`, `backend/villages/services/{area,registry}.py`, `backend/reports/views.py`, `backend/satellite/{models.py,migrations/0008_monitoringrun_unique_constraint.py,management/commands/acquire_sentinel2_optical.py}`, `backend/satellite/services/{concurrency,monitoring,ingestion,indices,quality}.py`, `backend/ml/tests/test_phase4_scientific.py`.
- Frontend & docs: `README.md`, `frontend/src/App.jsx`, `frontend/src/components/change-detection/ChangeDetection.jsx`, `frontend/src/components/analytics/{LulcAnalyticsDashboard,EnvironmentalAnalytics}.jsx`, `frontend/src/components/reports/Reports.jsx`, `frontend/src/components/villages/{VillageRegistry,VillageTable}.jsx`.

---

## 3. Model Generalization & Scientific Validity (**PARTIAL**)

### 3.1 Training vs. Inference Consistency
- **Saved Model Artifact (`backend/ml/models/rf_lulc.joblib`):** SHA-256 `85f7f715cb2be0988dbe471b83e54c58cdd35ca70908bb40f026b1a24674d4f7` (941,124 B, identical to `rf_lulc_generalized_9feat.joblib`), `model_version="hist_gb_9feat_v2"`, `n_features_in_=9`, `classes_=[10, 20, 30, 40, 50, 60, 80, 90]`, `optical_imputation_medians=[0.30474039912223816, -0.3756915032863617]`.
- **Exact 9-Feature Ordering:** `["VV_db", "VH_db", "SAR_CR", "RelElev", "TPI", "Slope", "NDVI", "NDWI", "OpticalValid"]` matches identically across `evaluate_models.py` (L44–54, L132–134), `train_random_forest.py` (L624–627, L684–686), `rf_lulc_metadata.json` (L6–16), and `scientific_audit.py`.
- **Units, Dtypes & NoData Handling:** SAR backscatter in dB (`float32`, nodata `-9999.0`), `SAR_CR = VH_db - VV_db` (`float32`), `RelElev = elev - median_village(elev)` (`float32`), `TPI = elev - 3x3_local_mean` (`float32`), Slope in degrees (`float32`), NDVI/NDWI in `[-1, 1]` (`float32`, invalid `np.nan`), `OpticalValid` (`1.0`/`0.0` cast to `float32`). Cloud/shadow SCL classes `(0, 1, 3, 7, 8, 9, 10)` are masked consistently via `build_optical_valid_mask`, set to `NaN`, and imputed from training medians `[0.30474, -0.37569]` while setting `OpticalValid = 0.0` (SAR-only fallback mode).
- **Subtle Consistency & Threshold Gaps:**
  1. `rf_lulc.joblib` does **not** store `review_threshold` (`payload.get("review_threshold")` is `None`); `train_random_forest.py` L724–733 dynamically loads `selected_review_threshold = 0.6` from `ml/reports/calibration_report.json` (falling back to `0.55` only if absent). Meanwhile `scientific_audit.py` (L143, L277) and `phase4_model_validation_report.md` (L321) state `0.55`.
  2. `predict_village_lulc_raster` L713 determines `multi_modal` whenever `optical_valid_in_aoi > 0.0%` (even if 99% cloudy), though individual cloudy pixels still impute and carry `OpticalValid = 0.0`.
  3. At village edges where `3x3` DEM `uniform_filter(..., mode="nearest")` uses `el_filled = np.where(valid_el, elev_2d, el_med)`, pixels near partial DEM boundaries (such as Bhatkaon, Baidpura, Ujhiyani) use artificial `el_med` neighbors in TPI.

### 3.2 Geographic Leakage Audit
- **Village-Level Split Integrity:** Confirmed zero overlap between the 16 training villages (3 Rajasthan: Piplantri, Mandawa, Kuldhara; 13 UP) and 4 holdout villages (Kothariya [2], Bhadla [4], Saifai [23], Atirajpur [30]; 183,144 px).
- **CV & Preprocessing:** `GroupKFold(n_splits=4)` in `scientific_audit.py` (L224–239) fits per-fold `impute_9feat` medians solely on fold training villages, and `evaluate_models.py` computes `[0.30474, -0.37569]` strictly on the 16 training villages (capped at 20,000 px/village -> 230,953 train pixels).
- **Model-Selection Holdout Leakage:** `evaluate_models.py` L152–215 fit three candidate algorithms (`rf_9feat_generalized`, `extratrees_9feat`, `hist_gb_9feat`) and chose `best_name = max(..., key=macro_f1)` **using the 4-village holdout set directly** (`0.3636` vs RF `0.3598`, ExtraTrees `0.3499`) rather than selecting solely via the 4-fold `GroupKFold` CV (`mean_macro_f1 = 0.2299`).

### 3.3 Quantitative Performance & Calibration Summary
- **4-Fold GroupKFold (16 Training Villages, n=230,953):** Fold accuracies `0.4143`, `0.4035`, `0.5531`, `0.6443` (**Mean = `0.5038`**); Fold Macro F1 `0.2476`, `0.1964`, `0.2348`, `0.2409` (**Mean = `0.2299`**).
- **4-Village Holdout Overall (n=183,144):** Accuracy = **`0.5745`**, Balanced Accuracy = **`0.4238`**, Macro F1 = **`0.3636`**, Weighted F1 = **`0.5727`**.
- **Per-Class Holdout Breakdown (`holdout_test_metrics.json`):**
  - Cropland (40): `support=62,837`, Prec `0.7776`, Rec `0.6599`, **F1 `0.7140`**
  - Bare / sparse veg (60): `support=43,462`, Prec `0.6525`, Rec `0.7905`, **F1 `0.7149`**
  - Shrubland (20): `support=24,773`, Prec `0.4237`, Rec `0.5016`, **F1 `0.4594`**
  - Built-up (50): `support=22,906`, Prec `0.4712`, Rec `0.3960`, **F1 `0.4304`**
  - Tree cover (10): `support=11,051`, Prec `0.3830`, Rec `0.4678`, **F1 `0.4212`**
  - **Grassland (30):** `support=18,112`, Prec `0.1922`, Rec `0.1506`, **F1 `0.1689`** (`9,197` misclassified as Shrubland; `8,611` true Cropland predicted as Grassland)
  - **Permanent water (80):** **`support=3`**, Prec `0.0`, Rec `0.0`, **F1 `0.0`** (with `784` false positives in Rajasthan + `80` in UP = `864` total false water predictions)
  - Herbaceous wetland (90): `support=0`, F1 `0.0` (`43` false positives).
- **Regional Divergence (`holdout_rajasthan_metrics.json` vs `holdout_uttar_pradesh_metrics.json`):**
  - **Rajasthan** (`n=99,632`, Kothariya + Bhadla): Acc = `0.5119`, Balanced Acc = `0.3255`, Macro F1 = `0.2455` (`0.3274` present classes), Weighted F1 = `0.4791`. Only Bare/sparse (`0.7240`) performs well; **Cropland F1 = `0.1197`**, **Built-up F1 = `0.1184`**, **Grassland F1 = `0.1456`**.
  - **Uttar Pradesh** (`n=83,512`, Saifai + Atirajpur): Acc = `0.6493`, Balanced Acc = `0.3178`, Macro F1 = `0.2569` (`0.2936` present classes), Weighted F1 = `0.6810`. Cropland F1 = `0.7996`, Built-up F1 = `0.5616`, Bare/sparse F1 = `0.0719`, Shrubland F1 = `0.0` (`support=20`).
- **Probability Calibration (`calibration_report.json`):** `calibrated: false`.
  - OOF (`n=230,953`): Brier = `0.6388`, Log Loss = `1.3698`, ECE (10 equal bins) = `0.0910`, Mean Max Prob = `0.5934` vs Acc `0.5025`.
  - Holdout (`n=183,144`): Brier = `0.5872`, Log Loss = `1.2183`, ECE = `0.0778`, Mean Max Prob = `0.6523` vs Acc `0.5745` (`[0.9, 1.0]` bin mean score `0.9331` vs empirical agreement `0.7317`, gap `-0.2014`).
  - At selected threshold `0.60`: `57.43%` pixels accepted (`0.6891` agreement with WorldCover 2021), `42.57%` flagged for review (`0.4199` agreement).
- **Scientific Suitability Conclusion:** **Suitable only as an exploratory spatial indicator with mandatory human review (`prediction_requires_review`). NOT suitable for operational governance or automated administrative action**, due to uncalibrated confidence, poor minority/grassland/water F1, arid-region confusion in Rajasthan, 5-year label gap to ESA WorldCover 2021, and holdout model selection.

---

## 4. Temporal Comparability & 20-Village Inventory (**PARTIAL**)

### 4.1 Complete 20-Village Acquisition, Grid & Comparability Matrix

All `NDVI.tif`/`NDWI.tif`/`rf_predicted_lulc.tif` grids use `10.0m × 10.0m` projected UTM coordinates; provenance reports cloud/shadow masking `SCL classes 0,1,3,7,8,9,10`. Multi-scene vs single-scene usage comes from `optical_provenance.json` and PostgreSQL `SatelliteScene`:

| ID | Village (State) | S1 | S2 Scenes (Count & Dates [DOY]) | Composite Method (`optical_provenance.json`) | UTM CRS & Grid (W×H) | AOI Valid Optical % | Observed Change (`observed_temporal_change`) | LULC Transition | Ref Disagreement Area (ha) |
|---:|---|---:|---|---|---|---:|---|---|---:|
| 1 | Piplantri (RJ) | 1 | **2**: `2024-03-22` [82], `2026-11-04` [308] | `single_scene` (`2026-11-04`) | `32643` 212×204 | 99.94% | `False` (`misaligned_rasters`) | `single_period_only` | 46.97 |
| 2 | Kothariya (RJ) | 1 | **1**: `2026-11-04` [308] | `single_scene` (`2026-11-04`) | `32643` 266×222 | 99.80% | `False` (< 2 S2 scenes) | `single_period_only` | 173.70 |
| 3 | Mandawa (RJ) | 1 | **1**: `2026-10-28` [301] | `single_scene` (`2026-10-28`) | `32643` 657×528 | 99.98% | `False` (< 2 S2 scenes) | `single_period_only` | 1084.68 |
| 4 | Bhadla (RJ) | 1 | **2**: `2024-03-30` [90], `2026-10-28` [301] | `single_scene` (`2024-03-30`¹) | `32643` 301×301 | 100.00% | `False` (`misaligned_rasters`) | `single_period_only` | 312.65 |
| 5 | Kuldhara (RJ) | 1 | **1**: `2026-10-28` [301] | `single_scene` (`2026-10-28`) | `32642` 301×301 | 99.86% | `False` (< 2 S2 scenes) | `single_period_only` | 178.90 |
| 22 | Gahmar (UP) | 1 | **4**: `2024-03-15` [75], `2024-03-25` [85], `2024-03-30` [90], `2026-10-26` [299] | `temporal_median_composite` (`2024-03-15..30`¹) | `32645` 452×353 | 99.72% | `False` (`t1` lacks `SpectralIndex`) | `single_period_only` | 287.46 |
| 23 | Saifai (UP) | 1 | **1**: `2026-11-11` [315] | `single_scene` (`2026-11-11`) | `32644` 344×339 | 99.73% | `False` (< 2 S2 scenes) | `single_period_only` | 211.35 |
| 24 | Juggaur (UP) | 1 | **1**: `2026-11-23` [327] | `single_scene` (`2026-11-23`) | `32644` 320×408 | 99.99% | `False` (< 2 S2 scenes) | `single_period_only` | 477.15 |
| 25 | Itaunja (UP) | 1 | **1**: `2026-11-23` [327] | `single_scene` (`2026-11-23`) | `32644` 205×211 | 99.94% | `False` (< 2 S2 scenes) | `single_period_only` | 114.63 |
| 26 | Dumri Khas (UP) | 1 | **1**: `2026-10-26` [299] | `single_scene` (`2026-10-26`) | `32644` 64×56 | 97.80% | `False` (< 2 S2 scenes) | `single_period_only` | 6.40 |
| 27 | Bhatkaon (UP) | 1 | **1**: `2026-10-26` [299] | `single_scene` (`2026-10-26`) | `32644` 61×33 | 99.62% | `False` (< 2 S2 scenes) | `single_period_only` | 1.62 |
| 28 | Chainpur (UP) | 1 | **1**: `2026-10-26` [299] | `single_scene` (`2026-10-26`) | `32645` 217×119 | 98.65% | `False` (< 2 S2 scenes) | `single_period_only` | 37.93 |
| 29 | Sonbarsa (UP) | 1 | **1**: `2026-10-26` [299] | `single_scene` (`2026-10-26`) | `32645` 110×142 | 92.43% | `False` (< 2 S2 scenes) | `single_period_only` | 25.94 |
| 30 | Atirajpur (UP) | 1 | **2**: `2024-03-31` [91], `2026-11-11` [315] | `single_scene` (`2026-11-11`) | `32644` 220×296 | 99.90% | `True` (`season_mismatch`: DOY diff `141`d) | `single_period_only` | 81.56 |
| 31 | Baidpura (UP) | 1 | **1**: `2026-11-26` [330] | `single_scene` (`2026-11-26`) | `32644` 274×207 | **83.70%**² | `False` (< 2 S2 scenes) | `single_period_only` | 7.55 |
| 32 | Parasana (UP) | 1 | **1**: `2026-11-26` [330] | `single_scene` (`2026-11-26`) | `32644` 390×310 | 99.98% | `False` (< 2 S2 scenes) | `single_period_only` | 129.36 |
| 33 | Phoolpur (UP) | 1 | **1**: `2026-11-26` [330] | `single_scene` (`2026-11-26`) | `32644` 229×191 | 99.93% | `False` (< 2 S2 scenes) | `single_period_only` | 102.34 |
| 34 | Tulsipur (UP) | 1 | **1**: `2026-11-26` [330] | `single_scene` (`2026-11-26`) | `32644` 143×225 | 99.91% | `False` (< 2 S2 scenes) | `single_period_only` | 35.88 |
| 35 | Ujhiyani (UP) | 1 | **1**: `2026-11-26` [330] | `single_scene` (`2026-11-26`) | `32644` 217×294 | **89.24%**² | `False` (< 2 S2 scenes) | `single_period_only` | 0.88 |
| 36 | Haswapara (UP) | 1 | **1**: `2026-11-18` [322] | `single_scene` (`2026-11-18`) | `32644` 256×321 | 99.98% | `False` (< 2 S2 scenes) | `single_period_only` | 124.41 |

¹ In Bhadla (`2024-03-30`) and Gahmar (`2024-03-15..30`), `build_optical_temporal_composite` excluded the `2026-10` scenes (>120d seasonal filter), meaning `rf_predicted_lulc.tif` fused **March 2024 optical data with Nov 2026 S1 SAR**.  
² In Baidpura and Ujhiyani, `optical_provenance.json` reported `100.0%` coverage relative to truncated DEM (`5,637` / `1,195` px), whereas true coverage against full `worldcover != 0` AOI is `83.70%` / `89.24%`.

### 4.2 Temporal Rules & Test Coverage Findings
- **Villages with Scientifically Valid Multi-Period Change:** **0 / 20**.
- **Comparability Logic (`change_detection/views.py` L30–42, L137–292):** Circular 60-day DOY + same agro-seasonal window (`Zaid Mar-May`, `Kharif Jun-Sep`, `Rabi Oct-Feb`), `MINIMUM_MAPPING_UNIT_PIXELS = 5` (`0.05 ha` at 10 m, reasonable for reducing single-pixel noise), `MINIMUM_VALID_OVERLAP_PCT = 50.0%` (minimum floor; still allows up to 50% missing data), and `MIN_LONG_TERM_DAYS = 180` are documented and cleanly distinguish `short_baseline_intra_season`, `season_mismatch`, `masking_mismatch`, `insufficient_observations`, `misaligned_rasters`, and `reliable_long_term_change`.
- **Technical & Test Gaps Found:**
  1. `_epoch_methodology` (`views.py` L45–52) falls back to `SCL [0,1,3,7,8,9,10]` + `single_scene_direct` when raster tags are absent (`export_index_geotiff` writes no `CLOUD_MASK`/`COMPOSITE_METHOD` tags), so differing cloud buffers or masking flags appear equivalent.
  2. `test_phase4_scientific.py` tests identical rasters, synthetic `+0.35` NDVI change, seasonal mismatch, <50% overlap, different grid shape (`4x4` vs `6x6`), and tag mismatch — **missing explicit tests** for differing CRS (`EPSG:32643` vs `EPSG:32644`), differing pixel resolutions (10 m vs 20 m), and the `0.01` silent CRS fallback bug in `views.py` L68–71 / L214–217.

---

## 5. Village Registry & Boundary Provenance Matrix (**FAIL**)

All 20 database villages hold valid `EPSG:4326` `MultiPolygon` geometries (`valid=True`), yet **0 / 20 have official LGD codes (`lgd_code=None`), subdistricts (`''`), `boundary_source` (`''`), or `boundary_version` (`''`)** — while **20 / 20 carry `registry_status='verified'`** (from legacy seeding defaults):

| Status Category | Count / 20 | Interpretation |
|---|---:|---|
| Valid Geometry (`MultiPolygon`, `EPSG:4326`, `valid=True`) | **20 / 20** | Geometric topology passes PostGIS checks — does NOT establish legal/official origin. |
| Officially Identified Village (`lgd_code` & `subdistrict` present) | **0 / 20** | No official Census/LGD identifiers attached in DB. |
| Officially Sourced Boundary (`boundary_source` & `boundary_version` present) | **0 / 20** | Boundary origin/vintage metadata empty across all 20 pilot records. |
| Application `registry_status == 'verified'` | **20 / 20** | Application flag misrepresents unverified provenance as `verified`. |

- **Importer Behavior (`villages/services/registry.py`):** Correctly avoids fabricating missing `lgd_code`/`boundary_source`, rejects invalid strings and self-intersecting bowties (verified by `test_registry_import_logs_missing_codes_and_invalid_geometry`), handles case/punctuation normalization (`normalize_admin_name`), and separates `IoU >= 0.70` as `duplicate_flagged`. **Untested/Missing Safeguards:**
  1. `detect_duplicate_candidate` (L67–70) matches `lgd_code` **without checking `state` or `district` consistency**, risking cross-state mis-merges if an LGD code is mistyped.
  2. `coerce_multipolygon` (L35–36) silently assigns `srid=4326` if `geom.srid` is `None/0`, rather than rejecting unknown CRS.
  3. `test_phase4_scientific.py` lacks boundary IoU tests at `<0.70` / `0.70` / `>0.70`, same-name-different-state/district tests, and same-`lgd_code`-different-state conflict tests.
  4. Live production `RegistryImportLog` contains 2 `test_fixture` rows (`TestOrg`, IDs 1 & 2 from `2026-12-12`).
- **Verdict:** **Cannot support official government boundary or nationwide coverage claims.**

---

## 6. Area Calculation & Geospatial Correctness (**PARTIAL**)

- **Production Utility Verification (`villages/services/area.py`):**
  - `get_raster_pixel_area_hectares('EPSG:32645', from_origin(500000, 2800000, 10, 10))` -> **`0.01` ha**.
  - `calculate_raster_area_summary(100, ...)` -> **`1.0` ha (`0.01` km²)**; `calculate_raster_area_summary(500, ...)` -> **`5.0` ha (`0.05` km²)**.
  - `calculate_geometry_area_hectares(box(100m×100m), 'EPSG:32645')` -> **`1.0008` ha (`0.010008` km²)** under `EPSG:6933`.
  - Correctly raises `ValueError` for `EPSG:4326`, `EPSG:4269`, and `None`.
- **Policy & Bug Audit:**
  1. **Silent Fallback Bug (`change_detection/views.py` L68–71 & L214–217):** `except ValueError: px_ha = 0.01` overrides `area.py`'s explicit geographic CRS guard!
  2. **Severe Partial DEM Coverage Discrepancy on 3 UP Villages:** When `predict_village_lulc_raster` masks pixels to `SAR ∩ DEM ∩ WorldCover`, Copernicus DEM tile-edge truncation silently drops most of the village AOI, while analytics/reports output partial area as total assessed village area:
     - **Bhatkaon (27):** `equal_area_6933 = 9.60 ha`, `WorldCover = 1,055 px`, **`pred = 288 px (2.88 ha, 27.30% coverage)`**.
     - **Baidpura (31):** `equal_area_6933 = 270.35 ha`, `WorldCover = 27,572 px`, **`pred = 5,637 px (56.37 ha, 20.44% coverage)`**.
     - **Ujhiyani (35):** `equal_area_6933 = 307.28 ha`, `WorldCover = 31,287 px`, **`pred = 1,195 px (11.95 ha, 3.82% coverage)`**.
  3. **DB Seed Area Discrepancy in Rajasthan:** Seeded `Village.area_hectares` differs up to 5× from actual PostGIS boundary equal-area (e.g., Bhadla DB `3500.0 ha` vs EPSG:6933 `687.97 ha` / raster `694.8 ha`; Piplantri `1050.0 ha` vs `273.30 ha`; Kothariya `1420.0 ha` vs `296.84 ha`).
  4. **Rotated Raster Assumption:** `area.py` L56–57 multiplies `abs(a) * abs(e)` without affine determinant `|a*e - b*d|` or rotation check (safe for north-up rasters; documented caveat).

---

## 7. Monitoring Reliability Cross-Check (**PASS**)

Cross-inspection of `concurrency.py`, `monitoring.py`, `ingestion.py`, `indices.py`, `quality.py`, `acquire_sentinel2_optical.py`, `train_random_forest.py`, `models.py`, and `MonitoringHardeningTests`:
- **Locks & Deadlock Check:** `advisory_lock` uses top-down DAG ordering (`monitor_village` → `optical_village` → `ingest_scene` | `compute_indices`) with SHA-256 64-bit integer keys, acquiring `RLock` before `pg_advisory_lock` and unlocking in `finally:`. *(Subtle edge case: if `connection.needs_rollback` became `True` inside a hypothetical outer failed `atomic()` block, `pg_advisory_unlock` skips until connection close; production callers do not wrap `advisory_lock` in failing `atomic()` blocks.)*
- **Atomic File Writes & DB Conflicts:** Every raster/PNG/JSON output uses sibling `.tmp_<pid>_<tid>_<uuid>_*` paths on the exact destination directory (`os.replace` guaranteed same-filesystem atomic) before persisting `safe_update_or_create` DB rows. Concurrent multi-threaded PostgreSQL tests (`test_01`, `test_02`, `test_03`, `test_08`) and fault tests (`test_04`–`test_10`) all pass `10/10`.
- **Production DB State:** Verified read-only that all 40 existing `MonitoringRun` records have `0` `(run_id, village)` duplicates; migration `0008_monitoringrun_unique_constraint` is ready for manual application after audit approval.

---

## 8. Report & API Consistency (**PARTIAL**)

Observed directly via `GET /api/villages/22/analytics/`, `GET /api/reports/villages/22/`, and `?export=csv`:
- **Consistent Values:** Areas (`832.52 ha`), model version (`hist_gb_9feat_v2`), 9-feature schema, optical coverage (`99.72%`), composite period (`2024-03-15 to 2024-03-30`), null `lgd_code`/`boundary_source` rendered as `"Unavailable"`, and uncalibrated score disclaimer all match cleanly between report JSON, CSV, and analytics API.
- **Discrepancies Found:**
  1. `villages/views.py` L305–308 marks Gahmar `prediction_status="prediction_generated"` even though `50.21%` of Gahmar pixels fall below the `0.60` uncertainty threshold (`rf_review_mask = 1`).
  2. `VillageLulcAnalyticsView` omits the `uncertainty` object (`mean_max_probability`, `low_confidence_pct`, `uncertainty_threshold`) and falls back to a 7-feature string if `FEATURES` tag is absent (`villages/views.py` L504).
  3. `Reports.jsx` renders static client-side village cards without fetching `/api/reports/villages/<id>/`, hardcodes `"Government of Rajasthan"` even for UP villages (L136), `"MultiPolygon Verified"` (L183), and `"7 GeoTIFFs"` fallback (L218).
  4. JSON `data_cutoff_date` (`2026-11-23` from S1) masks that optical indices in Gahmar/Bhadla came from March 2024; separate JSON and CSV HTTP calls emit slightly different `generated_at` timestamps and CSV omits `observed_temporal_change` and `reference_classification_disagreement`.

---

## 9. Overstated / Unsupported Scientific Claims Audit (**PARTIAL**)

| Location | Existing Wording | Evidence / Reality | Recommended Accurate Wording |
|---|---|---|---|
| `README.md:11` | `official Survey of India administrative village boundaries` & `unaffected by cloud cover or seasonal weather barriers` | `0/20` DB records have `boundary_source` / `lgd_code`; S2 optical drops below usable thresholds under cloud, triggering `sar_only_prediction` (`F1` drops). | `pilot village boundaries loaded in PostGIS (official source/LGD provenance pending audit); SAR+DEM fallback operates when optical data is cloudy with reduced class fidelity.` |
| `LandingPage.jsx:230` | `deliver verified 10-meter land use classification, hydrological indicators, and environmental change assessments` | Predictions are uncalibrated (`ECE=0.0778`), holdout Macro F1 is `0.3636`, `0/20` villages have reliable temporal change. | `deliver exploratory 10-meter land cover estimates (requiring review), spectral water/vegetation indices, and baseline observations.` |
| `VillageTable.jsx:69,80` / `SpatialInspector.jsx:124` / `VillageMap.jsx:360` | `Official Polygon` / `Official boundary loaded` / hardcoded `Active` monitoring | Boundary source is blank (`0/20` provenanced); `monitoring_status` varies dynamically and shouldn't hardcode `Active`. | Display `Polygon Loaded (Provenance Unverified)` unless `boundary_source && lgd_code`; bind Monitoring column directly to `village.monitoring_status`. |
| `Reports.jsx:136,183` | `Government of Rajasthan` (static) & `MultiPolygon Verified` | Displays Rajasthan header for all UP villages; boundary provenance is empty in DB. | Use `village.state`, show `village.registry_status` & `boundary_source || 'Unverified'`, and consume `/api/reports/villages/<id>/`. |
| `ChangeDetection.jsx:63,519,522` | `water volume depletion`, `Δ NDWI > +0.20`, `Groundwater recharge estimation; reservoir volume assessment.` | Optical NDWI only indicates **surface water area/moisture**, never volume or groundwater recharge; backend (`views.py:266`) uses `>= 0.15`, not `+0.20`. | `surface water extent shifts`; align UI threshold display to `Δ NDWI ≥ +0.15` (or align backend), remove `water volume` / `groundwater recharge` claims. |
| `EnvironmentalAnalytics.jsx:409` | `Verified Operational Status` | Appropriate only if scoped strictly to index computation status, not ground-verified accuracy. | `Optical Index Computation Ready (L2A + SCL Cloud Masking Active)`. |

---

## 10. Observed Test Commands & Outputs

All checks below ran cleanly after final hardening without modifying production data (`test_smart_village_db` + `tempfile.TemporaryDirectory`):
- `backend\venv\Scripts\python.exe -m py_compile ...` → `exit code 0`
- `backend\venv\Scripts\python.exe backend\manage.py check` → `System check identified no issues (0 silenced).`
- `backend\venv\Scripts\python.exe backend\manage.py makemigrations --check --dry-run` → `No changes detected`
- `backend\venv\Scripts\python.exe backend\manage.py test ml.tests.test_phase4_scientific ml.tests.test_cloud_masking --verbosity=2` → **`Ran 39 tests in 21.036s ... OK`**
- `Push-Location backend; .\venv\Scripts\python.exe manage.py test --verbosity=2` → **`Ran 81 tests in 21.004s ... OK`**
- Read-only production area check (`villages/services/area.py`): `px_ha=0.01`, `100 px -> 1.0 ha (0.01 km²)`, `500 px -> 5.0 ha (0.05 km²)`, `100m×100m poly -> 1.0008 ha (EPSG:6933)`, `EPSG:4326`/`4269`/`None` raise `ValueError`.

---

## 11. Prioritized Action Plan Required Before Phase 5

1. **Fix Registry Provenance Truthfulness (`registry_status`, LGD/State Checks, UI Labels):** Reset pilot `registry_status` to `'pending_review'` (or `'unverified'`) until LGD codes and authoritative `boundary_source`/`version` metadata are attached; enforce state/district consistency in `detect_duplicate_candidate`; reject missing-SRID geometries in `coerce_multipolygon`; clean the 2 `test_fixture` rows in `RegistryImportLog`; update `VillageTable.jsx` / `Reports.jsx` / `LandingPage.jsx` claims.
2. **Fix Partial DEM Tile-Edge Clipping & Area Coverage Warnings (Baidpura, Ujhiyani, Bhatkaon):** Re-acquire/mosaic full Copernicus DEM tiles covering 100% of each village's boundary + buffer, re-run LULC prediction for those 3 villages, and add a minimum AOI completeness ratio (`valid_pred_px / aoi_px`) warning in `VillageLulcAnalyticsView` and `VillageMonitoringReportView`.
3. **Eliminate Cross-Year Sensor Drift & Enable Valid Bi-Temporal Baseline:** Synchronize optical composites (`2026-10/11`) with `2026-11` SAR before prediction on Gahmar and Bhadla, and reproject/resample two-period optical epochs to the village reference grid in `acquire_sentinel2_optical` / `change_detection` so bi-temporal comparisons pass alignment checks rather than failing `misaligned_rasters`.
4. **Harden Change Detection Area & Methodology Checks + Threshold Consistency:** Remove the silent `except ValueError: px_ha = 0.01` fallback in `change_detection/views.py`; verify CRS/transform equality in `compare_categorical_lulc_rasters`; unify uncertainty threshold (`0.60` vs `0.55`) and trigger `prediction_requires_review` when `low_confidence_pct` exceeds an explicit bound (e.g. `> 25%`).
5. **Re-run Model Selection Strictly on GroupKFold & Expand Water/Grassland Training:** Select model family/hyperparameters on inner GroupKFold CV without touching the final holdout, apply post-hoc calibration (e.g., temperature/isotonic on OOF) if it lowers holdout Brier/ECE, and expand dryland Rajasthan + permanent water reference samples before claiming regional generalization.
6. **Apply Pending DB Migration Safely (`0008_monitoringrun_unique_constraint`):** Run `python backend/manage.py migrate` on the dev/production PostgreSQL instance (already verified to have 0 duplicates across all 40 existing `MonitoringRun` rows).
