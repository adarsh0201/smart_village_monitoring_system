# Phase 8.1 — Production Deployment Readiness Report

**Audit Timestamp:** 2026-12-20 14:15 IST  
**Target Release:** Gram Darpan v1.0.0 (`origin/main` `d07a19e`, tag `v1.0.0`)  
**Mode:** Strictly Read-Only Audit (0 code/DB/artifact mutations)

---

## 1. Executive Summary

Gram Darpan v1.0.0 is **deployment-ready** with targeted Linux/production configuration hardening. Crucially, the audit confirms that **all 102 monitoring locations, all environmental layers, all 100/100 HGB & U-Net predictions, and all 101/102 Change Detection maps can be served from precomputed rasters without installing PyTorch (`torch`) or executing live ML inference at request time.**

By pruning non-runtime training, seasonal, raw-band, and boundary-archive files (`7.36 GB`), the total runtime data footprint drops from **`7.82 GB`** to **`468.55 MB` (`~0.46 GB`)** (including the **`18.19 MB`** PostGIS database).

---

## 2. Key Technical Findings

### 2.1 Windows-to-Linux & Production Incompatibilities
1. **`backend/config/settings.py` (Lines 177–194):** Unconditionally sets `GDAL_LIBRARY_PATH = r"C:\Program Files\PostgreSQL\18\bin\libgdal-35.dll"` and `GEOS_LIBRARY_PATH = r"C:\Program Files\PostgreSQL\18\bin\libgeos_c.dll"`. On Linux, this crashes GeoDjango startup unless guarded by `if os.name == "nt":`.
2. **`backend/config/settings.py` (Lines 45–51, 170–173):** Hardcodes `SECRET_KEY`, `DEBUG = True`, `ALLOWED_HOSTS = ['*']`, and `CORS_ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]`; lacks `STATIC_ROOT`, `CSRF_TRUSTED_ORIGINS`, `SECURE_PROXY_SSL_HEADER`, and `REST_FRAMEWORK` throttling.
3. **`frontend/src/services/api.js` (Lines 4, 68, 104):** Hardcodes `http://127.0.0.1:8001/api/` instead of reading `import.meta.env.VITE_API_BASE_URL` (with `'/api/'` fallback behind a reverse proxy).
4. **Containerization:** No `Dockerfile` or `docker-compose.yml` exists yet (needs a slim Python 3.11 + `gdal-bin`/`libgdal-dev`/`libgeos-dev`/`libproj-dev` + Gunicorn image).

### 2.2 Runtime ML & Compute Requirements
- **Zero PyTorch at Runtime:** `grep` across `villages`, `satellite`, `change_detection`, and `ml/model_registry.py` confirms `torch` is never imported in web request handlers.
- **No `rf_lulc.joblib` Required for Read-Only Serving:** Precomputed `predicted_lulc.tif` rasters exist for `100/100` administrative villages (`hist_gb_9feat_v2` and `unet_dice_v1`). (Note: `villages/views.py:305` checks for `rf_lulc.joblib` on one legacy path; disabling write/monitoring endpoints in public read-only mode removes any runtime dependency on `558.63 MB` of `.joblib` weights.)
- **Minimum Safe Resources (Low-Traffic Public Demo):**
  - **RAM:** **1 GB** minimum (**2 GB** recommended for Gunicorn 2–3 workers + `rasterio` in-memory EPSG:3857 PNG warping).
  - **CPU:** **1–2 vCPU**.
  - **Disk / Volume:** **1 GB** minimum for pruned runtime bundle (`468.55 MB` data + OS/deps), **2–5 GB** recommended.

### 2.3 Security & Public Read-Only Hardening
- Set `DEBUG=False`, env-driven `SECRET_KEY`, strict `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, HTTPS (`SECURE_SSL_REDIRECT` / proxy TLS), and DRF `AnonRateThrottle` (`60/min`–`120/min`).
- **Protect/Disable Write & Acquisition Endpoints in Public Mode:** Gate `POST /api/villages/`, `PUT/PATCH/DELETE /api/villages/<pk>/`, `POST /api/satellite/search/`, `POST /api/satellite/download/`, `POST /api/satellite/scenes/<pk>/compute-indices/`, and `/admin/` behind authentication or a `READ_ONLY_PUBLIC_MODE=True` flag.

### 2.4 Licensing & Redistribution
- **Open-Source Application Code:** Deployable as a web application.
- **NWDP / Survey of India Village Boundaries:** Serve derived vector boundaries/analytics via API for visualization; do **not** redistribute raw bulk shapefiles (`2.54 GB` `vb_soi_*`).
- **Copernicus Sentinel-1/2/DEM & ESA WorldCover:** Copernicus open license with attribution; serve derived visualizations and statistics with attribution.

---

## 3. Three Recommended Hosting Configurations

| Tier | Architecture | Monthly Cost | Pros & Limitations |
| :--- | :--- | :---: | :--- |
| **1. Zero-Cost Demonstration** | Frontend on **Cloudflare Pages / Vercel** (free) + Backend/PostGIS on **Hugging Face Spaces (Docker, 16 GB RAM / 2 vCPU free)** or **Render Free + Neon/Supabase PostGIS (500 MB free)** | **\$0 / mo** | Zero cost; HF Spaces sleeps after inactivity (48h) and ephemeral disk requires bundling/fetching the `450 MB` pruned runtime tar on startup; Render free sleeps after 15 min. |
| **2. Minimum-Cost Persistent Cloud** | Single **Hetzner CX22 (2 vCPU, 4 GB RAM, 40 GB SSD)** or **DigitalOcean Basic Droplet (2 GB RAM, 50 GB SSD)** running Docker Compose (Nginx + Gunicorn + PostGIS + React `dist/`) + Cloudflare TLS | **\$4–\$12 / mo** | Always-on, zero cold starts, plenty of RAM/disk (`40–50 GB`), automated `pg_dump` backups, full control over GDAL/PostGIS. |
| **3. Recommended Reliable Cloud** | **Managed PostgreSQL + PostGIS** (Neon/Supabase/RDS) + **Cloud Run / Railway / Render Starter** (2 GB RAM) + **S3/R2** (`450 MB` media) + **Cloudflare Pages** CDN | **\$15–\$30 / mo** | Managed DB backups & point-in-time recovery, auto-TLS, zero server maintenance, clean separation of static frontend, API compute, and raster storage. |
