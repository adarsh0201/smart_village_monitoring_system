import datetime
import json
import os
import tempfile
import unittest

import joblib
import numpy as np
import rasterio
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rasterio.transform import from_origin
import shapely.geometry

from change_detection.views import (
    analyze_village_change_and_disagreement,
    compare_categorical_lulc_rasters,
)
from ml.evaluate_models import GENERALIZED_FEATURE_NAMES
from satellite.models import MonitoringRun, SatelliteScene, SpectralIndex
from satellite.services.monitoring import monitor_single_village
from villages.models import RegistryImportLog, Village
from villages.services.area import (
    calculate_geometry_area_hectares,
    calculate_raster_area_summary,
    get_raster_pixel_area_hectares,
)
from villages.services.registry import (
    coerce_multipolygon,
    detect_duplicate_candidate,
    import_village_records,
    reconcile_registry_statuses,
    rollback_registry_statuses,
)


class Phase4ScientificTests(TestCase):
    def test_area_calculation_rejects_degrees_and_matches_known_utm_and_equal_area(self):
        from django.conf import settings
        from rest_framework.test import APIClient

        # 1. Reject geographic (degree) and missing CRSs in production raster area utilities
        deg_transform = from_origin(75.0, 25.0, 0.0001, 0.0001)
        for bad_crs in ("EPSG:4326", "EPSG:4269", None):
            with self.assertRaises(ValueError):
                get_raster_pixel_area_hectares(bad_crs, deg_transform)
            with self.assertRaises(ValueError):
                calculate_raster_area_summary(100, bad_crs, deg_transform)

        # 2. Projected 10 m UTM raster: 100 px = 1 ha = 0.01 km^2, 500 px = 5 ha = 0.05 km^2
        utm_transform = from_origin(500000, 2800000, 10, 10)
        px_ha = get_raster_pixel_area_hectares("EPSG:32645", utm_transform)
        self.assertAlmostEqual(px_ha, 0.01, places=6)

        sum_100 = calculate_raster_area_summary(100, "EPSG:32645", utm_transform)
        self.assertEqual(sum_100["area_hectares"], 1.0)
        self.assertEqual(sum_100["area_sq_km"], 0.01)

        sum_500 = calculate_raster_area_summary(500, "EPSG:32645", utm_transform)
        self.assertEqual(sum_500["area_hectares"], 5.0)
        self.assertEqual(sum_500["area_sq_km"], 0.05)

        # 3. Known synthetic projected geometries -> EPSG:6933 equal-area check
        poly_1ha = shapely.geometry.box(500000.0, 2800000.0, 500100.0, 2800100.0)  # 100 m x 100 m = 1 ha
        g_1ha = calculate_geometry_area_hectares(poly_1ha, source_crs="EPSG:32645")
        self.assertEqual(g_1ha["method"], "EPSG:6933")
        self.assertAlmostEqual(g_1ha["area_hectares"], 1.0, places=2)
        self.assertAlmostEqual(g_1ha["area_sq_km"], 0.01, places=4)

        poly_5ha = shapely.geometry.box(500000.0, 2800000.0, 500500.0, 2800100.0)  # 500 m x 100 m = 5 ha
        g_5ha = calculate_geometry_area_hectares(poly_5ha, source_crs="EPSG:32645")
        self.assertAlmostEqual(g_5ha["area_hectares"], 5.0, places=2)
        self.assertAlmostEqual(g_5ha["area_sq_km"], 0.05, places=4)

        # 0.01 deg x 0.01 deg WGS84 box near equator (~1.11 km x 1.11 km -> ~123 ha, NOT 0.0001 deg^2)
        box = shapely.geometry.box(0.0, 0.0, 0.01, 0.01)
        res = calculate_geometry_area_hectares(box)
        self.assertEqual(res["method"], "EPSG:6933")
        self.assertTrue(120.0 < res["area_hectares"] < 126.0)
        self.assertAlmostEqual(res["area_sq_km"], res["area_hectares"] / 100.0, places=5)

        # 4. End-to-end check on real 10 m GeoTIFFs through production APIs and comparison helper
        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v = Village.objects.create(
                    name="__TestAreaVillage__",
                    district="TestDist",
                    state="Uttar Pradesh",
                    location=Point(83.8, 25.5, srid=4326),
                )
                wc_dir = os.path.join(tmp, "satellite", "worldcover", f"village_{v.id}")
                os.makedirs(wc_dir, exist_ok=True)
                pred_p = os.path.join(wc_dir, "rf_predicted_lulc.tif")
                wc_p = os.path.join(wc_dir, "worldcover_aligned.tif")

                # 25 x 24 = 600 grid pixels: 500 valid (100 Cropland = 1 ha, 400 Tree = 4 ha) + 100 NoData (0)
                arr = np.zeros((25, 24), dtype=np.uint8)
                arr[:5, :20] = 40   # 100 pixels -> 1.0 ha
                arr[5:25, :20] = 10  # 400 pixels -> 4.0 ha (total 500 valid -> 5.0 ha, 100 NoData -> 1.0 ha)
                for p in (pred_p, wc_p):
                    with rasterio.open(
                        p, "w", driver="GTiff", height=25, width=24, count=1,
                        dtype="uint8", crs="EPSG:32645", transform=utm_transform, nodata=0,
                    ) as dst:
                        dst.write(arr, 1)

                cmp_res = compare_categorical_lulc_rasters(wc_p, pred_p)
                self.assertEqual(cmp_res["unchanged_area_hectares"], 5.0)
                self.assertEqual(cmp_res["excluded_nodata_area_hectares"], 1.0)

                client = APIClient()
                lulc_resp = client.get(f"/api/villages/{v.id}/analytics/")
                self.assertEqual(lulc_resp.status_code, 200)
                lulc_api = lulc_resp.json()
                self.assertEqual(lulc_api["total_area_hectares"], 5.0)
                by_cls = {r["class_id"]: r["hectares"] for r in lulc_api["breakdown"]}
                self.assertEqual(by_cls[40], 1.0)
                self.assertEqual(by_cls[10], 4.0)

                rep_resp = client.get(f"/api/reports/villages/{v.id}/")
                self.assertEqual(rep_resp.status_code, 200)
                rep_api = rep_resp.json()
                rep_by_cls = {r["class_id"]: r["hectares"] for r in rep_api["domains"]["lulc"]["breakdown"]}
                self.assertEqual(rep_by_cls[40], 1.0)
                self.assertEqual(rep_by_cls[10], 4.0)

                # Overwrite with a geographic (EPSG:4326) raster: production view must reject degree coordinates
                with rasterio.open(
                    pred_p, "w", driver="GTiff", height=25, width=24, count=1,
                    dtype="uint8", crs="EPSG:4326", transform=deg_transform, nodata=0,
                ) as dst:
                    dst.write(arr, 1)
                bad_resp = client.get(f"/api/villages/{v.id}/analytics/")
                self.assertEqual(bad_resp.status_code, 500)
                self.assertIn("geographic", bad_resp.json()["error"].lower())
            finally:
                settings.MEDIA_ROOT = orig_media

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

    def test_identical_period_a_and_b_ndvi_ndwi_lulc_zero_change_and_nodata_excluded(self):
        """Identical Period A/B NDVI, NDWI, and LULC rasters produce zero diff, transitions, and changed area while excluding NoData."""
        from django.conf import settings
        from rest_framework.test import APIClient

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v = Village.objects.create(
                    name="__TestZeroChangeIdentical__",
                    district="TestDist",
                    state="Uttar Pradesh",
                    location=Point(83.8, 25.5, srid=4326),
                )
                t10 = from_origin(500000, 2800000, 10, 10)  # 0.01 ha per pixel

                # 6x6 NDVI with 4 NoData (-9999.0 / NaN) -> 32 valid pixels
                ndvi_arr = np.linspace(0.10, 0.80, 36, dtype=np.float32).reshape(6, 6)
                ndvi_arr[0, 0:2] = np.nan
                ndvi_arr[5, 4:6] = -9999.0

                # 6x6 NDWI with 5 NoData (-9999.0 / NaN) -> 31 valid pixels
                ndwi_arr = np.linspace(-0.70, 0.25, 36, dtype=np.float32).reshape(6, 6)
                ndwi_arr[0, 0:3] = np.nan
                ndwi_arr[4, 4:6] = -9999.0

                # 6x6 multi-class LULC with 6 NoData (0) pixels -> 30 valid pixels (0.30 ha)
                lulc_arr = np.full((6, 6), 40, dtype=np.uint8)
                lulc_arr[0:2, 0:2] = 10
                lulc_arr[2:4, 2:4] = 50
                lulc_arr[4, 0:3] = 80
                lulc_arr[5, :] = 0  # 6 NoData pixels

                idx_dir = os.path.join(tmp, "idx")
                wc_dir = os.path.join(tmp, "satellite", "worldcover", f"village_{v.id}")
                os.makedirs(idx_dir, exist_ok=True)
                os.makedirs(wc_dir, exist_ok=True)

                def write_float(name, arr):
                    p = os.path.join(idx_dir, name)
                    with rasterio.open(
                        p, "w", driver="GTiff", height=6, width=6, count=1,
                        dtype="float32", crs="EPSG:32645", transform=t10, nodata=-9999.0,
                    ) as dst:
                        out = arr.copy()
                        out[~np.isfinite(out)] = -9999.0
                        dst.write(out, 1)
                    return os.path.relpath(p, tmp)

                def write_lulc(path, arr):
                    with rasterio.open(
                        path, "w", driver="GTiff", height=6, width=6, count=1,
                        dtype="uint8", crs="EPSG:32645", transform=t10, nodata=0,
                    ) as dst:
                        dst.write(arr, 1)
                        dst.update_tags(MODEL="hist_gb_9feat_v2", PREDICTION_MODE="multi_modal")

                ndvi_a = write_float("ndvi_a.tif", ndvi_arr)
                ndvi_b = write_float("ndvi_b.tif", ndvi_arr)
                ndwi_a = write_float("ndwi_a.tif", ndwi_arr)
                ndwi_b = write_float("ndwi_b.tif", ndwi_arr)

                lulc_t1_p = os.path.join(wc_dir, "rf_predicted_lulc_t1.tif")
                lulc_t2_p = os.path.join(wc_dir, "rf_predicted_lulc.tif")
                wc_ref_p = os.path.join(wc_dir, "worldcover_aligned.tif")
                write_lulc(lulc_t1_p, lulc_arr)
                write_lulc(lulc_t2_p, lulc_arr)
                write_lulc(wc_ref_p, lulc_arr)

                s1 = SatelliteScene.objects.create(
                    village=v, scene_id="S2A_SYNTH_A",
                    acquisition_date=timezone.make_aware(datetime.datetime(2026, 2, 1)),
                    cloud_cover=0.0, status="completed", collection="sentinel-2-l2a",
                )
                s2 = SatelliteScene.objects.create(
                    village=v, scene_id="S2A_SYNTH_B",
                    acquisition_date=timezone.make_aware(datetime.datetime(2026, 2, 16)),  # 15d -> season comparable
                    cloud_cover=0.0, status="completed", collection="sentinel-2-l2a",
                )
                SpectralIndex.objects.create(scene=s1, index_type="NDVI", file_path=ndvi_a, crs="EPSG:32645", mean=0.45, status="completed")
                SpectralIndex.objects.create(scene=s2, index_type="NDVI", file_path=ndvi_b, crs="EPSG:32645", mean=0.45, status="completed")
                SpectralIndex.objects.create(scene=s1, index_type="NDWI", file_path=ndwi_a, crs="EPSG:32645", mean=-0.22, status="completed")
                SpectralIndex.objects.create(scene=s2, index_type="NDWI", file_path=ndwi_b, crs="EPSG:32645", mean=-0.22, status="completed")

                # Execute production API & direct helper functions
                res_fn = analyze_village_change_and_disagreement(v)
                res_api = APIClient().get(f"/api/change-detection/villages/{v.id}/").json()
                cmp_direct = compare_categorical_lulc_rasters(lulc_t1_p, lulc_t2_p)

                for payload in (res_fn, res_api):
                    otc = payload["observed_temporal_change"]
                    self.assertTrue(otc["available"])
                    self.assertTrue(otc["season_comparable"])
                    self.assertEqual(otc["valid_overlap_pixels"], 32)
                    self.assertEqual(otc["excluded_pixels"], 4)
                    self.assertEqual(otc["excluded_area_hectares"], 0.04)
                    self.assertEqual(otc["ndvi_abs_delta"], 0.0)
                    self.assertEqual(otc["ndvi_max_abs_delta"], 0.0)
                    self.assertEqual(otc["ndwi_valid_overlap_pixels"], 31)
                    self.assertEqual(otc["ndwi_excluded_pixels"], 5)
                    self.assertEqual(otc["ndwi_abs_delta"], 0.0)
                    self.assertEqual(otc["ndwi_max_abs_delta"], 0.0)
                    self.assertEqual(otc["vegetation_gain_hectares"], 0.0)
                    self.assertEqual(otc["vegetation_loss_hectares"], 0.0)
                    self.assertEqual(otc["water_gain_hectares"], 0.0)
                    self.assertEqual(otc["water_loss_ha"], 0.0)

                    lta = payload["lulc_transition_analysis"]
                    self.assertTrue(lta["available"])
                    self.assertEqual(lta["valid_pixels"], 30)
                    self.assertEqual(lta["excluded_nodata_pixels"], 6)
                    self.assertEqual(lta["excluded_nodata_area_hectares"], 0.06)
                    self.assertEqual(lta["unchanged_pixels"], 30)
                    self.assertEqual(lta["transition_pixels"], 0)
                    self.assertEqual(lta["unchanged_area_hectares"], 0.30)
                    self.assertEqual(lta["changed_area_hectares"], 0.0)
                    self.assertEqual(lta["agreement_pct"], 100.0)
                    self.assertEqual(lta["transitions"], [])
                    self.assertEqual(lta["raw_transitions"], [])

                    ref = payload["reference_classification_disagreement"]
                    self.assertTrue(ref["available"])
                    self.assertEqual(ref["valid_pixels"], 30)
                    self.assertEqual(ref["excluded_nodata_pixels"], 6)
                    self.assertEqual(ref["agreement_area_hectares"], 0.30)
                    self.assertEqual(ref["disagreement_area_hectares"], 0.0)
                    self.assertEqual(ref["class_disagreements"], [])

                self.assertEqual(cmp_direct["changed_pixels"], 0)
                self.assertEqual(cmp_direct["changed_area_hectares"], 0.0)
                self.assertEqual(cmp_direct["excluded_nodata_pixels"], 6)
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_worldcover_vs_model_is_never_returned_as_confirmed_temporal_change(self):
        """Prove ESA WorldCover 2021 vs ML prediction is isolated in reference_classification_disagreement."""
        from django.conf import settings
        from rest_framework.test import APIClient

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v = Village.objects.create(
                    name="__TestDisagreementIsolation__",
                    district="TestDist",
                    state="Uttar Pradesh",
                    location=Point(83.8, 25.5, srid=4326),
                )
                t10 = from_origin(500000, 2800000, 10, 10)
                wc_dir = os.path.join(tmp, "satellite", "worldcover", f"village_{v.id}")
                os.makedirs(wc_dir, exist_ok=True)

                wc_arr = np.full((5, 5), 40, dtype=np.uint8)  # 2021 ESA WorldCover: Cropland (25 px = 0.25 ha)
                pred_arr = np.full((5, 5), 50, dtype=np.uint8)  # Current ML prediction: Built-up (100% disagreement)

                for fname, arr in (("worldcover_aligned.tif", wc_arr), ("rf_predicted_lulc.tif", pred_arr)):
                    with rasterio.open(
                        os.path.join(wc_dir, fname), "w", driver="GTiff", height=5, width=5, count=1,
                        dtype="uint8", crs="EPSG:32645", transform=t10, nodata=0,
                    ) as dst:
                        dst.write(arr, 1)
                        dst.update_tags(MODEL="hist_gb_9feat_v2", PREDICTION_MODE="multi_modal")

                client = APIClient()
                cd_resp = client.get(f"/api/change-detection/villages/{v.id}/")
                rep_resp = client.get(f"/api/reports/villages/{v.id}/")
                self.assertEqual(cd_resp.status_code, 200)
                self.assertEqual(rep_resp.status_code, 200)

                cd = cd_resp.json()
                rep = rep_resp.json()

                # Neither observed_temporal_change nor lulc_transition_analysis can report 100% WorldCover-vs-ML diff
                self.assertFalse(cd["observed_temporal_change"]["available"])
                self.assertFalse(rep["observed_temporal_change"]["available"])
                self.assertFalse(cd["lulc_transition_analysis"]["available"])
                self.assertEqual(cd["lulc_transition_analysis"]["status"], "single_period_only")
                self.assertEqual(cd["lulc_transition_analysis"]["transitions"], [])

                for payload in (cd, rep):
                    ref = payload["reference_classification_disagreement"]
                    self.assertTrue(ref["available"])
                    self.assertEqual(ref["output_type"], "reference_classification_disagreement")
                    self.assertFalse(ref["is_confirmed_temporal_change"])
                    self.assertEqual(ref["disagreement_area_hectares"], 0.25)
                    self.assertEqual(ref["agreement_pct"], 0.0)
                    self.assertIn("NOT confirmed temporal land-cover change", ref["limitation"])
                    self.assertEqual(ref["class_disagreements"][0]["reference_class"], 40)
                    self.assertEqual(ref["class_disagreements"][0]["predicted_class"], 50)

                # Confirm frontend renders reference_classification_disagreement with non-temporal label
                jsx_path = os.path.abspath(os.path.join(
                    settings.BASE_DIR, "..", "frontend", "src", "components", "change-detection", "ChangeDetection.jsx"
                ))
                with open(jsx_path, "r", encoding="utf-8") as fh:
                    jsx = fh.read()
                self.assertIn("getVillageChangeDetection", jsx)
                self.assertIn("reference_classification_disagreement", jsx)
                self.assertIn("Reference Disagreement Only", jsx)
                self.assertIn("NOT confirmed temporal land-cover change", jsx)
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_seasonal_window_alignment_and_insufficient_observations_flagging(self):
        """Verify multi-year same-season is reliable when aligned/masked, whereas mismatched seasons, masking, alignment, or sparse observations are flagged."""
        from django.conf import settings
        from satellite.models import SatelliteBand

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v = Village.objects.create(
                    name="__TestSeasonalFlag__",
                    district="TestDist",
                    state="Uttar Pradesh",
                    location=Point(83.8, 25.5, srid=4326),
                )
                t10 = from_origin(500000, 2800000, 10, 10)
                idx_dir = os.path.join(tmp, "idx")
                os.makedirs(idx_dir, exist_ok=True)

                def write_idx(name, arr, crs="EPSG:32645", tr=t10, tags=None):
                    p = os.path.join(idx_dir, name)
                    h, w = arr.shape
                    with rasterio.open(
                        p, "w", driver="GTiff", height=h, width=w, count=1,
                        dtype="float32", crs=crs, transform=tr, nodata=-9999.0,
                    ) as dst:
                        out = arr.copy()
                        out[~np.isfinite(out)] = -9999.0
                        dst.write(out, 1)
                        if tags:
                            dst.update_tags(**tags)
                    return os.path.relpath(p, tmp)

                full_arr = np.full((6, 6), 0.35, dtype=np.float32)
                sparse_arr = np.full((6, 6), -9999.0, dtype=np.float32)
                sparse_arr[0:2, 0:6] = 0.35  # 12/36 = 33.3% valid (< 50% threshold -> insufficient observations)

                common_tags = {
                    "CLOUD_MASK": "SCL [0,1,3,7,8,9,10]",
                    "COMPOSITE_METHOD": "seasonal_median_composite",
                }
                p_full_a = write_idx("full_a.tif", full_arr, tags=common_tags)
                p_full_b = write_idx("full_b.tif", full_arr + 0.02, tags=common_tags)
                p_sparse = write_idx("sparse.tif", sparse_arr, tags=common_tags)

                # Case A: Same season across 2 years (Nov 2024 vs Nov 2026), aligned, equivalent masking/compositing -> reliable
                s1 = SatelliteScene.objects.create(
                    village=v, scene_id="S2A_RABI_2024",
                    acquisition_date=timezone.make_aware(datetime.datetime(2024, 11, 5)),
                    cloud_cover=0.0, status="completed", collection="sentinel-2-l2a",
                )
                s2 = SatelliteScene.objects.create(
                    village=v, scene_id="S2B_RABI_2026",
                    acquisition_date=timezone.make_aware(datetime.datetime(2026, 11, 10)),
                    cloud_cover=0.0, status="completed", collection="sentinel-2-l2a",
                )
                SatelliteBand.objects.create(scene=s1, band_name="SCL", file_path="scl1.tif", resolution=20.0, crs="EPSG:32645", file_size=1024)
                SatelliteBand.objects.create(scene=s2, band_name="SCL", file_path="scl2.tif", resolution=20.0, crs="EPSG:32645", file_size=1024)
                SpectralIndex.objects.create(scene=s1, index_type="NDVI", file_path=p_full_a, crs="EPSG:32645", mean=0.35, status="completed")
                i2 = SpectralIndex.objects.create(scene=s2, index_type="NDVI", file_path=p_full_b, crs="EPSG:32645", mean=0.37, status="completed")

                res_ok = analyze_village_change_and_disagreement(v)
                otc_ok = res_ok["observed_temporal_change"]
                self.assertTrue(otc_ok["available"])
                self.assertTrue(otc_ok["season_comparable"])
                self.assertTrue(otc_ok["alignment_verified"])
                self.assertTrue(otc_ok["masking_and_compositing_equivalent"])
                self.assertFalse(otc_ok["insufficient_observations"])
                self.assertTrue(otc_ok["reliable_long_term_change"])
                self.assertEqual(otc_ok["reliability_status"], "reliable_long_term_change")

                # Case B: Insufficient observations (33.3% valid overlap < 50%) -> flagged & NOT reliable long-term change
                i2.file_path = p_sparse
                i2.save()
                res_insuff = analyze_village_change_and_disagreement(v)
                otc_ins = res_insuff["observed_temporal_change"]
                self.assertTrue(otc_ins["insufficient_observations"])
                self.assertFalse(otc_ins["reliable_long_term_change"])
                self.assertEqual(otc_ins["reliability_status"], "insufficient_observations")
                self.assertTrue(any("Insufficient observations" in w for w in res_insuff["warnings"]))

                # Case C: Incompatible seasonal windows (March 2024 Zaid vs November 2026 Rabi) -> flagged & NOT reliable
                i2.file_path = p_full_b
                i2.save()
                s1.acquisition_date = timezone.make_aware(datetime.datetime(2024, 3, 31))
                s1.save()
                res_seas = analyze_village_change_and_disagreement(v)
                otc_seas = res_seas["observed_temporal_change"]
                self.assertFalse(otc_seas["season_comparable"])
                self.assertFalse(otc_seas["reliable_long_term_change"])
                self.assertEqual(otc_seas["reliability_status"], "season_mismatch")
                self.assertTrue(any("Season mismatch" in w for w in res_seas["warnings"]))

                # Case D: Misaligned grids -> flagged as misaligned_rasters & available=False
                p_misaligned = write_idx("misaligned.tif", np.full((4, 4), 0.35, dtype=np.float32), tags=common_tags)
                i2.file_path = p_misaligned
                i2.save()
                res_mis = analyze_village_change_and_disagreement(v)
                otc_mis = res_mis["observed_temporal_change"]
                self.assertFalse(otc_mis["available"])
                self.assertFalse(otc_mis["alignment_verified"])
                self.assertFalse(otc_mis["reliable_long_term_change"])
                self.assertEqual(otc_mis["reliability_status"], "misaligned_rasters")

                # Case E: Mismatched compositing methodology (composite vs direct single scene) -> flagged & NOT reliable
                p_direct = write_idx("direct.tif", full_arr + 0.01, tags={"CLOUD_MASK": "SCL [0,1,3,7,8,9,10]", "COMPOSITE_METHOD": "single_scene_direct"})
                s1.acquisition_date = timezone.make_aware(datetime.datetime(2024, 11, 5))
                s1.save()
                i2.file_path = p_direct
                i2.save()
                res_meth = analyze_village_change_and_disagreement(v)
                otc_meth = res_meth["observed_temporal_change"]
                self.assertFalse(otc_meth["masking_and_compositing_equivalent"])
                self.assertFalse(otc_meth["reliable_long_term_change"])
                self.assertEqual(otc_meth["reliability_status"], "masking_mismatch")
                self.assertTrue(any("Methodology mismatch" in w for w in res_meth["warnings"]))
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_registry_import_logs_missing_codes_and_invalid_geometry(self):
        bowtie_wkt = "POLYGON ((83.0 25.0, 83.1 25.1, 83.1 25.0, 83.0 25.1, 83.0 25.0))"
        valid_poly = Polygon(((83.0, 25.0), (83.0, 25.1), (83.1, 25.1), (83.1, 25.0), (83.0, 25.0)), srid=4326)
        overlap_poly = Polygon(((83.0, 25.0), (83.0, 25.1), (83.095, 25.1), (83.095, 25.0), (83.0, 25.0)), srid=4326)

        res = import_village_records(
            [
                {
                    "name": "__TestRegVillage__",
                    "district": "TestDist",
                    "state": "Uttar Pradesh",
                    "boundary": valid_poly,
                },
                {
                    "name": "__InvalidGeom__",
                    "district": "TestDist",
                    "state": "Uttar Pradesh",
                    "boundary": "NOT_A_GEOMETRY",
                },
                {
                    "name": "__SelfIntersectingBowtie__",
                    "district": "TestDist",
                    "state": "Uttar Pradesh",
                    "boundary": bowtie_wkt,
                },
                {
                    # Exact name+district match -> updates non-destructively without duplicating
                    "name": "  __testregvillage__ ",
                    "district": "testdist",
                    "state": "Uttar Pradesh",
                    "latitude": 25.05,
                    "longitude": 83.05,
                    "subdistrict": "Ghazipur Sadar",
                },
                {
                    # Different name with IoU >= 0.70 -> flagged duplicate_flagged, never merged
                    "name": "__AmbiguousSpatialNeighbor__",
                    "district": "TestDist",
                    "state": "Uttar Pradesh",
                    "boundary": overlap_poly,
                },
            ],
            target_state="Uttar Pradesh",
            source_organization="TestOrg",
            dataset_name="test_fixture",
        )
        self.assertEqual(res["created"], 2)
        self.assertEqual(res["updated"], 1)
        self.assertEqual(res["pending_review"], 1)
        self.assertEqual(res["flagged_for_review"], 1)
        self.assertEqual(res["skipped"], 2)
        self.assertEqual(res["missing_lgd_codes"], 5)

        v_ok = Village.objects.get(name="__TestRegVillage__", district="TestDist")
        self.assertIsNone(v_ok.lgd_code)  # Missing LGD code never fabricated
        self.assertEqual(v_ok.boundary_source, "")  # Provenance never fabricated
        self.assertEqual(v_ok.boundary_version, "")
        self.assertEqual(v_ok.subdistrict, "Ghazipur Sadar")
        self.assertEqual(v_ok.registry_status, "pending_review")

        v_dup = Village.objects.get(name="__AmbiguousSpatialNeighbor__", district="TestDist")
        self.assertIsNone(v_dup.lgd_code)
        self.assertEqual(v_dup.registry_status, "duplicate_flagged")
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

    def test_monitoring_idempotency_failure_retry_and_interrupted_recovery(self):
        """Prove repeated execution, acquisition-failure retry, and interrupted-run recovery produce zero duplicate scenes or outputs."""
        import hashlib
        from unittest.mock import patch
        from django.conf import settings
        import ml.train_random_forest as trf
        import satellite.services.monitoring as mon_svc

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            orig_fn = trf.get_base_and_media_dirs
            settings.MEDIA_ROOT = tmp
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v = Village.objects.create(
                    id=99998,
                    name="__TestIdempVillage__",
                    district="TestDist",
                    state="Uttar Pradesh",
                    location=Point(83.8, 25.5, srid=4326),
                )
                tr = from_origin(500000, 2800000, 10, 10)
                h, w = 8, 8

                def write_tif(subpath, arr, dtype, nodata):
                    full = os.path.join(tmp, subpath)
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    with rasterio.open(
                        full, "w", driver="GTiff", height=h, width=w, count=1,
                        dtype=dtype, crs="EPSG:32645", transform=tr, nodata=nodata,
                    ) as dst:
                        dst.write(arr, 1)
                    return full

                write_tif(f"satellite/sar/village_{v.id}/S1/VV_db.tif", np.full((h, w), -10.5, dtype=np.float32), "float32", -9999.0)
                write_tif(f"satellite/sar/village_{v.id}/S1/VH_db.tif", np.full((h, w), -17.5, dtype=np.float32), "float32", -9999.0)
                write_tif(f"satellite/dem/village_{v.id}/elevation_aligned.tif", np.full((h, w), 75.0, dtype=np.float32), "float32", -9999.0)
                write_tif(f"satellite/dem/village_{v.id}/slope_aligned.tif", np.full((h, w), 2.5, dtype=np.float32), "float32", -9999.0)
                write_tif(f"satellite/worldcover/village_{v.id}/worldcover_aligned.tif", np.full((h, w), 40, dtype=np.uint8), "uint8", 0)

                acq_calls = {"count": 0, "fail_next": False}

                def fake_call_command(cmd, **kwargs):
                    self.assertEqual(cmd, "acquire_sentinel2_optical")
                    acq_calls["count"] += 1
                    if acq_calls["fail_next"]:
                        acq_calls["fail_next"] = False
                        raise RuntimeError("Simulated STAC 503 network timeout")

                    scene, _ = SatelliteScene.objects.update_or_create(
                        village=v,
                        scene_id="S2A_IDEMP_20261110",
                        defaults={
                            "acquisition_date": timezone.make_aware(datetime.datetime(2026, 11, 10)),
                            "cloud_cover": 2.0,
                            "aoi_cloud_cover": 1.0,
                            "status": "completed",
                            "collection": "sentinel-2-l2a",
                        },
                    )
                    ndvi_rel = f"satellite/optical/village_{v.id}/NDVI.tif"
                    ndwi_rel = f"satellite/optical/village_{v.id}/NDWI.tif"
                    scl_rel = f"satellite/optical/village_{v.id}/SCL.tif"
                    obs_rel = f"satellite/optical/village_{v.id}/optical_obs_count.tif"
                    prov_rel = f"satellite/optical/village_{v.id}/optical_provenance.json"
                    write_tif(ndvi_rel, np.full((h, w), 0.45, dtype=np.float32), "float32", np.nan)
                    write_tif(ndwi_rel, np.full((h, w), -0.35, dtype=np.float32), "float32", np.nan)
                    write_tif(scl_rel, np.full((h, w), 4, dtype=np.uint8), "uint8", 0)
                    write_tif(obs_rel, np.full((h, w), 1, dtype=np.uint8), "uint8", 0)
                    prov_abs = os.path.join(tmp, prov_rel)
                    os.makedirs(os.path.dirname(prov_abs), exist_ok=True)
                    with open(prov_abs, "w", encoding="utf-8") as pf:
                        json.dump({
                            "selection_method": "single_scene",
                            "source_scenes": ["S2A_IDEMP_20261110"],
                            "observation_dates": ["2026-11-10"],
                            "overall_optical_coverage_pct": 100.0,
                            "aoi_quality": {"valid_optical_coverage_pct": 100.0},
                        }, pf)
                    SpectralIndex.objects.update_or_create(scene=scene, index_type="NDVI", defaults={"file_path": ndvi_rel, "crs": "EPSG:32645", "mean": 0.45, "status": "completed"})
                    SpectralIndex.objects.update_or_create(scene=scene, index_type="NDWI", defaults={"file_path": ndwi_rel, "crs": "EPSG:32645", "mean": -0.35, "status": "completed"})

                def list_worldcover_artifacts():
                    wc_dir = os.path.join(tmp, "satellite", "worldcover", f"village_{v.id}")
                    files = sorted(f for f in os.listdir(wc_dir) if f != "worldcover_aligned.tif")
                    hashes = {}
                    for fname in files:
                        with open(os.path.join(wc_dir, fname), "rb") as fh:
                            hashes[fname] = hashlib.sha256(fh.read()).hexdigest()[:16]
                    return files, hashes

                with patch.object(mon_svc, "call_command", side_effect=fake_call_command):
                    # Scenario 1: Identical monitoring request executed twice with same run_id + a second run_id
                    r1 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="idemp_run_01")
                    self.assertEqual(r1["status"], "completed")
                    self.assertFalse(r1["idempotent_reused"])
                    scenes_after_r1 = SatelliteScene.objects.filter(village=v).count()
                    indices_after_r1 = SpectralIndex.objects.filter(scene__village=v).count()
                    runs_after_r1 = MonitoringRun.objects.filter(village=v, run_id="idemp_run_01").count()
                    files_r1, hashes_r1 = list_worldcover_artifacts()

                    r2 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="idemp_run_01")
                    self.assertEqual(r2["status"], "completed")
                    self.assertTrue(r2["idempotent_reused"])
                    self.assertEqual(acq_calls["count"], 1)  # skipped duplicate execution completely

                    # Also execute again with a fresh run_id and identical inputs -> no duplicate scenes or extra files
                    r2_fresh = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="idemp_run_02")
                    self.assertEqual(r2_fresh["status"], "completed")
                    self.assertEqual(SatelliteScene.objects.filter(village=v).count(), scenes_after_r1)
                    self.assertEqual(SpectralIndex.objects.filter(scene__village=v).count(), indices_after_r1)
                    self.assertEqual(MonitoringRun.objects.filter(village=v, run_id="idemp_run_01").count(), runs_after_r1)
                    files_r2, hashes_r2 = list_worldcover_artifacts()
                    self.assertEqual(files_r2, files_r1)
                    self.assertEqual(hashes_r2, hashes_r1)

                    # Scenario 2: Acquisition failure followed by retry with same run_id
                    acq_calls["fail_next"] = True
                    r_fail = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="retry_run_01")
                    self.assertEqual(r_fail["status"], "failed")
                    self.assertIn("503", r_fail["error"])
                    self.assertEqual(MonitoringRun.objects.get(village=v, run_id="retry_run_01").acquisition_status, "failed")

                    r_retry = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="retry_run_01")
                    self.assertEqual(r_retry["status"], "completed")
                    self.assertEqual(r_retry["recovered_from_status"], "failed")
                    self.assertEqual(MonitoringRun.objects.filter(village=v, run_id="retry_run_01").count(), 1)
                    self.assertEqual(SatelliteScene.objects.filter(village=v).count(), scenes_after_r1)

                    # Scenario 3: Interrupted run mid-execution (optical checkpoint completed, run stuck in 'running') -> recovery
                    interrupted = MonitoringRun.objects.create(
                        run_id="crash_run_01",
                        village=v,
                        requested_period="latest_180d",
                        pipeline_version=mon_svc.PIPELINE_VERSION,
                        acquisition_status="completed",
                        prediction_status="pending",
                        status="running",
                    )
                    v.monitoring_status = "processing"
                    v.save(update_fields=["monitoring_status"])

                    acq_before_recovery = acq_calls["count"]
                    r_rec = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="crash_run_01")
                    self.assertEqual(r_rec["status"], "completed")
                    self.assertEqual(r_rec["recovered_from_status"], "running")
                    # Optical checkpoint was already completed -> skipped redundant acquisition!
                    self.assertEqual(acq_calls["count"], acq_before_recovery)
                    self.assertEqual(MonitoringRun.objects.filter(village=v, run_id="crash_run_01").count(), 1)
                    interrupted.refresh_from_db()
                    self.assertEqual(interrupted.status, "completed")
                    self.assertEqual(interrupted.prediction_status, "completed")
                    self.assertEqual(SatelliteScene.objects.filter(village=v).count(), 1)
                    files_final, hashes_final = list_worldcover_artifacts()
                    self.assertEqual(files_final, ["rf_max_probability.tif", "rf_predicted_lulc.tif", "rf_review_mask.tif"])
                    self.assertEqual(hashes_final, hashes_r1)
            finally:
                trf.get_base_and_media_dirs = orig_fn
                settings.MEDIA_ROOT = orig_media

    def test_report_json_and_csv_include_provenance_and_honest_missing_data(self):
        """Verify JSON & CSV exports contain provenance/schema/uncertainty/limitations and never fabricate missing data."""
        import csv as csv_mod
        import io
        from django.conf import settings
        from rest_framework.test import APIClient

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v_empty = Village.objects.create(
                    name="__TestEmptyReportVillage__",
                    district="TestDist",
                    state="Maharashtra",  # unseen state -> out_of_distribution
                    location=Point(75.5, 19.8, srid=4326),
                )
                client = APIClient()
                rep_json = client.get(f"/api/reports/villages/{v_empty.id}/").json()
                self.assertIsNotNone(rep_json["generated_at"])
                self.assertIsNone(rep_json["data_cutoff_date"])
                self.assertIsNone(rep_json["village_profile"]["lgd_code"])
                self.assertIsNone(rep_json["village_profile"]["boundary_source"])
                self.assertEqual(rep_json["status_dimensions"]["model_status"], "out_of_distribution")
                self.assertEqual(rep_json["status_dimensions"]["validation_status"], "out_of_distribution")
                self.assertIsNone(rep_json["model_metadata"]["feature_schema"])
                self.assertIsNone(rep_json["uncertainty"]["mean_max_probability"])
                self.assertIsNone(rep_json["domains"]["vegetation_agriculture"]["metrics"])
                self.assertIsNone(rep_json["domains"]["water_resources"]["metrics"])
                self.assertEqual(rep_json["domains"]["lulc"]["breakdown"], [])
                self.assertTrue(len(rep_json["limitations"]) >= 3)

                csv_resp = client.get(f"/api/reports/villages/{v_empty.id}/?export=csv")
                self.assertEqual(csv_resp.status_code, 200)
                rows = list(csv_mod.reader(io.StringIO(csv_resp.content.decode("utf-8"))))
                by_metric = {(r[0], r[1]): r[2] for r in rows[1:]}
                self.assertEqual(by_metric[("Profile", "LGD Code")], "Unavailable")
                self.assertEqual(by_metric[("Meta", "Data Cutoff Date")], "Unavailable")
                self.assertEqual(by_metric[("Model", "Feature Schema")], "Unavailable")
                self.assertEqual(by_metric[("Vegetation", "NDVI Mean")], "Unavailable")
                self.assertIn(("Limitations", "Limitation 1"), by_metric)
            finally:
                settings.MEDIA_ROOT = orig_media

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


