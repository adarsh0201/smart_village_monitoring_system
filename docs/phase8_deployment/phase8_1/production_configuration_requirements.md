# Production Configuration Requirements (Phase 8.1)

## 1. Environment Variables (`backend/.env` in Production)
- `DEBUG=False`
- `SECRET_KEY=<high-entropy-50+-char-random-string>`
- `ALLOWED_HOSTS=api.gramdarpan.example,localhost`
- `CORS_ALLOWED_ORIGINS=https://gramdarpan.example`
- `CSRF_TRUSTED_ORIGINS=https://gramdarpan.example`
- `READ_ONLY_PUBLIC_MODE=True`
- `DB_ENGINE=django.contrib.gis.db.backends.postgis`
- `DB_NAME=smart_village_db`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT=5432`

## 2. Required Code Changes (Deferred to Phase 8.2 Implementation)
1. **`backend/config/settings.py`:**
   - Read `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` from `env(...)`.
   - Guard Windows `POSTGRESQL_BIN`, `GDAL_LIBRARY_PATH`, and `GEOS_LIBRARY_PATH` under `if os.name == "nt":` so Linux uses system `libgdal` / `libgeos_c`.
   - Configure `STATIC_ROOT = BASE_DIR / "staticfiles"`, `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`, and DRF `DEFAULT_THROTTLE_CLASSES` (`AnonRateThrottle`).
2. **`frontend/src/services/api.js`:**
   - Replace hardcoded `http://127.0.0.1:8001/api/` with `import.meta.env.VITE_API_BASE_URL || '/api/'`.
3. **Read-Only Endpoint Protection:**
   - Disable or require staff authentication on `POST /api/villages/`, `POST /api/satellite/search/`, `POST /api/satellite/download/`, `compute-indices/`, and `/admin/`.

## 3. Linux System Dependencies (`apt`)
- `postgresql-client`, `gdal-bin`, `libgdal-dev`, `libgeos-dev`, `libproj-dev`, `python3-dev`, `build-essential`
- Python runtime: `gunicorn` + `whitenoise` (optional for static files) + `requirements.txt` (**no `torch` needed**).
