"""
Focused unit tests for targeted ML scientific-validation corrections:
1. calibration_analysis.calibration_metrics input/unknown-label validation.
2. train_random_forest.predict_village_lulc_raster calibration_report validation & 3-file output consistency.
3. regional_reports._metrics_from_cm unrounded weighted F1 & zero-support class handling.
4. atomic_write_geotiff_group pre-publication validation & destination preservation.

Isolated: uses temporary directories and synthetic arrays; no DB writes,
no model training, and no report regeneration.
"""

import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import rasterio
from rasterio.transform import from_origin
from django.conf import settings as django_settings
from django.test import SimpleTestCase

from ml.calibration_analysis import calibration_metrics
from ml.regional_reports import _metrics_from_cm, export_region
from ml.train_random_forest import predict_village_lulc_raster
from satellite.services.concurrency import atomic_write_geotiff_group


class _DummyModel:
    classes_ = np.array([10, 40], dtype=np.uint8)

    def predict(self, X):
        return np.where(X[:, 6] >= 0.3, 40, 10).astype(np.uint8)

    def predict_proba(self, X):
        p40 = np.where(X[:, 6] >= 0.3, 0.70, 0.40)
        p10 = np.where(X[:, 6] >= 0.3, 0.30, 0.60)
        return np.column_stack([p10, p40])


def _write_tif(path: Path, data: np.ndarray, dtype: str = "float32", nodata=-9999.0) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = data.shape
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype=dtype,
        crs="EPSG:32643",
        transform=from_origin(500000.0, 2800000.0, 10.0, 10.0),
        nodata=nodata,
    ) as dst:
        dst.write(data.astype(dtype), 1)
    return str(path)


