# Phase 5.5B — Multi-Source Reference Acquisition & Taxonomy Harmonization Final Report

**Verdict:** **PASS** (20/20 villages acquired for both Google Dynamic World `GOOGLE/DYNAMICWORLD/V1` and Esri `io-lulc-annual-v02` 2021; 0 quota or API failures).

## 1. Acquisition Summary
- **Dynamic World (`ee.Initialize(project='gram-darpan')`):** 20/20 villages acquired (`18–38` observations per village within temporally aligned Sentinel-2 windows), including all 9 probability bands + categorical `label` aligned to canonical 10 m grids in Git-ignored `backend/media/experimental_phase5_reference/`.
- **Esri `io-lulc-annual-v02` (2021):** 20/20 villages acquired and aligned via nearest-neighbour.

## 2. Taxonomy Harmonization & Piplantri Investigation
- **Piplantri (ID 1):** Strict ESA–Esri agreement was `9.83%`, but **broader diagnostic agreement** (grouping semi-arid `20 Shrubland`, `30 Grassland`, `60 Bare/Sparse` with Esri `Rangeland`) jumped to **`92.2%`** (`0.922`). Similarly, **Kothariya (ID 2)** rose from `38.7%` to `77.2%` and **Kuldhara (ID 5)** from `0.4%` to `83.9%`.
- **Uttar Pradesh Villages:** Strict ESA–Esri agreement reached `64.4%–95.5%` (e.g., `Tulsipur 95.5%`, `Sonbarsa 94.0%`, `Atirajpur 91.6%`, `Chainpur 90.2%`).

## 3. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase5.test_phase5_5b -v 2`: **2/2 passed**, `System check identified no issues (0 silenced)`.

## 4. Recommended Phase 5.5C
- Proceed to Phase 5.5C: blinded human review of the stratified disagreement/minority-class samples (`reference_review_samples.csv`) and finalization of the multi-source confidence-weighted reference mask for U-Net training.
