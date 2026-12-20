"""
Dedicated tests for `satellite.services.concurrency`.

Separates:
- Mocked PostgreSQL advisory-lock unit tests (fail-closed, opt-in fallback,
  unlock on normal/exception exit, rollback state) from
- Real local-thread serialization tests and
- Deterministic temporary-directory synthetic GeoTIFF atomic-write & validation tests.
"""

import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import rasterio
from rasterio.transform import from_origin
from django.test import SimpleTestCase

from satellite.services.concurrency import (
    AdvisoryLockError,
    advisory_lock,
    atomic_geotiff_write,
    atomic_temp_path,
    atomic_write_geotiff_group,
    validate_written_geotiff,
)


def _sample_meta(height=3, width=3, dtype="float32", crs="EPSG:32643", nodata=-9999.0, count=1):
    return {
        "driver": "GTiff",
        "height": height,
        "width": width,
        "count": count,
        "dtype": dtype,
        "crs": crs,
        "transform": from_origin(500000.0, 2800000.0, 10.0, 10.0),
        "nodata": nodata,
    }


def _mock_pg_connection(needs_rollback=False, execute_side_effect=None):
    cur = MagicMock()
    cur.fetchone.return_value = (True,)
    if execute_side_effect is not None:
        cur.execute.side_effect = execute_side_effect
    cur_cm = MagicMock()
    cur_cm.__enter__.return_value = cur
    cur_cm.__exit__.return_value = False
    conn = SimpleNamespace(
        vendor="postgresql",
        needs_rollback=needs_rollback,
        cursor=MagicMock(return_value=cur_cm),
    )
    return conn, cur


