import json
import os
import tempfile
import unittest
from types import SimpleNamespace

import joblib
import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import Resampling
from sklearn.ensemble import RandomForestClassifier

from ml.train_random_forest import (
    FEATURE_NAMES,
    build_optical_valid_mask,
    impute_optical_features,
    predict_village_lulc_raster,
)
from satellite.services.indices import (
    calculate_ndvi,
    calculate_ndwi,
    resample_to_reference,
)
from satellite.services.quality import (
    assess_scl_quality,
    build_optical_temporal_composite,
    build_scl_quality_mask,
)


class Sentinel2CloudMaskTests(unittest.TestCase):
    def test_cloud_shadow_and_invalid_scl_classes_are_rejected(self):
        scl = np.array([4, 0, 1, 3, 7, 8, 9, 10, 11], dtype=np.uint8)
        ndvi = np.full(scl.shape, 0.4, dtype=np.float32)
        ndwi = np.full(scl.shape, 0.1, dtype=np.float32)

        valid = build_optical_valid_mask(scl, ndvi, ndwi)

        np.testing.assert_array_equal(
            valid,
            np.array([True, False, False, False, False, False, False, False, True]),
        )

    def test_non_finite_and_out_of_range_indices_are_rejected(self):
        scl = np.full(4, 4, dtype=np.uint8)
        ndvi = np.array([0.3, np.nan, 1.2, -0.5], dtype=np.float32)
        ndwi = np.array([0.2, 0.1, 0.1, np.inf], dtype=np.float32)

        valid = build_optical_valid_mask(scl, ndvi, ndwi)

        np.testing.assert_array_equal(valid, np.array([True, False, False, False]))

    def test_mask_requires_matching_array_shapes(self):
        with self.assertRaises(ValueError):
            build_optical_valid_mask(
                np.array([4, 4]), np.array([0.2]), np.array([0.1, 0.2])
            )

    def test_imputation_uses_supplied_training_medians_and_keeps_validity_flag(self):
        features = np.array(
            [
                [-10, -15, 100, 2, 0.2, 0.1, 1],
                [-11, -16, 101, 3, np.nan, np.nan, 0],
                [-12, -17, 102, 4, 0.8, 0.3, 1],
            ],
            dtype=np.float32,
        )

        result, medians = impute_optical_features(features, medians=[0.25, 0.15])

        self.assertEqual(result.shape[1], len(FEATURE_NAMES))
        self.assertEqual(len(medians), 2)
        self.assertAlmostEqual(medians[0], 0.25)
        self.assertAlmostEqual(medians[1], 0.15)
        self.assertAlmostEqual(float(result[1, 4]), 0.25)
        self.assertAlmostEqual(float(result[1, 5]), 0.15)
        self.assertEqual(float(result[1, 6]), 0.0)
        self.assertTrue(np.isfinite(result).all())

    def test_empty_clear_optical_sample_uses_neutral_fallback(self):
        features = np.array([[0, 0, 1, 1, np.nan, np.nan, 0]], dtype=np.float32)

        result, medians = impute_optical_features(features)

        self.assertEqual(medians, [0.0, 0.0])
        self.assertTrue(np.isfinite(result).all())

    def test_dark_area_and_water_preserved_while_cloud_buffer_dilates_clouds_only(self):
        scl = np.full((5, 5), 4, dtype=np.uint8)
        scl[2, 2] = 9  # High-probability cloud at center
        scl[0, 0] = 6  # Water corner
        scl[0, 4] = 2  # Dark area corner

        unbuffered = build_scl_quality_mask(scl, cloud_buffer_pixels=0)
        buffered = build_scl_quality_mask(scl, cloud_buffer_pixels=1)

        self.assertFalse(unbuffered[0, 0])
        self.assertFalse(unbuffered[0, 4])
        self.assertTrue(buffered[2, 2])
        self.assertTrue(buffered[1, 2])
        self.assertTrue(buffered[2, 1])
        self.assertFalse(buffered[0, 0])
        self.assertFalse(buffered[0, 4])

    def test_assess_scl_quality_distinguishes_partial_and_insufficient_coverage(self):
        scl_partial = np.array([[4, 4, 8, 9], [5, 3, 6, 0]], dtype=np.uint8)
        q_partial = assess_scl_quality(scl_partial)
        self.assertEqual(q_partial["total_aoi_pixels"], 8)
        self.assertEqual(q_partial["valid_pixels"], 4)
        self.assertEqual(q_partial["cloud_pixels"], 2)
        self.assertEqual(q_partial["cloud_shadow_pixels"], 1)
        self.assertEqual(q_partial["nodata_pixels"], 1)
        self.assertEqual(q_partial["quality_status"], "partially_cloudy")

        scl_cloudy = np.full((4, 4), 9, dtype=np.uint8)
        q_cloudy = assess_scl_quality(scl_cloudy)
        self.assertEqual(q_cloudy["valid_optical_coverage_pct"], 0.0)
        self.assertEqual(q_cloudy["quality_status"], "optical_insufficient")

    def test_indices_division_by_zero_and_range_clamping(self):
        b08 = np.array([[0.0, 0.4, 0.1]], dtype=np.float32)
        b04 = np.array([[0.0, 0.1, 0.5]], dtype=np.float32)
        b03 = np.array([[0.0, 0.3, 0.2]], dtype=np.float32)

        ndvi = calculate_ndvi(b08, b04)
        ndwi = calculate_ndwi(b03, b08)

        self.assertTrue(np.isnan(ndvi[0, 0]))
        self.assertTrue(np.isnan(ndwi[0, 0]))
        self.assertTrue(np.all((ndvi[:, 1:] >= -1.0) & (ndvi[:, 1:] <= 1.0)))
        self.assertTrue(np.all((ndwi[:, 1:] >= -1.0) & (ndwi[:, 1:] <= 1.0)))

    def test_resample_to_reference_preserves_nan_nodata_without_bleeding(self):
        src = np.array([[0.5, 0.5], [np.nan, np.nan]], dtype=np.float32)
        src_t = from_origin(500000, 2800000, 20, 20)
        dst_t = from_origin(500000, 2800000, 10, 10)
        out = resample_to_reference(
            src,
            src_t,
            "EPSG:32645",
            (4, 4),
            dst_t,
            "EPSG:32645",
            resampling_method=Resampling.bilinear,
            src_nodata=np.nan,
            dst_nodata=np.nan,
        )
        valid_vals = out[np.isfinite(out)]
        self.assertTrue(valid_vals.size > 0)
        self.assertTrue(np.all((valid_vals >= 0.49) & (valid_vals <= 0.51)))

    def test_temporal_composite_fills_cloudy_pixels_and_records_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            t10 = from_origin(500000, 2800000, 10, 10)
            t20 = from_origin(500000, 2800000, 20, 20)
            ref_path = os.path.join(tmp, "ref.tif")
            with rasterio.open(
                ref_path, "w", driver="GTiff", height=4, width=4, count=1,
                dtype="float32", crs="EPSG:32645", transform=t10, nodata=-9999.0
            ) as dst:
                dst.write(np.full((4, 4), 50.0, dtype=np.float32), 1)

            def write_scene(name, b8_val, b4_val, b3_val, scl_arr):
                sdir = os.path.join(tmp, name)
                os.makedirs(sdir, exist_ok=True)
                for bname, val in [("B08.tif", b8_val), ("B04.tif", b4_val), ("B03.tif", b3_val)]:
                    with rasterio.open(
                        os.path.join(sdir, bname), "w", driver="GTiff", height=4, width=4, count=1,
                        dtype="uint16", crs="EPSG:32645", transform=t10, nodata=0
                    ) as d:
                        d.write(np.full((4, 4), val, dtype=np.uint16), 1)
                with rasterio.open(
                    os.path.join(sdir, "SCL.tif"), "w", driver="GTiff", height=2, width=2, count=1,
                    dtype="uint8", crs="EPSG:32645", transform=t20, nodata=0
                ) as d:
                    d.write(scl_arr, 1)
                return sdir

            scl1 = np.array([[4, 9], [4, 4]], dtype=np.uint8)  # top-right quadrant cloudy
            scl2 = np.array([[4, 4], [4, 4]], dtype=np.uint8)  # all clear
            s1 = write_scene("S2A_44RQP_20240315_0_L2A", 3000, 1000, 1500, scl1)
            s2 = write_scene("S2A_44RQP_20240325_0_L2A", 3000, 1000, 1500, scl2)

            out_dir = os.path.join(tmp, "optical")
            res = build_optical_temporal_composite([s1, s2], ref_path, out_dir, force=True)

            with rasterio.open(res["ndvi"]) as ds:
                ndvi = ds.read(1)
            with rasterio.open(res["obs_count"]) as ds:
                obs = ds.read(1)
            with open(res["provenance"], "r", encoding="utf-8") as f:
                prov = json.load(f)

            self.assertTrue(np.all(np.isfinite(ndvi)))
            self.assertEqual(int(obs[0, 3]), 1)  # filled from clear scene 2
            self.assertEqual(int(obs[0, 0]), 2)  # observed in both
            self.assertEqual(prov["selection_method"], "temporal_median_composite")
            self.assertEqual(prov["overall_optical_coverage_pct"], 100.0)

    def test_incompatible_6feature_model_rejected_and_sar_only_fallback_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            t10 = from_origin(500000, 2800000, 10, 10)
            media = os.path.join(tmp, "media")
            for sub in ["dem/village_99", "sar/village_99/S1", "worldcover/village_99"]:
                os.makedirs(os.path.join(media, "satellite", sub), exist_ok=True)

            def write_tif(rel, arr, dtype="float32", nodata=-9999.0):
                p = os.path.join(media, "satellite", rel)
                with rasterio.open(
                    p, "w", driver="GTiff", height=4, width=4, count=1,
                    dtype=dtype, crs="EPSG:32645", transform=t10, nodata=nodata
                ) as d:
                    d.write(arr, 1)

            write_tif("dem/village_99/elevation_aligned.tif", np.full((4, 4), 60.0, dtype=np.float32))
            write_tif("dem/village_99/slope_aligned.tif", np.full((4, 4), 2.0, dtype=np.float32))
            write_tif("sar/village_99/S1/VV_db.tif", np.full((4, 4), -10.0, dtype=np.float32))
            write_tif("sar/village_99/S1/VH_db.tif", np.full((4, 4), -16.0, dtype=np.float32))
            write_tif("worldcover/village_99/worldcover_aligned.tif", np.full((4, 4), 40, dtype=np.uint8), "uint8", 0)

            old_model_path = os.path.join(tmp, "old.joblib")
            joblib.dump({"model": None, "feature_names": ["VV_db", "VH_db", "Elevation", "Slope", "NDVI", "NDWI"]}, old_model_path)
            v = SimpleNamespace(id=99, name="TestVillage", district="Test", state="UP")

            with self.assertRaises(ValueError):
                predict_village_lulc_raster(v, model_path=old_model_path)

            # Train a tiny 7-feature model and verify SAR-only fallback when optical files are absent
            rf = RandomForestClassifier(n_estimators=5, random_state=42)
            X_tr = np.array([
                [-10, -16, 60, 2, 0.5, -0.2, 1],
                [-18, -24, 55, 0.5, -0.1, 0.4, 1],
                [-11, -17, 62, 3, 0.0, 0.0, 0],
            ], dtype=np.float32)
            y_tr = np.array([40, 80, 40], dtype=np.uint8)
            rf.fit(X_tr, y_tr)

            new_model_path = os.path.join(tmp, "new.joblib")
            joblib.dump({
                "model": rf,
                "feature_names": FEATURE_NAMES,
                "optical_imputation_medians": [0.2, -0.1],
            }, new_model_path)

            # Patch get_base_and_media_dirs temporarily via monkeypatch
            import ml.train_random_forest as trf
            orig_fn = trf.get_base_and_media_dirs
            trf.get_base_and_media_dirs = lambda: (tmp, media)
            try:
                out_tif = predict_village_lulc_raster(v, model_path=new_model_path)
                with rasterio.open(out_tif) as ds:
                    pred = ds.read(1)
                    tags = ds.tags()
                self.assertEqual(tags.get("PREDICTION_MODE"), "sar_only_prediction")
                self.assertTrue(np.all(pred == 40))
            finally:
                trf.get_base_and_media_dirs = orig_fn

    def test_multivillage_sampling_and_evaluation_metrics(self):
        from ml.train_multivillage import evaluate_predictions, sample_village_pixels

        X = np.arange(200 * 7, dtype=np.float32).reshape(200, 7)
        y = np.array([40] * 150 + [50] * 50, dtype=np.uint8)
        Xs, ys = sample_village_pixels(X, y, max_samples=40, random_state=42)
        self.assertLessEqual(len(ys), 40)
        self.assertEqual(set(np.unique(ys)), {40, 50})

        metrics = evaluate_predictions(np.array([40, 40, 50, 50]), np.array([40, 50, 50, 50]))
        self.assertEqual(metrics["accuracy"], 0.75)
        self.assertIn("macro_f1", metrics)
        self.assertIn("weighted_f1", metrics)
        self.assertIn("confusion_matrix", metrics)

    def test_api_quality_summary_distinguishes_unavailable_and_sar_only(self):
        from django.conf import settings
        from villages.views import build_village_data_quality_summary

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                dq_unavail = build_village_data_quality_summary(999, lulc_available=False)
                self.assertEqual(dq_unavail["status_code"], "prediction_unavailable")
                self.assertFalse(dq_unavail["ndvi_available"])

                sar_dir = os.path.join(tmp, "satellite", "sar", "village_999", "S1")
                os.makedirs(sar_dir, exist_ok=True)
                open(os.path.join(sar_dir, "VV_db.tif"), "wb").close()
                open(os.path.join(sar_dir, "VH_db.tif"), "wb").close()

                dq_sar = build_village_data_quality_summary(999, lulc_available=True, is_rf_model=True)
                self.assertEqual(dq_sar["status_code"], "sar_only_prediction")
                self.assertTrue(dq_sar["sar_available"])
                self.assertFalse(dq_sar["ndvi_available"])
            finally:
                settings.MEDIA_ROOT = orig_media


if __name__ == "__main__":
    unittest.main()