class SchemaCompatibilityTests(unittest.TestCase):
    """Verify training and inference 9-feature schemas, dtypes, NoData, and preprocessing match."""

    def test_training_and_inference_nine_feature_schemas_match_exactly(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from django.conf import settings
        import ml.evaluate_models as eval_mod
        import ml.train_random_forest as trf

        expected_features = [
            "VV_db",
            "VH_db",
            "SAR_CR",
            "RelElev",
            "TPI",
            "Slope",
            "NDVI",
            "NDWI",
            "OpticalValid",
        ]
        self.assertEqual(eval_mod.GENERALIZED_FEATURE_NAMES, expected_features)

        model_path = os.path.join(settings.BASE_DIR, "ml", "models", "rf_lulc.joblib")
        payload = joblib.load(model_path)
        self.assertEqual(payload["feature_names"], expected_features)
        self.assertEqual(payload["model"].n_features_in_, 9)
        self.assertEqual(len(payload["optical_imputation_medians"]), 2)

        # Build synthetic 4x4 rasters including valid, cloudy (SCL=9), and NoData (-9999 / WC=0) pixels
        h, w = 4, 4
        transform = from_origin(500000, 2800000, 10, 10)
        crs = "EPSG:32645"

        vv = np.full((h, w), -10.0, dtype=np.float32)
        vh = np.full((h, w), -17.0, dtype=np.float32)
        elev = np.arange(100, 100 + h * w, dtype=np.float32).reshape(h, w)
        slope = np.full((h, w), 3.5, dtype=np.float32)
        wc = np.full((h, w), 40, dtype=np.uint8)
        ndvi = np.full((h, w), 0.45, dtype=np.float32)
        ndwi = np.full((h, w), -0.35, dtype=np.float32)
        scl = np.full((h, w), 4, dtype=np.uint8)

        # Row 0 col 0: WorldCover background (nodata=0 -> excluded)
        wc[0, 0] = 0
        # Row 0 col 1: SAR NoData (-9999.0 -> excluded)
        vv[0, 1] = -9999.0
        # Row 1 col 1: Cloudy optical pixel (SCL=9 -> kept via SAR+DEM, NDVI/NDWI imputed, OpticalValid=0)
        scl[1, 1] = 9
        ndvi[1, 1] = 0.99
        ndwi[1, 1] = 0.99

        with tempfile.TemporaryDirectory() as tmp:
            def write_tif(name, arr, dtype, nodata):
                p = os.path.join(tmp, name)
                with rasterio.open(
                    p, "w", driver="GTiff", height=h, width=w, count=1,
                    dtype=dtype, crs=crs, transform=transform, nodata=nodata
                ) as dst:
                    dst.write(arr, 1)
                return p

            assets = {
                "vv": write_tif("vv.tif", vv, "float32", -9999.0),
                "vh": write_tif("vh.tif", vh, "float32", -9999.0),
                "elevation": write_tif("elev.tif", elev, "float32", -9999.0),
                "slope": write_tif("slope.tif", slope, "float32", -9999.0),
                "worldcover": write_tif("wc.tif", wc, "uint8", 0),
                "ndvi": write_tif("ndvi.tif", ndvi, "float32", -9999.0),
                "ndwi": write_tif("ndwi.tif", ndwi, "float32", -9999.0),
                "scl": write_tif("scl.tif", scl, "uint8", 0),
            }
            out_tif = os.path.join(tmp, "rf_predicted_lulc.tif")
            fake_village = SimpleNamespace(id=1, name="SyntheticTest")

            captured_X = {}

            class SpyModel:
                def predict(self, X):
                    captured_X["X"] = X.copy()
                    return payload["model"].predict(X)

                def predict_proba(self, X):
                    return payload["model"].predict_proba(X)

            spy_payload = dict(payload)
            spy_payload["model"] = SpyModel()

            with patch.object(eval_mod, "find_village_raster_assets", return_value=assets), \
                 patch.object(trf, "find_village_raster_assets", return_value=assets), \
                 patch.object(trf, "resolve_village_instance", return_value=fake_village), \
                 patch.object(trf.joblib, "load", return_value=spy_payload):
                X_train_raw, y_train = eval_mod.load_engineered_village_pixels(fake_village)
                X_train, _ = eval_mod.impute_9feat(
                    X_train_raw, medians=payload["optical_imputation_medians"]
                )
                trf.predict_village_lulc_raster(
                    fake_village, model_path=model_path, output_path=out_tif
                )

            X_infer = captured_X["X"]
            self.assertEqual(X_train.dtype, np.float32)
            self.assertEqual(X_infer.dtype, np.float32)
            self.assertEqual(X_train.shape, (14, 9))
            self.assertEqual(X_infer.shape, X_train.shape)
            np.testing.assert_allclose(X_infer, X_train, rtol=1e-6, atol=1e-6)
            self.assertEqual(y_train.dtype, np.uint8)
            self.assertTrue(os.path.isfile(out_tif))
            with rasterio.open(out_tif) as src:
                self.assertEqual(src.dtypes[0], "uint8")
                self.assertEqual(src.nodata, 0)
                self.assertEqual(src.tags().get("FEATURES"), ", ".join(expected_features))
                pred_arr = src.read(1)

            # Per-pixel uncertainty companions
            with rasterio.open(os.path.join(tmp, "rf_max_probability.tif")) as src:
                prob = src.read(1)
                self.assertEqual(src.nodata, -9999.0)
                self.assertIn("NOT verified accuracy", src.tags()["VARIABLE"])
            with rasterio.open(os.path.join(tmp, "rf_review_mask.tif")) as src:
                review = src.read(1)
                thr = float(src.tags()["UNCERTAINTY_THRESHOLD"])
            valid_px = pred_arr != 0
            self.assertTrue(np.all(review[~valid_px] == 255))
            self.assertTrue(np.all((prob[valid_px] >= 0.0) & (prob[valid_px] <= 1.0)))
            np.testing.assert_array_equal(
                review[valid_px], (prob[valid_px] < thr).astype(np.uint8)
            )

    def test_max_probability_never_described_as_verified_accuracy(self):
        """Fail if any source file describes probability/confidence as verified/actual accuracy."""
        import re
        from django.conf import settings

        root = os.path.abspath(os.path.join(settings.BASE_DIR, ".."))
        scan_dirs = [os.path.join(root, "backend"), os.path.join(root, "frontend", "src")]
        bad = re.compile(
            r"(probabilit|confidence)[^\n]{0,40}\b(is|as|=|means)\b[^\n]{0,20}(verified|true|actual|pixel) accuracy",
            re.IGNORECASE,
        )
        negation = re.compile(r"\b(not|never|NOT)\b")
        offenders = []
        for d in scan_dirs:
            for dirpath, dirnames, files in os.walk(d):
                dirnames[:] = [x for x in dirnames if x not in ("venv", "node_modules", "dist", "__pycache__", "media")]
                for fn in files:
                    if not fn.endswith((".py", ".jsx", ".js")) or fn == os.path.basename(__file__):
                        continue
                    with open(os.path.join(dirpath, fn), encoding="utf-8", errors="ignore") as fh:
                        for ln, line in enumerate(fh, 1):
                            if bad.search(line) and not negation.search(line):
                                offenders.append(f"{fn}:{ln}: {line.strip()}")
        self.assertEqual(offenders, [], "Probability described as accuracy:\n" + "\n".join(offenders))

    def test_zero_village_overlap_across_train_validation_and_holdout(self):
        """Assert zero village ID/name overlap across train, GroupKFold validation, and final holdout."""
        from django.conf import settings
        from sklearn.model_selection import GroupKFold

        rep_path = os.path.join(settings.BASE_DIR, "ml", "reports", "phase4_model_validation_report.json")
        with open(rep_path, "r", encoding="utf-8") as f:
            rep = json.load(f)

        train_villages = rep["geographic_scope"]["training_villages"]
        holdout_villages = rep["geographic_scope"]["holdout_villages"]

        train_ids = [v["id"] for v in train_villages]
        holdout_ids = [v["id"] for v in holdout_villages]
        train_names = [v["name"] for v in train_villages]
        holdout_names = [v["name"] for v in holdout_villages]

        # 1. No duplicates within groups
        self.assertEqual(len(train_ids), len(set(train_ids)), "Duplicate village IDs in training set")
        self.assertEqual(len(holdout_ids), len(set(holdout_ids)), "Duplicate village IDs in holdout set")

        # 2. Zero overlap between training/CV pool and final holdout test set
        id_overlap = set(train_ids) & set(holdout_ids)
        name_overlap = {n.lower() for n in train_names} & {n.lower() for n in holdout_names}
        self.assertEqual(id_overlap, set(), f"Village ID overlap between train and holdout: {id_overlap}")
        self.assertEqual(name_overlap, set(), f"Village name overlap between train and holdout: {name_overlap}")

        # 3. Verify 4-fold GroupKFold validation splits have zero overlap between train, val, and holdout
        groups = np.array(train_ids, dtype=np.int32)
        X_dummy = np.zeros((len(groups), 1), dtype=np.float32)
        y_dummy = np.zeros(len(groups), dtype=np.uint8)
        gkf = GroupKFold(n_splits=4)
        for fold_idx, (tr_idx, val_idx) in enumerate(gkf.split(X_dummy, y_dummy, groups), start=1):
            fold_train_ids = set(groups[tr_idx].tolist())
            fold_val_ids = set(groups[val_idx].tolist())
            self.assertEqual(
                fold_train_ids & fold_val_ids,
                set(),
                f"Fold {fold_idx} overlap between train and validation IDs",
            )
            self.assertEqual(
                fold_train_ids & set(holdout_ids),
                set(),
                f"Fold {fold_idx} train overlaps with final holdout IDs",
            )
            self.assertEqual(
                fold_val_ids & set(holdout_ids),
                set(),
                f"Fold {fold_idx} validation overlaps with final holdout IDs",
            )


class _AuditFixtureMixin:
    """Shared isolated village fixture + deterministic filesystem/DB snapshot helpers."""

    def _create_isolated_fixture(self, tmp, village_id=99990):
        from pyproj import Transformer
        from satellite.models import SatelliteBand

        tr = from_origin(500000, 2800000, 10, 10)
        h, w = 12, 12  # 120m x 120m UTM box -> [500000..500120, 2799880..2800000]
        to_wgs = Transformer.from_crs("EPSG:32645", "EPSG:4326", always_xy=True)
        min_lon, min_lat = to_wgs.transform(500000, 2799880)
        max_lon, max_lat = to_wgs.transform(500120, 2800000)
        cen_lon, cen_lat = to_wgs.transform(500060, 2799940)

        boundary = MultiPolygon(
            Polygon(((min_lon, min_lat), (min_lon, max_lat), (max_lon, max_lat), (max_lon, min_lat), (min_lon, min_lat)), srid=4326),
            srid=4326,
        )
        v = Village.objects.create(
            id=village_id,
            name="__AuditIsolatedVillage__",
            district="AuditDist",
            state="Uttar Pradesh",
            location=Point(cen_lon, cen_lat, srid=4326),
            boundary=boundary,
            registry_status="pending_review",
        )

        def write_tif(subpath, arr, dtype, nodata, custom_tr=tr):
            full = os.path.join(tmp, subpath)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with rasterio.open(
                full, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1,
                dtype=dtype, crs="EPSG:32645", transform=custom_tr, nodata=nodata,
            ) as dst:
                dst.write(arr, 1)
            return full

        # Pre-staged SAR, DEM, Slope, WorldCover assets + completed SAR scene
        vv_p = write_tif(f"satellite/sar/village_{v.id}/S1A_AUDIT_SAR/VV_db.tif", np.full((h, w), -10.2, dtype=np.float32), "float32", -9999.0)
        vh_p = write_tif(f"satellite/sar/village_{v.id}/S1A_AUDIT_SAR/VH_db.tif", np.full((h, w), -17.4, dtype=np.float32), "float32", -9999.0)
        write_tif(f"satellite/dem/village_{v.id}/elevation_aligned.tif", np.full((h, w), 78.0, dtype=np.float32), "float32", -9999.0)
        write_tif(f"satellite/dem/village_{v.id}/slope_aligned.tif", np.full((h, w), 2.1, dtype=np.float32), "float32", -9999.0)
        write_tif(f"satellite/worldcover/village_{v.id}/worldcover_aligned.tif", np.full((h, w), 40, dtype=np.uint8), "uint8", 0)

        sar_scene = SatelliteScene.objects.create(
            village=v,
            scene_id="S1A_AUDIT_SAR",
            provider="AuditFixture",
            collection="sentinel-1-rtc",
            acquisition_date=timezone.make_aware(datetime.datetime(2026, 11, 16)),
            cloud_cover=0.0,
            aoi_cloud_cover=0.0,
            status="completed",
        )
        SatelliteBand.objects.create(scene=sar_scene, band_name="VV", file_path=f"satellite/sar/village_{v.id}/S1A_AUDIT_SAR/VV_db.tif", resolution=10.0, crs="EPSG:32645", width=w, height=h, file_size=os.path.getsize(vv_p))
        SatelliteBand.objects.create(scene=sar_scene, band_name="VH", file_path=f"satellite/sar/village_{v.id}/S1A_AUDIT_SAR/VH_db.tif", resolution=10.0, crs="EPSG:32645", width=w, height=h, file_size=os.path.getsize(vh_p))

        # Local synthetic Sentinel-2 L2A STAC COG source (bigger grid covering village AOI so rasterio.mask crops cleanly)
        src_tr = from_origin(499800, 2800200, 10, 10)
        sh, sw = 60, 60
        band_urls = {}
        band_vals = {"B02": 700, "B03": 900, "B04": 600, "B08": 3200, "B11": 1800, "B12": 1100, "SCL": 4}
        for bname, val in band_vals.items():
            dtype = "uint8" if bname == "SCL" else "uint16"
            nodata = 0
            p = write_tif(f"stac_src/S2A_AUDIT_20261110_0_L2A/{bname}.tif", np.full((sh, sw), val, dtype=dtype), dtype, nodata, custom_tr=src_tr)
            band_urls[bname] = p

        stac_response = {
            "scenes": [{
                "scene_id": "S2A_AUDIT_20261110_0_L2A",
                "acquisition_date": "2026-11-10T05:11:40Z",
                "cloud_cover": 1.5,
                "provider": "AuditSyntheticSTAC",
                "collection": "sentinel-2-l2a",
                "required_bands_available": True,
                "band_assets": band_urls,
                "thumbnail_url": None,
            }]
        }
        return v, stac_response

    def _snapshot(self, tmp, village):
        import hashlib
        from satellite.models import SatelliteBand

        runs = list(MonitoringRun.objects.filter(village=village).order_by("id").values("id", "run_id", "status", "acquisition_status", "prediction_status"))
        scenes = list(SatelliteScene.objects.filter(village=village).order_by("id").values("id", "scene_id", "collection", "status"))
        bands = list(SatelliteBand.objects.filter(scene__village=village).order_by("id").values("id", "scene_id", "band_name"))
        indices = list(SpectralIndex.objects.filter(scene__village=village).order_by("id").values("id", "scene_id", "index_type", "status"))
        reg_logs = list(RegistryImportLog.objects.order_by("id").values_list("id", flat=True))

        sat_root = os.path.join(tmp, "satellite")
        artifacts = {}
        if os.path.isdir(sat_root):
            for root, _, files in os.walk(sat_root):
                for fname in sorted(files):
                    full = os.path.join(root, fname)
                    rel = os.path.relpath(full, tmp).replace("\\", "/")
                    with open(full, "rb") as fh:
                        sha = hashlib.sha256(fh.read()).hexdigest()
                    st = os.stat(full)
                    info = {"size_bytes": st.st_size, "sha256": sha, "mtime_ns": st.st_mtime_ns}
                    if fname.lower().endswith(".tif") and st.st_size > 0:
                        try:
                            with rasterio.open(full) as src:
                                info.update(width=src.width, height=src.height, crs=str(src.crs))
                        except Exception:
                            info["corrupt"] = True
                    artifacts[rel] = info

        return {
            "counts": {
                "Village": Village.objects.filter(pk=village.pk).count(),
                "MonitoringRun": len(runs),
                "SatelliteScene": len(scenes),
                "SatelliteBand": len(bands),
                "SpectralIndex": len(indices),
                "RegistryImportLog": len(reg_logs),
            },
            "ids": {
                "MonitoringRun": runs,
                "SatelliteScene": scenes,
                "SatelliteBand_ids": [b["id"] for b in bands],
                "SpectralIndex_ids": [i["id"] for i in indices],
                "RegistryImportLog_ids": reg_logs,
            },
            "artifacts": artifacts,
        }

    def _record_evidence(self, key, data):
        out_path = os.environ.get("SAVE_IDEMPOTENCY_AUDIT")
        if not out_path:
            return
        payload = {}
        if os.path.isfile(out_path):
            with open(out_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        payload[key] = data
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)


class MonitoringIdempotencyAuditTests(_AuditFixtureMixin, TestCase):
    """
    Phase 4 isolated end-to-end audit of monitor_single_village, acquire_sentinel2_optical,
    ingest_sentinel2_scene, compute_scene_indices, derive_and_align_optical_indices, and
    predict_village_lulc_raster across sequential audit scenarios 1-3.
    """

    def test_1_identical_monitoring_request_twice(self):
        """Test 1: Identical monitoring request twice (same run_id reuse + distinct execution history)."""
        from unittest.mock import patch
        from django.conf import settings
        import ml.train_random_forest as trf
        import satellite.management.commands.acquire_sentinel2_optical as acq_mod
        import satellite.services.ingestion as ing_mod

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            orig_fn = trf.get_base_and_media_dirs
            settings.MEDIA_ROOT = tmp
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v, stac_resp = self._create_isolated_fixture(tmp)
                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    snap_before = self._snapshot(tmp, v)

                    # Run 1
                    r1 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t1_same_id")
                    self.assertEqual(r1["status"], "completed")
                    self.assertFalse(r1["idempotent_reused"])
                    snap_after_r1 = self._snapshot(tmp, v)

                    # Expect 1 S2 scene added (1->2 total), 7 S2 bands (2->9), 4 SpectralIndex (NDVI,NDWI,SAVI,MNDWI)
                    self.assertEqual(snap_after_r1["counts"]["MonitoringRun"], 1)
                    self.assertEqual(snap_after_r1["counts"]["SatelliteScene"], 2)
                    self.assertEqual(snap_after_r1["counts"]["SatelliteBand"], 9)
                    self.assertEqual(snap_after_r1["counts"]["SpectralIndex"], 4)

                    # Run 2a: Identical call with SAME run_id -> strict no-op reuse (mtime & hashes & DB untouched)
                    r2_same = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t1_same_id")
                    self.assertEqual(r2_same["status"], "completed")
                    self.assertTrue(r2_same["idempotent_reused"])
                    snap_after_r2_same = self._snapshot(tmp, v)
                    self.assertEqual(snap_after_r2_same, snap_after_r1)

                    # Run 2b: Identical inputs with DISTINCT run_id -> new execution log, zero duplicate scenes/artifacts, identical SHA-256
                    r2_new = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t1_second_exec")
                    self.assertEqual(r2_new["status"], "completed")
                    self.assertFalse(r2_new["idempotent_reused"])
                    snap_after_r2_new = self._snapshot(tmp, v)

                    self.assertEqual(snap_after_r2_new["counts"]["MonitoringRun"], 2)  # legitimate execution history
                    self.assertEqual(snap_after_r2_new["counts"]["SatelliteScene"], 2)  # NO duplicate scenes
                    self.assertEqual(snap_after_r2_new["counts"]["SatelliteBand"], 9)   # NO duplicate bands
                    self.assertEqual(snap_after_r2_new["counts"]["SpectralIndex"], 4)  # NO duplicate indices
                    self.assertEqual(set(snap_after_r2_new["artifacts"].keys()), set(snap_after_r1["artifacts"].keys()))
                    for path, meta in snap_after_r1["artifacts"].items():
                        self.assertEqual(snap_after_r2_new["artifacts"][path]["sha256"], meta["sha256"], f"Non-deterministic output at {path}")

                    self._record_evidence("test_1", {
                        "before": snap_before,
                        "after_run_1": snap_after_r1,
                        "after_run_2_same_id": snap_after_r2_same,
                        "after_run_2_distinct_id": snap_after_r2_new,
                    })
            finally:
                trf.get_base_and_media_dirs = orig_fn
                settings.MEDIA_ROOT = orig_media

    def test_2_acquisition_failure_after_partial_stage_and_retry(self):
        """Test 2: Earlier ingestion stage succeeds (scene+bands saved), index computation fails, retry completes with zero duplicates."""
        from unittest.mock import patch
        from django.conf import settings
        import ml.train_random_forest as trf
        import satellite.management.commands.acquire_sentinel2_optical as acq_mod
        import satellite.services.ingestion as ing_mod

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            orig_fn = trf.get_base_and_media_dirs
            settings.MEDIA_ROOT = tmp
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v, stac_resp = self._create_isolated_fixture(tmp)
                snap_before = self._snapshot(tmp, v)
                ingest_spy = {"calls": 0}
                orig_ingest = acq_mod.ingest_sentinel2_scene

                def tracked_ingest(*args, **kwargs):
                    ingest_spy["calls"] += 1
                    return orig_ingest(*args, **kwargs)

                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(acq_mod, "ingest_sentinel2_scene", side_effect=tracked_ingest), \
                     patch.object(acq_mod, "compute_scene_indices", side_effect=RuntimeError("Injected SpectralIndex failure after band download")):
                    res_fail = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t2_fail_retry")

                self.assertEqual(res_fail["status"], "failed")
                self.assertIn("Injected SpectralIndex failure", res_fail["error"])
                snap_after_fail = self._snapshot(tmp, v)
                # Earlier stage (ingest_sentinel2_scene) succeeded: 1 S2 scene + 7 bands persisted; MonitoringRun marked failed
                self.assertEqual(snap_after_fail["counts"]["SatelliteScene"], 2)
                self.assertEqual(snap_after_fail["counts"]["SatelliteBand"], 9)
                self.assertEqual(snap_after_fail["counts"]["SpectralIndex"], 0)
                run_row = snap_after_fail["ids"]["MonitoringRun"][0]
                self.assertEqual(run_row["status"], "failed")
                self.assertEqual(run_row["acquisition_status"], "failed")
                self.assertNotIn(f"satellite/worldcover/village_{v.id}/rf_predicted_lulc.tif", snap_after_fail["artifacts"])

                # Retry with injected failure removed -> reuses ingested scene/bands without duplicates, finishes cleanly
                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    res_retry = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t2_fail_retry")

                self.assertEqual(res_retry["status"], "completed")
                self.assertEqual(res_retry["recovered_from_status"], "failed")
                snap_after_retry = self._snapshot(tmp, v)
                self.assertEqual(snap_after_retry["counts"]["MonitoringRun"], 1)
                self.assertEqual(snap_after_retry["ids"]["MonitoringRun"][0]["status"], "completed")
                self.assertEqual(snap_after_retry["counts"]["SatelliteScene"], 2)
                self.assertEqual(snap_after_retry["counts"]["SatelliteBand"], 9)
                self.assertEqual(snap_after_retry["counts"]["SpectralIndex"], 4)
                self.assertIn(f"satellite/worldcover/village_{v.id}/rf_predicted_lulc.tif", snap_after_retry["artifacts"])

                self._record_evidence("test_2", {
                    "before": snap_before,
                    "after_failure": snap_after_fail,
                    "after_retry": snap_after_retry,
                })
            finally:
                trf.get_base_and_media_dirs = orig_fn
                settings.MEDIA_ROOT = orig_media

    def test_3_interrupted_monitoring_and_corrupt_artifact_recovery(self):
        """Test 3: Interrupted run recovery detects valid intermediates, rejects corrupt/0-byte artifacts, and avoids duplicates."""
        from unittest.mock import patch
        from django.conf import settings
        import ml.train_random_forest as trf
        import satellite.management.commands.acquire_sentinel2_optical as acq_mod
        import satellite.services.ingestion as ing_mod
        import satellite.services.monitoring as mon_svc

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            orig_fn = trf.get_base_and_media_dirs
            settings.MEDIA_ROOT = tmp
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v, stac_resp = self._create_isolated_fixture(tmp)
                snap_before = self._snapshot(tmp, v)

                # Simulate interruption right after optical acquisition/compositing finished, before prediction
                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(mon_svc, "predict_village_lulc_raster", side_effect=RuntimeError("Simulated SIGTERM interruption before prediction")):
                    r_int = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t3_crash_01")

                self.assertEqual(r_int["status"], "failed")
                # Force MonitoringRun back to 'running' (as if abrupt process kill before except block)
                MonitoringRun.objects.filter(village=v, run_id="t3_crash_01").update(status="running", completed_at=None, error_details="")
                snap_interrupted = self._snapshot(tmp, v)
                ndvi_rel = f"satellite/optical/village_{v.id}/NDVI.tif"
                ndvi_sha_before = snap_interrupted["artifacts"][ndvi_rel]["sha256"]

                # Recovery run 1: detects valid optical intermediates, skips acquire_sentinel2_optical, finishes prediction
                with patch.object(mon_svc, "call_command", side_effect=AssertionError("Should reuse valid optical checkpoint")):
                    r_rec1 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t3_crash_01")
                self.assertEqual(r_rec1["status"], "completed")
                self.assertEqual(r_rec1["recovered_from_status"], "running")
                snap_recovered = self._snapshot(tmp, v)
                self.assertEqual(snap_recovered["artifacts"][ndvi_rel]["sha256"], ndvi_sha_before)
                self.assertEqual(snap_recovered["counts"]["MonitoringRun"], 1)
                self.assertEqual(snap_recovered["counts"]["SatelliteScene"], 2)

                # Repeated recovery call -> idempotent no-op reuse
                r_rec2 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t3_crash_01")
                self.assertTrue(r_rec2["idempotent_reused"])
                snap_re_recovered = self._snapshot(tmp, v)
                self.assertEqual(snap_re_recovered, snap_recovered)

                # Corrupt / 0-byte partial prediction artifact must NOT be treated as complete!
                pred_rel = f"satellite/worldcover/village_{v.id}/rf_predicted_lulc.tif"
                pred_abs = os.path.join(tmp, pred_rel)
                with open(pred_abs, "wb") as bf:
                    bf.write(b"")  # 0-byte truncated file
                self.assertFalse(mon_svc.is_valid_raster_file(pred_abs, require_nonzero=True))

                r_repair_pred = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t3_crash_01")
                self.assertFalse(r_repair_pred["idempotent_reused"])  # refused corrupt cached output and regenerated!
                self.assertEqual(r_repair_pred["status"], "completed")
                self.assertTrue(mon_svc.is_valid_raster_file(pred_abs, require_nonzero=True))

                # Corrupt / 0-byte intermediate NDVI.tif under an interrupted run must force optical re-acquisition/repair
                ndvi_abs = os.path.join(tmp, ndvi_rel)
                with open(ndvi_abs, "wb") as bf:
                    bf.write(b"corrupt")
                self.assertFalse(mon_svc.has_valid_optical_artifacts(v.id, require_provenance=False))
                MonitoringRun.objects.filter(village=v, run_id="t3_crash_01").update(status="running", acquisition_status="completed")

                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    r_repair_opt = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="t3_crash_01")

                self.assertEqual(r_repair_opt["status"], "completed")
                snap_repaired = self._snapshot(tmp, v)
                self.assertEqual(snap_repaired["artifacts"][ndvi_rel]["sha256"], ndvi_sha_before)
                self.assertEqual(snap_repaired["counts"]["MonitoringRun"], 1)
                self.assertEqual(snap_repaired["counts"]["SatelliteScene"], 2)
                self.assertEqual(snap_repaired["counts"]["SpectralIndex"], 4)

                self._record_evidence("test_3", {
                    "before": snap_before,
                    "after_interruption": snap_interrupted,
                    "after_recovery_1": snap_recovered,
                    "after_recovery_2_repeat": snap_re_recovered,
                    "after_corrupt_repair": snap_repaired,
                })
            finally:
                trf.get_base_and_media_dirs = orig_fn
                settings.MEDIA_ROOT = orig_media


