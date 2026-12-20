# Gram Darpan — Satellite-Based Village Monitoring and Environmental Intelligence System

**See Every Village. Understand Every Change.**

Gram Darpan is an open-science, full-stack geospatial monitoring platform built with Django REST Framework, PostGIS, React, Vite, and Leaflet. It integrates multi-sensor satellite observations (Sentinel-2 optical, Sentinel-1 SAR, Copernicus DEM), machine learning land-cover classification, and validated bi-temporal change detection across **102 monitoring locations** (**100 verified administrative villages** across **10 Indian states** plus **2 special monitoring areas**).

---

## 1. Project Overview

Rural environmental monitoring in India often lacks accessible, village-boundary-aligned geospatial intelligence. Raw satellite archives are difficult for non-specialists to interpret, and uncalibrated automated outputs frequently obscure coverage gaps, cloud contamination, or boundary provenance differences.

Gram Darpan addresses this by pairing **authoritative Survey of India / NWDP administrative village boundaries** with **scientifically validated satellite analytics**, **model-selectable 10 m land-cover classification**, and **two-period environmental change detection**—presenting both quantitative summaries and explicit uncertainty/provenance disclosures.

---

## 2. Problem Statement

- Rural planners, researchers, and local stakeholders rarely have village-level access to multi-sensor optical and radar satellite indicators without specialized GIS software.
- Unclipped or unaligned rasters introduce boundary artifacts and misleading area statistics.
- Automated land-cover models and spectral index differences are often presented without disclosing reference-label limitations, seasonal offsets, or missing-data exclusions.

---

## 3. Project Objectives

1. **Authoritative Spatial Registry:** Maintain verified administrative village boundaries (`EPSG:4326` storage, `EPSG:6933` equal-area computation) separately from special monitoring areas.
2. **Multi-Sensor Environmental Analytics:** Compute and visualize Sentinel-2 optical indices (`NDVI`, `NDWI`), Sentinel-1 RTC radar backscatter (`VV`, `VH`, `SAR_CR`, `RVI`), and Copernicus DEM terrain metrics on canonical 10 m UTM grids.
3. **Model-Selectable Land-Cover Mapping:** Serve both the production Histogram Gradient Boosting model (`hist_gb_9feat_v2`) and the experimental U-Net segmentation model (`unet_dice_v1`) with strict polygon clipping and explicit scientific caveats.
4. **Validated Bi-Temporal Change Detection:** Compare October–November 2024 vs. October–November 2026 (`2026 minus 2024`) across six optical and radar difference layers with sensor-specific exclusion gates.

---

## 4. Key Features

- **GIS Explorer:** Interactive Leaflet satellite map (`Esri World Imagery` default basemap) displaying all 102 village boundaries and exploratory 10 m land-cover overlays.
- **Village Registry:** Searchable, state-filterable directory across all 10 states, distinguishing `verified_administrative_village` records from `special_monitoring_area` records (`registry_status`, `monitoring_area_category`, Census 2011 `census_village_code`).
- **Satellite Imagery:** Scene inventory and discovery tracking Sentinel-2 L2A and Sentinel-1 RTC observations, acquisition dates, and coverage.
- **Environment Analytics:** Interactive village-clipped raster viewer for `NDVI`, `NDWI`, `VV`, `VH`, terrain metrics, and model-selectable Land Cover (`hist_gb_9feat_v2` / `unet_dice_v1`) with `EPSG:6933` composition statistics and donut chart.
- **Environmental Change Detection:** Validated October–November 2024 vs. October–November 2026 difference maps (`ΔNDVI`, `ΔNDWI`, `ΔVV`, `ΔVH`, `ΔCR`, `ΔRVI`), native float32 pixel probing, regional cohort dashboards, and sensor-exclusion handling.
- **Reports:** Village-level environmental dossiers, epoch/delta statistics, scientific assessments, and downloadable CSV/JSON/Markdown reports.

---

## 5. Geographic Coverage