class AdvisoryLockMockedPostgresTests(SimpleTestCase):
    def test_pg_acquisition_failure_fails_closed_and_releases_local_lock(self):
        conn, cur = _mock_pg_connection(execute_side_effect=RuntimeError("PG connection lost"))
        with patch("satellite.services.concurrency.connection", conn):
            with self.assertRaises(AdvisoryLockError):
                with advisory_lock("test_ns", "k1"):
                    pass

        # Local lock must be released so a subsequent non-PG or fallback call does not deadlock
        conn_ok, _ = _mock_pg_connection()
        with patch("satellite.services.concurrency.connection", conn_ok):
            with advisory_lock("test_ns", "k1"):
                pass

    def test_pg_needs_rollback_fails_closed_unless_opt_in_fallback(self):
        conn_rb, _ = _mock_pg_connection(needs_rollback=True)
        with patch("satellite.services.concurrency.connection", conn_rb):
            with self.assertRaises(AdvisoryLockError):
                with advisory_lock("test_ns", "k_rb"):
                    pass

            with self.assertLogs("satellite.concurrency", level="WARNING") as cm:
                with advisory_lock("test_ns", "k_rb", allow_local_fallback=True):
                    pass
            self.assertTrue(any("allow_local_fallback=True" in msg for msg in cm.output))

    def test_pg_lock_acquired_is_always_unlocked_even_on_body_exception(self):
        conn, cur = _mock_pg_connection()
        with patch("satellite.services.concurrency.connection", conn):
            with advisory_lock("test_ns", "k_ok"):
                pass
            self.assertEqual(cur.execute.call_count, 2)
            self.assertIn("pg_advisory_lock", cur.execute.call_args_list[0][0][0])
            self.assertIn("pg_advisory_unlock", cur.execute.call_args_list[1][0][0])

            cur.execute.reset_mock()
            with self.assertRaises(ValueError):
                with advisory_lock("test_ns", "k_ok"):
                    raise ValueError("body error")
            self.assertEqual(cur.execute.call_count, 2)
            self.assertIn("pg_advisory_unlock", cur.execute.call_args_list[1][0][0])

    def test_pg_needs_rollback_during_body_handles_normal_and_error_exit(self):
        conn, cur = _mock_pg_connection()
        with patch("satellite.services.concurrency.connection", conn):
            with self.assertLogs("satellite.concurrency", level="ERROR") as cm:
                with self.assertRaises(AdvisoryLockError):
                    with advisory_lock("test_ns", "k_rb_mid"):
                        conn.needs_rollback = True
            self.assertTrue(any("requires rollback" in msg for msg in cm.output))
            self.assertEqual(cur.execute.call_count, 1)  # Only pg_advisory_lock, no unlock on aborted tx

            # Local lock must be released
            conn_ok, _ = _mock_pg_connection()
        with patch("satellite.services.concurrency.connection", conn_ok):
            with advisory_lock("test_ns", "k_rb_mid"):
                pass

        conn2, cur2 = _mock_pg_connection()
        with patch("satellite.services.concurrency.connection", conn2):
            with self.assertLogs("satellite.concurrency", level="ERROR") as cm2:
                with self.assertRaises(ValueError):
                    with advisory_lock("test_ns", "k_rb_mid_err"):
                        conn2.needs_rollback = True
                        raise ValueError("original body error")
            self.assertTrue(any("requires rollback" in msg for msg in cm2.output))
            self.assertEqual(cur2.execute.call_count, 1)

        with patch("satellite.services.concurrency.connection", conn_ok):
            with advisory_lock("test_ns", "k_rb_mid_err"):
                pass

    def test_pg_unlock_exception_handles_normal_and_error_exit(self):
        def _fail_on_unlock(sql, params=None):
            if "pg_advisory_unlock" in sql:
                raise RuntimeError("unlock failed")

        conn, cur = _mock_pg_connection(execute_side_effect=_fail_on_unlock)
        with patch("satellite.services.concurrency.connection", conn):
            with self.assertLogs("satellite.concurrency", level="ERROR") as cm:
                with self.assertRaises(AdvisoryLockError):
                    with advisory_lock("test_ns", "k_unlock_exc"):
                        pass
            self.assertTrue(any("unlock" in msg.lower() for msg in cm.output))

            with self.assertLogs("satellite.concurrency", level="ERROR"):
                with self.assertRaises(ValueError):
                    with advisory_lock("test_ns", "k_unlock_exc"):
                        raise ValueError("body error preserved")

        conn_ok, _ = _mock_pg_connection()
        with patch("satellite.services.concurrency.connection", conn_ok):
            with advisory_lock("test_ns", "k_unlock_exc"):
                pass

    def test_pg_unlock_returns_false_raises_and_releases_local_lock(self):
        conn, cur = _mock_pg_connection()
        cur.fetchone.return_value = (False,)
        with patch("satellite.services.concurrency.connection", conn):
            with self.assertLogs("satellite.concurrency", level="ERROR") as cm:
                with self.assertRaises(AdvisoryLockError):
                    with advisory_lock("test_ns", "k_unlock_false"):
                        pass
            self.assertTrue(any("not held" in msg.lower() or "false" in msg.lower() for msg in cm.output))

        conn_ok, _ = _mock_pg_connection()
        with patch("satellite.services.concurrency.connection", conn_ok):
            with advisory_lock("test_ns", "k_unlock_false"):
                pass

    def test_pg_unlock_missing_or_malformed_row_raises_and_preserves_body_exc(self):
        for bad_row in (None, (), (None,), ("true",), (1,), (True, False)):
            conn, cur = _mock_pg_connection()
            cur.fetchone.return_value = bad_row
            with patch("satellite.services.concurrency.connection", conn):
                with self.assertLogs("satellite.concurrency", level="ERROR"):
                    with self.assertRaises(AdvisoryLockError):
                        with advisory_lock("test_ns", "k_unlock_bad_row"):
                            pass

            conn_ok, _ = _mock_pg_connection()
            with patch("satellite.services.concurrency.connection", conn_ok):
                with advisory_lock("test_ns", "k_unlock_bad_row"):
                    pass

        # Body exception must be preserved if unlock also returns None
        conn_err, cur_err = _mock_pg_connection()
        cur_err.fetchone.return_value = None
        with patch("satellite.services.concurrency.connection", conn_err):
            with self.assertLogs("satellite.concurrency", level="ERROR"):
                with self.assertRaises(ValueError):
                    with advisory_lock("test_ns", "k_unlock_bad_row_exc"):
                        raise ValueError("body error preserved")

    def test_pg_acquisition_cursor_cleanup_failure_still_unlocks_acquired_lock(self):
        cur_acq = MagicMock()
        cur_acq_cm = MagicMock()
        cur_acq_cm.__enter__.return_value = cur_acq
        cur_acq_cm.__exit__.side_effect = RuntimeError("cursor close failed after lock")

        cur_rel = MagicMock()
        cur_rel.fetchone.return_value = (True,)
        cur_rel_cm = MagicMock()
        cur_rel_cm.__enter__.return_value = cur_rel
        cur_rel_cm.__exit__.return_value = False

        conn = SimpleNamespace(
            vendor="postgresql",
            needs_rollback=False,
            cursor=MagicMock(side_effect=[cur_acq_cm, cur_rel_cm]),
        )
        with patch("satellite.services.concurrency.connection", conn):
            with self.assertRaises(AdvisoryLockError):
                with advisory_lock("test_ns", "k_acq_close_fail"):
                    pass
        self.assertEqual(cur_acq.execute.call_count, 1)
        self.assertIn("pg_advisory_lock", cur_acq.execute.call_args[0][0])
        self.assertEqual(cur_rel.execute.call_count, 1)
        self.assertIn("pg_advisory_unlock", cur_rel.execute.call_args[0][0])

        conn_ok, _ = _mock_pg_connection()
        with patch("satellite.services.concurrency.connection", conn_ok):
            with advisory_lock("test_ns", "k_acq_close_fail"):
                pass


