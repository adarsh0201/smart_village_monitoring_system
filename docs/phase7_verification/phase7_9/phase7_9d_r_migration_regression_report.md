# Phase 7.9D-R — Migration and ML Regression Remediation Report

**Timestamp:** 2026-12-20 13:15 IST
**Status:** PASS (`169 / 169` Django tests passed on a fresh isolated test database)

---

## 1. Root Cause Investigation

- `villages/migrations/0006_village_census_village_code_and_namespace.py` **already existed** and was applied (`[X]`) on the live database, and `manage.py makemigrations --check --dry-run` reported **`No changes detected`**.
- The 10 `UndefinedColumn: column "census_village_code" of relation "villages" does not exist` errors in `ml.tests.test_phase4_scientific.MonitoringHardeningTests` were caused by `Migration0004SchemaBehaviorTest.test_migration_0004_changes_default_only_without_mutating_existing_rows` (`backend/ml/tests/test_phase4_scientific.py`, lines 2350–2396).
- That test migrated the isolated test database backwards to `("villages", "0003_registryimportlog")`, migrated forward to `("villages", "0004_alter_village_registry_status")`, and in its `finally:` block executed `executor.migrate(new_target)` (`0004`)—leaving the test database rolled back at `0004` (missing `0005` and `0006`) for subsequent `TransactionTestCase` classes.

## 2. Minimal Corrective Implementation

- Updated `Migration0004SchemaBehaviorTest` in [test_phase4_scientific.py](file:///c:/Users/bit/Desktop/smart-village-monitor/backend/ml/tests/test_phase4_scientific.py) to capture `restore_targets = [t for t in executor.loader.graph.leaf_nodes() if t[0] == "villages"]` before migrating backwards and restore `executor.migrate(restore_targets)` in the `finally:` block.
- No migrations were modified or faked, no assertions were weakened, and no tests were removed or skipped.

## 3. Fresh Database Verification

- `manage.py showmigrations villages`: `[X] 0001` through `[X] 0006` all present and applied.
- `manage.py makemigrations --check --dry-run`: **`No changes detected`**.
- `manage.py check`: **`0` issues**.
- `manage.py test villages.tests satellite.tests change_detection.tests ml.tests --noinput` (fresh `test_smart_village_db`):
  - **Discovered:** `169` tests
  - **Passed:** **`169`**
  - **Failed:** `0`
  - **Skipped:** `0`
  - **Errored:** `0`
  - **Runtime:** `40.601s`
