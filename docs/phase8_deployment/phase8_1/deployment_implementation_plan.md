# Gram Darpan v1.0.0 — Deployment Implementation Plan

## Phase 8.2 Execution Steps (Awaiting User Approval)

1. **Harden Settings & Frontend Base URL:**
   - Update `backend/config/settings.py` for Linux GDAL/GEOS auto-detection, env-driven `SECRET_KEY`/`DEBUG`/`ALLOWED_HOSTS`/`CORS`/`CSRF`, `STATIC_ROOT`, HTTPS proxy headers, and DRF rate throttling.
   - Add `READ_ONLY_PUBLIC_MODE` permission guard on write/acquisition endpoints.
   - Update `frontend/src/services/api.js` to use `import.meta.env.VITE_API_BASE_URL || '/api/'`.

2. **Add Containerization:**
   - Create `backend/Dockerfile` (`python:3.11-slim` + `libgdal-dev` + `libgeos-dev` + `libproj-dev` + `gunicorn`).
   - Create `docker-compose.yml` (`postgis/postgis:16-3.4`, `backend`, `frontend` served by Nginx).

3. **Create Runtime Data Bundle (`468.55 MB`):**
   - Export `pg_dump -Fc smart_village_db > smart_village_v1_0_0.dump` (`~18 MB` uncompressed, `< 5 MB` compressed) preserving all 102 village IDs.
   - Package only the `450.36 MB` runtime-required GeoTIFFs and manifests (excluding `7.35 GB` of training/raw/experimental files).

4. **Deploy & Verify:**
   - Restore `pg_dump` into production PostGIS, mount/sync the `450 MB` runtime media bundle, run `collectstatic` and `manage.py check --deploy`, and verify all 102 locations, HGB/U-Net switching, and Change Detection maps over HTTPS.
