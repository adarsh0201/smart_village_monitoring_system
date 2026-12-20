# Phase 5.7B Reconciliation

1. **Why S1 & S2 decreased from `174/200` to `172/200`:** In `run_phase5_7b.py`, any site-season with `s2_valid_pct == 0` or `s1_ok == False` had its `season_meta.json` deleted and re-run. During re-run, `22 Gahmar monsoon` and `23 Saifai winter` (re-run for `s2=0`) hit transient S1 network errors (`s1_before=True -> s1_after=False`), and `25 Itaunja pre_monsoon` and `121 Hoshiarpur winter` (re-run for `s1=False`) hit transient S2 STAC errors (`s2_before=100.0 -> s2_after=0.0`).
2. **Dynamic World `178` vs `176`:** 2 site-seasons had `dw_obs_count == 0`, which passed `>= 0` in 5.7A-R but failed the corrected `> 0` positive-observation criterion in 5.7B.
3. **28 Incomplete Combinations:** Unique `(site_id, season)` combinations with at least one sensor failure (`S2_ZERO_COVERAGE`, `S1_FAILED`, or `DW_ERROR`).
4. **Seasonal Difference Features:** Confirmed `compute_temporal_features()` computes `ndvi_monsoon_minus_pre = ndvi_s[2] - ndvi_s[1]` and `ndvi_post_minus_monsoon = ndvi_s[3] - ndvi_s[2]`, requiring both specific seasons.
5. **Existing GeoTIFFs:** All previously written valid GeoTIFFs on disk were preserved.
