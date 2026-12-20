# Phase 7.7G — Expanded 102-Location Backend Integration Contract

- `GET /api/villages/` returns all `102` monitoring locations (`100` `verified_administrative_village` + `2` `special_monitoring_area`) with `census_village_code`, `source_identifier_namespace`, `boundary_source`, and `monitoring_area_category`.
- `model_registry.resolve_village_model_raster` and `environment_raster_renderer` resolve `monitoring_100_villages/village_<id>/` via manifest presence (`acquisition_meta.json`), preserving original pilot IDs `1..36` untouched.
- Change Detection remains restricted to the original 20 pilot locations (`observed_temporal_change.available = false` for new villages).
