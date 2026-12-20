# Satellite Observation Comparison API (Phase 8.1A)

Base prefix: `/api/satellite/villages/<int:village_id>/`

1. **`GET observations/`** — Returns chronologically sorted Sentinel-2 observations (`observation_id`, `scene_id`, `acquisition_date`, `display_date`, `season`, `source_type`, `cloud_cover_pct`, `analysis_ready`, `availability_status`, `unavailable_reason`).
2. **`GET compare/?from_obs=<id>&to_obs=<id>`** — Validates `from_obs != to_obs` and `from_date < to_date` (returns `400` otherwise; `409` if rasters are missing). Returns `ndvi` and `ndwi` `statistics` (baseline/comparative mean & median, mean & median pixel difference, std, min, max, percentiles, common valid area ha & %, excluded area ha), `distribution` (`increased`, `relatively_stable`, `decreased`), `temporal_trend` series (measured points only, gaps for unavailable observations), deterministic `summary` & `caveats`, and `methodology`.
3. **`GET compare-map/?from_obs=<id>&to_obs=<id>&index=ndvi|ndwi&mode=before|after|difference&opacity=0.85&highlight=`** — Renders EPSG:3857 RGBA PNG overlay with `X-Bounds-Wgs84` and `X-Valid-Pixels` headers.
4. **`GET compare-probe/?from_obs=<id>&to_obs=<id>&index=ndvi|ndwi&lat=<float>&lon=<float>`** — Samples native GeoTIFF pixels (`baseline_value`, `comparative_value`, `difference`, `change_category`, `valid`).
5. **`GET compare-export/?from_obs=<id>&to_obs=<id>&export_format=csv|json`** — Downloads structured CSV or JSON comparison report.