Gram Darpan monitors **102 locations** across **10 Indian states**:
- **100 Verified Administrative Villages** using Survey of India boundaries distributed through the **National Water Data Portal (NWDP)** with **Census 2011 village identifier namespace (`census_village_code`)** and **`EPSG:6933` equal-area calculations**.
- **2 Special Monitoring Areas** retained from the original pilot cohort (explicitly distinguished via `monitoring_area_category = 'special_monitoring_area'`):
  - **Bhadla (ID 4, Rajasthan):** Synthetic 1.5 km analysis buffer around the Bhadla solar park monitoring site.
  - **Kuldhara (ID 5, Rajasthan):** Project-defined analysis area (~688.85 ha) for an abandoned heritage site without an established official boundary.

| State | Administrative Villages | Special Monitoring Areas | Total Locations |
| :--- | :---: | :---: | :---: |
| Uttar Pradesh | 15 | 0 | 15 |
| Rajasthan | 10 | 2 (Bhadla, Kuldhara) | 12 |
| Madhya Pradesh | 10 | 0 | 10 |
| Punjab | 10 | 0 | 10 |
| Maharashtra | 10 | 0 | 10 |
| Gujarat | 10 | 0 | 10 |
| Odisha | 10 | 0 | 10 |
| Karnataka | 10 | 0 | 10 |
| Bihar | 10 | 0 | 10 |
| Assam | 5 | 0 | 5 |
| **Total** | **100** | **2** | **102** |

---

## 6. System Architecture

```mermaid
flowchart LR
    STAC["STAC APIs (Earth Search / Planetary Computer)"] --> ACQ["Acquisition & Canonical 10m UTM Grid"]
    NWDP["NWDP / Survey of India Boundaries"] --> PG["PostgreSQL + PostGIS (102 Locations)"]
    ACQ --> FEAT["Feature Engineering (9 HGB / 41 U-Net)"]
    ACQ --> CD["Change Detection (2026 - 2024)"]
    FEAT --> ML["Model Registry (hist_gb_9feat_v2 | unet_dice_v1)"]
    PG --> API["Django REST Framework API"]
    ML --> API
    CD --> API
    API --> UI["React + Vite + Leaflet Frontend"]
```

---

## 7. Satellite Data Sources

- **Sentinel-2 Level-2A (Optical, 10 m / 20 m):** Surface reflectance bands (`B02–B08`, `B8A`, `B11`, `B12`) and Scene Classification Layer (`SCL`) via Element84 Earth Search STAC.
- **Sentinel-1 RTC (SAR, 10 m):** Radiometrically terrain-corrected `VV` and `VH` backscatter (`dB = 10 * log10(max(linear, 1e-6))`) via Microsoft Planetary Computer STAC.
- **Copernicus DEM GLO-30 (30 m resampled to 10 m):** Elevation, relative elevation, topographic position index (`TPI`), and slope via Planetary Computer STAC.
- **Reference Land Cover (Training/Evaluation Only):** ESA WorldCover 2021 (8-class harmonized taxonomy), Esri Land Cover, and Google Dynamic World (via Google Earth Engine).

---

## 8. Environmental Processing Pipeline

1. Each village boundary (`EPSG:4326`) is projected to its local **UTM zone (`EPSG:326xx`)** and snapped to a **canonical 10 m grid** (with a 320 m context buffer for spatial features).
2. Sentinel-2 pixels are filtered using **SCL cloud/shadow/invalid masks** (`[0, 1, 3, 7, 8, 9, 10]` excluded) before computing `NDVI`, `NDWI`, `SAVI`, `MNDWI`, `EVI`, `BSI`, `NDBI`, `NDMI`, and `NDRE`.
3. Sentinel-1 `VV` and `VH` linear intensities are converted to decibels (`VV_db`, `VH_db`), cross-ratio (`SAR_CR = VH_db - VV_db`), and Radar Vegetation Index (`RVI = 4 * VH_lin / (VV_lin + VH_lin)`).
4. Valid-pixel masks preserve uncovered or masked regions as `NoData` (`NaN` / `-9999.0`)—never converting missing data to zero.
5. In-boundary land-cover and change-area statistics are computed in **`EPSG:6933` (World Cylindrical Equal Area)**.