class MonitoringHardeningTests(_AuditFixtureMixin, TransactionTestCase):
    """
    Phase 4 concurrent execution, complete companion artifact validation,
    atomic temp-file write safety, and uniqueness conflict retry tests.
    Uses TransactionTestCase with PostgreSQL worker threads on an isolated
    test database and temporary MEDIA_ROOT directory.
    """

    def _save_hardening(self, key, data):
        out_path = os.environ.get("SAVE_HARDENING_AUDIT")
        if not out_path:
            return
        payload = {}
        if os.path.isfile(out_path):
            with open(out_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        payload[key] = data
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

    def test_01_concurrent_same_run_id_and_village(self):
        """1. Two simultaneous monitor_single_village calls with identical (run_id, village)."""
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        from django.conf import settings
        from django.db import connections
        import ml.train_random_forest as trf
        import satellite.management.commands.acquire_sentinel2_optical as acq_mod
        import satellite.services.ingestion as ing_mod

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            orig_fn = trf.get_base_and_media_dirs
            settings.MEDIA_ROOT = tmp
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99991)
                snap_before = self._snapshot(tmp, v)
                barrier = threading.Barrier(2)

                def worker():
                    try:
                        barrier.wait(timeout=15)
                        v_local = Village.objects.get(pk=v.pk)
                        return monitor_single_village(
                            v_local, acquire_optical=True, run_prediction=True, run_id="conc_same_01"
                        )
                    finally:
                        connections.close_all()

                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        f1 = pool.submit(worker)
                        f2 = pool.submit(worker)
                        r1, r2 = f1.result(timeout=60), f2.result(timeout=60)

                self.assertEqual(r1["status"], "completed")
                self.assertEqual(r2["status"], "completed")
                self.assertEqual(sorted([r1["idempotent_reused"], r2["idempotent_reused"]]), [False, True])
                snap_after = self._snapshot(tmp, v)
                self.assertEqual(snap_after["counts"]["MonitoringRun"], 1)
                self.assertEqual(snap_after["counts"]["SatelliteScene"], 2)
                self.assertEqual(snap_after["counts"]["SatelliteBand"], 9)
                self.assertEqual(snap_after["counts"]["SpectralIndex"], 4)
                self._save_hardening("test_01_concurrent_same_run", {"before": snap_before, "after": snap_after, "results": [r1, r2]})
            finally:
                trf.get_base_and_media_dirs = orig_fn
                settings.MEDIA_ROOT = orig_media

    def test_02_concurrent_same_scene_ingestion(self):
        """2. Two simultaneous ingest_sentinel2_scene calls for the exact same (village, scene_id)."""
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        from django.conf import settings
        from django.db import connections
        import satellite.services.ingestion as ing_mod
        from satellite.models import SatelliteBand

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99992)
                barrier = threading.Barrier(2)

                def worker():
                    try:
                        barrier.wait(timeout=15)
                        v_local = Village.objects.get(pk=v.pk)
                        return ing_mod.ingest_sentinel2_scene(v_local, "S2A_AUDIT_20261110_0_L2A")
                    finally:
                        connections.close_all()

                with patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        f1 = pool.submit(worker)
                        f2 = pool.submit(worker)
                        res1, res2 = f1.result(timeout=60), f2.result(timeout=60)

                self.assertTrue(res1["success"])
                self.assertTrue(res2["success"])
                self.assertEqual(sorted([res1["cached"], res2["cached"]]), [False, True])
                self.assertEqual(SatelliteScene.objects.filter(village=v, scene_id="S2A_AUDIT_20261110_0_L2A").count(), 1)
                scene = SatelliteScene.objects.get(village=v, scene_id="S2A_AUDIT_20261110_0_L2A")
                self.assertEqual(scene.status, "completed")
                self.assertEqual(SatelliteBand.objects.filter(scene=scene).count(), 7)
                self._save_hardening("test_02_concurrent_scene_ingest", {"snapshot": self._snapshot(tmp, v)})
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_03_concurrent_band_and_index_creation(self):
        """3. Concurrent band safe_update_or_create and concurrent compute_scene_indices execution."""
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        from django.conf import settings
        from django.db import connections
        import satellite.services.ingestion as ing_mod
        import satellite.services.indices as idx_mod
        from satellite.models import SatelliteBand
        from satellite.services.concurrency import safe_update_or_create
        from satellite.services.quality import validate_scene_index_artifacts

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99993)
                with patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    ing_res = ing_mod.ingest_sentinel2_scene(v, "S2A_AUDIT_20261110_0_L2A")
                scene = ing_res["scene"]
                existing_b02 = SatelliteBand.objects.get(scene=scene, band_name="B02")

                barrier_band = threading.Barrier(2)

                def band_worker(val_size):
                    try:
                        barrier_band.wait(timeout=15)
                        obj, created = safe_update_or_create(
                            SatelliteBand,
                            scene=scene,
                            band_name="VH",
                            defaults={
                                "file_path": existing_b02.file_path,
                                "resolution": existing_b02.resolution,
                                "crs": existing_b02.crs,
                                "width": existing_b02.width,
                                "height": existing_b02.height,
                                "file_size": val_size,
                            },
                        )
                        return obj.id, created
                    finally:
                        connections.close_all()

                with ThreadPoolExecutor(max_workers=2) as pool:
                    bf1 = pool.submit(band_worker, existing_b02.file_size)
                    bf2 = pool.submit(band_worker, existing_b02.file_size)
                    b1, b2 = bf1.result(timeout=30), bf2.result(timeout=30)
                self.assertEqual(b1[0], b2[0])
                self.assertEqual(sorted([b1[1], b2[1]]), [False, True])
                self.assertEqual(SatelliteBand.objects.filter(scene=scene, band_name="VH").count(), 1)
                SatelliteBand.objects.filter(scene=scene, band_name="VH").delete()

                barrier_idx = threading.Barrier(2)

                def index_worker():
                    try:
                        barrier_idx.wait(timeout=15)
                        sc = SatelliteScene.objects.get(pk=scene.pk)
                        return idx_mod.compute_scene_indices(sc, mask_clouds=True, overwrite=False)
                    finally:
                        connections.close_all()

                with ThreadPoolExecutor(max_workers=2) as pool:
                    f1 = pool.submit(index_worker)
                    f2 = pool.submit(index_worker)
                    ir1, ir2 = f1.result(timeout=60), f2.result(timeout=60)

                self.assertTrue(ir1["success"] and ir2["success"])
                self.assertEqual(sorted([ir1.get("cached", False), ir2.get("cached", False)]), [False, True])
                self.assertEqual(SpectralIndex.objects.filter(scene=scene).count(), 4)
                self.assertTrue(validate_scene_index_artifacts(scene, tmp))
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_04_missing_prediction_companion_raster(self):
        """4. Deleting companion rf_max_probability.tif or rf_review_mask.tif invalidates cache & prevents false completion."""
        from unittest.mock import patch
        from django.conf import settings
        import ml.train_random_forest as trf
        import satellite.management.commands.acquire_sentinel2_optical as acq_mod
        import satellite.services.ingestion as ing_mod
        import satellite.services.monitoring as mon_svc
        from satellite.services.quality import validate_prediction_artifacts

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            orig_fn = trf.get_base_and_media_dirs
            settings.MEDIA_ROOT = tmp
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99994)
                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    r1 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="comp_pred_01")
                    self.assertEqual(r1["status"], "completed")

                    prob_p = os.path.join(tmp, f"satellite/worldcover/village_{v.id}/rf_max_probability.tif")
                    rev_p = os.path.join(tmp, f"satellite/worldcover/village_{v.id}/rf_review_mask.tif")
                    os.remove(prob_p)
                    run_obj = MonitoringRun.objects.get(village=v, run_id="comp_pred_01")
                    self.assertFalse(validate_prediction_artifacts(run_obj.output_artifacts)[0])

                    r2 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="comp_pred_01")
                    self.assertFalse(r2["idempotent_reused"])
                    self.assertEqual(r2["status"], "completed")
                    self.assertTrue(os.path.isfile(prob_p) and os.path.isfile(rev_p))

                    # Verify monitor_single_village fails cleanly (never completed) if predict leaves a companion missing
                    orig_pred = trf.predict_village_lulc_raster

                    def incomplete_predict(vil):
                        out_p = orig_pred(vil)
                        os.remove(rev_p)
                        return out_p

                    with patch.object(mon_svc, "predict_village_lulc_raster", side_effect=incomplete_predict):
                        r_bad = monitor_single_village(v, acquire_optical=True, run_prediction=True, force=True, run_id="comp_pred_fail")
                    self.assertEqual(r_bad["status"], "failed")
                    self.assertEqual(MonitoringRun.objects.get(village=v, run_id="comp_pred_fail").status, "failed")
            finally:
                trf.get_base_and_media_dirs = orig_fn
                settings.MEDIA_ROOT = orig_media

    def test_05_missing_optical_obs_count_raster(self):
        """5. Deleting optical_obs_count.tif prevents cache reuse and forces regeneration without duplicates."""
        from unittest.mock import patch
        from django.conf import settings
        import ml.train_random_forest as trf
        import satellite.management.commands.acquire_sentinel2_optical as acq_mod
        import satellite.services.ingestion as ing_mod
        import satellite.services.monitoring as mon_svc

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            orig_fn = trf.get_base_and_media_dirs
            settings.MEDIA_ROOT = tmp
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99995)
                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    r1 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="comp_obs_01")
                    self.assertEqual(r1["status"], "completed")
                    obs_rel = f"satellite/optical/village_{v.id}/optical_obs_count.tif"
                    obs_abs = os.path.join(tmp, obs_rel)
                    sha_before = self._snapshot(tmp, v)["artifacts"][obs_rel]["sha256"]

                    os.remove(obs_abs)
                    self.assertFalse(mon_svc.has_valid_optical_artifacts(v.id))

                    r2 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="comp_obs_01")
                    self.assertFalse(r2["idempotent_reused"])
                    self.assertEqual(r2["status"], "completed")
                    snap_after = self._snapshot(tmp, v)
                    self.assertEqual(snap_after["artifacts"][obs_rel]["sha256"], sha_before)
                    self.assertEqual(snap_after["counts"]["MonitoringRun"], 1)
                    self.assertEqual(snap_after["counts"]["SatelliteScene"], 2)
            finally:
                trf.get_base_and_media_dirs = orig_fn
                settings.MEDIA_ROOT = orig_media

    def test_06_corrupt_spectral_index_despite_db_rows(self):
        """6. Corrupt ndvi.tif or mndwi.png forces recomputation despite 4 completed SpectralIndex DB rows."""
        import hashlib
        from unittest.mock import patch
        from django.conf import settings
        import satellite.services.ingestion as ing_mod
        import satellite.services.indices as idx_mod

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99996)
                with patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    scene = ing_mod.ingest_sentinel2_scene(v, "S2A_AUDIT_20261110_0_L2A")["scene"]

                res1 = idx_mod.compute_scene_indices(scene, mask_clouds=True, overwrite=False)
                self.assertTrue(res1["success"])
                ndvi_idx = SpectralIndex.objects.get(scene=scene, index_type="NDVI")
                mndwi_idx = SpectralIndex.objects.get(scene=scene, index_type="MNDWI")
                ndvi_tif = os.path.join(tmp, ndvi_idx.file_path)
                mndwi_png = os.path.join(tmp, mndwi_idx.png_path)
                with open(ndvi_tif, "rb") as f:
                    orig_ndvi_sha = hashlib.sha256(f.read()).hexdigest()
                with open(mndwi_png, "rb") as f:
                    orig_png_sha = hashlib.sha256(f.read()).hexdigest()

                with open(ndvi_tif, "wb") as f:
                    f.write(b"corrupt_geotiff")
                with open(mndwi_png, "wb") as f:
                    f.write(b"corrupt_png")

                res_repair = idx_mod.compute_scene_indices(scene, mask_clouds=True, overwrite=False)
                self.assertFalse(res_repair.get("cached", False))
                with open(ndvi_tif, "rb") as f:
                    self.assertEqual(hashlib.sha256(f.read()).hexdigest(), orig_ndvi_sha)
                with open(mndwi_png, "rb") as f:
                    self.assertEqual(hashlib.sha256(f.read()).hexdigest(), orig_png_sha)
                self.assertEqual(SpectralIndex.objects.filter(scene=scene).count(), 4)
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_07_interrupted_temporary_raster_write(self):
        """7. Interrupted atomic temp write leaves zero .tmp files and preserves pre-existing valid outputs."""
        import hashlib
        from unittest.mock import patch
        from django.conf import settings
        import satellite.services.ingestion as ing_mod
        import satellite.services.indices as idx_mod
        import satellite.services.quality as qual_mod

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99997)
                with patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    ing_mod.ingest_sentinel2_scene(v, "S2A_AUDIT_20261110_0_L2A")

                ref_dem = os.path.join(tmp, f"satellite/dem/village_{v.id}/elevation_aligned.tif")
                opt_dir = os.path.join(tmp, f"satellite/optical/village_{v.id}")
                s2_dir = os.path.join(tmp, f"satellite/villages/{v.id}/S2A_AUDIT_20261110_0_L2A")
                comp = qual_mod.build_optical_temporal_composite([s2_dir], ref_dem, opt_dir)
                ndvi_path = comp["ndvi"]
                with open(ndvi_path, "rb") as f:
                    orig_ndvi_sha = hashlib.sha256(f.read()).hexdigest()

                # Interrupt mid-write on force rebuild (atomic write should clean temp files & preserve valid NDVI.tif)
                orig_open = qual_mod.rasterio.open
                write_calls = {"n": 0}

                def crash_second_write(path, mode="r", *args, **kwargs):
                    if mode == "w":
                        write_calls["n"] += 1
                        if write_calls["n"] >= 2:
                            raise IOError("Simulated power loss during atomic temp raster write")
                    return orig_open(path, mode, *args, **kwargs)

                with patch.object(qual_mod.rasterio, "open", side_effect=crash_second_write):
                    with self.assertRaises(IOError):
                        qual_mod.build_optical_temporal_composite([s2_dir], ref_dem, opt_dir, force=True)

                with open(ndvi_path, "rb") as f:
                    self.assertEqual(hashlib.sha256(f.read()).hexdigest(), orig_ndvi_sha)
                leftovers = [fn for fn in os.listdir(opt_dir) if fn.startswith(".tmp_")]
                self.assertEqual(leftovers, [])

                # Also verify clean path crash via export_index_geotiff leaves NO destination partial file
                bad_out = os.path.join(tmp, "partial_check/bad.tif")
                with patch.object(idx_mod.rasterio, "open", side_effect=IOError("Disk full during temp write")):
                    with self.assertRaises(IOError):
                        with orig_open(ref_dem) as rds:
                            idx_mod.export_index_geotiff(bad_out, np.ones((12, 12), dtype=np.float32), rds.meta.copy())
                self.assertFalse(os.path.exists(bad_out))
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_08_db_uniqueness_conflict_and_retry(self):
        """8. Simulated PostgreSQL UniqueConstraint IntegrityError collision triggers savepoint rollback + clean retry."""
        from django.db import transaction
        from satellite.services.concurrency import safe_update_or_create

        with tempfile.TemporaryDirectory() as tmp:
            v, _ = self._create_isolated_fixture(tmp, village_id=99998)
            existing_run = MonitoringRun.objects.create(
                run_id="conflict_run_01",
                village=v,
                status="running",
                acquisition_status="pending",
                prediction_status="pending",
            )

            orig_filter = MonitoringRun.objects.filter
            call_state = {"calls": 0}

            class _ForceInsertOnFirst:
                def __init__(self, qs):
                    self._qs = qs

                def select_for_update(self):
                    return self

                def filter(self, **kwargs):
                    call_state["calls"] += 1
                    if call_state["calls"] == 1:
                        return MonitoringRun.objects.none()
                    return self._qs.filter(**kwargs)

            from unittest.mock import patch
            with patch.object(MonitoringRun.objects.__class__, "select_for_update", return_value=_ForceInsertOnFirst(MonitoringRun.objects)):
                obj, created = safe_update_or_create(
                    MonitoringRun,
                    run_id="conflict_run_01",
                    village=v,
                    defaults={"status": "completed", "prediction_status": "completed"},
                )

            self.assertFalse(created)
            self.assertEqual(obj.pk, existing_run.pk)
            self.assertEqual(obj.status, "completed")
            self.assertEqual(call_state["calls"], 2)
            self.assertEqual(MonitoringRun.objects.filter(village=v, run_id="conflict_run_01").count(), 1)
            self.assertFalse(transaction.get_autocommit() is False)

    def test_09_partial_ingestion_failure_and_recovery(self):
        """9. Failure mid-band loop leaves status='failed', preserves earlier valid bands on retry, finishes with 0 duplicates."""
        from unittest.mock import patch
        from django.conf import settings
        import satellite.services.ingestion as ing_mod
        from satellite.models import SatelliteBand

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99999)
                orig_open = ing_mod.rasterio.open
                opened_files = []

                def fail_on_b08(path, mode="r", *args, **kwargs):
                    opened_files.append(str(path))
                    if mode == "r" and os.path.basename(str(path)) == "B08.tif":
                        raise OSError("Simulated HTTP timeout reading B08 COG")
                    return orig_open(path, mode, *args, **kwargs)

                with patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod.rasterio, "open", side_effect=fail_on_b08):
                    with self.assertRaises(OSError):
                        ing_mod.ingest_sentinel2_scene(v, "S2A_AUDIT_20261110_0_L2A")

                scene = SatelliteScene.objects.get(village=v, scene_id="S2A_AUDIT_20261110_0_L2A")
                self.assertEqual(scene.status, "failed")
                partial_bands = list(SatelliteBand.objects.filter(scene=scene).order_by("band_name").values_list("band_name", flat=True))
                self.assertEqual(partial_bands, ["B02", "B03", "B04"])

                # Retry cleanly: B02, B03, B04 should be reused on disk without re-opening remote stac_src!
                retry_opens = []

                def track_retry_open(path, mode="r", *args, **kwargs):
                    if mode == "r":
                        retry_opens.append(str(path).replace("\\", "/"))
                    return orig_open(path, mode, *args, **kwargs)

                with patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod.rasterio, "open", side_effect=track_retry_open):
                    res = ing_mod.ingest_sentinel2_scene(v, "S2A_AUDIT_20261110_0_L2A")

                self.assertTrue(res["success"])
                self.assertFalse(res["cached"])
                scene.refresh_from_db()
                self.assertEqual(scene.status, "completed")
                self.assertIsNotNone(scene.aoi_cloud_cover)
                self.assertEqual(SatelliteBand.objects.filter(scene=scene).count(), 7)
                # Ensure remote stac_src B02/B03/B04 were NOT re-opened on retry
                for reused_band in ("B02.tif", "B03.tif", "B04.tif"):
                    self.assertFalse(any(f"stac_src/S2A_AUDIT_20261110_0_L2A/{reused_band}" in p for p in retry_opens))
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_10_repeated_completed_run_invocation(self):
        """10. Repeated invocation on fully completed run returns deterministic reuse with exact identical hashes & mtimes."""
        from unittest.mock import patch
        from django.conf import settings
        import ml.train_random_forest as trf
        import satellite.management.commands.acquire_sentinel2_optical as acq_mod
        import satellite.services.ingestion as ing_mod

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            orig_fn = trf.get_base_and_media_dirs
            settings.MEDIA_ROOT = tmp
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99989)
                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    r1 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="rep_01")
                    self.assertEqual(r1["status"], "completed")
                    snap_1 = self._snapshot(tmp, v)

                    r2 = monitor_single_village(v, acquire_optical=True, run_prediction=True, run_id="rep_01")
                    self.assertEqual(r2["status"], "completed")
                    self.assertTrue(r2["idempotent_reused"])
                    snap_2 = self._snapshot(tmp, v)

                self.assertEqual(snap_1, snap_2)
                self._save_hardening("test_10_repeated_completed", {"after_1": snap_1, "after_2": snap_2})
            finally:
                trf.get_base_and_media_dirs = orig_fn
                settings.MEDIA_ROOT = orig_media


