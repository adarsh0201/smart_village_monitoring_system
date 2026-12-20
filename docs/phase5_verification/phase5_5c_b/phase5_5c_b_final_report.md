# Phase 5.5C-B — Human Review Analysis & Confidence-Weighted Reference Optimization Report

**Verdict:** **PASS** (41/60 pilot reviews validated, 19 preserved as `UNREVIEWED`, conservative `ref_weight.tif` generated for all 16 development villages).

## 1. Imported Review Audit (`pilot_reviews.json`)
- **Total Pilot Samples:** 60 (`41` reviewed, `19` `UNREVIEWED`).
- **Reliability Breakdown:**
  - `UNCERTAIN_CLASSIFICATION`: **34**
  - `INSUFFICIENT_EVIDENCE`: **5**
  - `TENTATIVE_INTERPRETATION`: **2**
  - `RELIABLE_VISUAL_INTERPRETATION`: **0**
- **Scientific Limitation:** Most reviewed samples were marked uncertain or insufficient-evidence due to 10 m Sentinel-2 resolution limits, unknown Google Maps basemap dates, and mixed/semi-arid pixels. These visual interpretations are not treated as independently verified ground truth.

## 2. Conservative Reference Weighting (16 Development Villages)
- Generated `ref_weight.tif` (`float32`) under `backend/media/experimental_phase5_reference/village_<id>/confidence/`:
  - `HIGHER_CONFIDENCE_CANDIDATE`: `1.00`
  - `MODERATE_CONFIDENCE_CANDIDATE`: `0.60`
  - `LOW_CONFIDENCE_CANDIDATE`: `0.25`
  - `UNRESOLVED` / `INVALID`: `0.00` (excluded from reliable training subset)
- Original ESA, Esri, and Dynamic World rasters remain unmodified.

## 3. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase5.test_phase5_5c_b -v 2`: **2/2 passed**, `System check identified no issues (0 silenced)`.
- `run_phase5_5c_b.py` completed in 1.6s.