---

## 9. Machine Learning Methodology

Gram Darpan registers two selectable 8-class land-cover models (`Tree cover`, `Shrubland`, `Grassland`, `Cropland`, `Built-up`, `Bare / sparse vegetation`, `Permanent water`, `Herbaceous wetland`) via `backend/ml/model_registry.py`:

- **Production Default — `hist_gb_9feat_v2` (Histogram Gradient Boosting):**
  - **9-Feature Contract:** `NDVI`, `NDWI`, `SAVI`, `MNDWI`, `VV_db`, `VH_db`, `SAR_CR`, `elevation`, `slope`.
- **Experimental Alternative — `unet_dice_v1` (Lightweight U-Net, `base_width=32`):**
  - **41-Channel Input Contract:** Multi-season 2026 Sentinel-2 spectral/index features, Sentinel-1 radar features, temporal summary statistics (`std`, `min`, `max`, `amp`, seasonal differences), and DEM terrain features (`elevation`, `rel_elev`, `tpi`, `slope`).
  - **Inference:** Overlapping `64x64` sliding-window inference (`stride=32`) with Gaussian blending and frozen per-channel normalization (`unet_dice_86_norm_v1.json`).
  - **Dataset Design:** Trained on **86 geographically diverse development sites** across 10 Indian states using `GroupKFold` spatial cross-validation, evaluated on **10 spatially separated independent evaluation sites** (`>= 49.3 km` separation from development sites) and **4 historical holdout sites**, using moderated inverse-square-root class weighting and `0.7 * CrossEntropy + 0.3 * Dice` loss.
  - **Output:** Predictions are strictly clipped to authoritative village boundaries (`100/100` administrative villages; Bhadla and Kuldhara excluded).

---

## 10. Model Evaluation Results

> **Important Scientific Disclosure:** Metrics below measure **agreement with ESA WorldCover 2021 reference labels**, not independently verified ground-truth accuracy. `hist_gb_9feat_v2` and `unet_dice_v1` were evaluated on different datasets and are not directly comparable on identical test pixels. No accuracy metrics have been measured across the 100 administrative monitoring villages.

| Model | Role | Evaluation Dataset | Reported Reference-Agreement Metrics |
| :--- | :--- | :--- | :--- |
| `hist_gb_9feat_v2` | Production Default | Historical 4-village holdout | Holdout accuracy: **57.45%** |
| `unet_dice_v1` | Experimental | 10 independent evaluation sites (Phase 6.4, pre-remediation) | Reference-agreement accuracy: **75.96%**, Supported Macro F1: **0.5133**, Supported Mean IoU: **0.3936** |

*Note on U-Net Inference Remediation:* Sliding-window Gaussian inference with recovered training normalization (`Phase 7.3B-R2`) eliminated `64x64` tile-boundary artifacts; original Phase 6.4 metrics are reported for provenance and are not claimed as newly measured post-remediation accuracy. Additionally, `unet_dice_v1` training normalization was computed with a known `-9999` finite-sentinel limitation; NoData-aware retraining is planned for a future release.

---

## 11. Environmental Change Detection Methodology

Comparisons evaluate **October–November 2024 (Baseline T1)** vs. **October–November 2026 (Comparison T2)** using **`2026 minus 2024`**:

- **6 Validated Difference Layers (`float32`, `nodata = -9999.0`):**
  - Optical (Sentinel-2, `>= 90.0%` valid AOI overlap gate): `delta_ndvi`, `delta_ndwi`
  - Radar (Sentinel-1, `>= 99.0%` valid AOI overlap gate): `delta_vv_db`, `delta_vh_db`, `delta_cr_db`, `delta_rvi`