class RegistryProvenanceHardeningTests(TestCase):
    """Isolated tests for Phase 4 Remediation 1: registry semantics, LGD duplicate matching, and CRS enforcement."""

    @staticmethod
    def _wgs84_box(minx=83.80, miny=25.48, maxx=83.84, maxy=25.52, srid=4326):
        return Polygon(((minx, miny), (minx, maxy), (maxx, maxy), (maxx, miny), (minx, miny)), srid=srid)

    def test_default_registry_status_and_strict_verified_gating(self):
        v_raw = Village.objects.create(
            name="__UnverifiedDefault__",
            district="Ghazipur",
            state="Uttar Pradesh",
            location=Point(83.82, 25.50, srid=4326),
        )
        self.assertEqual(v_raw.registry_status, "unverified")

        # Partial provenance (LGD + valid boundary, but missing subdistrict & boundary_source/version) must stay pending_review
        res_partial = import_village_records(
            [
                {
                    "name": "__PartialProv__",
                    "district": "Ghazipur",
                    "state": "Uttar Pradesh",
                    "lgd_code": "209901",
                    "boundary": self._wgs84_box(83.81, 25.49, 83.83, 25.51),
                }
            ],
            target_state="Uttar Pradesh",
            dry_run=False,
        )
        v_partial = Village.objects.get(name="__PartialProv__", district="Ghazipur")
        self.assertEqual(v_partial.registry_status, "pending_review")
        self.assertEqual(res_partial["pending_review"], 1)

        # Complete official provenance promotes cleanly to verified
        res_complete = import_village_records(
            [
                {
                    "name": "__CompleteProv__",
                    "district": "Ghazipur",
                    "subdistrict": "Zamania",
                    "state": "Uttar Pradesh",
                    "lgd_code": "209902",
                    "boundary": self._wgs84_box(83.70, 25.40, 83.72, 25.42),
                    "boundary_source": "LGD / Survey of India",
                    "boundary_version": "2024-v1",
                }
            ],
            target_state="Uttar Pradesh",
            dry_run=False,
        )
        v_complete = Village.objects.get(name="__CompleteProv__", district="Ghazipur")
        self.assertEqual(v_complete.registry_status, "verified")
        self.assertEqual(res_complete["pending_review"], 0)

    def test_lgd_duplicate_matching_scenarios(self):
        base_poly = self._wgs84_box(83.80, 25.48, 83.82, 25.50)
        seed = Village.objects.create(
            name="Gahmar",
            district="Ghazipur",
            subdistrict="Zamania",
            state="Uttar Pradesh",
            lgd_code="205884",
            location=Point(83.81, 25.49, srid=4326),
            boundary=MultiPolygon(base_poly, srid=4326),
            boundary_source="LGD / Survey of India",
            boundary_version="2024-v1",
            registry_status="verified",
        )

        # 1. Same LGD code, same district and state -> exact_lgd_match & repeated import stays idempotent
        match1, status1, _ = detect_duplicate_candidate("Gahmar", "Ghazipur", "Uttar Pradesh", lgd_code="205884")
        self.assertEqual(status1, "exact_lgd_match")
        self.assertEqual(match1.id, seed.id)

        # 2. Same LGD code, different state -> duplicate_flagged, never merges
        match2, status2, reason2 = detect_duplicate_candidate("Gahmar", "Ghazipur", "Rajasthan", lgd_code="205884")
        self.assertEqual(status2, "duplicate_flagged")
        self.assertEqual(match2.id, seed.id)
        self.assertIn("state", reason2.lower())

        # 3. Same LGD code, different district -> duplicate_flagged, never merges
        match3, status3, reason3 = detect_duplicate_candidate("Gahmar", "Varanasi", "Uttar Pradesh", lgd_code="205884")
        self.assertEqual(status3, "duplicate_flagged")
        self.assertEqual(match3.id, seed.id)
        self.assertIn("district", reason3.lower())

        # 4. Different LGD code with identical (name, district, state) -> duplicate_flagged, never overwrites
        match4, status4, reason4 = detect_duplicate_candidate("Gahmar", "Ghazipur", "Uttar Pradesh", lgd_code="999888")
        self.assertEqual(status4, "duplicate_flagged")
        self.assertEqual(match4.id, seed.id)
        self.assertIn("conflict", reason4.lower())

        # 5. Same name in different district (no LGD conflict) -> new_record, distinct entity allowed
        match5, status5, _ = detect_duplicate_candidate("Gahmar", "Jaunpur", "Uttar Pradesh", lgd_code="206111")
        self.assertIsNone(match5)
        self.assertEqual(status5, "new_record")

        # 6. Repeated imports & conflict rejection end-to-end via import_village_records
        poly_jaunpur = self._wgs84_box(82.65, 25.74, 82.67, 25.76)
        res = import_village_records(
            [
                # Repeated import of existing verified village -> updates non-destructively
                {
                    "name": "Gahmar",
                    "district": "Ghazipur",
                    "subdistrict": "Zamania",
                    "state": "Uttar Pradesh",
                    "lgd_code": "205884",
                    "boundary": base_poly,
                    "boundary_source": "LGD / Survey of India",
                    "boundary_version": "2024-v1",
                },
                # Conflicting state for existing LGD -> flagged_conflict, skipped, original intact
                {
                    "name": "Gahmar",
                    "district": "Ghazipur",
                    "state": "Rajasthan",
                    "lgd_code": "205884",
                    "latitude": 25.0,
                    "longitude": 73.8,
                },
                # Conflicting LGD for same (name, district, state) -> flagged_conflict, original intact
                {
                    "name": "Gahmar",
                    "district": "Ghazipur",
                    "state": "Uttar Pradesh",
                    "lgd_code": "999888",
                    "latitude": 25.49,
                    "longitude": 83.81,
                },
                # Legitimate homonym in different district -> created cleanly
                {
                    "name": "Gahmar",
                    "district": "Jaunpur",
                    "subdistrict": "Sadar",
                    "state": "Uttar Pradesh",
                    "lgd_code": "206111",
                    "boundary": poly_jaunpur,
                    "boundary_source": "LGD / Survey of India",
                    "boundary_version": "2024-v1",
                },
            ]
        )
        self.assertEqual(res["updated"], 1)
        self.assertEqual(res["created"], 1)
        self.assertEqual(res["flagged_for_review"], 2)
        self.assertEqual(res["skipped"], 2)
        seed.refresh_from_db()
        self.assertEqual(seed.state, "Uttar Pradesh")
        self.assertEqual(seed.lgd_code, "205884")
        self.assertEqual(seed.registry_status, "verified")
        self.assertTrue(Village.objects.filter(name="Gahmar", district="Jaunpur", lgd_code="206111").exists())

    def test_coerce_multipolygon_crs_enforcement(self):
        # 1. Valid EPSG:4326 geometry
        mp_wgs84 = coerce_multipolygon(self._wgs84_box(83.80, 25.48, 83.84, 25.52, srid=4326))
        self.assertIsInstance(mp_wgs84, MultiPolygon)
        self.assertEqual(mp_wgs84.srid, 4326)

        # GeoJSON dict without CRS fails; with explicit crs succeeds
        geojson_no_crs = json.loads(self._wgs84_box(83.80, 25.48, 83.84, 25.52).geojson)
        with self.assertRaisesRegex(ValueError, "Missing explicit CRS"):
            coerce_multipolygon(geojson_no_crs)
        mp_geojson_ok = coerce_multipolygon(geojson_no_crs, crs="EPSG:4326")
        self.assertEqual(mp_geojson_ok.srid, 4326)

        # 2. Valid projected geometry (EPSG:32645 UTM Zone 45N) transforms accurately to EPSG:4326
        from pyproj import Transformer
        to_utm45 = Transformer.from_crs("EPSG:4326", "EPSG:32645", always_xy=True)
        minx, miny = to_utm45.transform(83.80, 25.48)
        maxx, maxy = to_utm45.transform(83.84, 25.52)
        utm_poly = Polygon(((minx, miny), (minx, maxy), (maxx, maxy), (maxx, miny), (minx, miny)))  # no srid on obj
        mp_proj = coerce_multipolygon(utm_poly, crs="EPSG:32645")
        self.assertEqual(mp_proj.srid, 4326)
        self.assertAlmostEqual(mp_proj.centroid.x, 83.82, places=3)
        self.assertAlmostEqual(mp_proj.centroid.y, 25.50, places=3)

        # 3. Missing CRS -> rejected
        no_srid_wkt = "POLYGON ((83.80 25.48, 83.80 25.52, 83.84 25.52, 83.84 25.48, 83.80 25.48))"
        with self.assertRaisesRegex(ValueError, "Missing explicit CRS"):
            coerce_multipolygon(no_srid_wkt)
        with self.assertRaisesRegex(ValueError, "Missing explicit CRS"):
            coerce_multipolygon(Polygon(((83.80, 25.48), (83.80, 25.52), (83.84, 25.52), (83.84, 25.48), (83.80, 25.48))))

        # 4. Invalid CRS -> rejected
        with self.assertRaisesRegex(ValueError, "Invalid CRS"):
            coerce_multipolygon(no_srid_wkt, crs="EPSG:999999")
        with self.assertRaisesRegex(ValueError, "Invalid CRS"):
            coerce_multipolygon(no_srid_wkt, crs="NOT_A_VALID_CRS")

        # 5. Invalid geometry (self-intersecting bowtie) -> rejected even with valid SRID
        bowtie = "SRID=4326;POLYGON ((83.0 25.0, 83.1 25.1, 83.1 25.0, 83.0 25.1, 83.0 25.0))"
        with self.assertRaisesRegex(ValueError, "Invalid boundary geometry"):
            coerce_multipolygon(bowtie)

        # 6. Incorrectly labelled CRS -> rejected
        # 6a. UTM meters labelled as EPSG:4326
        with self.assertRaisesRegex(ValueError, "incorrectly labelled"):
            coerce_multipolygon(utm_poly, crs="EPSG:4326")
        # 6b. WGS84 degrees labelled as EPSG:32645
        with self.assertRaisesRegex(ValueError, "incorrectly labelled"):
            coerce_multipolygon(no_srid_wkt, crs="EPSG:32645")
        # 6c. Coordinates far outside declared UTM Zone 45N area_of_use (e.g. >106E falsely labelled EPSG:32645)
        far_easting_poly = Polygon(((2500000, 2800000), (2500000, 2801000), (2501000, 2801000), (2501000, 2800000), (2500000, 2800000)))
        with self.assertRaisesRegex(ValueError, "incorrectly labelled"):
            coerce_multipolygon(far_easting_poly, crs="EPSG:32645")
        # 6d. Explicit geometry SRID conflicting with crs argument
        utm_poly_tagged = Polygon(((minx, miny), (minx, maxy), (maxx, maxy), (maxx, miny), (minx, miny)), srid=32645)
        with self.assertRaisesRegex(ValueError, "Conflicting CRS"):
            coerce_multipolygon(utm_poly_tagged, crs="EPSG:32610")


class RegistryDataMigrationAuditTests(TestCase):
    """Isolated tests for Phase 4 Remediation 1.1: status reconciliation, rollback, and monitoring independence."""

    @staticmethod
    def _poly(minx=83.80, miny=25.48, maxx=83.82, maxy=25.50):
        return MultiPolygon(
            Polygon(((minx, miny), (minx, maxy), (maxx, maxy), (maxx, miny), (minx, miny)), srid=4326),
            srid=4326,
        )

    def test_reconcile_dry_run_apply_idempotency_and_rollback(self):
        from io import StringIO
        from django.core.management import call_command

        b_seed = self._poly(83.80, 25.48, 83.82, 25.50)
        b_partial = self._poly(83.70, 25.40, 83.72, 25.42)
        b_complete = self._poly(83.60, 25.30, 83.62, 25.32)

        v_seed = Village.objects.create(
            name="__LegacySeed__",
            district="Ghazipur",
            state="Uttar Pradesh",
            location=Point(83.81, 25.49, srid=4326),
            boundary=b_seed,
            area_hectares=410.0,
            population=3200,
            registry_status="verified",
        )
        v_partial = Village.objects.create(
            name="__LegacyPartial__",
            district="Ghazipur",
            state="Uttar Pradesh",
            lgd_code="205999",
            location=Point(83.71, 25.41, srid=4326),
            boundary=b_partial,
            registry_status="verified",
        )
        v_complete = Village.objects.create(
            name="__VerifiedComplete__",
            district="Ghazipur",
            subdistrict="Zamania",
            state="Uttar Pradesh",
            lgd_code="205884",
            location=Point(83.61, 25.31, srid=4326),
            boundary=b_complete,
            boundary_source="LGD / Survey of India",
            boundary_version="2024-v1",
            registry_status="verified",
        )
        v_unverified = Village.objects.create(
            name="__AlreadyUnverified__",
            district="Etawah",
            state="Uttar Pradesh",
            location=Point(79.02, 26.78, srid=4326),
            registry_status="unverified",
        )
        v_pending = Village.objects.create(
            name="__AlreadyPending__",
            district="Etawah",
            state="Uttar Pradesh",
            lgd_code="205777",
            location=Point(79.10, 26.80, srid=4326),
            registry_status="pending_review",
        )
        v_flagged = Village.objects.create(
            name="__AlreadyFlagged__",
            district="Etawah",
            state="Uttar Pradesh",
            location=Point(79.15, 26.82, srid=4326),
            registry_status="duplicate_flagged",
        )

        # 1. Dry-run executes read-only, identifies only falsely verified rows, modifies nothing
        with tempfile.TemporaryDirectory() as tmp:
            backup_path = os.path.join(tmp, "registry_backup.json")
            out_buf = StringIO()
            call_command(
                "reconcile_registry_statuses",
                "--dry-run",
                "--backup-file",
                backup_path,
                stdout=out_buf,
            )
            dry_res = json.loads(out_buf.getvalue())
            self.assertTrue(dry_res["dry_run"])
            self.assertEqual(dry_res["total_inspected"], 6)
            self.assertEqual(dry_res["verified_retained"], 1)
            self.assertEqual(dry_res["transition_candidates"], 2)
            self.assertEqual(dry_res["updated_count"], 0)
            self.assertEqual(dry_res["to_unverified"], 1)
            self.assertEqual(dry_res["to_pending_review"], 1)
            self.assertEqual(dry_res["already_non_verified_retained"], 3)

            for v_obj in (v_seed, v_partial, v_complete):
                v_obj.refresh_from_db()
                self.assertEqual(v_obj.registry_status, "verified")

            # 2. Apply transition -> legacy missing-provenance transitions safely without mutating geometry/admin fields
            apply_out = StringIO()
            call_command(
                "reconcile_registry_statuses",
                "--apply",
                "--backup-file",
                backup_path,
                stdout=apply_out,
            )
            apply_res = json.loads(apply_out.getvalue())
            self.assertFalse(apply_res["dry_run"])
            self.assertEqual(apply_res["updated_count"], 2)
            self.assertEqual(apply_res["verified_retained"], 1)

            v_seed.refresh_from_db()
            v_partial.refresh_from_db()
            v_complete.refresh_from_db()
            v_unverified.refresh_from_db()
            v_pending.refresh_from_db()
            v_flagged.refresh_from_db()

            self.assertEqual(v_seed.registry_status, "unverified")
            self.assertIsNone(v_seed.lgd_code)
            self.assertEqual(v_seed.boundary_source, "")
            self.assertEqual(v_seed.boundary_version, "")
            self.assertEqual(v_seed.boundary.wkt, b_seed.wkt)
            self.assertEqual(v_seed.area_hectares, 410.0)
            self.assertEqual(v_seed.population, 3200)

            self.assertEqual(v_partial.registry_status, "pending_review")
            self.assertEqual(v_partial.lgd_code, "205999")
            self.assertEqual(v_complete.registry_status, "verified")
            self.assertEqual(v_unverified.registry_status, "unverified")
            self.assertEqual(v_pending.registry_status, "pending_review")
            self.assertEqual(v_flagged.registry_status, "duplicate_flagged")

            # 3. Repeated reconciliation is a clean no-op
            repeat_res = reconcile_registry_statuses(dry_run=False)
            self.assertEqual(repeat_res["transition_candidates"], 0)
            self.assertEqual(repeat_res["updated_count"], 0)
            self.assertEqual(repeat_res["verified_retained"], 1)
            self.assertEqual(repeat_res["already_non_verified_retained"], 5)

            # 4. Repeated import without full provenance does not auto-promote v_seed and LGD conflict cannot overwrite v_complete
            reimport_res = import_village_records(
                [
                    {
                        "name": "__LegacySeed__",
                        "district": "Ghazipur",
                        "state": "Uttar Pradesh",
                        "boundary": b_seed,
                    },
                    {
                        "name": "__VerifiedComplete__",
                        "district": "Ghazipur",
                        "state": "Rajasthan",
                        "lgd_code": "205884",
                        "latitude": 25.0,
                        "longitude": 73.8,
                    },
                ],
                dry_run=False,
            )
            self.assertEqual(reimport_res["updated"], 1)
            self.assertEqual(reimport_res["flagged_for_review"], 1)
            v_seed.refresh_from_db()
            v_complete.refresh_from_db()
            self.assertEqual(v_seed.registry_status, "pending_review")
            self.assertIsNone(v_seed.lgd_code)
            self.assertEqual(v_complete.state, "Uttar Pradesh")
            self.assertEqual(v_complete.lgd_code, "205884")

            # 5. Rollback restores v_seed and v_partial cleanly to their backed-up prior statuses
            rb_out = StringIO()
            call_command(
                "reconcile_registry_statuses",
                "--rollback",
                backup_path,
                "--apply",
                stdout=rb_out,
            )
            rb_res = json.loads(rb_out.getvalue())
            self.assertEqual(rb_res["restored_count"], 2)
            v_seed.refresh_from_db()
            v_partial.refresh_from_db()
            self.assertEqual(v_seed.registry_status, "verified")
            self.assertEqual(v_partial.registry_status, "verified")

    def test_monitoring_and_data_quality_independent_of_registry_status(self):
        from django.conf import settings
        from villages.views import build_village_data_quality_summary

        for status_val, idx in [("unverified", 1), ("pending_review", 2), ("duplicate_flagged", 3)]:
            with tempfile.TemporaryDirectory() as tmp:
                orig_media = settings.MEDIA_ROOT
                settings.MEDIA_ROOT = tmp
                try:
                    v = Village.objects.create(
                        name=f"__MonIndep_{idx}__",
                        district="Ghazipur",
                        state="Uttar Pradesh",
                        location=Point(83.80 + idx * 0.01, 25.48, srid=4326),
                        registry_status=status_val,
                    )
                    # Monitoring pipeline evaluates raster prerequisites (not registry_status)
                    mon_res = monitor_single_village(v, acquire_optical=False, run_prediction=True, run_id=f"reg_ind_{idx}")
                    self.assertNotIn("registry_status", (mon_res.get("error") or "").lower())
                    self.assertIn("Missing required rasters", mon_res.get("error") or "")

                    dq = build_village_data_quality_summary(v.id, village_state=v.state)
                    self.assertEqual(dq["satellite_status"], "acquisition_pending")
                finally:
                    settings.MEDIA_ROOT = orig_media