class CalibrationMetricsValidationTests(SimpleTestCase):
    def test_rejects_empty_shape_mismatch_and_unknown_labels(self):
        with self.assertRaises(ValueError):
            calibration_metrics([], np.empty((0, 2)), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics([10, 40], np.array([[0.8, 0.2]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics([10, 99], np.array([[0.8, 0.2], [0.3, 0.7]]), [10, 40])
        # Empty / duplicate / non-integral classes and non-integral y
        with self.assertRaises(ValueError):
            calibration_metrics([10], np.array([[1.0]]), [])
        with self.assertRaises(ValueError):
            calibration_metrics([10], np.array([[0.5, 0.5]]), [10, 10])
        with self.assertRaises(ValueError):
            calibration_metrics([10], np.array([[0.5, 0.5]]), [10.5, 40])
        with self.assertRaises(ValueError):
            calibration_metrics([10.5, 40], np.array([[0.8, 0.2], [0.2, 0.8]]), [10, 40])
        # Non-finite, out-of-[0,1], and non-unit-sum probability rows
        with self.assertRaises(ValueError):
            calibration_metrics([10, 40], np.array([[np.nan, 0.2], [0.3, 0.7]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics([10, 40], np.array([[np.inf, 0.0], [0.3, 0.7]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics([10, 40], np.array([[-0.1, 1.1], [0.3, 0.7]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics([10, 40], np.array([[0.5, 0.4], [0.3, 0.7]]), [10, 40])
        # Object-array booleans, numeric strings, object-array strings, uint64 > INT64_MAX, out-of-range floats
        with self.assertRaises(ValueError):
            calibration_metrics(np.array([True, False], dtype=object), np.array([[0.8, 0.2], [0.3, 0.7]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics(["10", "40"], np.array([[0.8, 0.2], [0.3, 0.7]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics(np.array(["10", "40"], dtype=object), np.array([[0.8, 0.2], [0.3, 0.7]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics(np.array([2**63, 40], dtype=np.uint64), np.array([[0.8, 0.2], [0.3, 0.7]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics([-1e20, 40], np.array([[0.8, 0.2], [0.3, 0.7]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics([1e20, 40], np.array([[0.8, 0.2], [0.3, 0.7]]), [10, 40])
        with self.assertRaises(ValueError):
            calibration_metrics([float(2**63), 40], np.array([[0.8, 0.2], [0.3, 0.7]]), [10, 40])

        # Reject non-real-numeric probability inputs before float64 coercion
        for invalid_p in (
            np.array([[True, False], [False, True]], dtype=bool),
            np.array([[True, False], [False, True]], dtype=object),
            [[True, 0.0], [0.0, 1.0]],
            np.array([["0.8", "0.2"], ["0.3", "0.7"]]),
            np.array([[b"0.8", b"0.2"], [b"0.3", b"0.7"]]),
            np.array([[0.8 + 0j, 0.2], [0.3, 0.7]]),
            np.array([[object(), 0.2], [0.3, 0.7]], dtype=object),
            [[10**400, 0], [0, 1]],
            np.array([[10**400, 0], [0, 1]], dtype=object),
        ):
            with self.assertRaises(ValueError):
                calibration_metrics([10, 40], invalid_p, [10, 40])

        # Reject mixed boolean/integer labels in Python sequences before NumPy promotion
        for bad_seq in ([True, 40], [10, False]):
            with self.assertRaises(ValueError):
                calibration_metrics(bad_seq, [[0.8, 0.2], [0.3, 0.7]], [10, 40])
            with self.assertRaises(ValueError):
                calibration_metrics([10, 40], [[0.8, 0.2], [0.3, 0.7]], bad_seq)

    def test_valid_calibration_metrics_integral_floats_and_int64_boundaries_succeed(self):
        int_prob_res, _, _ = calibration_metrics(
            [10, 40],
            np.array([[1, 0], [0, 1]], dtype=np.int64),
            [10, 40],
        )
        self.assertEqual(int_prob_res["n"], 2)
        self.assertEqual(int_prob_res["accuracy"], 1.0)
        res, conf, corr = calibration_metrics(
            [10.0, 40.0],
            np.array([[0.8, 0.20005], [0.25, 0.75]]),
            [10.0, 40.0],
        )
        self.assertEqual(res["n"], 2)
        self.assertEqual(res["unknown_label_pixels"], 0)
        self.assertEqual(res["accuracy"], 1.0)
        self.assertEqual(len(conf), 2)
        self.assertEqual(len(corr), 2)

        # Valid mixed integer/float inputs (exact representable) remain accepted
        mixed_res, _, _ = calibration_metrics(
            [10, 40.0],
            [[1, 0], [0.25, 0.75]],
            [10, 40.0],
        )
        self.assertEqual(mixed_res["n"], 2)
        self.assertEqual(mixed_res["accuracy"], 1.0)

        # Mixed integer/float labels where integer > 2**53 must not lose precision via float64 promotion
        big_int = 2**53 + 1
        big_flt = float(2**53)
        big_res, _, _ = calibration_metrics(
            [big_int, big_flt],
            [[0.9, 0.1], [0.1, 0.9]],
            [big_int, big_flt],
        )
        self.assertEqual(big_res["n"], 2)
        self.assertEqual(big_res["accuracy"], 1.0)

        # Boundary int64 values representable in int64
        i64_min = -(2**63)
        i64_max = 2**63 - 1
        res_b, _, _ = calibration_metrics(
            np.array([i64_min, i64_max], dtype=np.int64),
            np.array([[0.9, 0.1], [0.1, 0.9]]),
            np.array([i64_min, i64_max], dtype=np.int64),
        )
        self.assertEqual(res_b["accuracy"], 1.0)


class RegionalReportsUnroundedWeightedF1Tests(SimpleTestCase):
    def test_weighted_f1_uses_unrounded_per_class_f1_and_excludes_zero_support_from_present_macro(self):
        # Class 10: support=4, predicted=2, tp=2 -> p=1.0, r=0.5, f1=2/3
        # Class 40: support=3, predicted=3, tp=3 -> p=1.0, r=1.0, f1=1.0
        # Class 80: support=0, predicted=2, tp=0 -> f1=0.0 (excluded from macro_f1_present_classes)
        cm = np.array(
            [
                [2, 0, 2],
                [0, 3, 0],
                [0, 0, 0],
            ],
            dtype=np.int64,
        )
        res = _metrics_from_cm(cm, [10, 40, 80])
        expected_weighted = round((4 * (2.0 / 3.0) + 3 * 1.0) / 7.0, 4)
        self.assertEqual(res["weighted_f1"], expected_weighted)
        self.assertEqual(res["classes_present"], 2)
        self.assertEqual(res["macro_f1_present_classes"], round(((2.0 / 3.0) + 1.0) / 2.0, 4))

    def test_metrics_from_cm_and_export_region_reject_invalid_inputs(self):
        # Object-array booleans, strings, and mixed int+bool
        with self.assertRaises(ValueError):
            _metrics_from_cm(np.array([[True, False], [False, True]], dtype=object), [10, 40])
        with self.assertRaises(ValueError):
            _metrics_from_cm(np.array([["1", "2"], ["3", "4"]], dtype=object), [10, 40])
        with self.assertRaises(ValueError):
            _metrics_from_cm(np.array([[1, True], [0, 2]], dtype=object), [10, 40])
        # Empty matrix
        with self.assertRaises(ValueError):
            _metrics_from_cm([], [])
        # Non-square matrix
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1, 2, 3], [4, 5, 6]], [10, 40])
        # Label count mismatch
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1, 0], [0, 1]], [10, 40, 80])
        # Duplicate labels
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1, 0], [0, 1]], [10, 10])
        # Negative counts
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1, -1], [0, 2]], [10, 40])
        # Non-integral float counts must not be silently truncated
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1.5, 0.0], [0.0, 2.0]], [10, 40])
        # Oversized uint64 and oversized float exceeding int64 range
        with self.assertRaises(ValueError):
            _metrics_from_cm(np.array([[2**63, 0], [0, 1]], dtype=np.uint64), [10, 40])
        with self.assertRaises(ValueError):
            _metrics_from_cm(np.array([[1e20, 0.0], [0.0, 1.0]], dtype=np.float64), [10, 40])
        # Individual cells fit in int64, but combined total exceeds INT64_MAX
        with self.assertRaises(ValueError):
            _metrics_from_cm(np.array([[2**62, 2**62], [1, 0]], dtype=np.int64), [10, 40])
        # Valid matrix with large but safe total <= INT64_MAX
        large_safe = _metrics_from_cm(np.array([[2**61, 0], [0, 1]], dtype=np.int64), [10, 40])
        self.assertEqual(large_safe["n_samples"], 2**61 + 1)
        self.assertEqual(large_safe["accuracy"], 1.0)
        # Non-integral labels must not be silently truncated
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1, 0], [0, 1]], [10.5, 40])

        # Valid 1D NumPy-array labels should succeed
        np_label_metrics = _metrics_from_cm([[2, 0], [0, 3]], np.array([10, 40], dtype=np.int64))
        self.assertEqual(np_label_metrics["accuracy"], 1.0)

        # Out-of-range int64 labels (uint64 / float) must raise ValueError
        for bad_labels in (
            np.array([2**63, 40], dtype=np.uint64),
            [-1e20, 40],
            [1e20, 40],
        ):
            with self.assertRaises(ValueError):
                _metrics_from_cm([[1, 0], [0, 1]], bad_labels)
        # Mixed Python list boolean/integer counts & labels must be rejected before NumPy promotion
        with self.assertRaises(ValueError):
            _metrics_from_cm([[True, 0], [0, 1]], [10, 40])
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1, 0], [0, True]], [10, 40])
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1.0, 0.0], [True, 1.0]], [10, 40])
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1, 0], [0]], [10, 40])
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1, 0], [0, 1, 2]], [10, 40])
        with self.assertRaises(ValueError):
            _metrics_from_cm([[1, 0], [0, 1]], [True, 40])

        # Valid mixed int/float confusion matrix and labels remain accepted
        mixed_cm_res = _metrics_from_cm([[2, 0.0], [0, 3.0]], [10, 40.0])
        self.assertEqual(mixed_cm_res["n_samples"], 5)
        self.assertEqual(mixed_cm_res["accuracy"], 1.0)

        # Mixed int/float labels with integer > 2**53 preserve exact integer key without float64 collision
        big_int = 2**53 + 1
        big_flt = float(2**53)
        big_cm_res = _metrics_from_cm([[2, 0], [0, 3]], [big_int, big_flt])
        self.assertIn(str(big_int), big_cm_res["per_class"])
        self.assertIn(str(int(big_flt)), big_cm_res["per_class"])

        # Zero total sample count
        with self.assertRaises(ValueError):
            _metrics_from_cm([[0, 0], [0, 0]], [10, 40])

        # Label-name count mismatch, pixel-sum mismatch, and accuracy mismatch in export_region raise ValueError
        bad_report = {
            "model_version": "hist_gb_9feat_v2",
            "geographic_scope": {"holdout_villages": [{"id": 2, "name": "Kothariya", "state": "Rajasthan", "pixels": 2}]},
            "holdout_evaluation": {
                "rajasthan": {
                    "labels": [10, 40],
                    "label_names": ["Tree cover (10)"],
                    "confusion_matrix": [[1, 0], [0, 1]],
                    "overall_accuracy": 1.0,
                    "balanced_accuracy": 1.0,
                    "macro_f1": 1.0,
                    "weighted_f1": 1.0,
                    "per_class": {},
                }
            },
        }
        with self.assertRaises(ValueError):
            export_region("rajasthan", "Rajasthan", bad_report)

        bad_pixels_report = json.loads(json.dumps(bad_report))
        bad_pixels_report["holdout_evaluation"]["rajasthan"]["label_names"] = ["Tree cover (10)", "Cropland (40)"]
        bad_pixels_report["geographic_scope"]["holdout_villages"][0]["pixels"] = 99
        with self.assertRaises(ValueError):
            export_region("rajasthan", "Rajasthan", bad_pixels_report)

        bad_acc_report = json.loads(json.dumps(bad_report))
        bad_acc_report["holdout_evaluation"]["rajasthan"]["label_names"] = ["Tree cover (10)", "Cropland (40)"]
        bad_acc_report["holdout_evaluation"]["rajasthan"]["overall_accuracy"] = 0.25
        with self.assertRaises(ValueError):
            export_region("rajasthan", "Rajasthan", bad_acc_report)

        # Malformed labels and label_names structures/types in export_region raise clear ValueError
        for bad_labels, bad_names in (
            (None, ["Tree cover (10)", "Cropland (40)"]),
            (123, ["Tree cover (10)", "Cropland (40)"]),
            ("10", ["Tree cover (10)", "Cropland (40)"]),
            ([10, 40], None),
            ([10, 40], 123),
            ([10, 40], "Tree cover"),
            ([10, 40], [10, 40]),
            ([10, 40], ["", "Cropland (40)"]),
        ):
            malformed = json.loads(json.dumps(bad_report))
            malformed["holdout_evaluation"]["rajasthan"]["labels"] = bad_labels
            malformed["holdout_evaluation"]["rajasthan"]["label_names"] = bad_names
            with self.assertRaises(ValueError):
                export_region("rajasthan", "Rajasthan", malformed)

        # Malformed geographic_scope, holdout_villages, village entries, and overall_accuracy raise ValueError
        valid_base = json.loads(json.dumps(bad_report))
        valid_base["holdout_evaluation"]["rajasthan"]["label_names"] = ["Tree cover (10)", "Cropland (40)"]

        for bad_geo in (None, [], "Rajasthan", {"holdout_villages": "not-a-list"}, {"holdout_villages": [123]}):
            r = json.loads(json.dumps(valid_base))
            r["geographic_scope"] = bad_geo
            with self.assertRaises(ValueError):
                export_region("rajasthan", "Rajasthan", r)

        for bad_village in (
            {"id": 2, "name": "Kothariya", "state": None, "pixels": 2},
            {"id": 2, "name": "Kothariya", "state": "", "pixels": 2},
            {"id": 2, "name": "Kothariya", "state": "Rajasthan", "pixels": -1},
            {"id": 2, "name": "Kothariya", "state": "Rajasthan", "pixels": 2.5},
            {"id": 2, "name": "Kothariya", "state": "Rajasthan", "pixels": True},
            {"id": 2, "name": "Kothariya", "state": "Rajasthan", "pixels": "2"},
        ):
            r = json.loads(json.dumps(valid_base))
            r["geographic_scope"]["holdout_villages"] = [bad_village]
            with self.assertRaises(ValueError):
                export_region("rajasthan", "Rajasthan", r)

        for bad_acc in (True, False, "1.0", 1.0 + 0j, float("nan"), float("inf"), None):
            r = copy_report = json.loads(json.dumps(valid_base))
            copy_report["holdout_evaluation"]["rajasthan"]["overall_accuracy"] = bad_acc
            with self.assertRaises(ValueError):
                export_region("rajasthan", "Rajasthan", r)