- **Combined 102-Location Coverage:**
  - **Optical (S2):** `101 / 102` (`87` Sipur excluded: `58.09%` 2026 cloud-limited overlap)
  - **Radar (S1):** `100 / 102` (`3` Mandawa excluded: `1.27%` orbit-136 gap; `84` Sodvadar excluded: `83.93%` swath gap)
  - **Both Sensors:** `99 / 102`
- **Automated Scientific Assessment (82 Expanded Villages):** `43 CREDIBLE_PATTERN`, `39 CONDITIONAL_PATTERN`, `0 INSUFFICIENT_EVIDENCE`, and **`82/82 UNREVIEWED`** by human visual inspection.

> Index differences measure radiometric/spectral shifts between two dates only. They do **not** establish environmental improvement or degradation, groundwater/water-volume changes, or confirmed land-cover transitions.

---

## 12. Technology Stack

- **Backend:** Python 3.11.9, Django 5.2.19, Django REST Framework 3.18.3, PostgreSQL + PostGIS (`psycopg 3.3.8`)
- **Geospatial & ML:** `rasterio 1.4.4`, `pyproj 3.7.2`, `shapely 2.2.0`, `geopandas 1.2.0`, `numpy 2.4.6`, `scipy 1.17.1`, `scikit-learn 1.9.1`, `joblib 1.6.0`, PyTorch (experimental U-Net environment)
- **Frontend:** React 19.3.1, Vite 8.3.6, Leaflet 1.9.4, `react-leaflet 5.0.0`, `axios 1.21.0`, `lucide-react 1.70.0`, `oxlint 1.90.0`

---

## 13. Application Interface

Key workspace views available in the web application:
- **Landing & Overview:** System summary, cohort counts, and quick navigation.
- **GIS Explorer:** Full-screen Leaflet satellite map with 102 boundaries and 10 m LULC overlay.
- **Village Registry:** Filterable 10-state table with sticky provenance inspector.
- **Environment Analytics:** `NDVI`, `NDWI`, `VV`, `VH`, terrain, and HGB/U-Net land-cover dashboard.
- **Environmental Change Detection:** Interactive 6-layer difference maps, native pixel probe, scientific assessment, and regional/village comparison tables.
- **Reports:** Per-village dossiers, regional summaries, and CSV/JSON/Markdown exports.

---

## 14. Repository Structure

```text
smart-village-monitor/
├── backend/
│   ├── change_detection/     # Bi-temporal delta rendering, pixel probe, metadata & reports
│   ├── config/               # Django settings & URL routing
│   ├── ml/                   # Model registry, inference services, & Phase 5–7 pipelines
│   ├── satellite/            # STAC search, raster acquisition & environment raster APIs
│   ├── villages/             # Village PostGIS models, area services (EPSG:6933) & registry APIs
│   ├── .env.example          # Safe environment variable template
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/       # Analytics, Change Detection, GIS, Registry, Reports, Satellite
│   │   ├── services/         # Axios API clients
│   │   └── utils/            # Palette, area semantics & UI helpers
│   └── package.json
├── docs/                     # Scientific & technical verification reports (Phases 4–7)
├── CHANGELOG.md
└── README.md
```

---

## 15. Installation and Configuration

### Prerequisites
- Python **3.11+**
- Node.js **20+** (tested with `v26.13.0`)
- PostgreSQL **14+** with **PostGIS** extension enabled

