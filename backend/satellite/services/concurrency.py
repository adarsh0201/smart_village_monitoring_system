"""
Concurrency Control, Integrity-Retry Persistence, and Atomic Filesystem Writes.

Provides cross-thread + PostgreSQL session-level advisory locking,
transaction-safe `update_or_create` with `select_for_update()` and
`IntegrityError` conflict retries, and atomic temp-file replacement so
partially written GeoTIFF/PNG/JSON outputs are never exposed at final paths.
"""

from contextlib import contextmanager
import hashlib
import logging
import math
import os
import threading
import time
import uuid

import numpy as np
from django.db import IntegrityError, connection, transaction

logger = logging.getLogger("satellite.concurrency")

_LOCAL_LOCKS = {}
_LOCAL_LOCKS_GUARD = threading.Lock()


class AdvisoryLockError(RuntimeError):
    """Raised when required cross-process PostgreSQL advisory locking cannot be acquired."""


def _get_local_lock(lock_name):
    with _LOCAL_LOCKS_GUARD:
        lock = _LOCAL_LOCKS.get(lock_name)
        if lock is None:
            lock = threading.RLock()
            _LOCAL_LOCKS[lock_name] = lock
        return lock


def _advisory_lock_keys(namespace, key):
    digest = hashlib.sha256(f"{namespace}:{key}".encode("utf-8")).digest()
    k1 = int.from_bytes(digest[:4], "big", signed=True)
    k2 = int.from_bytes(digest[4:8], "big", signed=True)
    return k1, k2


@contextmanager
def advisory_lock(namespace, key, allow_local_fallback=False):
    """
    Serialize execution per (namespace, key) across both in-process threads
    and PostgreSQL connections/processes using deterministic two-key advisory locks.

    Failure policy:
    - When `connection.vendor == "postgresql"`, fails closed by raising
      `AdvisoryLockError` if the connection is in a failed-transaction rollback
      state or if `pg_advisory_lock` raises an exception, rather than silently
      claiming cross-process serialization.
    - Pass `allow_local_fallback=True` only when callers explicitly opt into
      degrading to process-local thread locking (`threading.RLock`) on PG lock failure.
    - Non-PostgreSQL backends (e.g., SQLite) provide process-local thread locking only.
    - Local locks are always released; PostgreSQL locks are always unlocked when acquired,
      except when `connection.needs_rollback` is True at exit.

    Supported usage restriction:
    - Do NOT acquire `advisory_lock()` inside an outer `transaction.atomic()` block if
      the protected body can abort the PostgreSQL transaction (`connection.needs_rollback`).
      PostgreSQL rejects all SQL (including `pg_advisory_unlock`) on an aborted
      transaction, and `advisory_lock()` will not reset or roll back a caller-owned
      connection. In that state, it logs an error, raises `AdvisoryLockError` (unless
      preserving an in-flight body exception), and the session-level lock remains held
      until the outer transaction rolls back or the connection resets. Place
      `advisory_lock()` outside `transaction.atomic()` so failed transactions roll back
      before lock release.
    """
    lock_name = f"{namespace}:{key}"
    local_lock = _get_local_lock(lock_name)
    pg_locked = False
    k1, k2 = _advisory_lock_keys(namespace, key)

    local_lock.acquire()
    body_exc = None
    try:
        if connection.vendor == "postgresql":
            if connection.needs_rollback:
                msg = f"Cannot acquire PostgreSQL advisory lock ({lock_name}): connection requires rollback."
                if not allow_local_fallback:
                    raise AdvisoryLockError(msg)
                logger.warning("%s Falling back to process-local lock only (allow_local_fallback=True).", msg)
            else:
                try:
                    with connection.cursor() as cur:
                        cur.execute("SELECT pg_advisory_lock(%s, %s)", [k1, k2])
                        pg_locked = True
                except Exception as exc:
                    msg = f"Failed to acquire PostgreSQL advisory lock ({lock_name}): {exc}"
                    if not allow_local_fallback:
                        body_exc = AdvisoryLockError(msg)
                        raise body_exc from exc
                    if pg_locked:
                        # Lock was acquired before cursor cleanup failed; do not silently run unlocked/fallback.
                        body_exc = AdvisoryLockError(msg)
                        raise body_exc from exc
                    logger.warning("%s Falling back to process-local lock only (allow_local_fallback=True).", msg)
        try:
            yield
        except BaseException as exc:
            body_exc = exc
            raise
    finally:
        release_error = None
        if pg_locked:
            try:
                if connection.needs_rollback:
                    msg = (
                        f"Cannot release PostgreSQL advisory lock ({lock_name}): "
                        "connection requires rollback; session lock may remain held until rollback/reset."
                    )
                    logger.error(msg)
                    release_error = AdvisoryLockError(msg)
                else:
                    with connection.cursor() as cur:
                        cur.execute("SELECT pg_advisory_unlock(%s, %s)", [k1, k2])
                        row = cur.fetchone()
                    if row is None or not isinstance(row, (tuple, list)) or len(row) != 1 or not isinstance(row[0], bool):
                        msg = (
                            f"PostgreSQL advisory lock ({lock_name}) release returned invalid result: {row!r}."
                        )
                        logger.error(msg)
                        release_error = AdvisoryLockError(msg)
                    elif not row[0]:
                        msg = (
                            f"PostgreSQL advisory lock ({lock_name}) was not held at release "
                            "(pg_advisory_unlock returned false)."
                        )
                        logger.error(msg)
                        release_error = AdvisoryLockError(msg)
            except Exception as exc:
                msg = f"Failed to release PostgreSQL advisory lock ({lock_name}): {exc}"
                logger.error(msg)
                release_error = AdvisoryLockError(msg)
                release_error.__cause__ = exc
        local_lock.release()
        if release_error is not None and body_exc is None:
            raise release_error