class Migration0004SchemaBehaviorTest(TransactionTestCase):
    """Verify migration 0004 only changes the DB default and leaves existing rows intact (isolated test DB)."""

    def test_migration_0004_changes_default_only_without_mutating_existing_rows(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        executor = MigrationExecutor(connection)
        restore_targets = [
            target for target in executor.loader.graph.leaf_nodes()
            if target[0] == "villages"
        ]
        old_target = [("villages", "0003_registryimportlog")]
        new_target = [("villages", "0004_alter_village_registry_status")]

        try:
            executor.migrate(old_target)
            old_apps = executor.loader.project_state(old_target).apps
            OldVillage = old_apps.get_model("villages", "Village")
            self.assertEqual(OldVillage._meta.get_field("registry_status").default, "verified")

            legacy_row = OldVillage.objects.create(
                name="__Pre0004LegacyRow__",
                district="Ghazipur",
                state="Uttar Pradesh",
                location=Point(83.82, 25.50, srid=4326),
            )
            self.assertEqual(legacy_row.registry_status, "verified")

            # Migrate forward to 0004 in isolated test DB
            executor = MigrationExecutor(connection)
            executor.migrate(new_target)
            new_apps = executor.loader.project_state(new_target).apps
            NewVillage = new_apps.get_model("villages", "Village")
            self.assertEqual(NewVillage._meta.get_field("registry_status").default, "unverified")

            # Existing row retains previous 'verified' status (no RunPython data mutation in 0004)
            legacy_after = NewVillage.objects.get(pk=legacy_row.pk)
            self.assertEqual(legacy_after.registry_status, "verified")

            # Newly inserted rows post-0004 default to 'unverified'
            post_row = NewVillage.objects.create(
                name="__Post0004NewRow__",
                district="Ghazipur",
                state="Uttar Pradesh",
                location=Point(83.83, 25.51, srid=4326),
            )
            self.assertEqual(post_row.registry_status, "unverified")
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(restore_targets)


class VillageAPIRegistryIntegrityTests(_AuditFixtureMixin, TestCase):
    """
    Isolated tests for Phase 4 Remediation 1.2: REST API read-only registry_status safeguards.
    Uses DRF APIClient directly with the isolated test PostgreSQL database.
    """

    def setUp(self):
        from django.urls import reverse
        from rest_framework.test import APIClient

        self.client = APIClient()
        self.list_url = reverse("village-list-create")

    def _detail_url(self, pk):
        from django.urls import reverse

        return reverse("village-detail", kwargs={"pk": pk})

    def test_1_post_with_verified_registry_status_cannot_bypass(self):
        payload = {
            "name": "__APIPostAttempt__",
            "district": "Ghazipur",
            "state": "Uttar Pradesh",
            "latitude": 25.49,
            "longitude": 83.81,
            "area_hectares": 320.0,
            "population": 1900,
            "registry_status": "verified",
        }
        resp = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["registry_status"], "unverified")
        v = Village.objects.get(pk=resp.data["id"])
        self.assertEqual(v.registry_status, "unverified")

    def test_2_patch_cannot_promote_incomplete_village(self):
        v = Village.objects.create(
            name="__APIPatchAttempt__",
            district="Ghazipur",
            state="Uttar Pradesh",
            location=Point(83.81, 25.49, srid=4326),
            population=1000,
            registry_status="pending_review",
        )
        resp = self.client.patch(
            self._detail_url(v.id),
            {"population": 1250, "registry_status": "verified"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["population"], 1250)
        self.assertEqual(resp.data["registry_status"], "pending_review")
        v.refresh_from_db()
        self.assertEqual(v.population, 1250)
        self.assertEqual(v.registry_status, "pending_review")

    def test_3_put_cannot_bypass_restriction(self):
        v = Village.objects.create(
            name="__APIPutAttempt__",
            district="Rajsamand",
            state="Rajasthan",
            location=Point(73.83, 25.07, srid=4326),
            area_hectares=500.0,
            population=2100,
            registry_status="unverified",
        )
        resp = self.client.put(
            self._detail_url(v.id),
            {
                "name": "__APIPutAttempt__",
                "district": "Rajsamand",
                "state": "Rajasthan",
                "latitude": 25.08,
                "longitude": 73.84,
                "area_hectares": 525.0,
                "population": 2200,
                "registry_status": "verified",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["area_hectares"], 525.0)
        self.assertEqual(resp.data["registry_status"], "unverified")
        v.refresh_from_db()
        self.assertEqual(v.registry_status, "unverified")

    def test_4_complete_verified_village_retains_status_across_api_updates(self):
        poly = MultiPolygon(
            Polygon(((83.80, 25.48), (83.80, 25.50), (83.82, 25.50), (83.82, 25.48), (83.80, 25.48)), srid=4326),
            srid=4326,
        )
        v = Village.objects.create(
            name="__APIVerifiedRetain__",
            district="Ghazipur",
            subdistrict="Zamania",
            state="Uttar Pradesh",
            lgd_code="205884",
            location=Point(83.81, 25.49, srid=4326),
            boundary=poly,
            boundary_source="LGD / Survey of India",
            boundary_version="2024-v1",
            population=25000,
            registry_status="verified",
        )
        resp = self.client.patch(
            self._detail_url(v.id),
            {"population": 26100, "registry_status": "unverified"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["population"], 26100)
        self.assertEqual(resp.data["registry_status"], "verified")
        v.refresh_from_db()
        self.assertEqual(v.registry_status, "verified")

    def test_5_incomplete_village_remains_unverified_after_ordinary_api_updates(self):
        v = Village.objects.create(
            name="__APIOrdinaryUpdate__",
            district="Etawah",
            state="Uttar Pradesh",
            location=Point(79.02, 26.78, srid=4326),
            area_hectares=400.0,
            population=1800,
        )
        self.assertEqual(v.registry_status, "unverified")
        resp = self.client.patch(
            self._detail_url(v.id),
            {"area_hectares": 412.5, "population": 1850},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["registry_status"], "unverified")
        v.refresh_from_db()
        self.assertEqual(v.area_hectares, 412.5)
        self.assertEqual(v.registry_status, "unverified")

    def test_6_internal_reconciliation_and_import_workflows_still_work(self):
        poly = Polygon(((83.75, 25.45), (83.75, 25.47), (83.77, 25.47), (83.77, 25.45), (83.75, 25.45)), srid=4326)
        res = import_village_records(
            [
                {
                    "name": "__APIInternalComplete__",
                    "district": "Ghazipur",
                    "subdistrict": "Zamania",
                    "state": "Uttar Pradesh",
                    "lgd_code": "205950",
                    "boundary": poly,
                    "boundary_source": "LGD / Survey of India",
                    "boundary_version": "2024-v1",
                },
                {
                    "name": "__APIInternalPartial__",
                    "district": "Ghazipur",
                    "state": "Uttar Pradesh",
                    "latitude": 25.48,
                    "longitude": 83.78,
                },
            ],
            target_state="Uttar Pradesh",
        )
        self.assertEqual(res["created"], 2)
        v_comp = Village.objects.get(name="__APIInternalComplete__", district="Ghazipur")
        v_part = Village.objects.get(name="__APIInternalPartial__", district="Ghazipur")
        self.assertEqual(v_comp.registry_status, "verified")
        self.assertEqual(v_part.registry_status, "pending_review")

        # False 'verified' created internally still reconciles cleanly
        v_false = Village.objects.create(
            name="__APIReconcileFalse__",
            district="Etawah",
            state="Uttar Pradesh",
            location=Point(79.10, 26.80, srid=4326),
            registry_status="verified",
        )
        rec_res = reconcile_registry_statuses(dry_run=False)
        self.assertEqual(rec_res["verified_retained"], 1)
        self.assertEqual(rec_res["updated_count"], 1)
        v_false.refresh_from_db()
        self.assertEqual(v_false.registry_status, "unverified")

    def test_7_monitoring_and_lulc_prediction_independent_of_registry_status(self):
        from unittest.mock import patch
        from django.conf import settings
        import ml.train_random_forest as trf
        import satellite.management.commands.acquire_sentinel2_optical as acq_mod
        import satellite.services.ingestion as ing_mod

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            orig_fn = trf.get_base_and_media_dirs
            settings.MEDIA_ROOT = tmp
            trf.get_base_and_media_dirs = lambda: (settings.BASE_DIR, tmp)
            try:
                v, stac_resp = self._create_isolated_fixture(tmp, village_id=99971)
                v.registry_status = "unverified"
                v.save(update_fields=["registry_status", "updated_at"])

                with patch.object(acq_mod, "search_sentinel2_scenes", return_value=stac_resp), \
                     patch.object(ing_mod, "search_sentinel2_scenes", return_value=stac_resp):
                    mon_res = monitor_single_village(
                        v,
                        acquire_optical=True,
                        run_prediction=True,
                        run_id="api_int_mon_01",
                    )

                self.assertEqual(mon_res["status"], "completed")
                self.assertEqual(mon_res["prediction_status"], "completed")
                self.assertTrue(os.path.isfile(mon_res["prediction_path"]))
                v.refresh_from_db()
                self.assertEqual(v.monitoring_status, "completed")
                self.assertEqual(v.registry_status, "unverified")
            finally:
                trf.get_base_and_media_dirs = orig_fn
                settings.MEDIA_ROOT = orig_media


class ProductionPreflightRollbackTests(TestCase):
    """
    Isolated tests for Phase 4 Remediation 1.3:
    Validates rollback using the prepared production backup manifest format,
    checksum verification, identity verification, --confirm-db protection,
    and idempotent repeated rollback without modifying production records.
    """

    def test_rollback_from_prepared_production_backup_manifest_in_isolated_db(self):
        from io import StringIO
        from django.conf import settings
        from django.core.management import call_command
        from django.utils import timezone

        backup_path = os.path.join(
            str(settings.BASE_DIR),
            "backups",
            "registry",
            "registry_reconciliation_backup_20261212T2108Z.json",
        )
        self.assertTrue(os.path.isfile(backup_path), f"Prepared backup missing at {backup_path}")
        with open(backup_path, "r", encoding="utf-8") as fh:
            backup_payload = json.load(fh)

        records = backup_payload["backup_records"]
        self.assertEqual(len(records), 20)
        self.assertTrue(backup_payload.get("checksum_sha256"))

        # Stage isolated test DB mirror of all 20 pilot villages with exact IDs/identities
        expected_wkt_by_id = {}
        for idx, rec in enumerate(records):
            dx = idx * 0.05
            poly = MultiPolygon(
                Polygon(
                    (
                        (73.0 + dx, 25.0),
                        (73.0 + dx, 25.02),
                        (73.02 + dx, 25.02),
                        (73.02 + dx, 25.0),
                        (73.0 + dx, 25.0),
                    ),
                    srid=4326,
                ),
                srid=4326,
            )
            v = Village.objects.create(
                id=rec["id"],
                name=rec["name"],
                district=rec["district"],
                subdistrict=rec["subdistrict"],
                state=rec["state"],
                lgd_code=rec["lgd_code"],
                location=Point(73.01 + dx, 25.01, srid=4326),
                boundary=poly,
                boundary_source=rec["boundary_source"],
                boundary_version=rec["boundary_version"],
                area_hectares=500.0 + idx,
                population=2000 + idx,
                registry_status=rec["previous_status"],
                monitoring_status=rec["monitoring_status_preserved"],
            )
            expected_wkt_by_id[v.id] = v.boundary.wkt

        # Transition all 20 isolated records via reconciliation
        rec_res = reconcile_registry_statuses(dry_run=False, missing_provenance_mode="auto")
        self.assertEqual(rec_res["total_inspected"], 20)
        self.assertEqual(rec_res["updated_count"], 20)
        self.assertEqual(rec_res["to_unverified"], 20)
        self.assertEqual(Village.objects.filter(registry_status="unverified").count(), 20)

        # Rollback from prepared production backup manifest in isolated test DB
        rb_out = StringIO()
        call_command("reconcile_registry_statuses", "--rollback", backup_path, "--apply", stdout=rb_out)
        rb_res = json.loads(rb_out.getvalue())
        self.assertTrue(rb_res["checksum_verified"])
        self.assertEqual(rb_res["total_backup_records"], 20)
        self.assertEqual(rb_res["restored_count"], 20)
        self.assertEqual(rb_res["already_matching_count"], 0)
        self.assertEqual(rb_res["missing_ids"], [])

        # Confirm original statuses, provenance values, boundaries, and monitoring_status preserved
        for idx, rec in enumerate(records):
            v = Village.objects.get(pk=rec["id"])
            self.assertEqual(v.registry_status, "verified")
            self.assertEqual(v.lgd_code, rec["lgd_code"])
            self.assertEqual(v.subdistrict, rec["subdistrict"])
            self.assertEqual(v.boundary_source, rec["boundary_source"])
            self.assertEqual(v.boundary_version, rec["boundary_version"])
            self.assertEqual(v.monitoring_status, rec["monitoring_status_preserved"])
            self.assertEqual(v.boundary.wkt, expected_wkt_by_id[v.id])
            self.assertEqual(v.area_hectares, 500.0 + idx)
            self.assertEqual(v.population, 2000 + idx)

        # Repeated rollback must be an idempotent no-op
        rb_repeat_out = StringIO()
        call_command("reconcile_registry_statuses", "--rollback", backup_path, "--apply", stdout=rb_repeat_out)
        rb_repeat_res = json.loads(rb_repeat_out.getvalue())
        self.assertTrue(rb_repeat_res["checksum_verified"])
        self.assertEqual(rb_repeat_res["restored_count"], 0)
        self.assertEqual(rb_repeat_res["already_matching_count"], 20)

    def test_backup_checksum_identity_mismatch_and_confirm_db_guards(self):
        from django.core.management import CommandError, call_command

        v = Village.objects.create(
            name="__GuardVillage__",
            district="Ghazipur",
            subdistrict="Zamania",
            state="Uttar Pradesh",
            lgd_code="205999",
            location=Point(83.81, 25.49, srid=4326),
            registry_status="verified",
        )
        manifest = reconcile_registry_statuses(dry_run=True)
        self.assertEqual(manifest["updated_count"], 0)

        # Reconcile -> transitions partial village to pending_review while keeping lgd_code & subdistrict
        apply_res = reconcile_registry_statuses(dry_run=False)
        self.assertEqual(apply_res["to_pending_review"], 1)
        v.refresh_from_db()
        self.assertEqual(v.registry_status, "pending_review")

        # Tampered checksum is rejected cleanly without mutating DB
        tampered = json.loads(json.dumps(manifest))
        tampered["checksum_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Backup checksum mismatch"):
            rollback_registry_statuses(tampered, dry_run=False)
        v.refresh_from_db()
        self.assertEqual(v.registry_status, "pending_review")

        # Identity mismatch (wrong village name for same ID) is rejected cleanly without mutating DB
        wrong_id_manifest = json.loads(json.dumps(manifest))
        wrong_id_manifest["backup_records"][0]["name"] = "__DifferentVillageName__"
        del wrong_id_manifest["checksum_sha256"]
        with self.assertRaisesRegex(ValueError, "Identity mismatch"):
            rollback_registry_statuses(wrong_id_manifest, dry_run=False)
        v.refresh_from_db()
        self.assertEqual(v.registry_status, "pending_review")

        # Wrong --confirm-db fails immediately
        with self.assertRaisesRegex(CommandError, "does not match --confirm-db"):
            call_command("reconcile_registry_statuses", "--dry-run", "--confirm-db", "wrong_database_name")

        # Valid manifest restores original status and preserves LGD/subdistrict
        rb_res = rollback_registry_statuses(manifest, dry_run=False)
        self.assertTrue(rb_res["checksum_verified"])
        self.assertEqual(rb_res["restored_count"], 1)
        v.refresh_from_db()
        self.assertEqual(v.registry_status, "verified")
        self.assertEqual(v.lgd_code, "205999")
        self.assertEqual(v.subdistrict, "Zamania")


class SpatialCoverageValidationTests(TestCase):
    """
    Isolated tests for Phase 4 Remediation 2.0:
    Synthetic geometry & raster tests covering full/partial/outside coverage,
    internal NoData holes, differing CRS/resolution, misaligned grids,
    invalid geographic CRS rejection, and exact 100 px = 1 ha / 500 px = 5 ha metrics.
    """

    @staticmethod
    def _build_synthetic_village(village_id, minx=500000.0, miny=2799500.0, maxx=500500.0, maxy=2800000.0, src_crs="EPSG:32645"):
        from pyproj import Transformer

        tr_wgs = Transformer.from_crs(src_crs, "EPSG:4326", always_xy=True)
        # Reproject ring corners cleanly into EPSG:4326
        pts = [
            tr_wgs.transform(minx, miny),
            tr_wgs.transform(minx, maxy),
            tr_wgs.transform(maxx, maxy),
            tr_wgs.transform(maxx, miny),
            tr_wgs.transform(minx, miny),
        ]
        cx, cy = tr_wgs.transform((minx + maxx) / 2.0, (miny + maxy) / 2.0)
        poly = MultiPolygon(Polygon(pts, srid=4326), srid=4326)
        return Village.objects.create(
            id=village_id,
            name=f"__CovSynth_{village_id}__",
            district="SynthDist",
            state="Uttar Pradesh",
            location=Point(cx, cy, srid=4326),
            boundary=poly,
            registry_status="unverified",
        )

    @staticmethod
    def _write_raster(path, arr, transform, crs, dtype="float32", nodata=-9999.0):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            height=arr.shape[0],
            width=arr.shape[1],
            count=1,
            dtype=dtype,
            crs=crs,
            transform=transform,
            nodata=nodata,
        ) as dst:
            dst.write(arr, 1)

    def _stage_raster_stack(
        self,
        media_root,
        village_id,
        *,
        shape=(50, 50),
        res=10.0,
        origin=(500000.0, 2800000.0),
        crs="EPSG:32645",
        opt_shape=None,
        opt_res=None,
        opt_origin=None,
        opt_crs=None,
        vv_slice=None,
        dem_slice=None,
        hole_slice=None,
        cloud_slice=None,
        pred_mask=None,
        include_sar_cr=True,
    ):
        tr = from_origin(origin[0], origin[1], res, res)
        h, w = shape
        vv = np.full((h, w), -10.5, dtype=np.float32)
        vh = np.full((h, w), -17.8, dtype=np.float32)
        if vv_slice is not None:
            m = np.zeros((h, w), dtype=bool)
            m[vv_slice] = True
            vv[~m] = -9999.0
            vh[~m] = -9999.0

        el = np.full((h, w), 82.0, dtype=np.float32)
        sl = np.full((h, w), 1.8, dtype=np.float32)
        if dem_slice is not None:
            dm = np.zeros((h, w), dtype=bool)
            dm[dem_slice] = True
            el[~dm] = -9999.0
            sl[~dm] = -9999.0

        if hole_slice is not None:
            vv[hole_slice] = -9999.0
            vh[hole_slice] = -9999.0
            el[hole_slice] = -9999.0
            sl[hole_slice] = -9999.0

        sar_valid = (vv != -9999.0) & (vh != -9999.0)
        sar_cr = np.where(sar_valid, vh - vv, -9999.0).astype(np.float32)

        wc = np.full((h, w), 40, dtype=np.uint8)
        if pred_mask is None:
            pred = np.where(sar_valid & (el != -9999.0), 40, 0).astype(np.uint8)
        else:
            pred = pred_mask.astype(np.uint8)

        sar_dir = os.path.join(media_root, "satellite", "sar", f"village_{village_id}", "S1A_SYNTH")
        dem_dir = os.path.join(media_root, "satellite", "dem", f"village_{village_id}")
        wc_dir = os.path.join(media_root, "satellite", "worldcover", f"village_{village_id}")
        opt_dir = os.path.join(media_root, "satellite", "optical", f"village_{village_id}")

        self._write_raster(os.path.join(sar_dir, "VV_db.tif"), vv, tr, crs)
        self._write_raster(os.path.join(sar_dir, "VH_db.tif"), vh, tr, crs)
        if include_sar_cr:
            self._write_raster(os.path.join(sar_dir, "SAR_CrossRatio_VH_VV.tif"), sar_cr, tr, crs)
        self._write_raster(os.path.join(dem_dir, "elevation_aligned.tif"), el, tr, crs)
        self._write_raster(os.path.join(dem_dir, "slope_aligned.tif"), sl, tr, crs)
        self._write_raster(os.path.join(wc_dir, "worldcover_aligned.tif"), wc, tr, crs, dtype="uint8", nodata=0)
        self._write_raster(os.path.join(wc_dir, "rf_predicted_lulc.tif"), pred, tr, crs, dtype="uint8", nodata=0)

        oh, ow = opt_shape or shape
        ores = opt_res or res
        oorig = opt_origin or origin
        ocrs = opt_crs or crs
        otr = from_origin(oorig[0], oorig[1], ores, ores)
        ndvi = np.full((oh, ow), 0.48, dtype=np.float32)
        ndwi = np.full((oh, ow), -0.32, dtype=np.float32)
        scl = np.full((oh, ow), 4, dtype=np.uint8)
        if cloud_slice is not None:
            ndvi[cloud_slice] = np.nan
            ndwi[cloud_slice] = np.nan
            scl[cloud_slice] = 9  # High-probability cloud

        self._write_raster(os.path.join(opt_dir, "NDVI.tif"), ndvi, otr, ocrs, nodata=np.nan)
        self._write_raster(os.path.join(opt_dir, "NDWI.tif"), ndwi, otr, ocrs, nodata=np.nan)
        self._write_raster(os.path.join(opt_dir, "SCL.tif"), scl, otr, ocrs, dtype="uint8", nodata=0)

    def test_area_unit_identities_resolutions_and_invalid_crs(self):
        # Exact 10m pixel metrics: 100 px = 1 ha = 0.01 km^2, 500 px = 5 ha = 0.05 km^2
        tr10 = from_origin(500000.0, 2800000.0, 10.0, 10.0)
        self.assertAlmostEqual(get_raster_pixel_area_hectares("EPSG:32645", tr10), 0.01, places=6)
        s100 = calculate_raster_area_summary(100, "EPSG:32645", tr10)
        self.assertEqual(s100["area_hectares"], 1.0)
        self.assertEqual(s100["area_sq_km"], 0.01)
        s500 = calculate_raster_area_summary(500, "EPSG:32645", tr10)
        self.assertEqual(s500["area_hectares"], 5.0)
        self.assertEqual(s500["area_sq_km"], 0.05)

        # Non-10m resolutions scale quadratically (20m = 400 m^2 = 0.04 ha, 30m = 900 m^2 = 0.09 ha)
        tr20 = from_origin(500000.0, 2800000.0, 20.0, 20.0)
        self.assertAlmostEqual(get_raster_pixel_area_hectares("EPSG:32645", tr20), 0.04, places=6)
        self.assertEqual(calculate_raster_area_summary(25, "EPSG:32645", tr20)["area_hectares"], 1.0)

        tr30 = from_origin(500000.0, 2800000.0, 30.0, 30.0)
        self.assertAlmostEqual(get_raster_pixel_area_hectares("EPSG:6933", tr30), 0.09, places=6)

        # Geographic / missing CRSs must raise ValueError
        deg_tr = from_origin(75.0, 25.0, 0.0001, 0.0001)
        for bad_crs in ("EPSG:4326", "EPSG:4269", None):
            with self.assertRaises(ValueError):
                get_raster_pixel_area_hectares(bad_crs, deg_tr)

    def test_synthetic_coverage_full_partial_holes_outside_crs_resolution_misaligned(self):
        from django.conf import settings
        from villages.services.coverage import assess_village_spatial_coverage

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                # 1. Fully covered village (500m x 500m = 25 ha)
                v_full = self._build_synthetic_village(98001)
                self._stage_raster_stack(tmp, v_full.id, shape=(50, 50), res=10.0)
                r_full = assess_village_spatial_coverage(v_full, media_root=tmp)
                self.assertEqual(r_full["coverage_class"], "complete_coverage")
                self.assertGreaterEqual(r_full["predicted_coverage_pct"], 99.0)
                self.assertGreaterEqual(r_full["common_all9_pct"], 99.0)
                self.assertLessEqual(r_full["nodata_in_poly_pct"], 1.0)

                # 2. Partially covered village (65% covered -> partial_coverage; 20% covered -> insufficient_coverage)
                v_part = self._build_synthetic_village(98002)
                self._stage_raster_stack(tmp, v_part.id, shape=(50, 50), res=10.0, dem_slice=(slice(None), slice(0, 32)))
                r_part = assess_village_spatial_coverage(v_part, media_root=tmp)
                self.assertEqual(r_part["coverage_class"], "partial_coverage")
                self.assertTrue(60.0 <= r_part["predicted_coverage_pct"] <= 68.0)
                self.assertTrue(30.0 <= r_part["nodata_in_poly_pct"] <= 40.0)

                v_insuff = self._build_synthetic_village(98003)
                self._stage_raster_stack(tmp, v_insuff.id, shape=(50, 50), res=10.0, dem_slice=(slice(None), slice(0, 10)))
                r_insuff = assess_village_spatial_coverage(v_insuff, media_root=tmp)
                self.assertEqual(r_insuff["coverage_class"], "insufficient_coverage")
                self.assertAlmostEqual(r_insuff["dem_valid_pct"], 20.0, delta=1.5)
                self.assertAlmostEqual(r_insuff["sar_valid_pct"], 100.0, delta=1.5)
                self.assertAlmostEqual(r_insuff["predicted_coverage_pct"], 20.0, delta=1.5)

                # 3. Village completely outside raster footprint (shifted +50 km east)
                v_out = self._build_synthetic_village(98004, minx=550000.0, maxx=550500.0)
                self._stage_raster_stack(tmp, v_out.id, shape=(50, 50), res=10.0, origin=(500000.0, 2800000.0))
                r_out = assess_village_spatial_coverage(v_out, media_root=tmp)
                self.assertEqual(r_out["coverage_class"], "unavailable_or_invalid")
                self.assertEqual(r_out["predicted_coverage_pct"], 0.0)
                self.assertEqual(r_out["nodata_in_poly_pct"], 100.0)

                # 4. Internal NoData holes + cloud hole (10x10 SAR/DEM hole = 4% + 10x10 cloud hole = 4%)
                v_hole = self._build_synthetic_village(98005)
                self._stage_raster_stack(
                    tmp,
                    v_hole.id,
                    shape=(50, 50),
                    res=10.0,
                    hole_slice=(slice(10, 20), slice(10, 20)),
                    cloud_slice=(slice(25, 35), slice(25, 35)),
                )
                r_hole = assess_village_spatial_coverage(v_hole, media_root=tmp)
                self.assertTrue(94.0 <= r_hole["predicted_coverage_pct"] <= 97.5)
                self.assertTrue(90.0 <= r_hole["common_all9_pct"] <= 93.5)

                # 5. Different pixel resolution (20 m x 20 m -> 25 x 25 = 625 px = 25 ha!)
                v_res20 = self._build_synthetic_village(98006)
                self._stage_raster_stack(tmp, v_res20.id, shape=(25, 25), res=20.0)
                r_res20 = assess_village_spatial_coverage(v_res20, media_root=tmp)
                self.assertAlmostEqual(r_res20["pixel_area_ha"], 0.04, places=6)
                self.assertEqual(r_res20["coverage_class"], "complete_coverage")
                self.assertAlmostEqual(r_res20["predicted_in_poly_ha"], 25.0, delta=0.5)

                # 6. Different CRS (EPSG:32643 Rajasthan UTM Zone 43N)
                v_crs43 = self._build_synthetic_village(98007, minx=350000.0, miny=2769500.0, maxx=350500.0, maxy=2770000.0, src_crs="EPSG:32643")
                self._stage_raster_stack(tmp, v_crs43.id, shape=(50, 50), res=10.0, origin=(350000.0, 2770000.0), crs="EPSG:32643")
                r_crs43 = assess_village_spatial_coverage(v_crs43, media_root=tmp)
                self.assertEqual(r_crs43["coverage_class"], "complete_coverage")
                self.assertGreaterEqual(r_crs43["predicted_coverage_pct"], 99.0)

                # 7. Misaligned optical grid (different CRS EPSG:32644 + coarser 20 m + sub-pixel shifted origin)
                # Under Remediation 2.5, unaligned mandatory features MUST NOT silently produce complete_coverage.
                from pyproj import Transformer
                v_mis = self._build_synthetic_village(98008)
                tr_45_to_44 = Transformer.from_crs("EPSG:32645", "EPSG:32644", always_xy=True)
                # Shift optical extent 100 m west/north so transformed bounds cover the 500 m box completely
                ox, oy = tr_45_to_44.transform(499800.0, 2800200.0)
                self._stage_raster_stack(
                    tmp,
                    v_mis.id,
                    shape=(50, 50),
                    res=10.0,
                    origin=(500000.0, 2800000.0),
                    crs="EPSG:32645",
                    opt_shape=(50, 50),
                    opt_res=20.0,
                    opt_origin=(ox, oy),
                    opt_crs="EPSG:32644",
                )
                r_mis = assess_village_spatial_coverage(v_mis, media_root=tmp)
                self.assertFalse(r_mis["feature_validation"]["passed"])
                self.assertEqual(r_mis["coverage_class"], "unavailable_or_invalid")
                self.assertNotEqual(r_mis["coverage_class"], "complete_coverage")
                self.assertTrue(any("CRS" in err or "transform" in err or "dimensions" in err for err in r_mis["feature_validation"]["errors"]))
            finally:
                settings.MEDIA_ROOT = orig_media


class SpatialCoverageRemediationTests(TestCase):
    """
    Isolated synthetic tests for Phase 4 Remediation 2.1:
    1. Multi-tile Copernicus DEM mosaicking across 1° grid seams + incomplete mosaic rejection.
    2. Sentinel-1 SAR full-AOI scene selection, compatibility enforcement, multi-scene mosaicking,
       and strict NoData preservation for partial coverage.
    3. Sentinel-2 multi-MGRS same-date mosaicking (same CRS & cross-UTM), observation count non-doubling,
       and multi-tile candidate selection.
    4. Coverage API integration (Analytics, State Summary, Report JSON/CSV, Monitoring separation).
    """

    @staticmethod
    def _write_gtiff(path, arr, transform, crs, dtype="float32", nodata=-9999.0):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            height=arr.shape[0],
            width=arr.shape[1],
            count=1,
            dtype=dtype,
            crs=crs,
            transform=transform,
            nodata=nodata,
        ) as dst:
            dst.write(arr.astype(dtype), 1)

    @staticmethod
    def _make_lonlat_village(village_id, west=78.995, south=26.900, east=79.005, north=26.910):
        pts = [(west, south), (west, north), (east, north), (east, south), (west, south)]
        poly = MultiPolygon(Polygon(pts, srid=4326), srid=4326)
        return Village.objects.create(
            id=village_id,
            name=f"__RemSynth_{village_id}__",
            district="Etawah",
            state="Uttar Pradesh",
            location=Point((west + east) / 2.0, (south + north) / 2.0, srid=4326),
            boundary=poly,
            registry_status="unverified",
            monitoring_status="completed",
        )

    def test_dem_multi_tile_mosaicking_and_incomplete_rejection(self):
        from django.conf import settings
        from unittest.mock import patch
        from satellite.services.dem_ingestion import download_and_clip_dem

        village = self._make_lonlat_village(98101, west=78.995, south=26.900, east=79.005, north=26.910)
        res_deg = 0.00025  # ~27.8 m synthetic 30m DEM resolution

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                tile_w = os.path.join(tmp, "tiles", "Copernicus_DSM_COG_10_N26_00_E078_00_DEM.tif")
                tile_e = os.path.join(tmp, "tiles", "Copernicus_DSM_COG_10_N26_00_E079_00_DEM.tif")
                tile_bad_res = os.path.join(tmp, "tiles", "BadRes_E079.tif")

                # West tile: [78.990, 79.000], height=56, width=40 (covers west half across 79.0E seam)
                arr_w = np.full((56, 40), 160.0, dtype=np.float32)
                arr_w[16:22, 24:30] = 0.0  # Sea-level 0.0 m inside village boundary [78.995..79.000] must be preserved
                self._write_gtiff(tile_w, arr_w, from_origin(78.990, 26.912, res_deg, res_deg), "EPSG:4326", nodata=-9999.0)

                # East tile: [79.000, 79.010], height=56, width=40 (covers east half)
                arr_e = np.full((56, 40), 165.0, dtype=np.float32)
                self._write_gtiff(tile_e, arr_e, from_origin(79.000, 26.912, res_deg, res_deg), "EPSG:4326", nodata=-9999.0)

                # Bad resolution tile (5x coarser)
                self._write_gtiff(
                    tile_bad_res,
                    np.full((12, 8), 165.0, dtype=np.float32),
                    from_origin(79.000, 26.912, res_deg * 5.0, res_deg * 5.0),
                    "EPSG:4326",
                )

                # Before state simulation: only east tile (~50% coverage) MUST be rejected rather than silently truncated
                with patch(
                    "satellite.services.dem_ingestion.search_copernicus_dem_tiles",
                    return_value=[{"tile_id": "N26_E079", "data_url": tile_e, "raw_url": tile_e}],
                ):
                    with self.assertRaises(ValueError):
                        download_and_clip_dem(village, min_coverage_pct=95.0)

                # Remediated multi-tile discovery: BOTH intersecting tiles mosaicked -> 100% coverage & preserved 0.0m pixels
                with patch(
                    "satellite.services.dem_ingestion.search_copernicus_dem_tiles",
                    return_value=[
                        {"tile_id": "N26_E079", "data_url": tile_e, "raw_url": tile_e},
                        {"tile_id": "N26_E078", "data_url": tile_w, "raw_url": tile_w},
                    ],
                ):
                    dem_res = download_and_clip_dem(village, min_coverage_pct=95.0)
                    self.assertEqual(dem_res["tile_count"], 2)
                    self.assertEqual(set(dem_res["tile_ids"]), {"N26_E078", "N26_E079"})
                    self.assertGreaterEqual(dem_res["mosaic_coverage_pct"], 99.0)

                    with rasterio.open(dem_res["elevation_30m_path"]) as ds_e, \
                         rasterio.open(dem_res["slope_30m_path"]) as ds_s:
                        e_arr = ds_e.read(1)
                        s_arr = ds_s.read(1)
                        self.assertEqual(ds_e.crs.to_epsg(), 4326)
                        self.assertAlmostEqual(abs(ds_e.transform.a), res_deg, places=6)
                        self.assertTrue(np.any(e_arr == 0.0))  # Sea-level 0.0 m not falsely wiped as NoData
                        self.assertGreaterEqual(np.nanmin(s_arr[s_arr != -9999.0]), 0.0)
                        self.assertEqual(ds_e.tags().get("TILE_COUNT"), "2")

                # Incompatible tile resolution must be rejected
                with patch(
                    "satellite.services.dem_ingestion.search_copernicus_dem_tiles",
                    return_value=[
                        {"tile_id": "N26_E078", "data_url": tile_w, "raw_url": tile_w},
                        {"tile_id": "BadRes_E079", "data_url": tile_bad_res, "raw_url": tile_bad_res},
                    ],
                ):
                    with self.assertRaises(ValueError):
                        download_and_clip_dem(village)
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_sar_full_aoi_selection_compatibility_mosaicking_and_partial_detection(self):
        from django.conf import settings
        from pyproj import Transformer
        from satellite.services.sar_ingestion import (
            are_sar_scenes_compatible,
            ingest_sentinel1_sar_mosaic,
            select_sar_scenes_for_full_aoi,
        )

        # Build 600 m x 400 m projected square village in EPSG:32644 (Bhatkaon-like swath test)
        minx, miny, maxx, maxy = 745500.0, 2924000.0, 746100.0, 2924400.0
        tr_wgs = Transformer.from_crs("EPSG:32644", "EPSG:4326", always_xy=True)
        pts = [
            tr_wgs.transform(minx, miny),
            tr_wgs.transform(minx, maxy),
            tr_wgs.transform(maxx, maxy),
            tr_wgs.transform(maxx, miny),
            tr_wgs.transform(minx, miny),
        ]
        cx, cy = tr_wgs.transform((minx + maxx) / 2.0, (miny + maxy) / 2.0)
        village = Village.objects.create(
            id=98102,
            name="__SARSynth_98102__",
            district="Gorakhpur",
            state="Uttar Pradesh",
            location=Point(cx, cy, srid=4326),
            boundary=MultiPolygon(Polygon(pts, srid=4326), srid=4326),
            registry_status="unverified",
        )

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                # Compatible scenes: Scene A covers west 55%, Scene B covers east 55% (overlap 10%, union 100%)
                # Scene C covers full AOI BUT is incompatible (descending vs ascending AND grd vs rtc)
                # Scene D covers east 25% leaving middle [55%..75%] empty for partial coverage test
                gt_full = from_origin(minx, maxy, 10.0, 10.0)
                vv_a = np.zeros((40, 60), dtype=np.float32)
                vh_a = np.zeros((40, 60), dtype=np.float32)
                vv_a[:, :33] = 0.08
                vh_a[:, :33] = 0.015

                vv_b = np.zeros((40, 60), dtype=np.float32)
                vh_b = np.zeros((40, 60), dtype=np.float32)
                vv_b[:, 27:] = 0.09
                vh_b[:, 27:] = 0.018

                vv_gap = np.zeros((40, 60), dtype=np.float32)
                vh_gap = np.zeros((40, 60), dtype=np.float32)
                vv_gap[:, 45:] = 0.09
                vh_gap[:, 45:] = 0.018

                p_vva = os.path.join(tmp, "raw", "vv_a.tif")
                p_vha = os.path.join(tmp, "raw", "vh_a.tif")
                p_vvb = os.path.join(tmp, "raw", "vv_b.tif")
                p_vhb = os.path.join(tmp, "raw", "vh_b.tif")
                p_vvg = os.path.join(tmp, "raw", "vv_g.tif")
                p_vhg = os.path.join(tmp, "raw", "vh_g.tif")
                for p, a in ((p_vva, vv_a), (p_vha, vh_a), (p_vvb, vv_b), (p_vhb, vh_b), (p_vvg, vv_gap), (p_vhg, vh_gap)):
                    self._write_gtiff(p, a, gt_full, "EPSG:32644", nodata=0.0)

                def _box_geom(x0, y0, x1, y1):
                    w0, s0 = tr_wgs.transform(x0, y0)
                    w1, s1 = tr_wgs.transform(x1, y1)
                    return {"type": "Polygon", "coordinates": [[[w0, s0], [w0, s1], [w1, s1], [w1, s0], [w0, s0]]]}

                cand_a = {
                    "scene_id": "S1A_WEST_PARTIAL",
                    "collection": "sentinel-1-rtc",
                    "instrument_mode": "IW",
                    "orbit_state": "ascending",
                    "relative_orbit": 100,
                    "polarizations": ["VV", "VH"],
                    "acquisition_date": "2026-11-20T00:30:00Z",
                    "geometry": _box_geom(minx, miny, minx + 330.0, maxy),
                    "assets": {"vv": p_vva, "vh": p_vha},
                }
                cand_b = {
                    "scene_id": "S1A_EAST_COMPAT",
                    "collection": "sentinel-1-rtc",
                    "instrument_mode": "IW",
                    "orbit_state": "ascending",
                    "relative_orbit": 100,
                    "polarizations": ["VV", "VH"],
                    "acquisition_date": "2026-11-20T00:30:25Z",
                    "geometry": _box_geom(minx + 270.0, miny, maxx, maxy),
                    "assets": {"vv": p_vvb, "vh": p_vhb},
                }
                cand_incompat = {
                    "scene_id": "S1A_INCOMPAT_GRD_DESC",
                    "collection": "sentinel-1-grd",
                    "instrument_mode": "IW",
                    "orbit_state": "descending",
                    "relative_orbit": 44,
                    "polarizations": ["VV", "VH"],
                    "acquisition_date": "2026-11-20T12:30:00Z",
                    "geometry": _box_geom(minx + 270.0, miny, maxx, maxy),
                    "assets": {"vv": p_vvb, "vh": p_vhb},
                }
                cand_gap = {
                    "scene_id": "S1A_EAST_SMALL_GAP",
                    "collection": "sentinel-1-rtc",
                    "instrument_mode": "IW",
                    "orbit_state": "ascending",
                    "relative_orbit": 100,
                    "polarizations": ["VV", "VH"],
                    "acquisition_date": "2026-11-20T00:30:25Z",
                    "geometry": _box_geom(minx + 450.0, miny, maxx, maxy),
                    "assets": {"vv": p_vvg, "vh": p_vhg},
                }

                # Compatibility gate checks
                ok_ab, _ = are_sar_scenes_compatible(cand_a, cand_b)
                self.assertTrue(ok_ab)
                ok_ac, reason_ac = are_sar_scenes_compatible(cand_a, cand_incompat)
                self.assertFalse(ok_ac)
                self.assertIn("Collection mismatch", reason_ac)

                # Selection combines cand_a + cand_b and rejects cand_incompat
                plan = select_sar_scenes_for_full_aoi([cand_a, cand_incompat, cand_b], village, min_coverage_pct=95.0)
                self.assertEqual({s["scene_id"] for s in plan["selected"]}, {"S1A_WEST_PARTIAL", "S1A_EAST_COMPAT"})
                self.assertGreaterEqual(plan["union_footprint_pct"], 98.0)
                self.assertEqual(plan["incompatible_skipped"][0]["scene_id"], "S1A_INCOMPAT_GRD_DESC")

                # Mosaic ingestion yields 100% coverage & enforces mutual VV/VH dB validity
                res_full = ingest_sentinel1_sar_mosaic(
                    village, [cand_a, cand_incompat, cand_b], min_coverage_pct=95.0, require_full_coverage=True
                )
                self.assertEqual(res_full["coverage_status"], "complete")
                self.assertGreaterEqual(res_full["actual_coverage_pct"], 99.0)
                self.assertEqual(set(res_full["source_scenes"]), {"S1A_WEST_PARTIAL", "S1A_EAST_COMPAT"})
                with rasterio.open(res_full["manifest"]["vv_path"]) as dv, rasterio.open(res_full["manifest"]["vh_path"]) as dh:
                    vv_arr = dv.read(1)
                    vh_arr = dh.read(1)
                    self.assertTrue(np.array_equal(vv_arr == -9999.0, vh_arr == -9999.0))

                # Partial SAR coverage detection: middle 20% missing MUST stay NoData & fail require_full_coverage=True
                with self.assertRaises(ValueError):
                    ingest_sentinel1_sar_mosaic(village, [cand_a, cand_gap], min_coverage_pct=95.0, require_full_coverage=True)

                res_partial = ingest_sentinel1_sar_mosaic(
                    village, [cand_a, cand_gap], min_coverage_pct=95.0, require_full_coverage=False
                )
                self.assertEqual(res_partial["coverage_status"], "partial")
                self.assertTrue(70.0 <= res_partial["actual_coverage_pct"] <= 85.0)
                with rasterio.open(res_partial["manifest"]["vv_path"]) as dvp:
                    arr_p = dvp.read(1)
                    # Uncovered middle gap columns [35:45] remain strictly -9999.0 NoData (never fabricated)
                    self.assertTrue(np.all(arr_p[:, 35:45] == -9999.0))
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_sentinel2_multi_mgrs_compositing_same_and_cross_utm_plus_candidate_selection(self):
        from django.conf import settings
        from django.core.management import call_command
        from django.utils import timezone
        from unittest.mock import patch
        from satellite.services.quality import build_optical_temporal_composite

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                ref_path = os.path.join(tmp, "ref_grid.tif")
                ref_tr = from_origin(500000.0, 2800000.0, 10.0, 10.0)
                self._write_gtiff(ref_path, np.ones((40, 40), dtype=np.float32), ref_tr, "EPSG:32645", nodata=-9999.0)

                def _stage_s2_tile(sdir, origin_xy, shape_hw, crs_str, b8_v=4000, b4_v=1000, b3_v=2000, cloud_box=None):
                    t10 = from_origin(origin_xy[0], origin_xy[1], 10.0, 10.0)
                    t20 = from_origin(origin_xy[0], origin_xy[1], 20.0, 20.0)
                    h, w = shape_hw
                    self._write_gtiff(os.path.join(sdir, "B08.tif"), np.full((h, w), b8_v, dtype=np.uint16), t10, crs_str, dtype="uint16", nodata=0)
                    self._write_gtiff(os.path.join(sdir, "B04.tif"), np.full((h, w), b4_v, dtype=np.uint16), t10, crs_str, dtype="uint16", nodata=0)
                    self._write_gtiff(os.path.join(sdir, "B03.tif"), np.full((h, w), b3_v, dtype=np.uint16), t10, crs_str, dtype="uint16", nodata=0)
                    scl = np.full((max(1, h // 2), max(1, w // 2)), 4, dtype=np.uint8)
                    if cloud_box is not None:
                        scl[cloud_box] = 9
                    self._write_gtiff(os.path.join(sdir, "SCL.tif"), scl, t20, crs_str, dtype="uint8", nodata=0)

                # Adjacent MGRS tiles sharing a clean vertical seam + 40m overlap strip on SAME date 2026-11-26
                d_w = os.path.join(tmp, "s2", "S2A_44RKQ_20261126_0_L2A")
                d_e = os.path.join(tmp, "s2", "S2A_44RLQ_20261126_0_L2A")
                _stage_s2_tile(d_w, (500000.0, 2800000.0), (40, 22), "EPSG:32645", b8_v=4500, b4_v=1500, b3_v=1500)
                _stage_s2_tile(d_e, (500180.0, 2800000.0), (40, 22), "EPSG:32645", b8_v=4500, b4_v=1500, b3_v=1500)

                out_dir = os.path.join(tmp, "opt_same_crs")
                res_mosaic = build_optical_temporal_composite([d_w, d_e], ref_path, out_dir, force=True)
                prov = res_mosaic["provenance_data"]
                self.assertEqual(prov["selection_method"], "multi_tile_mosaic")
                self.assertEqual(prov["mgrs_tiles"], ["44RKQ", "44RLQ"])
                self.assertEqual(prov["overall_optical_coverage_pct"], 100.0)

                with rasterio.open(res_mosaic["ndvi"]) as dn, rasterio.open(res_mosaic["obs_count"]) as dobs:
                    ndvi_arr = dn.read(1)
                    obs_arr = dobs.read(1)
                    # Zero NaN seams and expected NDVI = (4500-1500)/(4500+1500) = 0.50
                    self.assertEqual(int(np.isnan(ndvi_arr).sum()), 0)
                    self.assertTrue(np.allclose(ndvi_arr, 0.5, atol=1e-4))
                    # CRITICAL: same-day MGRS overlap strip must count as 1 overpass, NOT 2
                    self.assertEqual(int(obs_arr.max()), 1)
                    self.assertEqual(int(obs_arr.min()), 1)

                # Adding a second distinct clear date (2026-12-06) SHOULD increment obs_count to 2
                d_e2 = os.path.join(tmp, "s2", "S2A_44RLQ_20261206_0_L2A")
                _stage_s2_tile(d_e2, (500180.0, 2800000.0), (40, 22), "EPSG:32645", b8_v=4500, b4_v=1500, b3_v=1500)
                out_dir_2 = os.path.join(tmp, "opt_multi_date")
                res_td = build_optical_temporal_composite([d_w, d_e, d_e2], ref_path, out_dir_2, force=True)
                self.assertEqual(res_td["provenance_data"]["selection_method"], "multi_tile_temporal_median_composite")
                with rasterio.open(res_td["obs_count"]) as dobs2:
                    obs2 = dobs2.read(1)
                    self.assertEqual(int(obs2[:, 22:].min()), 2)
                    self.assertEqual(int(obs2[:, :18].max()), 1)

                # Cross-UTM MGRS seam (west tile in EPSG:32644 + east tile in EPSG:32645)
                from pyproj import Transformer
                tr_45_to_44 = Transformer.from_crs("EPSG:32645", "EPSG:32644", always_xy=True)
                wx, wy = tr_45_to_44.transform(499850.0, 2800150.0)
                d_utm44 = os.path.join(tmp, "s2_cross", "S2A_43R_20261126_0_L2A")
                _stage_s2_tile(d_utm44, (wx, wy), (70, 50), "EPSG:32644", b8_v=4000, b4_v=1000, b3_v=2000)
                out_cross = os.path.join(tmp, "opt_cross_utm")
                res_cross = build_optical_temporal_composite([d_utm44, d_e], ref_path, out_cross, force=True)
                self.assertGreaterEqual(res_cross["provenance_data"]["overall_optical_coverage_pct"], 98.0)

                # Command-level candidate planner selects across multiple intersecting MGRS tiles instead of stopping at Tile 1
                v_s2 = self._make_lonlat_village(98103, west=78.995, south=26.900, east=79.005, north=26.910)
                fake_scenes = [
                    {"scene_id": "S2A_44RLQ_20261126_0_L2A", "tile_id": "44RLQ", "cloud_cover": 0.5, "acquisition_date": "2026-11-26T05:00:00Z", "required_bands_available": True},
                    {"scene_id": "S2A_44RLQ_20261116_0_L2A", "tile_id": "44RLQ", "cloud_cover": 1.0, "acquisition_date": "2026-11-16T05:00:00Z", "required_bands_available": True},
                    {"scene_id": "S2A_44RKQ_20261126_0_L2A", "tile_id": "44RKQ", "cloud_cover": 1.2, "acquisition_date": "2026-11-26T05:00:00Z", "required_bands_available": True},
                ]
                called_sids = []

                def _fake_ingest(village, scene_id, buffer_km=2.5, force_refresh=False):
                    called_sids.append(scene_id)
                    sc, _ = SatelliteScene.objects.update_or_create(
                        village=village,
                        scene_id=scene_id,
                        defaults={
                            "provider": "Test",
                            "collection": "sentinel-2-l2a",
                            "acquisition_date": timezone.now(),
                            "cloud_cover": 1.0,
                            "aoi_cloud_cover": 1.0,  # Low cloud on Tile 1 must NOT abort Tile 2 ingestion!
                            "status": "completed",
                        },
                    )
                    return {"scene": sc, "cached": False}

                with patch("satellite.management.commands.acquire_sentinel2_optical.search_sentinel2_scenes", return_value={"scenes": fake_scenes}), \
                     patch("satellite.management.commands.acquire_sentinel2_optical.ingest_sentinel2_scene", side_effect=_fake_ingest), \
                     patch("satellite.management.commands.acquire_sentinel2_optical.compute_scene_indices", return_value={"indices": ["NDVI"]}):
                    call_command("acquire_sentinel2_optical", village=str(v_s2.id), max_scenes=2, force=True)

                self.assertIn("S2A_44RLQ_20261126_0_L2A", called_sids)
                self.assertIn("S2A_44RKQ_20261126_0_L2A", called_sids)
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_coverage_api_serialization_and_non_conflation(self):
        from django.conf import settings
        from rest_framework.test import APIClient
        from satellite.services.monitoring import monitor_single_village

        v_cov = SpatialCoverageValidationTests._build_synthetic_village(98104)
        v_cov.monitoring_status = "completed"
        v_cov.save(update_fields=["monitoring_status"])

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                # Stage a partial (20% DEM) completed prediction so monitoring_status='completed' vs coverage='insufficient_coverage'
                helper = SpatialCoverageValidationTests()
                helper._stage_raster_stack(tmp, v_cov.id, shape=(50, 50), res=10.0, dem_slice=(slice(None), slice(0, 10)))

                client = APIClient()

                # 1. Analytics endpoint (/api/villages/<id>/analytics/)
                r_an = client.get(f"/api/villages/{v_cov.id}/analytics/")
                self.assertEqual(r_an.status_code, 200)
                an_data = r_an.json()
                self.assertEqual(an_data["monitoring_status"], "completed")
                sc = an_data["spatial_coverage"]
                self.assertIsNotNone(sc)
                self.assertEqual(sc["coverage_class"], "insufficient_coverage")
                for key in (
                    "raster_footprint_pct",
                    "s2_footprint_pct",
                    "valid_optical_pct",
                    "valid_sar_pct",
                    "dem_coverage_pct",
                    "slope_coverage_pct",
                    "common_all9_pct",
                    "predicted_coverage_pct",
                    "nodata_pct",
                    "coverage_class",
                    "coverage_note",
                ):
                    self.assertIn(key, sc)
                self.assertTrue(15.0 <= sc["predicted_coverage_pct"] <= 25.0)
                self.assertTrue(75.0 <= sc["nodata_pct"] <= 85.0)
                self.assertIn("does not", sc["coverage_note"].lower())
                # Incomplete coverage must trigger prediction_requires_review rather than unflagged prediction_generated
                self.assertEqual(an_data["data_quality"]["prediction_status"], "prediction_requires_review")

                # 2. State Summary endpoint (/api/villages/state-summary/)
                r_st = client.get("/api/villages/state-summary/")
                self.assertEqual(r_st.status_code, 200)
                st_data = r_st.json()
                self.assertIn("coverage_note", st_data)
                up_entry = next(s for s in st_data["states"] if s["state"] == "Uttar Pradesh")
                self.assertIn("spatial_coverage_breakdown", up_entry)
                self.assertGreaterEqual(up_entry["spatial_coverage_breakdown"]["insufficient_coverage"], 1)

                # 3. Village Report JSON + CSV (/api/reports/villages/<id>/)
                r_rep = client.get(f"/api/reports/villages/{v_cov.id}/")
                self.assertEqual(r_rep.status_code, 200)
                rep_json = r_rep.json()
                self.assertEqual(rep_json["spatial_coverage"]["coverage_class"], "insufficient_coverage")
                r_csv = client.get(f"/api/reports/villages/{v_cov.id}/?export=csv")
                self.assertEqual(r_csv.status_code, 200)
                self.assertIn("Coverage Class,insufficient_coverage", r_csv.content.decode("utf-8"))

                # 4. Monitoring workflow return payload surfaces spatial_coverage + coverage_warning cleanly
                from unittest.mock import patch
                # Stage required companion probability/review rasters and tags so monitoring passes validation
                pred_path_cov = os.path.join(tmp, "satellite", "worldcover", f"village_{v_cov.id}", "rf_predicted_lulc.tif")
                with rasterio.open(pred_path_cov, "r+") as dst_pred:
                    dst_pred.update_tags(MODEL="hist_gb_9feat_v2", PREDICTION_MODE="multi_modal")
                prob = np.where(np.arange(2500).reshape(50, 50) >= 0, 0.85, 0.0).astype(np.float32)
                rev = np.zeros((50, 50), dtype=np.uint8)
                tr = from_origin(500000.0, 2800000.0, 10.0, 10.0)
                self._write_gtiff(os.path.join(tmp, "satellite", "worldcover", f"village_{v_cov.id}", "rf_max_probability.tif"), prob, tr, "EPSG:32645", nodata=-9999.0)
                self._write_gtiff(os.path.join(tmp, "satellite", "worldcover", f"village_{v_cov.id}", "rf_review_mask.tif"), rev, tr, "EPSG:32645", dtype="uint8", nodata=255)
                with patch("satellite.services.monitoring.predict_village_lulc_raster", return_value=os.path.join(tmp, "satellite", "worldcover", f"village_{v_cov.id}", "rf_predicted_lulc.tif")):
                    mon_res2 = monitor_single_village(v_cov, acquire_optical=False, run_prediction=True, force=True, run_id="cov_test_run2")
                self.assertEqual(mon_res2["status"], "completed")
                self.assertEqual(mon_res2["spatial_coverage"]["coverage_class"], "insufficient_coverage")
                self.assertIn("coverage_warning", mon_res2)
            finally:
                settings.MEDIA_ROOT = orig_media


class SpatialCoverageRemediation25Tests(TestCase):
    """
    Isolated tests for Phase 4 Remediation 2.5:
    1. Atomic SAR raster writes (download_and_clip_sar_raster, process_sar_scene_for_village,
       clip_geotiff_to_village), interrupted writes, and existing-file preservation.
    2. Strict 9-feature raster validation (VV_db, VH_db, SAR_CrossRatio_VH_VV, RelElev, TPI,
       Slope, NDVI, NDWI, OpticalValid) including CRS/grid/dtype/NoData/finiteness/cross-ratio.
    3. Standardized EPSG:6933 continuous geometric intersection vs pixel-centre vs model-valid coverage.
    """

    def test_atomic_sar_writes_validation_and_existing_file_preservation(self):
        import hashlib
        from unittest.mock import patch
        from django.conf import settings
        from django.contrib.gis.geos import MultiPolygon, Polygon, Point
        from villages.models import Village
        from satellite.services.sar_ingestion import (
            download_and_clip_sar_raster,
            process_sar_scene_for_village,
        )
        from satellite.services.concurrency import atomic_geotiff_write, atomic_write_geotiff_group

        # Build isolated village in EPSG:32645 -> EPSG:4326
        from pyproj import Transformer
        import shapely.geometry
        from shapely.ops import transform as shp_tx
        tx = Transformer.from_crs("EPSG:32645", "EPSG:4326", always_xy=True)
        utm_box = shapely.geometry.box(500050.0, 2799550.0, 500450.0, 2799950.0)
        wgs = shp_tx(tx.transform, utm_box)
        poly = Polygon(list(wgs.exterior.coords), srid=4326)
        v = Village.objects.create(
            pk=98201,
            name="AtomicSARTestVillage",
            district="Mirzapur",
            state="Uttar Pradesh",
            location=Point(wgs.centroid.x, wgs.centroid.y, srid=4326),
            boundary=MultiPolygon(poly, srid=4326),
            area_hectares=16.0,
        )

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                tr = from_origin(500000.0, 2800000.0, 10.0, 10.0)
                vv_src = os.path.join(tmp, "src_vv.tif")
                vh_src = os.path.join(tmp, "src_vh.tif")
                meta_lin = {
                    "driver": "GTiff", "height": 50, "width": 50, "count": 1,
                    "dtype": "float32", "crs": "EPSG:32645", "transform": tr, "nodata": 0.0,
                }
                vv_arr = np.full((50, 50), 0.1, dtype=np.float32)
                vh_arr = np.full((50, 50), 0.02, dtype=np.float32)
                with rasterio.open(vv_src, "w", **meta_lin) as d:
                    d.write(vv_arr, 1)
                with rasterio.open(vh_src, "w", **meta_lin) as d:
                    d.write(vh_arr, 1)

                # 1. download_and_clip_sar_raster atomic write + temp cleanup
                clipped_out = os.path.join(tmp, "out", "VV_clip.tif")
                download_and_clip_sar_raster(vv_src, clipped_out, v, buffer_km=0.5)
                self.assertTrue(os.path.isfile(clipped_out))
                self.assertEqual([f for f in os.listdir(os.path.dirname(clipped_out)) if f.startswith(".tmp_")], [])
                with rasterio.open(clipped_out) as ds:
                    self.assertEqual(ds.dtypes[0], "float32")
                    self.assertEqual(ds.nodata, 0.0)

                # 2. process_sar_scene_for_village produces all 4 validated outputs atomically & cleans raw intermediates
                sar_dir = os.path.join(tmp, "sar_proc")
                res = process_sar_scene_for_village(v, "S1_TEST_ATOM", vv_src, vh_src, output_dir=sar_dir)
                expected_names = ["VV_db.tif", "VH_db.tif", "SAR_CrossRatio_VH_VV.tif", "SAR_RVI.tif"]
                for fn in expected_names:
                    self.assertTrue(os.path.isfile(os.path.join(sar_dir, fn)))
                self.assertFalse(os.path.exists(os.path.join(sar_dir, "VV_raw.tif")))
                self.assertFalse(os.path.exists(os.path.join(sar_dir, "VH_raw.tif")))
                self.assertEqual([f for f in os.listdir(sar_dir) if f.startswith(".tmp_")], [])

                # Record existing valid SHA-256 digests before simulating failure
                pre_hashes = {}
                for fn in expected_names:
                    with open(os.path.join(sar_dir, fn), "rb") as fh:
                        pre_hashes[fn] = hashlib.sha256(fh.read()).hexdigest()

                # 3. Missing CRS / dimension mismatch in atomic_geotiff_write preserves destination & cleans temp
                vv_target = os.path.join(sar_dir, "VV_db.tif")
                bad_meta = {**meta_lin, "dtype": "float32", "nodata": -9999.0}
                with self.assertRaises(ValueError):
                    atomic_geotiff_write(
                        vv_target,
                        np.ones((50, 50), dtype=np.float32),
                        {**bad_meta, "crs": None},
                        require_crs=True,
                    )
                with self.assertRaises(Exception):
                    atomic_geotiff_write(
                        vv_target,
                        np.ones((40, 40), dtype=np.float32),
                        bad_meta,
                    )
                with open(vv_target, "rb") as fh:
                    self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), pre_hashes["VV_db.tif"])
                self.assertEqual([f for f in os.listdir(sar_dir) if f.startswith(".tmp_")], [])

                # 3b. Failed process_sar_scene_for_village preserves pre-existing valid SAR stack and cleans raw intermediates
                with patch("satellite.services.sar_ingestion.compute_sar_cross_ratio", side_effect=RuntimeError("interrupted CR")):
                    with self.assertRaises(RuntimeError):
                        process_sar_scene_for_village(v, "S1_TEST_ATOM", vv_src, vh_src, output_dir=sar_dir)
                self.assertFalse(os.path.exists(os.path.join(sar_dir, "VV_raw.tif")))
                self.assertFalse(os.path.exists(os.path.join(sar_dir, "VH_raw.tif")))
                for fn in expected_names:
                    with open(os.path.join(sar_dir, fn), "rb") as fh:
                        self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), pre_hashes[fn])

                # 4. Interrupted multi-file group write (exception on 3rd file after 1 & 2 closed & validated)
                with self.assertRaises(RuntimeError):
                    with patch("satellite.services.concurrency.validate_written_geotiff", side_effect=[None, None, RuntimeError("simulated interruption")]):
                        atomic_write_geotiff_group([
                            {"target_path": os.path.join(sar_dir, "VV_db.tif"), "data": np.zeros((50, 50), dtype=np.float32), "meta": bad_meta},
                            {"target_path": os.path.join(sar_dir, "VH_db.tif"), "data": np.zeros((50, 50), dtype=np.float32), "meta": bad_meta},
                            {"target_path": os.path.join(sar_dir, "SAR_CrossRatio_VH_VV.tif"), "data": np.zeros((50, 50), dtype=np.float32), "meta": bad_meta},
                        ])
                # Every existing destination raster must be 100% preserved & zero temp files left
                for fn in expected_names:
                    with open(os.path.join(sar_dir, fn), "rb") as fh:
                        self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), pre_hashes[fn])
                self.assertEqual([f for f in os.listdir(sar_dir) if f.startswith(".tmp_")], [])
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_standardized_epsg6933_coverage_and_nine_feature_validation(self):
        from django.conf import settings
        from pyproj import Transformer
        import shapely.geometry
        from shapely.ops import transform as shp_tx
        from django.contrib.gis.geos import MultiPolygon, Polygon, Point
        from villages.models import Village
        from villages.services.coverage import assess_village_spatial_coverage

        helper = SpatialCoverageValidationTests()

        def _make_box_village(pk, minx, miny, maxx, maxy, crs="EPSG:32645"):
            tx = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
            box = shapely.geometry.box(minx, miny, maxx, maxy)
            wgs = shp_tx(tx.transform, box)
            return Village.objects.create(
                pk=pk,
                name=f"Cov25_{pk}",
                district="TestDist",
                state="Uttar Pradesh",
                location=Point(wgs.centroid.x, wgs.centroid.y, srid=4326),
                boundary=MultiPolygon(Polygon(list(wgs.exterior.coords), srid=4326), srid=4326),
                area_hectares=25.0,
            )

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                # 1. Exact raster-polygon coverage (100.0%, never > 100%) + explicit RelElev/TPI/Slope/OpticalValid files
                v_exact = _make_box_village(98210, 500000.0, 2799500.0, 500500.0, 2800000.0, crs="EPSG:32645")
                helper._stage_raster_stack(tmp, v_exact.id, shape=(50, 50), res=10.0, origin=(500000.0, 2800000.0), crs="EPSG:32645")
                # Also write explicit RelElev.tif, TPI.tif, Slope.tif, OpticalValid.tif to test explicit 9-file path
                feat_dir = os.path.join(tmp, "satellite", "features", f"village_{v_exact.id}")
                tr = from_origin(500000.0, 2800000.0, 10.0, 10.0)
                helper._write_raster(os.path.join(feat_dir, "RelElev.tif"), np.zeros((50, 50), dtype=np.float32), tr, "EPSG:32645")
                helper._write_raster(os.path.join(feat_dir, "TPI.tif"), np.zeros((50, 50), dtype=np.float32), tr, "EPSG:32645")
                helper._write_raster(os.path.join(feat_dir, "Slope.tif"), np.full((50, 50), 1.5, dtype=np.float32), tr, "EPSG:32645")
                helper._write_raster(os.path.join(feat_dir, "OpticalValid.tif"), np.ones((50, 50), dtype=np.uint8), tr, "EPSG:32645", dtype="uint8", nodata=255)

                r_exact = assess_village_spatial_coverage(v_exact, media_root=tmp)
                self.assertEqual(r_exact["area_crs"], "EPSG:6933")
                self.assertTrue(r_exact["feature_validation"]["passed"])
                self.assertEqual(r_exact["coverage_class"], "complete_coverage")
                self.assertLessEqual(r_exact["continuous_intersection_coverage_pct"], 100.0)
                self.assertGreaterEqual(r_exact["continuous_intersection_coverage_pct"], 99.9)
                self.assertLessEqual(r_exact["pixel_centre_coverage_pct"], 100.0)
                self.assertLessEqual(r_exact["model_valid_coverage_pct"], 100.0)
                self.assertEqual(r_exact["feature_validation"]["features"]["RelElev"]["source"], "file")
                self.assertEqual(r_exact["feature_validation"]["features"]["OpticalValid"]["source"], "file")

                # 2. Partial coverage (half covered -> ~50%, partial_coverage)
                v_part = _make_box_village(98211, 500000.0, 2799500.0, 500500.0, 2800000.0, crs="EPSG:32645")
                helper._stage_raster_stack(tmp, v_part.id, shape=(50, 50), res=10.0, dem_slice=(slice(None), slice(0, 26)))
                r_part = assess_village_spatial_coverage(v_part, media_root=tmp)
                self.assertTrue(r_part["feature_validation"]["passed"])
                self.assertEqual(r_part["coverage_class"], "partial_coverage")
                self.assertTrue(48.0 <= r_part["continuous_intersection_coverage_pct"] <= 56.0)
                self.assertLessEqual(r_part["pixel_centre_coverage_pct"], 100.0)

                # 3. Boundary pixels: small polygon strictly inside 1 pixel gap (0 interior pixel centers -> pixel_centre=0%, continuous > 99%)
                # Pixel (0, 0) spans [500000..500010, 2799990..2800000]; place a 4x4m polygon inside [500000.5..500004.5, 2799995.5..2799999.5]
                # (Wait: pixel center is at (500005, 2799995), strictly OUTSIDE this box!)
                v_sub = _make_box_village(98212, 500000.5, 2799995.5, 500004.5, 2799999.5, crs="EPSG:32645")
                helper._stage_raster_stack(tmp, v_sub.id, shape=(10, 10), res=10.0, origin=(500000.0, 2800000.0), crs="EPSG:32645")
                r_sub = assess_village_spatial_coverage(v_sub, media_root=tmp)
                self.assertEqual(r_sub["pixel_centre_total_pixels"], 0)
                self.assertEqual(r_sub["pixel_centre_coverage_pct"], 0.0)
                self.assertGreaterEqual(r_sub["continuous_intersection_coverage_pct"], 99.0)
                self.assertLessEqual(r_sub["continuous_intersection_coverage_pct"], 100.0)
                self.assertEqual(r_sub["coverage_class"], "complete_coverage")

                # 4. Different source CRS east of central meridian (Bhatkaon-like EPSG:32644 at 83.46E -> never > 100.0%)
                v_utm44 = _make_box_village(98213, 745540.0, 2924120.0, 745840.0, 2924420.0, crs="EPSG:32644")
                helper._stage_raster_stack(tmp, v_utm44.id, shape=(30, 30), res=10.0, origin=(745540.0, 2924420.0), crs="EPSG:32644")
                r_utm44 = assess_village_spatial_coverage(v_utm44, media_root=tmp)
                self.assertLessEqual(r_utm44["continuous_intersection_coverage_pct"], 100.0)
                self.assertLessEqual(r_utm44["predicted_coverage_pct"], 100.0)
                self.assertLessEqual(r_utm44["model_valid_coverage_pct"], 100.0)
                self.assertEqual(r_utm44["coverage_class"], "complete_coverage")

                # 5. NoData holes (SAR/DEM hole + cloud hole -> model_valid_coverage_pct < continuous_intersection_coverage_pct)
                v_holes = _make_box_village(98214, 500000.0, 2799500.0, 500500.0, 2800000.0, crs="EPSG:32645")
                helper._stage_raster_stack(
                    tmp, v_holes.id, shape=(50, 50), res=10.0,
                    hole_slice=(slice(5, 15), slice(5, 15)),
                    cloud_slice=(slice(20, 35), slice(20, 35)),
                )
                r_holes = assess_village_spatial_coverage(v_holes, media_root=tmp)
                self.assertTrue(r_holes["feature_validation"]["passed"])
                self.assertLess(r_holes["model_valid_coverage_pct"], r_holes["continuous_intersection_coverage_pct"])
                self.assertAlmostEqual(r_holes["nodata_in_poly_pct"], 4.0, delta=0.5)

                # 6. Missing SAR_CrossRatio_VH_VV.tif -> NEVER complete_coverage
                v_nocr = _make_box_village(98215, 500000.0, 2799500.0, 500500.0, 2800000.0, crs="EPSG:32645")
                helper._stage_raster_stack(tmp, v_nocr.id, shape=(50, 50), res=10.0, include_sar_cr=False)
                r_nocr = assess_village_spatial_coverage(v_nocr, media_root=tmp)
                self.assertFalse(r_nocr["feature_validation"]["passed"])
                self.assertEqual(r_nocr["coverage_class"], "unavailable_or_invalid")
                self.assertEqual(r_nocr["model_valid_coverage_pct"], 0.0)
                self.assertEqual(r_nocr["feature_validation"]["features"]["SAR_CrossRatio_VH_VV"]["status"], "missing")

                # 7. Corrupt / inconsistent Cross-Ratio formula (SAR_CR != VH_db - VV_db) -> rejected
                v_badcr = _make_box_village(98216, 500000.0, 2799500.0, 500500.0, 2800000.0, crs="EPSG:32645")
                helper._stage_raster_stack(tmp, v_badcr.id, shape=(50, 50), res=10.0, include_sar_cr=False)
                cr_bad_p = os.path.join(tmp, "satellite", "sar", f"village_{v_badcr.id}", "S1A_SYNTH", "SAR_CrossRatio_VH_VV.tif")
                helper._write_raster(cr_bad_p, np.full((50, 50), 99.0, dtype=np.float32), tr, "EPSG:32645")
                r_badcr = assess_village_spatial_coverage(v_badcr, media_root=tmp)
                self.assertFalse(r_badcr["feature_validation"]["passed"])
                self.assertEqual(r_badcr["coverage_class"], "unavailable_or_invalid")
            finally:
                settings.MEDIA_ROOT = orig_media