class AdvisoryLockLocalThreadTests(SimpleTestCase):
    def test_local_thread_serialization(self):
        active = 0
        max_active = 0
        guard = threading.Lock()
        errors = []

        def worker():
            nonlocal active, max_active
            try:
                with advisory_lock("local_ns", "shared_key"):
                    with guard:
                        active += 1
                        max_active = max(max_active, active)
                    time.sleep(0.02)
                    with guard:
                        active -= 1
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        sqlite_conn = SimpleNamespace(vendor="sqlite", needs_rollback=False)
        with patch("satellite.services.concurrency.connection", sqlite_conn):
            threads = [threading.Thread(target=worker) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        self.assertEqual(errors, [])
        self.assertEqual(max_active, 1)


class AtomicGeoTiffWriteAndValidationTests(SimpleTestCase):
    def test_duplicate_destination_paths_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dup.tif"
            meta = _sample_meta(2, 2)
            arr = np.ones((2, 2), dtype=np.float32)
            with self.assertRaises(ValueError):
                atomic_write_geotiff_group(
                    [
                        {"target_path": str(p), "data": arr, "meta": meta},
                        {"target_path": str(p), "data": arr, "meta": meta},
                    ]
                )
            self.assertFalse(p.exists())

    def test_validation_failure_leaves_existing_destinations_unchanged_and_cleans_temp_files(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            p1 = tmp / "a.tif"
            p2 = tmp / "b.tif"
            meta = _sample_meta(2, 2)
            atomic_geotiff_write(str(p1), np.full((2, 2), 1.0, dtype=np.float32), meta)
            orig_bytes = p1.read_bytes()

            bad_meta = _sample_meta(2, 2, crs=None)
            with self.assertRaises(ValueError):
                atomic_write_geotiff_group(
                    [
                        {"target_path": str(p1), "data": np.full((2, 2), 2.0, dtype=np.float32), "meta": meta},
                        {"target_path": str(p2), "data": np.full((2, 2), 3.0, dtype=np.float32), "meta": bad_meta},
                    ],
                    require_crs=True,
                )

            self.assertEqual(p1.read_bytes(), orig_bytes)
            self.assertFalse(p2.exists())
            self.assertEqual([f for f in tmp.iterdir() if f.name.startswith(".tmp_")], [])

    def test_later_replace_failure_demonstrates_partial_publication_and_cleans_temps(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            p1 = tmp / "first.tif"
            p2 = tmp / "second.tif"
            meta = _sample_meta(2, 2)
            atomic_geotiff_write(str(p1), np.full((2, 2), 1.0, dtype=np.float32), meta)
            atomic_geotiff_write(str(p2), np.full((2, 2), 1.0, dtype=np.float32), meta)
            orig_p1 = p1.read_bytes()
            orig_p2 = p2.read_bytes()

            from satellite.services import concurrency as conc_mod
            real_replace = conc_mod.atomic_file_replace
            calls = {"n": 0}

            def fail_on_second(tmp_p, target_p):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise PermissionError("Simulated Windows lock on second destination")
                return real_replace(tmp_p, target_p)

            with patch("satellite.services.concurrency.atomic_file_replace", side_effect=fail_on_second):
                with self.assertRaises(PermissionError):
                    atomic_write_geotiff_group(
                        [
                            {"target_path": str(p1), "data": np.full((2, 2), 9.0, dtype=np.float32), "meta": meta},
                            {"target_path": str(p2), "data": np.full((2, 2), 9.0, dtype=np.float32), "meta": meta},
                        ]
                    )

            # Sequential replacement updated first.tif while second.tif remained at original bytes; temps cleaned
            self.assertNotEqual(p1.read_bytes(), orig_p1)
            self.assertEqual(p2.read_bytes(), orig_p2)
            self.assertEqual([f for f in tmp.iterdir() if f.name.startswith(".tmp_")], [])

    def test_atomic_temp_path_cleanup_on_failure_and_success(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            target = tmp / "single.txt"
            with self.assertRaises(RuntimeError):
                with atomic_temp_path(str(target)) as tp:
                    Path(tp).write_text("partial", encoding="utf-8")
                    raise RuntimeError("abort")
            self.assertFalse(target.exists())
            self.assertEqual([f for f in tmp.iterdir() if f.name.startswith(".tmp_")], [])

            with atomic_temp_path(str(target)) as tp:
                Path(tp).write_text("complete", encoding="utf-8")
            self.assertEqual(target.read_text(encoding="utf-8"), "complete")

    def test_validate_written_geotiff_rejects_metadata_and_shape_mismatches(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "valid.tif"
            meta = _sample_meta(3, 4)
            arr = np.ones((3, 4), dtype=np.float32)
            atomic_geotiff_write(str(p), arr, meta)

            # Unsupported array shape
            with self.assertRaises(ValueError):
                atomic_geotiff_write(str(Path(td) / "bad_shape.tif"), np.ones((2, 2), dtype=np.float32), meta)

            # Mismatched dimensions
            with self.assertRaises(ValueError):
                validate_written_geotiff(str(p), _sample_meta(2, 4))
            # Mismatched band count
            with self.assertRaises(ValueError):
                validate_written_geotiff(str(p), _sample_meta(3, 4, count=2))
            # Mismatched CRS
            with self.assertRaises(ValueError):
                validate_written_geotiff(str(p), _sample_meta(3, 4, crs="EPSG:32644"))
            # Mismatched transform
            bad_tr = {**meta, "transform": from_origin(500100.0, 2800000.0, 10.0, 10.0)}
            with self.assertRaises(ValueError):
                validate_written_geotiff(str(p), bad_tr)
            # Mismatched dtype
            with self.assertRaises(ValueError):
                validate_written_geotiff(str(p), _sample_meta(3, 4, dtype="uint8"))
            # Mismatched NoData
            with self.assertRaises(ValueError):
                validate_written_geotiff(str(p), _sample_meta(3, 4, nodata=0))

    def test_multiband_shape_and_dtype_validation_plus_two_band_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            meta_2band = _sample_meta(3, 4, dtype="float32", count=2)

            # 2D array with count=2 must raise ValueError
            with self.assertRaises(ValueError):
                atomic_write_geotiff_group(
                    [{"target_path": str(tmp / "2d_on_2band.tif"), "data": np.ones((3, 4), dtype=np.float32), "meta": meta_2band}]
                )

            # Incorrect 3D band count must raise ValueError
            with self.assertRaises(ValueError):
                atomic_write_geotiff_group(
                    [{"target_path": str(tmp / "bad_bands.tif"), "data": np.ones((3, 3, 4), dtype=np.float32), "meta": meta_2band}]
                )

            # Incorrect 3D spatial dimensions must raise ValueError
            with self.assertRaises(ValueError):
                atomic_write_geotiff_group(
                    [{"target_path": str(tmp / "bad_hw.tif"), "data": np.ones((2, 5, 4), dtype=np.float32), "meta": meta_2band}]
                )

            # Input dtype mismatch must raise ValueError
            with self.assertRaises(ValueError):
                atomic_write_geotiff_group(
                    [{"target_path": str(tmp / "bad_dtype.tif"), "data": np.ones((2, 3, 4), dtype=np.float64), "meta": meta_2band}]
                )

            # Valid two-band GeoTIFF write and readback succeeds
            out_2b = tmp / "valid_2band.tif"
            band1 = np.full((3, 4), 1.5, dtype=np.float32)
            band2 = np.full((3, 4), -2.25, dtype=np.float32)
            data_2b = np.stack([band1, band2], axis=0)
            atomic_write_geotiff_group(
                [{"target_path": str(out_2b), "data": data_2b, "meta": meta_2band}]
            )
            with rasterio.open(out_2b) as ds:
                self.assertEqual(ds.count, 2)
                self.assertEqual((ds.height, ds.width), (3, 4))
                self.assertEqual(ds.dtypes, ("float32", "float32"))
                np.testing.assert_array_equal(ds.read(1), band1)
                np.testing.assert_array_equal(ds.read(2), band2)

    def test_empty_items_rejected_and_generator_items_succeed(self):
        with self.assertRaises(ValueError):
            atomic_write_geotiff_group([])

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            meta = _sample_meta(3, 4, dtype="float32", count=1)
            out1 = tmp / "gen_1.tif"
            out2 = tmp / "gen_2.tif"
            arr1 = np.full((3, 4), 1.0, dtype=np.float32)
            arr2 = np.full((3, 4), 2.0, dtype=np.float32)
            items_gen = (
                item
                for item in [
                    {"target_path": str(out1), "data": arr1, "meta": meta},
                    {"target_path": str(out2), "data": arr2, "meta": meta},
                ]
            )
            atomic_write_geotiff_group(items_gen)
            with rasterio.open(out1) as ds1, rasterio.open(out2) as ds2:
                np.testing.assert_array_equal(ds1.read(1), arr1)
                np.testing.assert_array_equal(ds2.read(1), arr2)