def run_with_integrity_retry(fn, max_retries=3):
    """
    Execute `fn()` and retry on `IntegrityError` caused by concurrent DB inserts.
    `fn` must wrap its DB work inside `transaction.atomic()` so only its savepoint
    rolls back cleanly on conflict.
    """
    attempt = 0
    while True:
        try:
            return fn()
        except IntegrityError:
            attempt += 1
            if attempt > max_retries:
                raise


def safe_update_or_create(model, defaults=None, max_retries=3, **lookup):
    """
    Concurrency-safe `update_or_create`:
    - Uses a savepoint (`transaction.atomic()`) + row locking (`select_for_update()`).
    - Retries cleanly on `UniqueConstraint` `IntegrityError` if another worker
      inserts the matching row concurrently between `SELECT` and `INSERT`.
    """
    defaults = defaults or {}

    def _op():
        with transaction.atomic():
            qs = model.objects
            if connection.features.has_select_for_update:
                qs = qs.select_for_update()
            obj = qs.filter(**lookup).order_by("pk").first()
            if obj is None:
                create_kwargs = {**lookup, **defaults}
                obj = model.objects.create(**create_kwargs)
                return obj, True
            if defaults:
                for field, value in defaults.items():
                    setattr(obj, field, value)
                obj.save()
            return obj, False

    return run_with_integrity_retry(_op, max_retries=max_retries)


def atomic_file_replace(tmp_path, target_path):
    """Atomically swap `tmp_path` onto `target_path` with brief Windows lock retry."""
    if not os.path.isfile(tmp_path) or os.path.getsize(tmp_path) <= 0:
        raise IOError(f"Refusing atomic replace with empty/missing temp file: {tmp_path}")

    last_exc = None
    for _ in range(5):
        try:
            os.replace(tmp_path, target_path)
            return
        except PermissionError as exc:
            last_exc = exc
            time.sleep(0.02)
    raise last_exc


@contextmanager
def atomic_temp_path(target_path):
    """
    Provide a temporary sibling file path inside the target directory, then
    atomically move it onto `target_path` on clean completion via `os.replace`.
    On any failure, cleans up the temp file and leaves any existing `target_path` untouched.
    Guarantees single-file replacement atomicity only.
    """
    abs_target = os.path.abspath(target_path)
    parent = os.path.dirname(abs_target)
    os.makedirs(parent, exist_ok=True)
    tmp_name = f".tmp_{os.getpid()}_{threading.get_ident()}_{uuid.uuid4().hex[:8]}_{os.path.basename(abs_target)}"
    tmp_path = os.path.join(parent, tmp_name)
    try:
        yield tmp_path
        atomic_file_replace(tmp_path, abs_target)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _nodata_matches(actual, expected):
    if actual is None and expected is None:
        return True
    if actual is None or expected is None:
        return False
    try:
        a_f, e_f = float(actual), float(expected)
        if math.isnan(a_f) and math.isnan(e_f):
            return True
        return math.isclose(a_f, e_f, rel_tol=1e-6, abs_tol=1e-6)
    except (TypeError, ValueError):
        return actual == expected