class AreaCalculationRemediation31Tests(TestCase):
    """
    Isolated tests for Phase 3.1 — Area Calculation Correctness & Geographic Consistency:
    1. Rejection of geographic/missing CRS, invalid/degenerate transforms, empty/invalid geometries.
    2. Elimination of silent 0.01 ha fallbacks in change_detection and worldcover_ingestion.
    3. Equal-area EPSG:6933 in-boundary LULC accounting excluding exterior all_touched pixels,
       strict 7-class summation, partial coverage, NoData holes, and boundary balance.
    4. Equal-area compute_geometry_iou and reconcile_village_areas dry-run/apply safety.
    5. Kuldhara abandoned-site special handling (`boundary_authority_not_established`).
    """

    def test_area_guards_reject_invalid_crs_transform_empty_and_invalid_geometries(self):
        import shapely.geometry
        from affine import Affine
        from villages.services.area import calculate_geometry_area_hectares, get_raster_pixel_area_hectares
        from satellite.services.worldcover_ingestion import calculate_class_distribution

        tr10 = from_origin(500000.0, 2800000.0, 10.0, 10.0)
        deg_tr = from_origin(75.0, 25.0, 0.0001, 0.0001)

        for bad_crs in (None, "", "EPSG:4326", "EPSG:4269", "NOT_A_CRS"):
            with self.assertRaises(ValueError):
                get_raster_pixel_area_hectares(bad_crs, tr10)
        for bad_tr in (None, Affine(0.0, 0.0, 0.0, 0.0, 0.0, 0.0), Affine(0.0, 0.0, 0.0, 0.0, -10.0, 0.0)):
            with self.assertRaises(ValueError):
                get_raster_pixel_area_hectares("EPSG:32645", bad_tr)

        with self.assertRaises(ValueError):
            calculate_geometry_area_hectares(None)
        with self.assertRaises(ValueError):
            calculate_geometry_area_hectares(shapely.geometry.Polygon())
        bowtie = shapely.geometry.Polygon([(0, 0), (2, 2), (2, 0), (0, 2), (0, 0)])
        with self.assertRaises(ValueError):
            calculate_geometry_area_hectares(bowtie)

        arr = np.full((10, 10), 40, dtype=np.uint8)
        with self.assertRaises(ValueError):
            calculate_class_distribution(arr, crs="EPSG:4326", affine_transform=deg_tr)
        with self.assertRaises(ValueError):
            calculate_class_distribution(arr, pixel_size_meters=-5.0)
        dist_ok = calculate_class_distribution(arr, crs="EPSG:32645", affine_transform=tr10)
        self.assertEqual(dist_ok["classes"][40]["area_hectares"], 1.0)

    def test_change_detection_rejects_geographic_crs_without_silent_fallback(self):
        from django.conf import settings
        from django.contrib.gis.geos import Point
        from villages.models import Village
        from satellite.models import SatelliteScene, SpectralIndex

        deg_tr = from_origin(75.0, 25.0, 0.0001, 0.0001)
        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                p1 = os.path.join(tmp, "deg_a.tif")
                p2 = os.path.join(tmp, "deg_b.tif")
                a1 = np.full((10, 10), 40, dtype=np.uint8)
                a2 = np.full((10, 10), 50, dtype=np.uint8)
                meta = {"driver": "GTiff", "height": 10, "width": 10, "count": 1, "dtype": "uint8", "crs": "EPSG:4326", "transform": deg_tr, "nodata": 0}
                with rasterio.open(p1, "w", **meta) as d:
                    d.write(a1, 1)
                with rasterio.open(p2, "w", **meta) as d:
                    d.write(a2, 1)

                cmp_bad = compare_categorical_lulc_rasters(p1, p2)
                self.assertFalse(cmp_bad["available"])
                self.assertEqual(cmp_bad["reliability_status"], "invalid_or_geographic_crs")
                self.assertIsNone(cmp_bad["changed_area_hectares"])
                self.assertIsNone(cmp_bad["pixel_area_hectares"])

                v = Village.objects.create(pk=98301, name="DegChangeV", district="D", state="Uttar Pradesh", location=Point(75.0, 25.0, srid=4326))
                n1p = os.path.join(tmp, "n1.tif")
                n2p = os.path.join(tmp, "n2.tif")
                meta_f = {**meta, "dtype": "float32", "nodata": np.nan}
                with rasterio.open(n1p, "w", **meta_f) as d:
                    d.write(np.full((10, 10), 0.2, dtype=np.float32), 1)
                with rasterio.open(n2p, "w", **meta_f) as d:
                    d.write(np.full((10, 10), 0.6, dtype=np.float32), 1)
                sc1 = SatelliteScene.objects.create(village=v, scene_id="S2A_D1", provider="T", collection="sentinel-2-l2a", acquisition_date=timezone.now() - datetime.timedelta(days=365), cloud_cover=0.0, status="completed")
                sc2 = SatelliteScene.objects.create(village=v, scene_id="S2A_D2", provider="T", collection="sentinel-2-l2a", acquisition_date=timezone.now(), cloud_cover=0.0, status="completed")
                SpectralIndex.objects.create(scene=sc1, index_type="NDVI", file_path="n1.tif", resolution=10.0, crs="EPSG:4326", status="completed")
                SpectralIndex.objects.create(scene=sc2, index_type="NDVI", file_path="n2.tif", resolution=10.0, crs="EPSG:4326", status="completed")

                res = analyze_village_change_and_disagreement(v)
                self.assertFalse(res["observed_temporal_change"]["available"])
                self.assertEqual(res["observed_temporal_change"]["reliability_status"], "invalid_or_geographic_crs")
                self.assertNotIn("vegetation_gain_hectares", res["observed_temporal_change"])
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_in_boundary_seven_class_lulc_accounting_excludes_exterior_all_touched_pixels(self):
        from django.conf import settings
        from django.contrib.gis.geos import MultiPolygon, Polygon, Point
        from pyproj import Transformer
        import shapely.geometry
        from shapely.ops import transform as shp_tx
        from rest_framework.test import APIClient
        from villages.models import Village
        from villages.services.area import calculate_geometry_area_hectares
        from villages.services.registry import compute_geometry_iou

        tx = Transformer.from_crs("EPSG:32645", "EPSG:4326", always_xy=True)
        utm_poly = shapely.geometry.box(500050.0, 2799450.0, 500550.0, 2799950.0)
        wgs = shp_tx(tx.transform, utm_poly)
        geos_mp = MultiPolygon(Polygon(list(wgs.exterior.coords), srid=4326), srid=4326)
        v = Village.objects.create(
            pk=98302,
            name="InPoly7Cls",
            district="Mirzapur",
            state="Uttar Pradesh",
            location=Point(wgs.centroid.x, wgs.centroid.y, srid=4326),
            boundary=geos_mp,
            area_hectares=calculate_geometry_area_hectares(geos_mp)["area_hectares"],
        )

        self.assertAlmostEqual(compute_geometry_iou(geos_mp, geos_mp), 1.0, places=5)

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                wc_dir = os.path.join(tmp, "satellite", "worldcover", f"village_{v.id}")
                os.makedirs(wc_dir, exist_ok=True)
                pred_p = os.path.join(wc_dir, "rf_predicted_lulc.tif")
                tr = from_origin(500000.0, 2800000.0, 10.0, 10.0)
                arr = np.full((60, 60), 40, dtype=np.uint8)
                arr[5:12, 5:55] = 10
                arr[12:18, 5:55] = 20
                arr[18:24, 5:55] = 30
                arr[24:35, 5:55] = 40
                arr[35:40, 5:55] = 50
                arr[40:45, 5:55] = 60
                arr[45:50, 5:55] = 80
                arr[50:55, 5:55] = 0
                with rasterio.open(pred_p, "w", driver="GTiff", height=60, width=60, count=1, dtype="uint8", crs="EPSG:32645", transform=tr, nodata=0) as d:
                    d.write(arr, 1)

                client = APIClient()
                an = client.get(f"/api/villages/{v.id}/analytics/").json()
                rep = client.get(f"/api/reports/villages/{v.id}/").json()

                self.assertEqual(an["area_crs"], "EPSG:6933")
                self.assertGreater(an["exterior_pixels_excluded"], 900)
                self.assertTrue(22.0 <= an["total_area_hectares"] <= 23.0)
                self.assertAlmostEqual(sum(r["hectares"] for r in an["breakdown"]), an["total_area_hectares"], places=2)
                self.assertAlmostEqual(
                    an["classified_in_boundary_ha"] + an["nodata_in_boundary_ha"],
                    an["boundary_area_hectares"],
                    delta=0.002,
                )
                self.assertEqual(len(an["breakdown"]), 7)
                rep_sum = round(sum(r["hectares"] for r in rep["domains"]["lulc"]["breakdown"]), 2)
                self.assertEqual(rep_sum, an["total_area_hectares"])
                self.assertEqual(rep["domains"]["lulc"]["area_crs"], "EPSG:6933")
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_kuldhara_abandoned_special_handling_and_reconciliation_safety(self):
        from django.contrib.gis.geos import MultiPolygon, Polygon, Point
        from django.core.management import call_command
        from django.db import connection
        from pyproj import Transformer
        import shapely.geometry
        from shapely.ops import transform as shp_tx
        from rest_framework.test import APIClient
        from villages.models import Village

        tx = Transformer.from_crs("EPSG:32642", "EPSG:4326", always_xy=True)
        utm_k = shapely.geometry.box(675000.0, 2970000.0, 677600.0, 2972650.0)
        wgs = shp_tx(tx.transform, utm_k)
        mp_k = MultiPolygon(Polygon(list(wgs.exterior.coords), srid=4326), srid=4326)
        kuld = Village.objects.create(
            pk=98303,
            name="Kuldhara",
            district="Jaisalmer",
            state="Rajasthan",
            location=Point(wgs.centroid.x, wgs.centroid.y, srid=4326),
            boundary=mp_k,
            area_hectares=1800.0,
            registry_status="unverified",
        )
        other = Village.objects.create(
            pk=98304,
            name="SeedTestVillage",
            district="Rajsamand",
            state="Rajasthan",
            location=Point(wgs.centroid.x, wgs.centroid.y, srid=4326),
            boundary=mp_k,
            area_hectares=1050.0,
            registry_status="unverified",
        )

        client = APIClient()
        k_api = client.get(f"/api/villages/{kuld.id}/").json()
        self.assertEqual(k_api["boundary_authority"], "boundary_authority_not_established")
        self.assertFalse(k_api["is_official_administrative_boundary"])
        self.assertEqual(k_api["area_scope"], "mapped_analysis_area")
        self.assertIsNotNone(k_api["analysis_area_hectares"])
        self.assertIsNone(k_api["official_village_area_hectares"])

        st_api = client.get("/api/villages/state-summary/").json()
        rj = next(s for s in st_api["states"] if s["state"] == "Rajasthan")
        self.assertEqual(rj["with_verified_official_boundary"], 0)
        self.assertGreaterEqual(rj["boundary_authority_not_established"], 1)

        with tempfile.TemporaryDirectory() as tmp:
            jpath = os.path.join(tmp, "rec.json")
            bpath = os.path.join(tmp, "backup_legacy.json")
            call_command("reconcile_village_areas", "--dry-run", "--json-output", jpath)
            with open(jpath, "r", encoding="utf-8") as fh:
                rec = json.load(fh)
            by_id = {r["village_id"]: r for r in rec["villages"]}
            self.assertEqual(by_id[kuld.id]["classification"], "boundary_authority_not_established")
            self.assertEqual(by_id[kuld.id]["proposed_action"], "skip_preserve_abandoned_heritage_record")
            self.assertEqual(by_id[other.id]["classification"], "legacy_seed_discrepancy")
            self.assertEqual(by_id[other.id]["proposed_action"], "skip_unselected_classification")

            call_command(
                "reconcile_village_areas",
                "--dry-run",
                "--classifications",
                "legacy_seed_discrepancy",
                "--backup-file",
                bpath,
            )
            db_name = connection.settings_dict["NAME"]
            call_command(
                "reconcile_village_areas",
                "--apply",
                "--confirm-db",
                str(db_name),
                "--classifications",
                "legacy_seed_discrepancy",
                "--backup-file",
                bpath,
                "--expected-count",
                "1",
            )
            kuld.refresh_from_db()
            other.refresh_from_db()
            self.assertEqual(kuld.area_hectares, 1800.0)
            self.assertAlmostEqual(other.area_hectares, by_id[other.id]["epsg6933_area_hectares"], delta=0.05)