### Backend Setup
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Edit backend/.env with your local PostgreSQL/PostGIS credentials
```

### Frontend Setup
```powershell
cd frontend
npm install
```

---

## 16. Database Initialization

Ensure PostgreSQL has a PostGIS-enabled database matching `DB_NAME` in `backend/.env`:
```sql
CREATE DATABASE smart_village_db;
\c smart_village_db
CREATE EXTENSION postgis;
```
Apply all Django migrations:
```powershell
cd backend
.\venv\Scripts\python.exe manage.py migrate
```

> **Note on Distributed Artifacts:** Large GeoTIFF satellite rasters, NWDP boundary archives, and trained model binaries (`*.tif`, `*.pt`, `*.joblib`, `backend/media/`) are excluded from Git to keep the repository lightweight. A fresh clone requires running the acquisition/inference scripts (with Planetary Computer / Earth Search STAC access and optional Google Earth Engine project `gram-darpan` for Dynamic World) or restoring local `backend/media/` and `models/` artifacts.

---

## 17. Running the Application Locally

Start the Django backend (port `8001`):
```powershell
backend\venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8001
```
Start the Vite frontend (port `5173`):
```powershell
cd frontend
npm run dev -- --port 5173
```

---

## 18. API Overview

- `GET /api/villages/` & `GET /api/villages/state-summary/` — Registry list and 10-state coverage summary.
- `GET /api/models/` — Available LULC models (`hist_gb_9feat_v2`, `unet_dice_v1`).
- `GET /api/villages/<id>/analytics/?model=<model_id>` — `EPSG:6933` land-cover composition statistics.
- `GET /api/satellite/villages/<id>/environment-layers/?model=<model_id>` — Available environmental layer metadata.
- `GET /api/satellite/villages/<id>/environment-raster/?layer=<layer>&model=<model_id>` — Clipped PNG overlay (`ndvi`, `ndwi`, `sar_vv`, `sar_vh`, `lulc`).
- `GET /api/change-detection/phase4/metadata/` & `/phase4/reports/regions/` — Cohort metadata and regional aggregates.
- `GET /api/change-detection/villages/<id>/phase4-summary/`, `/phase4-report/`, `/delta-map/`, `/delta-probe/` — Village change summary, statistics, PNG difference map, and native float32 pixel probe.

---

## 19. Testing

Backend regression suite (`villages`, `satellite`, `change_detection`, `ml`):
```powershell
cd backend
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test villages.tests satellite.tests change_detection.tests ml.tests --noinput
```
Frontend checks:
```powershell
cd frontend
node --test src/utils/lulcClassPalette.test.js
npm run build
npm run lint
```

---

## 20. Scientific Limitations

- **Reference-Label Agreement:** ML evaluation metrics reflect agreement with ESA WorldCover 2021, not field-verified ground truth.
- **U-Net Training Normalization:** Frozen `unet_dice_v1` normalization includes a known `-9999` finite-sentinel artifact; NoData-aware retraining is planned.
- **Bi-Temporal Scope:** Change Detection compares two Oct–Nov snapshots (`2024` vs. `2026`); it does not capture continuous multi-year trends or establish causation.
- **Human Review Coverage:** `8` of `20` original pilot villages and `0` of `82` expanded administrative villages have undergone visual human review.

---

## 21. Future Improvements

- Retrain `unet_dice_v1` with NoData-aware per-channel normalization and independent ground-truth validation plots.
- Expand human visual review beyond the 8 reviewed pilot villages.
- Add multi-year time-series trend analysis once additional annual post-monsoon epochs accumulate.

---

## 22. Data Sources and Acknowledgements

- **Village Boundaries:** Survey of India / National Water Data Portal (NWDP) — subject to publisher redistribution and attribution terms.
- **Optical Imagery:** Copernicus Sentinel-2 L2A (ESA / Element84 Earth Search STAC).
- **SAR Imagery:** Copernicus Sentinel-1 RTC (ESA / Microsoft Planetary Computer STAC).
- **Terrain:** Copernicus DEM GLO-30 (ESA / Planetary Computer STAC).
- **Reference Land Cover:** ESA WorldCover 2021, Esri Land Cover, and Google Dynamic World.
- **Basemaps:** Esri World Imagery, OpenStreetMap.

---

## 23. Author & Documentation

- **Technical Documentation Index:** [docs/README.md](docs/README.md)
- **Release Changelog:** [CHANGELOG.md](CHANGELOG.md)
- **Project:** Gram Darpan (`smart-village-monitor`)