def _transforms_match(actual_tr, expected_tr, tol=1e-6):
    if actual_tr is None or expected_tr is None:
        return False
    try:
        return bool(actual_tr.almost_equals(expected_tr, precision=tol))
    except Exception:
        return all(abs(float(a) - float(b)) <= tol for a, b in zip(tuple(actual_tr)[:6], tuple(expected_tr)[:6]))


def _crs_matches(actual_crs, expected_crs):
    """Compare CRS definitions reliably using pyproj.CRS (independent of GDAL PROJ_LIB)."""
    if actual_crs is None or expected_crs is None:
        return False
    try:
        from pyproj import CRS as PyProjCRS
        return PyProjCRS.from_user_input(actual_crs) == PyProjCRS.from_user_input(expected_crs)
    except Exception:
        return str(actual_crs) == str(expected_crs)


def validate_written_geotiff(raster_path, expected_meta, require_crs=True):
    """
    Re-open a closed temporary GeoTIFF and validate size, structural readability,
    CRS, affine transform, dimensions, band count, dtype, and NoData value.
    Raises IOError/ValueError on any mismatch or corruption.

    Note: Successful band readback verifies file/compression integrity only;
    it does not validate the scientific correctness of raster pixel values.
    """
    import rasterio

    if not raster_path or not os.path.isfile(raster_path) or os.path.getsize(raster_path) <= 0:
        raise IOError(f"Written GeoTIFF missing or empty: {raster_path}")

    exp_crs = expected_meta.get("crs")
    exp_tr = expected_meta.get("transform")
    exp_w = int(expected_meta["width"])
    exp_h = int(expected_meta["height"])
    exp_count = int(expected_meta.get("count", 1))
    exp_dtype = str(np.dtype(expected_meta["dtype"]))
    has_exp_nodata = "nodata" in expected_meta
    exp_nodata = expected_meta.get("nodata")

    with rasterio.open(raster_path) as ds:
        if ds.width <= 0 or ds.height <= 0:
            raise ValueError(f"Invalid GeoTIFF dimensions {(ds.height, ds.width)} in {raster_path}")
        if (ds.height, ds.width) != (exp_h, exp_w):
            raise ValueError(
                f"GeoTIFF dimension mismatch in {raster_path}: got {(ds.height, ds.width)}, expected {(exp_h, exp_w)}"
            )
        if ds.count != exp_count:
            raise ValueError(
                f"GeoTIFF band count mismatch in {raster_path}: got {ds.count}, expected {exp_count}"
            )
        if require_crs and ds.crs is None:
            raise ValueError(f"GeoTIFF missing CRS: {raster_path}")
        if exp_crs is not None and not _crs_matches(ds.crs, exp_crs):
            raise ValueError(
                f"GeoTIFF CRS mismatch in {raster_path}: got {ds.crs}, expected {exp_crs}"
            )
        if exp_tr is not None and not _transforms_match(ds.transform, exp_tr):
            raise ValueError(
                f"GeoTIFF transform mismatch in {raster_path}: got {tuple(ds.transform)[:6]}, expected {tuple(exp_tr)[:6]}"
            )
        actual_dtype = str(np.dtype(ds.dtypes[0]))
        if actual_dtype != exp_dtype:
            raise ValueError(
                f"GeoTIFF dtype mismatch in {raster_path}: got {actual_dtype}, expected {exp_dtype}"
            )
        if has_exp_nodata and not _nodata_matches(ds.nodata, exp_nodata):
            raise ValueError(
                f"GeoTIFF NoData mismatch in {raster_path}: got {ds.nodata}, expected {exp_nodata}"
            )
        # Read pixel payload to confirm compression/block decoding integrity
        for bidx in range(1, ds.count + 1):
            arr = ds.read(bidx)
            if arr.shape != (exp_h, exp_w):
                raise ValueError(f"GeoTIFF band {bidx} array shape mismatch in {raster_path}: {arr.shape}")


