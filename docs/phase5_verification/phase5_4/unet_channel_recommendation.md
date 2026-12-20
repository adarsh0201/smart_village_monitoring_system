# Phase 5.4 — U-Net Channel & Dataset Recommendation

**Status:** Planning document only (no PyTorch installation or U-Net training performed in Phase 5.4).

## 1. Recommended Input Channels (26 Channels)
Unlike classical pixel-wise GBDTs/RF that require explicit `3×3` and `5×5` neighbourhood mean/std features, a U-Net encoder learns multi-scale spatial context directly via `3×3` convolutions. Therefore, we recommend **26 physically distinct input channels**:
- **9 Base Channels:** `VV_db`, `VH_db`, `SAR_CR`, `RelElev`, `TPI`, `Slope`, `NDVI`, `NDWI`, `OpticalValid` (kept unscaled).
- **10 Sentinel-2 Reflectance Bands:** `B02`, `B03`, `B04`, `B05`, `B06`, `B07`, `B08`, `B8A`, `B11`, `B12`.
- **7 Additional Spectral Indices:** `EVI`, `SAVI`, `NDBI`, `MNDWI`, `BSI`, `NDRE`, `NDMI`.

## 2. Patch Readiness & Hardware Plan
- **Patch Size:** `64×64` (or `32×32` for smaller villages) with `float32` tensors, `TrainingOnlyNormalizer` fitted on the 16 development villages, `ignore_index = 255` for `worldcover == 0` / invalid pixels, and `moderated_inv_sqrt` (`1/sqrt(freq)`) class weighting.
- **Architecture:** Lightweight U-Net (e.g., 4-stage encoder-decoder with base width 32, batch norm, and dropout) suitable for CPU training within 3.5 GB available RAM.
