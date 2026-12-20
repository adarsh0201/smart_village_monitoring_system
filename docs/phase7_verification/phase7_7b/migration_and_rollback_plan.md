# Phase 7.7B — Migration and Rollback Plan

## 1. Pre-Migration Backup
- Backup file: `backend/backups/pre_phase7_7b_backup.json` (`710,623` bytes, SHA-256 recorded in `database_backup_manifest.json`).
- All `20` existing village IDs (`1..5`, `22..36`), `boundary_sha256` geometry checksums, and dependent `satellite` / `change_detection` table counts were snapshotted before migration.

## 2. Applied Migration
- `villages/migrations/0005_village_monitoring_area_category_and_lgd_unique.py`
  - Adds `monitoring_area_category` to `Village`.
  - Adds `unique_non_empty_lgd_code` conditional unique constraint.

## 3. Rollback Procedure
1. Reverse schema migration cleanly:
   `backend\venv\Scripts\python.exe backend\manage.py migrate villages 0004`
2. If metadata restoration of the 20 pilot villages is needed, restore from `backend/backups/pre_phase7_7b_backup.json` via `loaddata` (or transactional update).