def atomic_write_geotiff_group(items, require_crs=True):
    """
    Write and pre-validate one or more GeoTIFFs before sequential publication:
      1. Reject duplicate destination paths up front.
      2. Write each dataset to a sibling temp file in its target directory and close it.
      3. Re-open and validate CRS, transform, dimensions, band count, dtype, NoData, and readback.
      4. Only after all temp rasters pass validation, move each into place via sequential
         `os.replace` calls.
      5. Clean up any remaining temporary files on failure.

    Limitation: Because step 4 performs sequential `os.replace` calls rather than a
    multi-file OS transaction, a failure on a later replacement can leave earlier
    destinations already updated while later destinations remain unchanged/missing.

    Each item is a dict with keys:
      - target_path (str)
      - data (np.ndarray, 2D or 3D matching band count)
      - meta (dict: rasterio metadata including crs, transform, width, height, dtype, nodata)
      - tags (optional dict of dataset tags)
    """
    import rasterio

    items_list = list(items)
    if not items_list:
        raise ValueError("atomic_write_geotiff_group requires at least one item.")

    seen_targets = set()
    for item in items_list:
        abs_t = os.path.abspath(item["target_path"])
        norm_t = os.path.normcase(abs_t)
        if norm_t in seen_targets:
            raise ValueError(f"Duplicate destination path in atomic_write_geotiff_group: {abs_t}")
        seen_targets.add(norm_t)

    staged = []
    try:
        for item in items_list:
            abs_target = os.path.abspath(item["target_path"])
            parent = os.path.dirname(abs_target)
            os.makedirs(parent, exist_ok=True)
            tmp_name = f".tmp_{os.getpid()}_{threading.get_ident()}_{uuid.uuid4().hex[:8]}_{os.path.basename(abs_target)}"
            tmp_path = os.path.join(parent, tmp_name)
            staged.append((tmp_path, abs_target))

            meta = dict(item["meta"])
            meta.setdefault("driver", "GTiff")
            meta.setdefault("count", 1)
            arr = np.asarray(item["data"])
            exp_h, exp_w, exp_c = int(meta["height"]), int(meta["width"]), int(meta["count"])
            exp_dtype = np.dtype(meta["dtype"])
            if arr.dtype != exp_dtype:
                raise ValueError(
                    f"Array dtype {arr.dtype} != expected {exp_dtype} for {abs_target}"
                )
            if arr.ndim == 2:
                if exp_c != 1:
                    raise ValueError(
                        f"2D array not allowed when metadata count={exp_c} (!= 1) for {abs_target}; "
                        f"expected 3D shape ({exp_c}, {exp_h}, {exp_w})"
                    )
                if arr.shape != (exp_h, exp_w):
                    raise ValueError(f"Array shape {arr.shape} != expected ({exp_h}, {exp_w}) for {abs_target}")
            elif arr.ndim == 3:
                if arr.shape != (exp_c, exp_h, exp_w):
                    raise ValueError(f"Array shape {arr.shape} != expected ({exp_c}, {exp_h}, {exp_w}) for {abs_target}")
            else:
                raise ValueError(f"Unsupported array ndim={arr.ndim} for GeoTIFF {abs_target}")

            with rasterio.open(tmp_path, "w", **meta) as dst:
                if arr.ndim == 2:
                    dst.write(arr, 1)
                else:
                    dst.write(arr)
                tags = item.get("tags")
                if tags:
                    dst.update_tags(**tags)

            # Dataset is now closed; validate before ever calling os.replace
            validate_written_geotiff(tmp_path, meta, require_crs=require_crs)

        for tmp_path, abs_target in staged:
            atomic_file_replace(tmp_path, abs_target)
    finally:
        for tmp_path, _ in staged:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass


def atomic_geotiff_write(target_path, data, meta, tags=None, require_crs=True):
    """Validated single-file atomic GeoTIFF write (delegates to `atomic_write_geotiff_group`)."""
    atomic_write_geotiff_group(
        [{"target_path": target_path, "data": data, "meta": meta, "tags": tags}],
        require_crs=require_crs,
    )
    return os.path.abspath(target_path)
