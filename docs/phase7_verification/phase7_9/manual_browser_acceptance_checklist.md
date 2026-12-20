# Gram Darpan v1.0 — Manual Browser Acceptance Checklist

**Frontend URL:** `http://localhost:5174/` (or `5173` if restarted on default port)
**Backend URL:** `http://127.0.0.1:8001/`

1. **Homepage & Navigation:** Confirm forest-green navigation, off-white canvas, and smooth scroll/navigation to all 6 workspace pages.
2. **Village Registry:** Confirm `102` monitoring locations (`100` Admin Villages, `2` Special Areas, `10` States), state filter across all 10 states, and Bhadla (ID 4) / Kuldhara (ID 5) special-area labels.
3. **GIS Explorer:** Confirm all 102 village boundaries render cleanly with Esri World Imagery default basemap and no model selector added.
4. **Environment Analytics:**
   - Test **Neemra (ID 42)**, **Gahmar (ID 22)**, and **Birsing Halanga Char Pt I (ID 121)**: verify NDVI, NDWI, SAR VV, SAR VH, and Land Cover (`hist_gb_9feat_v2` vs `unet_dice_v1` switching) load cleanly with updated `EPSG:6933` composition statistics.
5. **Environmental Change Detection:**
   - **Neemra (ID 42):** Verify `ΔNDVI`, `ΔNDWI`, `ΔVV`, `ΔVH`, `ΔCR`, `ΔRVI` maps, pixel probing, observation dates, and per-village statistical report render with zero `Phase 4` / `Phase 4.8D` / `single_period_only` errors.
   - **Mandawa (ID 3) & Sodvadar (ID 84):** Verify radar layers are disabled with clear exclusion reasons while optical layers remain operational.
   - **Sipur (ID 87):** Verify optical layers are disabled with clear cloud-cover reason while radar layers remain operational.
   - **Regional Overview & Village Comparison:** Verify all 10 states appear in the expanded cohort summary table and original 20-village pilot cohort remains distinct.
6. **Reports:** Verify Change & Regional Reports and Village Spatial Dossier render cleanly for both original pilot and expanded villages.