class AreaReconciliationSafeguardTests(TestCase):
    """
    Phase 3.4A — Isolated tests for reconcile_village_areas safeguard hardening (15 checks):
    1. Dry-run never writes.
    2. Only utm_projection_drift records are selected by default / filter.
    3. Legacy discrepancies cannot be updated accidentally.
    4. Kuldhara (ID 5 & abandoned metadata) cannot be updated.
    5. Bhadla (ID 4 & synthetic 1.5 km buffer) cannot be updated.
    6. Invalid classification names are rejected.
    7. Missing backup prevents apply.
    8. Wrong database confirmation prevents apply.
    9. Backup checksum tampering is detected.
    10. Wrong database rollback is rejected.
    11. Geometry changes invalidate rollback.
    12. Changed stored values invalidate rollback.
    13. Rollback dry-run does not write.
    14. Successful isolated apply and rollback restore exact original values.
    15. Transaction rolls back all changes when one selected record fails validation.
    """

    def setUp(self):
        from django.contrib.gis.geos import MultiPolygon, Polygon, Point
        from pyproj import Transformer
        import shapely.geometry
        from shapely.ops import transform as shp_tx
        from villages.models import Village
        from villages.services.area import calculate_geometry_area_hectares

        # Polygon in UTM Zone 44N near Lucknow (81°E, where UTM compression gives ~ -0.45 ha drift on ~550 ha)
        tx_to_wgs = Transformer.from_crs("EPSG:32644", "EPSG:4326", always_xy=True)
        box_utm = shapely.geometry.box(500000.0, 2970000.0, 502400.0, 2972300.0)  # 2400m x 2300m = 552.00 ha UTM44
        wgs = shp_tx(tx_to_wgs.transform, box_utm)
        self.mp_utm_drift = MultiPolygon(Polygon(list(wgs.exterior.coords), srid=4326), srid=4326)
        self.area_6933_drift = calculate_geometry_area_hectares(self.mp_utm_drift, source_crs="EPSG:4326")["area_hectares"]
        self.utm_stored_area = 552.00  # UTM44 planar -> diff ~ -0.44 ha vs EPSG:6933 -> utm_projection_drift

        # Second drift polygon slightly offset
        box_utm2 = shapely.geometry.box(505000.0, 2970000.0, 507500.0, 2972200.0)  # 2500m x 2200m = 550.00 ha UTM44
        wgs2 = shp_tx(tx_to_wgs.transform, box_utm2)
        self.mp_utm_drift2 = MultiPolygon(Polygon(list(wgs2.exterior.coords), srid=4326), srid=4326)
        self.area_6933_drift2 = calculate_geometry_area_hectares(self.mp_utm_drift2, source_crs="EPSG:4326")["area_hectares"]
        self.utm_stored_area2 = 550.00

        # Synthetic 1.5 km 16-gon polygon for Bhadla / Kuldhara (~688.83 ha, 17 exterior coords)
        angles = [i * (2.0 * np.pi / 16.0) for i in range(16)]
        ring_utm = [(675000.0 + 1500.0 * np.cos(a), 2970000.0 + 1500.0 * np.sin(a)) for a in angles]
        ring_utm.append(ring_utm[0])
        tx42_to_wgs = Transformer.from_crs("EPSG:32642", "EPSG:4326", always_xy=True)
        ring_wgs = shp_tx(tx42_to_wgs.transform, shapely.geometry.Polygon(ring_utm))
        self.mp_16gon = MultiPolygon(Polygon(list(ring_wgs.exterior.coords), srid=4326), srid=4326)

        self.v_drift1 = Village.objects.create(
            pk=98401, name="TestDriftOne", district="Lucknow", state="Uttar Pradesh",
            location=Point(wgs.centroid.x, wgs.centroid.y, srid=4326),
            boundary=self.mp_utm_drift, area_hectares=self.utm_stored_area, registry_status="unverified",
        )
        self.v_drift2 = Village.objects.create(
            pk=98402, name="TestDriftTwo", district="Barabanki", state="Uttar Pradesh",
            location=Point(wgs2.centroid.x, wgs2.centroid.y, srid=4326),
            boundary=self.mp_utm_drift2, area_hectares=self.utm_stored_area2, registry_status="unverified",
        )
        self.v_legacy = Village.objects.create(
            pk=98403, name="TestLegacySeed", district="Rajsamand", state="Rajasthan",
            location=Point(wgs.centroid.x, wgs.centroid.y, srid=4326),
            boundary=self.mp_utm_drift, area_hectares=1050.0, registry_status="unverified",
        )
        self.v_aligned = Village.objects.create(
            pk=98404, name="TestAligned", district="Etawah", state="Uttar Pradesh",
            location=Point(wgs.centroid.x, wgs.centroid.y, srid=4326),
            boundary=self.mp_utm_drift, area_hectares=round(self.area_6933_drift, 2), registry_status="unverified",
        )
        self.v_bhadla = Village.objects.create(
            pk=4, name="Bhadla", district="Phalodi", state="Rajasthan",
            location=Point(ring_wgs.centroid.x, ring_wgs.centroid.y, srid=4326),
            boundary=self.mp_16gon, area_hectares=3500.0, registry_status="unverified",
            boundary_source="",
        )
        self.v_kuldhara = Village.objects.create(
            pk=5, name="Kuldhara", district="Jaisalmer", state="Rajasthan",
            location=Point(ring_wgs.centroid.x, ring_wgs.centroid.y, srid=4326),
            boundary=self.mp_16gon, area_hectares=1800.0, registry_status="unverified",
            boundary_source="",
        )

    def _active_db(self):
        from django.db import connection
        return str(connection.settings_dict["NAME"])

    def _make_backup(self, tmp, classifications="utm_projection_drift"):
        from django.core.management import call_command
        bpath = os.path.join(tmp, "area_backup.json")
        jpath = os.path.join(tmp, "dryrun_report.json")
        call_command(
            "reconcile_village_areas",
            "--dry-run",
            "--classifications",
            classifications,
            "--backup-file",
            bpath,
            "--json-output",
            jpath,
        )
        return bpath, jpath

    def test_01_dry_run_never_writes(self):
        from django.core.management import call_command
        before = {v.pk: v.area_hectares for v in self.v_drift1.__class__.objects.all()}
        with tempfile.TemporaryDirectory() as tmp:
            jpath = os.path.join(tmp, "dry.json")
            call_command("reconcile_village_areas", "--json-output", jpath)
            with open(jpath, "r", encoding="utf-8") as fh:
                rep = json.load(fh)
            self.assertEqual(rep["mode"], "dry_run")
            self.assertEqual(rep["updated_count"], 0)
        after = {v.pk: v.area_hectares for v in self.v_drift1.__class__.objects.all()}
        self.assertEqual(before, after)

    def test_02_only_utm_projection_drift_records_selected(self):
        from django.core.management import call_command
        with tempfile.TemporaryDirectory() as tmp:
            jpath = os.path.join(tmp, "sel.json")
            call_command("reconcile_village_areas", "--json-output", jpath)
            with open(jpath, "r", encoding="utf-8") as fh:
                rep = json.load(fh)
            self.assertEqual(rep["classifications_filter"], ["utm_projection_drift"])
            self.assertEqual(rep["selected_count"], 2)
            self.assertEqual(rep["protected_excluded_count"], 2)
            self.assertEqual(rep["skipped_count"], 2)
            by_id = {r["village_id"]: r for r in rep["villages"]}
            self.assertEqual(by_id[self.v_drift1.pk]["proposed_action"], "propose_update_to_epsg6933")
            self.assertEqual(by_id[self.v_drift2.pk]["proposed_action"], "propose_update_to_epsg6933")
            self.assertEqual(by_id[self.v_legacy.pk]["proposed_action"], "skip_unselected_classification")
            self.assertEqual(by_id[self.v_aligned.pk]["proposed_action"], "no_change_within_tolerance")

    def test_03_legacy_discrepancies_cannot_be_updated_accidentally(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as tmp:
            bpath, _ = self._make_backup(tmp, "utm_projection_drift")
            # Missing --classifications on --apply fails
            with self.assertRaises(CommandError):
                call_command(
                    "reconcile_village_areas",
                    "--apply",
                    "--confirm-db", self._active_db(),
                    "--backup-file", bpath,
                    "--expected-count", "2",
                )
            # Applying utm_projection_drift leaves legacy untouched
            call_command(
                "reconcile_village_areas",
                "--apply",
                "--confirm-db", self._active_db(),
                "--classifications", "utm_projection_drift",
                "--backup-file", bpath,
                "--expected-count", "2",
            )
            self.v_legacy.refresh_from_db()
            self.assertEqual(self.v_legacy.area_hectares, 1050.0)

    def test_04_kuldhara_cannot_be_updated(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as tmp:
            # Explicit inclusion via --village-ids 5 or --classifications boundary_authority_not_established rejected
            with self.assertRaises(CommandError):
                call_command("reconcile_village_areas", "--village-ids", "5")
            with self.assertRaises(CommandError):
                call_command("reconcile_village_areas", "--classifications", "boundary_authority_not_established")
            # Even when legacy_seed_discrepancy is selected, Kuldhara remains protected and untouched
            bpath, _ = self._make_backup(tmp, "legacy_seed_discrepancy")
            call_command(
                "reconcile_village_areas",
                "--apply", "--confirm-db", self._active_db(),
                "--classifications", "legacy_seed_discrepancy",
                "--backup-file", bpath, "--expected-count", "1",
            )
            self.v_kuldhara.refresh_from_db()
            self.assertEqual(self.v_kuldhara.area_hectares, 1800.0)

    def test_05_bhadla_cannot_be_updated(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CommandError):
                call_command("reconcile_village_areas", "--village-ids", "4")
            with self.assertRaises(CommandError):
                call_command("reconcile_village_areas", "--classifications", "synthetic_buffer_boundary")
            bpath, _ = self._make_backup(tmp, "legacy_seed_discrepancy")
            with open(bpath, "r", encoding="utf-8") as fh:
                bdata = json.load(fh)
            self.assertNotIn(4, [r["village_id"] for r in bdata["records"]])
            call_command(
                "reconcile_village_areas",
                "--apply", "--confirm-db", self._active_db(),
                "--classifications", "legacy_seed_discrepancy",
                "--backup-file", bpath, "--expected-count", "1",
            )
            self.v_bhadla.refresh_from_db()
            self.assertEqual(self.v_bhadla.area_hectares, 3500.0)

    def test_06_invalid_classification_names_rejected(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        for bad_cls in ("bogus_class", "aligned_within_tolerance", "boundary_authority_not_established"):
            with self.assertRaises(CommandError):
                call_command("reconcile_village_areas", "--classifications", bad_cls)

    def test_07_missing_backup_prevents_apply(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as tmp:
            missing_p = os.path.join(tmp, "does_not_exist.json")
            with self.assertRaises(CommandError):
                call_command(
                    "reconcile_village_areas",
                    "--apply", "--confirm-db", self._active_db(),
                    "--classifications", "utm_projection_drift",
                    "--backup-file", missing_p, "--expected-count", "2",
                )
            with self.assertRaises(CommandError):
                call_command(
                    "reconcile_village_areas",
                    "--apply", "--confirm-db", self._active_db(),
                    "--classifications", "utm_projection_drift", "--expected-count", "2",
                )
            self.v_drift1.refresh_from_db()
            self.assertEqual(self.v_drift1.area_hectares, self.utm_stored_area)

    def test_08_wrong_database_confirmation_prevents_apply(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as tmp:
            bpath, _ = self._make_backup(tmp, "utm_projection_drift")
            with self.assertRaises(CommandError):
                call_command(
                    "reconcile_village_areas",
                    "--apply", "--confirm-db", "wrong_production_db",
                    "--classifications", "utm_projection_drift",
                    "--backup-file", bpath, "--expected-count", "2",
                )
            self.v_drift1.refresh_from_db()
            self.assertEqual(self.v_drift1.area_hectares, self.utm_stored_area)

    def test_09_backup_checksum_tampering_detected(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as tmp:
            bpath, _ = self._make_backup(tmp, "utm_projection_drift")
            with open(bpath, "r", encoding="utf-8") as fh:
                bdata = json.load(fh)
            bdata["records"][0]["original_area_hectares"] = 9999.0
            with open(bpath, "w", encoding="utf-8") as fh:
                json.dump(bdata, fh)
            with self.assertRaises(CommandError):
                call_command(
                    "reconcile_village_areas",
                    "--apply", "--confirm-db", self._active_db(),
                    "--classifications", "utm_projection_drift",
                    "--backup-file", bpath, "--expected-count", "2",
                )
            with self.assertRaises(CommandError):
                call_command("reconcile_village_areas", "--rollback", bpath)

    def test_10_wrong_database_rollback_rejected(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from villages.management.commands.reconcile_village_areas import compute_backup_checksum
        with tempfile.TemporaryDirectory() as tmp:
            bpath, _ = self._make_backup(tmp, "utm_projection_drift")
            with open(bpath, "r", encoding="utf-8") as fh:
                bdata = json.load(fh)
            bdata["database"] = "other_wrong_db"
            bdata["checksum_sha256"] = compute_backup_checksum(bdata)
            with open(bpath, "w", encoding="utf-8") as fh:
                json.dump(bdata, fh)
            with self.assertRaises(CommandError):
                call_command("reconcile_village_areas", "--rollback", bpath, "--apply", "--confirm-db", self._active_db())

    def test_11_geometry_changes_invalidate_rollback(self):
        from django.contrib.gis.geos import MultiPolygon, Polygon
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from pyproj import Transformer
        import shapely.geometry
        from shapely.ops import transform as shp_tx
        with tempfile.TemporaryDirectory() as tmp:
            bpath, _ = self._make_backup(tmp, "utm_projection_drift")
            call_command(
                "reconcile_village_areas",
                "--apply", "--confirm-db", self._active_db(),
                "--classifications", "utm_projection_drift",
                "--backup-file", bpath, "--expected-count", "2",
            )
            tx_to_wgs = Transformer.from_crs("EPSG:32644", "EPSG:4326", always_xy=True)
            shifted = shp_tx(tx_to_wgs.transform, shapely.geometry.box(500010.0, 2970010.0, 502410.0, 2972310.0))
            self.v_drift1.boundary = MultiPolygon(Polygon(list(shifted.exterior.coords), srid=4326), srid=4326)
            self.v_drift1.save(update_fields=["boundary"])
            with self.assertRaises(CommandError):
                call_command("reconcile_village_areas", "--rollback", bpath, "--apply", "--confirm-db", self._active_db())

    def test_12_changed_stored_values_invalidate_rollback(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as tmp:
            bpath, _ = self._make_backup(tmp, "utm_projection_drift")
            call_command(
                "reconcile_village_areas",
                "--apply", "--confirm-db", self._active_db(),
                "--classifications", "utm_projection_drift",
                "--backup-file", bpath, "--expected-count", "2",
            )
            self.v_drift1.area_hectares = 777.77
            self.v_drift1.save(update_fields=["area_hectares"])
            with self.assertRaises(CommandError):
                call_command("reconcile_village_areas", "--rollback", bpath, "--apply", "--confirm-db", self._active_db())

    def test_13_rollback_dry_run_does_not_write(self):
        from django.core.management import call_command
        with tempfile.TemporaryDirectory() as tmp:
            bpath, _ = self._make_backup(tmp, "utm_projection_drift")
            rjson = os.path.join(tmp, "rb_dry.json")
            call_command(
                "reconcile_village_areas",
                "--apply", "--confirm-db", self._active_db(),
                "--classifications", "utm_projection_drift",
                "--backup-file", bpath, "--expected-count", "2",
            )
            self.v_drift1.refresh_from_db()
            reconciled_val = self.v_drift1.area_hectares
            self.assertEqual(reconciled_val, round(self.area_6933_drift, 2))
            call_command("reconcile_village_areas", "--rollback", bpath, "--json-output", rjson)
            with open(rjson, "r", encoding="utf-8") as fh:
                rdata = json.load(fh)
            self.assertEqual(rdata["mode"], "rollback_dry_run")
            self.assertEqual(rdata["restored_count"], 0)
            self.v_drift1.refresh_from_db()
            self.assertEqual(self.v_drift1.area_hectares, reconciled_val)

    def test_14_successful_isolated_apply_and_rollback_restore_exact_originals(self):
        from django.core.management import call_command
        with tempfile.TemporaryDirectory() as tmp:
            bpath, _ = self._make_backup(tmp, "utm_projection_drift")
            with open(bpath, "r", encoding="utf-8") as fh:
                bdata = json.load(fh)
            self.assertIn("checksum_sha256", bdata)
            self.assertEqual(bdata["area_crs"], "EPSG:6933")
            self.assertEqual(len(bdata["records"]), 2)

            call_command(
                "reconcile_village_areas",
                "--apply", "--confirm-db", self._active_db(),
                "--classifications", "utm_projection_drift",
                "--backup-file", bpath, "--expected-count", "2",
            )
            self.v_drift1.refresh_from_db()
            self.v_drift2.refresh_from_db()
            self.assertEqual(self.v_drift1.area_hectares, round(self.area_6933_drift, 2))
            self.assertEqual(self.v_drift2.area_hectares, round(self.area_6933_drift2, 2))

            call_command("reconcile_village_areas", "--rollback", bpath, "--apply", "--confirm-db", self._active_db())
            self.v_drift1.refresh_from_db()
            self.v_drift2.refresh_from_db()
            self.assertEqual(self.v_drift1.area_hectares, self.utm_stored_area)
            self.assertEqual(self.v_drift2.area_hectares, self.utm_stored_area2)

    def test_15_transaction_rolls_back_all_when_one_selected_record_fails(self):
        from django.contrib.gis.geos import MultiPolygon, Polygon
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from pyproj import Transformer
        import shapely.geometry
        from shapely.ops import transform as shp_tx
        with tempfile.TemporaryDirectory() as tmp:
            bpath, _ = self._make_backup(tmp, "utm_projection_drift")
            # Shift record #2 geometry slightly so it stays classified as utm_projection_drift
            # and enters transaction.atomic(), passes record #1's SQL update, and fails record #2's WKB SHA-256 check.
            tx_to_wgs = Transformer.from_crs("EPSG:32644", "EPSG:4326", always_xy=True)
            shifted2 = shp_tx(tx_to_wgs.transform, shapely.geometry.box(505005.0, 2970005.0, 507505.0, 2972205.0))
            self.v_drift2.boundary = MultiPolygon(Polygon(list(shifted2.exterior.coords), srid=4326), srid=4326)
            self.v_drift2.save(update_fields=["boundary"])

            with self.assertRaises(CommandError):
                call_command(
                    "reconcile_village_areas",
                    "--apply", "--confirm-db", self._active_db(),
                    "--classifications", "utm_projection_drift",
                    "--backup-file", bpath, "--expected-count", "2",
                )
            # Confirm atomic rollback reverted record #1 back to its original stored area
            self.v_drift1.refresh_from_db()
            self.v_drift2.refresh_from_db()
            self.assertEqual(self.v_drift1.area_hectares, self.utm_stored_area)
            self.assertEqual(self.v_drift2.area_hectares, self.utm_stored_area2)