class PredictionThresholdAndOutputValidationTests(SimpleTestCase):
    def _run_predict(self, tmpdir: Path, cal_payload, model_version="hist_gb_9feat_v2", review_threshold=None):
        base_dir = tmpdir / "backend"
        media_dir = base_dir / "media"
        (base_dir / "ml" / "models").mkdir(parents=True, exist_ok=True)
        (base_dir / "ml" / "models" / "rf_lulc.joblib").write_bytes(b"dummy")
        (base_dir / "ml" / "reports").mkdir(parents=True, exist_ok=True)

        if cal_payload is not None:
            cal_path = base_dir / "ml" / "reports" / "calibration_report.json"
            if isinstance(cal_payload, str):
                cal_path.write_text(cal_payload, encoding="utf-8")
            else:
                cal_path.write_text(json.dumps(cal_payload), encoding="utf-8")

        # 3x3 grid:
        # - [0, 0] is invalid SAR (-9999.0) -> pred=0, max_prob=-9999.0, review=255
        # - [0, 1] has ndvi=0.10 (< 0.3) -> pred=10, max_prob=0.60, review=1 when thr=0.65
        # - remaining valid pixels have ndvi=0.45 (>= 0.3) -> pred=40, max_prob=0.70, review=0 when thr=0.65
        vv = np.full((3, 3), -10.0, dtype=np.float32)
        vv[0, 0] = -9999.0
        ndvi = np.full((3, 3), 0.45, dtype=np.float32)
        ndvi[0, 1] = 0.10

        assets = {
            "vv": _write_tif(media_dir / "vv.tif", vv),
            "vh": _write_tif(media_dir / "vh.tif", np.full((3, 3), -16.0)),
            "elevation": _write_tif(media_dir / "el.tif", np.full((3, 3), 200.0)),
            "slope": _write_tif(media_dir / "sl.tif", np.full((3, 3), 2.0)),
            "worldcover": _write_tif(media_dir / "wc.tif", np.full((3, 3), 40), dtype="uint8", nodata=0),
            "ndvi": _write_tif(media_dir / "ndvi.tif", ndvi),
            "ndwi": _write_tif(media_dir / "ndwi.tif", np.full((3, 3), -0.15)),
            "scl": _write_tif(media_dir / "scl.tif", np.full((3, 3), 4), dtype="uint8", nodata=0),
        }

        payload = {
            "model": _DummyModel(),
            "model_version": model_version,
            "feature_names": [
                "VV_db", "VH_db", "SAR_CR",
                "RelElev", "TPI", "Slope",
                "NDVI", "NDWI", "OpticalValid",
            ],
            "optical_imputation_medians": [0.2, -0.1],
        }
        if review_threshold is not None:
            payload["review_threshold"] = review_threshold
        out_path = str(media_dir / "satellite" / "worldcover" / "village_99" / "rf_predicted_lulc.tif")
        village = SimpleNamespace(id=99, name="TestVillage")

        with patch("ml.train_random_forest.__file__", str(base_dir / "ml" / "train_random_forest.py")), \
             patch.object(django_settings, "BASE_DIR", str(base_dir)), \
             patch.object(django_settings, "MEDIA_ROOT", str(media_dir)), \
             patch("ml.train_random_forest.joblib.load", return_value=payload), \
             patch("ml.train_random_forest.find_village_raster_assets", return_value=assets):
            return predict_village_lulc_raster(
                village,
                model_path=str(base_dir / "ml" / "models" / "rf_lulc.joblib"),
                output_path=out_path,
            )

    def test_valid_matching_calibration_report_and_consistent_three_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            out_p = self._run_predict(
                Path(td),
                {"model_version": "hist_gb_9feat_v2", "selected_review_threshold": 0.65},
            )
            out_dir = Path(out_p).parent
            prob_p = out_dir / "rf_max_probability.tif"
            rev_p = out_dir / "rf_review_mask.tif"
            self.assertTrue(os.path.isfile(out_p) and prob_p.is_file() and rev_p.is_file())

            with rasterio.open(out_p) as dp, rasterio.open(prob_p) as dpr, rasterio.open(rev_p) as dr:
                # Identical grid metadata
                self.assertEqual((dp.width, dp.height), (3, 3))
                self.assertEqual((dpr.width, dpr.height), (dp.width, dp.height))
                self.assertEqual((dr.width, dr.height), (dp.width, dp.height))
                self.assertEqual(dp.crs, dpr.crs)
                self.assertEqual(dp.crs, dr.crs)
                self.assertEqual(dp.transform, dpr.transform)
                self.assertEqual(dp.transform, dr.transform)

                # Expected dtypes & NoData metadata
                self.assertEqual(dp.dtypes[0], "uint8")
                self.assertEqual(dpr.dtypes[0], "float32")
                self.assertEqual(dr.dtypes[0], "uint8")
                self.assertEqual(dp.nodata, 0)
                self.assertEqual(dpr.nodata, -9999.0)
                self.assertEqual(dr.nodata, 255)

                # Pixel values & documented semantics
                pred_arr = dp.read(1)
                prob_arr = dpr.read(1)
                rev_arr = dr.read(1)

                # [0,0] invalid SAR -> NoData across all 3 rasters
                self.assertEqual(pred_arr[0, 0], 0)
                self.assertEqual(prob_arr[0, 0], -9999.0)
                self.assertEqual(rev_arr[0, 0], 255)

                # [0,1] low confidence (0.60 < 0.65) -> review=1
                self.assertEqual(pred_arr[0, 1], 10)
                self.assertAlmostEqual(float(prob_arr[0, 1]), 0.60, places=5)
                self.assertEqual(rev_arr[0, 1], 1)

                # [1,1] accepted confidence (0.70 >= 0.65) -> review=0
                self.assertEqual(pred_arr[1, 1], 40)
                self.assertAlmostEqual(float(prob_arr[1, 1]), 0.70, places=5)
                self.assertEqual(rev_arr[1, 1], 0)

                self.assertEqual(dp.tags().get("UNCERTAINTY_THRESHOLD"), "0.65")
                self.assertIn("NOT verified accuracy", dpr.tags().get("VARIABLE", ""))

    def test_invalid_or_stale_calibration_reports_fall_back_with_warning_and_missing_falls_back(self):
        bad_cases = [
            {"model_version": "old_rf_v1", "selected_review_threshold": 0.80},
            "{invalid json",
            {"model_version": "hist_gb_9feat_v2"},
            {"model_version": "hist_gb_9feat_v2", "selected_review_threshold": True},
            {"model_version": "hist_gb_9feat_v2", "selected_review_threshold": "0.65"},
            {"model_version": "hist_gb_9feat_v2", "selected_review_threshold": -0.10},
            {"model_version": "hist_gb_9feat_v2", "selected_review_threshold": 1.25},
            '{"model_version": "hist_gb_9feat_v2", "selected_review_threshold": NaN}',
            '{"model_version": "hist_gb_9feat_v2", "selected_review_threshold": Infinity}',
            '{"model_version": "hist_gb_9feat_v2", "selected_review_threshold": -Infinity}',
        ]
        for case in bad_cases:
            with tempfile.TemporaryDirectory() as td:
                with self.assertLogs("ml.train_rf", level="WARNING") as cm:
                    out_p = self._run_predict(Path(td), case)
                self.assertTrue(any("0.55" in msg for msg in cm.output))
                with rasterio.open(out_p) as dp:
                    self.assertEqual(dp.tags().get("UNCERTAINTY_THRESHOLD"), "0.55")

        # Missing calibration_report.json also falls back cleanly to 0.55
        with tempfile.TemporaryDirectory() as td:
            out_p = self._run_predict(Path(td), None)
            with rasterio.open(out_p) as dp:
                self.assertEqual(dp.tags().get("UNCERTAINTY_THRESHOLD"), "0.55")

        # Missing or empty model_version in payload enforces hard 0.55 fallback
        # regardless of payload.review_threshold or calibration_report.json
        for bad_ver in (None, "", "   "):
            with tempfile.TemporaryDirectory() as td:
                with self.assertLogs("ml.train_rf", level="WARNING") as cm:
                    out_p = self._run_predict(
                        Path(td),
                        {"model_version": "hist_gb_9feat_v2", "selected_review_threshold": 0.75},
                        model_version=bad_ver,
                        review_threshold=0.85,
                    )
                self.assertTrue(any("model_version" in msg and "0.55" in msg for msg in cm.output))
                with rasterio.open(out_p) as dp:
                    self.assertEqual(dp.tags().get("UNCERTAINTY_THRESHOLD"), "0.55")

    def test_atomic_write_geotiff_group_rejects_invalid_output_before_publishing_any_destination(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            p1 = tmp / "out1.tif"
            p2 = tmp / "out2.tif"
            sentinel = np.full((2, 2), 7, dtype=np.uint8)
            _write_tif(p1, sentinel, dtype="uint8", nodata=0)
            orig_bytes = p1.read_bytes()

            good_meta = {
                "driver": "GTiff",
                "height": 2,
                "width": 2,
                "count": 1,
                "dtype": "uint8",
                "crs": "EPSG:32643",
                "transform": from_origin(500000.0, 2800000.0, 10.0, 10.0),
                "nodata": 0,
            }
            bad_meta_no_crs = {**good_meta, "crs": None}

            with self.assertRaises(ValueError):
                atomic_write_geotiff_group(
                    [
                        {"target_path": str(p1), "data": np.full((2, 2), 9, dtype=np.uint8), "meta": good_meta},
                        {"target_path": str(p2), "data": np.full((2, 2), 5, dtype=np.uint8), "meta": bad_meta_no_crs},
                    ],
                    require_crs=True,
                )

            # Neither destination was published/overwritten, and no temp files remain
            self.assertEqual(p1.read_bytes(), orig_bytes)
            self.assertFalse(p2.exists())
            leftovers = [f for f in tmp.iterdir() if f.name.startswith(".tmp_")]
            self.assertEqual(leftovers, [])
