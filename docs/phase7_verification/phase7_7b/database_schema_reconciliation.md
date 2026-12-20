# Phase 7.7B — Database Schema Reconciliation

## 1. Existing Fields Reused
The existing `Village` model (`villages` table) already provided:
- `lgd_code` (nullable `CharField(32)`, indexed)
- `subdistrict` (`CharField(100)`, indexed)
- `boundary_source` (`CharField(120)`)
- `boundary_version` (`CharField(50)`)
- `registry_status` (`verified`, `pending_review`, `duplicate_flagged`, `unverified`)
- `monitoring_status`, `last_monitored_at`, `location` (`PointField`, SRID 4326), `boundary` (`MultiPolygonField`, SRID 4326), `area_hectares`, `population`.

## 2. Minimal Backward-Compatible Schema Addition (`villages/0005`)
- Added `monitoring_area_category` (`CharField(40)`, `db_index=True`, default `'unverified_village_analysis_area'`) with choices:
  1. `verified_administrative_village`
  2. `unverified_village_analysis_area`
  3. `special_monitoring_area`
- Added conditional `UniqueConstraint` `unique_non_empty_lgd_code` on `lgd_code` (`Q(lgd_code__isnull=False) & ~Q(lgd_code='')`), enforcing unique Census/LGD codes for administrative villages while allowing `NULL` for special monitoring areas (Bhadla and Kuldhara).
- Added `'monitoring_area_category'` to `VillageSerializer.Meta.fields` (additive, non-breaking).
