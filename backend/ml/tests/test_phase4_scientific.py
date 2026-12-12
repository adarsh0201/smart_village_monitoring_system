import datetime
import json
import os
import tempfile
import unittest

import joblib
import numpy as np
import rasterio
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.test import TestCase
from django.utils import timezone
from rasterio.transform import from_origin
import shapely.geometry

from change_detection.views import analyze_village_change_and_disagreement
from ml.evaluate_models import GENERALIZED_FEATURE_NAMES
from satellite.models import MonitoringRun, SatelliteScene, SpectralIndex
from satellite.services.monitoring import monitor_single_village
from villages.models import RegistryImportLog, Village
from villages.services.area import (
    calculate_geometry_area_hectares,
    get_raster_pixel_area_hectares,
)
from villages.services.registry import import_village_records


class Phase4ScientificTests(TestCase):
    def test_area_calculation_rejects_degrees_and_matches_known_utm_and_equal_area(self):
        with self.assertRaises(ValueError):
            get_raster_pixel_area_hectares("EPSG:4326", from_origin(75.0, 25.0, 0.0001, 0.0001))

        px_ha = get_raster_pixel_area_hectares("EPSG:32645", from_origin(500000, 2800000, 10, 10))
        self.assertAlmostEqual(px_ha, 0.01, places=6)

        # 0.01 deg x 0.01 deg box near equator (~1.11 km x 1.11 km -> ~123 ha)
        box = shapely.geometry.box(0.0, 0.0, 0.01, 0.01)
        res = calculate_geometry_area_hectares(box)
        self.assertEqual(res["method"], "EPSG:6933")
        self.assertTrue(120.0 < res["area_hectares"] < 126.0)

    def test_change_detection_identical_synthetic_and_season_warnings(self):
        from django.conf import settings

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v = Village.objects.create(
                    name="__TestChangeVillage__",
                    district="TestDist",
                    state="Uttar Pradesh",
                    location=Point(83.8, 25.5, srid=4326),
                )
                t10 = from_origin(500000, 2800000, 10, 10)
                idx_dir = os.path.join(tmp, "idx")
                os.makedirs(idx_dir, exist_ok=True)

                arr1 = np.full((5, 5), 0.2, dtype=np.float32)
                arr1[0, 0] = np.nan  # excluded nodata
                arr2_same = arr1.copy()
                arr2_changed = arr1.copy()
                arr2_changed[2:4, 0:5] = 0.55  # 10 pixels (+0.35 -> 0.10 ha gain)

                def write_idx(fname, arr):
                    p = os.path.join(idx_dir, fname)
                    with rasterio.open(
                        p, "w", driver="GTiff", height=5, width=5, count=1,
                        dtype="float32", crs="EPSG:32645", transform=t10, nodata=-9999.0
                    ) as d:
                        out = arr.copy()
                        out[~np.isfinite(out)] = -9999.0
                        d.write(out, 1)
                    return os.path.relpath(p, tmp)

                s1 = SatelliteScene.objects.create(
                    village=v, scene_id="S2A_TEST_T1",
                    acquisition_date=timezone.make_aware(datetime.datetime(2026, 1, 1)),
                    cloud_cover=0.0, status="completed", collection="sentinel-2-l2a",
                )
                s2 = SatelliteScene.objects.create(
                    village=v, scene_id="S2A_TEST_T2",
                    acquisition_date=timezone.make_aware(datetime.datetime(2026, 4, 15)),  # > 60d apart
                    cloud_cover=0.0, status="completed", collection="sentinel-2-l2a",
                )
                p1 = write_idx("t1.tif", arr1)
                p2_same = write_idx("t2_same.tif", arr2_same)
                p2_chg = write_idx("t2_chg.tif", arr2_changed)

                SpectralIndex.objects.create(scene=s1, index_type="NDVI", file_path=p1, crs="EPSG:32645", mean=0.2, status="completed")
                i2 = SpectralIndex.objects.create(scene=s2, index_type="NDVI", file_path=p2_same, crs="EPSG:32645", mean=0.2, status="completed")

                res_same = analyze_village_change_and_disagreement(v)
                otc_same = res_same["observed_temporal_change"]
                self.assertTrue(otc_same["available"])
                self.assertAlmostEqual(otc_same["ndvi_abs_delta"], 0.0, places=4)
                self.assertEqual(otc_same["vegetation_gain_hectares"], 0.0)
                self.assertEqual(otc_same["excluded_pixels"], 1)
                self.assertFalse(otc_same["season_comparable"])
                self.assertTrue(any("Season mismatch" in w for w in res_same["warnings"]))

                i2.file_path = p2_chg
                i2.save()
                res_chg = analyze_village_change_and_disagreement(v)
                self.assertAlmostEqual(res_chg["observed_temporal_change"]["vegetation_gain_hectares"], 0.10, places=2)
                self.assertEqual(res_chg["reference_classification_disagreement"]["output_type"], "reference_classification_disagreement")
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_registry_import_logs_missing_codes_and_invalid_geometry(self):
        res = import_village_records(
            [
                {
                    "name": "__TestRegVillage__",
                    "district": "TestDist",
                    "state": "Uttar Pradesh",
                    "latitude": 25.5,
                    "longitude": 83.8,
                },
                {
                    "name": "__InvalidGeom__",
                    "district": "TestDist",
                    "state": "Uttar Pradesh",
                    "boundary": "NOT_A_GEOMETRY",
                },
            ],
            target_state="Uttar Pradesh",
            source_organization="TestOrg",
            dataset_name="test_fixture",
        )
        self.assertEqual(res["created"], 1)
        self.assertEqual(res["skipped"], 1)
        self.assertEqual(res["missing_lgd_codes"], 2)
        self.assertTrue(RegistryImportLog.objects.filter(pk=res["import_log_id"]).exists())

    def test_monitoring_run_records_failure_when_rasters_missing(self):
        import ml.train_random_forest as trf
        from django.conf import settings

        with tempfile.TemporaryDirectory() as tmp:
            orig_fn = trf.get_base_and_media_dirs
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v = Village.objects.create(
                    id=99999,
                    name="__TestFailMonitor__",
                    district="TestDist",
                    state="Uttar Pradesh",
                    location=Point(83.8, 25.5, srid=4326),
                )
                res = monitor_single_village(v, acquire_optical=False, run_prediction=True)
                self.assertEqual(res["status"], "failed")
                run = MonitoringRun.objects.filter(village=v, run_id=res["run_id"]).first()
                self.assertIsNotNone(run)
                self.assertEqual(run.status, "failed")
                self.assertTrue(len(run.error_details) > 0)
            finally:
                trf.get_base_and_media_dirs = orig_fn

    def test_promoted_model_schema_and_validation_report_exist(self):
        from django.conf import settings

        model_path = os.path.join(settings.BASE_DIR, "ml", "models", "rf_lulc.joblib")
        payload = joblib.load(model_path)
        self.assertEqual(payload["feature_names"], GENERALIZED_FEATURE_NAMES)

        rep_path = os.path.join(settings.BASE_DIR, "ml", "reports", "phase4_model_validation_report.json")
        self.assertTrue(os.path.isfile(rep_path))
        with open(rep_path, "r", encoding="utf-8") as f:
            rep = json.load(f)
        self.assertTrue(rep["schema_verified"])
        self.assertIn("brier_score_multiclass", rep["uncertainty_and_calibration"]["calibration_metrics"])
