# Phase 5.3 — Pilot Validation Report (4 Development Villages)

## 1. Pilot Villages
- **Piplantri (ID 1, Rajasthan):** `S2A_43RCH_20261104_0_L2A` | Valid SCL: `99.26%` | Duration: `67.26s`
- **Mandawa (ID 3, Rajasthan):** `S2B_43REM_20261028_1_L2A` | Valid SCL: `100.0%` | Duration: `57.44s`
- **Gahmar (ID 22, Uttar Pradesh):** `99.85%` valid SCL | Duration: `72.87s`
- **Chainpur (ID 28, Uttar Pradesh):** `100.0%` valid SCL | Duration: `53.74s`

## 2. Quality & Visual Verification
- All 10 Sentinel-2 Level-2A bands (`B02`, `B03`, `B04`, `B05`, `B06`, `B07`, `B08`, `B8A`, `B11`, `B12`) and `SCL` were acquired and aligned to each village's canonical 10 m grid.
- Bilinear resampling was used for continuous reflectance bands and nearest-neighbour for categorical `SCL`.
- **Disclosure:** Resampling 20 m bands (`B05`, `B06`, `B07`, `B8A`, `B11`, `B12`) to 10 m does not create genuine 10 m spatial detail.
- RGB, False-Colour (NIR-R-G), NDVI, and NDBI plots were generated under `docs/phase5_verification/phase5_3/plots/`.
