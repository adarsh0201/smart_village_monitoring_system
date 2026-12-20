# Phase 5.2B — Spectral Expansion Plan (Future Sentinel-2 Band Acquisition)

**Status:** Planning document only (no satellite downloads or production changes performed in Phase 5.2B).

## 1. Current Spectral Limitation
The existing Phase 4/5 pipeline uses 9 engineered features derived from Sentinel-1 (`VV_db`, `VH_db`, `SAR_CR`), Copernicus DEM (`RelElev`, `TPI`, `Slope`), and only two Sentinel-2 indices (`NDVI`, `NDWI`) plus `OpticalValid`. Raw Sentinel-2 reflectance bands (`B02`, `B03`, `B04`, `B08`, `B11`, `B12`) and red-edge bands (`B05`, `B06`, `B07`, `B8A`) are not retained in the feature stack.

## 2. Proposed Spectral Expansion
When future satellite acquisition is authorized:
1. **Retain 10m & 20m Sentinel-2 bands:**
   - 10m: `B02` (Blue), `B03` (Green), `B04` (Red), `B08` (NIR).
   - 20m (bilinearly resampled to 10m grid): `B05`, `B06`, `B07`, `B8A` (Red-Edge), `B11` (SWIR-1), `B12` (SWIR-2).
2. **Additional Spectral Indices:**
   - `MNDWI` (`(B03 - B11) / (B03 + B11)`) for built-up vs. water separation.
   - `NDBI` (`(B11 - B08) / (B11 + B08)`) for built-up (`50`) vs. bare/sparse (`60`) separation.
   - `SAVI` / `EVI` for sparse arid vegetation in Rajasthan villages.
3. **Expected Impact:**
   - Addresses the primary confusion observed in Phase 5.2A/5.2B between `Built-up (50)`, `Bare / Sparse (60)`, and `Cropland (40)` in semi-arid Rajasthan and Indo-Gangetic Uttar Pradesh.
