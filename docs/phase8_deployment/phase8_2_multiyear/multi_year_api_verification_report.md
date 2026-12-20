# Phase 8.2 — Multi-Year API & Frontend Verification Report

## 1. Backend API Extensions
- `GET /api/change-detection/year-pairs/` (and `?village_id=<id>`): Serves `available_years` (`[2024, 2025, 2026]`), `supported_year_pairs` (`["2024_2025", "2025_2026", "2024_2026"]`), per-year metadata, and `three_year_trend`.
- `GET /api/change-detection/phase4/metadata/`: Exposes `available_years` and `supported_year_pairs`.
- `GET /api/change-detection/villages/<id>/phase4-summary/?from_year=&to_year=`: Supports `2024_2025`, `2025_2026`, `2024_2026`; omits or defaults to `2024_2026` for backward compatibility; rejects invalid/reverse pairs with `400 Bad Request`.
- `GET /api/change-detection/villages/<id>/phase4-report/?from_year=&to_year=`: Supports all three year pairs and returns `three_year_trend`.
- `GET /api/change-detection/villages/<id>/delta-map/?layer=&from_year=&to_year=`: Renders EPSG:3857 PNG overlays with pair-scoped ETags (`409 Conflict` for excluded sensors).
- `GET /api/change-detection/villages/<id>/delta-probe/?layer=&lat=&lon=&from_year=&to_year=`: Probes native float32 GeoTIFF pixels for the requested year pair.

## 2. Frontend Integration
- Updated `frontend/src/services/phase4Api.js` with `getYearPairsRegistry` and `{ fromYear, toYear }` support.
- Updated `frontend/src/components/change-detection/Phase4DeltaMap.jsx` to propagate `fromYear`/`toYear` to map overlay and pixel probe requests.
- Updated `frontend/src/components/change-detection/ChangeDetection.jsx` to rename `Historical Change` to `Yearly Change Detection`, add dynamic `From Year` / `To Year` selectors and quick pair pills, and render `MultiYearChartsPanel.jsx` (grouped 2024/2025/2026 bar chart, 3-year trend line graph, positive/negative delta bar chart, and NDVI/NDWI change distribution donut charts).
- **Frontend Build & Lint:** `vite build` passed (`2.22s`); `oxlint` passed (`0 errors`, `3 warnings`).
