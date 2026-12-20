# Phase 5.5A — Alternative Reference Dataset Assessment Final Report

**Verdict:** **CONDITIONAL PASS** (Esri `io-lulc-annual-v02` acquired and analyzed for all 4 pilot villages; Google Dynamic World blocked by missing `earthengine-api` and GEE authentication; ISRO Bhuvan lacks public programmatic GeoTIFF/STAC API).

## 1. Reference Source Availability & Blockers
- **ESA WorldCover 2021 (v200):** Available locally for all 20 villages (10m).
- **Esri `io-lulc-annual-v02`:** Accessible without auth via Planetary Computer STAC (2017–2023+, 10m).
- **Google Dynamic World:** **Blocked** — `earthengine-api` (`ee`) is not installed and no GEE credentials are configured. Setup: `pip install earthengine-api` + `earthengine authenticate`.
- **ISRO NRSC/Bhuvan:** Publicly viewable via WMS/WMTS portals, but lacks unauthenticated programmatic GeoTIFF download for ML training.

## 2. Pilot Cross-Source Agreement (ESA WorldCover 2021 vs. Esri 2021 / 2023)
| Village | State | Valid Pixels | ESA vs Esri 2021 | Kappa 2021 | ESA vs Esri 2023 |
|---|---|---:|---:|---:|---:|
| Piplantri (1) | Rajasthan | 27,738 | **9.83%** | 0.0000 | 9.83% |
| Mandawa (3) | Rajasthan | 190,056 | **52.47%** | 0.3375 | 52.34% |
| Gahmar (22) | Uttar Pradesh | 83,282 | **75.30%** | 0.6183 | 75.29% |
| Chainpur (28) | Uttar Pradesh | 16,405 | **90.17%** | 0.4662 | 89.64% |

- **Key Finding:** Uttar Pradesh villages show high agreement (`75.3%–90.2%`), whereas semi-arid Rajasthan villages (`Piplantri` `9.8%`, `Mandawa` `52.5%`) show severe taxonomy divergence because Esri `Rangeland (11)` absorbs WorldCover `Shrubland (20)` and `Bare/Sparse (60)`.

## 3. Verification
- `backend\venv\Scripts\python.exe backend\manage.py test ml.experiments.phase5.test_phase5_5a -v 2`: **3/3 passed**, `System check identified no issues (0 silenced)`.

## 4. Recommended Phase 5.5B
- Expand Esri `io-lulc-annual-v02` to all 20 villages (and optionally configure GEE auth for Dynamic World) to build a multi-source confidence-weighted reference mask, then proceed to U-Net training.
