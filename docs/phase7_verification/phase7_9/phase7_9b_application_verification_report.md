# Phase 7.9B — Final Application Verification Report

**Timestamp:** 2026-12-20 12:22 IST
**Verification Script:** [verify_phase7_9b_api.py](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_9/verify_phase7_9b_api.py)
**Status:** PASS (Automated API Verification Complete; Manual Browser Acceptance Pending)

## Scope Verified
Verified all 10 states via `14` representative locations (`42` Neemra, `22` Gahmar, `3` Mandawa, `4` Bhadla, `5` Kuldhara, `52` Sardarpur, `59` Khizarpura, `71` Sawargaon Jahagir, `84` Sodvadar, `87` Sipur, `90` Khairpali, `100` Narasaihna Agrahara, `115` Madhukar Chak Parmanandpur, `121` Birsing Halanga Char Pt I):

1. **Registry & State Summary:** `/api/villages/?page_size=200` returned `102` locations; `/api/villages/state-summary/` returned `10` states.
2. **Model Registry:** `/api/models/` confirmed `hist_gb_9feat_v2` (default) and `unet_dice_v1` (experimental).
3. **Environment Analytics:** `200 OK` on `environment-layers/`, `environment-raster/?layer=ndvi`, `environment-raster/?layer=sar_vv`, `analytics/?model=hist_gb_9feat_v2`, `analytics/?model=unet_dice_v1`, and `X-Model-Id: unet_dice_v1` header on LULC rasters for all administrative villages.
4. **Change Detection & Reports:** `200 OK` on `phase4-summary/` and `phase4-report/` across all `14/14` locations, including **Neemra (ID 42)**. Excluded sensors (`3` Mandawa S1, `84` Sodvadar S1, `87` Sipur S2) returned `409 Conflict` cleanly while preserving available sensors (`200 OK`).

## Browser Tooling Note
Automated browser automation (`chrome-devtools` MCP / `playwright`) is unavailable in this environment; interactive UI checks are documented in [manual_browser_acceptance_checklist.md](file:///c:/Users/bit/Desktop/smart-village-monitor/docs/phase7_verification/phase7_9/manual_browser_acceptance_checklist.md).
