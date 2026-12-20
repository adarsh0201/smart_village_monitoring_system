import json
import os
import tempfile
import unittest
from types import SimpleNamespace

import numpy as np
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.test import Client, TestCase

from villages.models import Village
from villages.services.registry import (
    compute_geometry_iou,
    normalize_admin_name,
)
from villages.views import build_village_data_quality_summary


class Phase3PipelineTests(TestCase):
    def test_status_dimensions_separate_satellite_model_and_prediction(self):
        from django.conf import settings

        with tempfile.TemporaryDirectory() as tmp:
            orig_media = settings.MEDIA_ROOT
            settings.MEDIA_ROOT = tmp
            try:
                opt_dir = os.path.join(tmp, "satellite", "optical", "village_999")
                os.makedirs(opt_dir, exist_ok=True)
                open(os.path.join(opt_dir, "NDVI.tif"), "wb").close()
                open(os.path.join(opt_dir, "NDWI.tif"), "wb").close()

                # Out-of-distribution state with valid optical imagery -> prediction_requires_review
                dq_ood = build_village_data_quality_summary(
                    999,
                    tags={"PREDICTION_MODE": "multi_modal"},
                    is_rf_model=True,
                    lulc_available=True,
                    village_state="Maharashtra",
                )
                self.assertEqual(dq_ood["satellite_status"], "available_validated")
                self.assertEqual(dq_ood["model_status"], "out_of_distribution")
                self.assertEqual(dq_ood["prediction_status"], "prediction_requires_review")

                # Rajasthan has limited_validation
                dq_rj = build_village_data_quality_summary(
                    999,
                    tags={"PREDICTION_MODE": "multi_modal"},
                    is_rf_model=True,
                    lulc_available=True,
                    village_state="Rajasthan",
                )
                self.assertEqual(dq_rj["model_status"], "limited_validation")
                self.assertEqual(dq_rj["prediction_status"], "prediction_requires_review")

                # Uttar Pradesh is validated_for_region -> prediction_generated
                dq_up = build_village_data_quality_summary(
                    999,
                    tags={"PREDICTION_MODE": "multi_modal"},
                    is_rf_model=True,
                    lulc_available=True,
                    village_state="Uttar Pradesh",
                )
                self.assertEqual(dq_up["model_status"], "validated_for_region")
                self.assertEqual(dq_up["prediction_status"], "prediction_generated")
            finally:
                settings.MEDIA_ROOT = orig_media

    def test_registry_name_normalization_and_geometry_iou(self):
        self.assertEqual(normalize_admin_name("  Gahmar - (East) "), "gahmar east")
        p1 = MultiPolygon(Polygon(((0, 0), (0, 2), (2, 2), (2, 0), (0, 0))), srid=4326)
        p2 = MultiPolygon(Polygon(((0, 0), (0, 2), (2, 2), (2, 0), (0, 0))), srid=4326)
        p3 = MultiPolygon(Polygon(((10, 10), (10, 12), (12, 12), (12, 10), (10, 10))), srid=4326)
        self.assertAlmostEqual(compute_geometry_iou(p1, p2), 1.0)
        self.assertAlmostEqual(compute_geometry_iou(p1, p3), 0.0)

    def test_phase3_api_endpoints_return_valid_metadata(self):
        v = Village.objects.create(
            name="__Phase3ApiTestVillage__",
            district="Ghazipur",
            state="Uttar Pradesh",
            location=Point(83.8, 25.5, srid=4326),
        )
        c = Client(HTTP_HOST="127.0.0.1:8001")
        r_state = c.get("/api/villages/state-summary/")
        self.assertEqual(r_state.status_code, 200)
        d_state = json.loads(r_state.content)
        self.assertGreaterEqual(d_state["total_villages"], 1)
        self.assertTrue(len(d_state["states"]) >= 1)

        r_cd = c.get(f"/api/change-detection/villages/{v.id}/")
        self.assertEqual(r_cd.status_code, 200)
        d_cd = json.loads(r_cd.content)
        self.assertEqual(d_cd["village_id"], v.id)
        self.assertIn("observed_temporal_change", d_cd)
        self.assertIn("reference_classification_disagreement", d_cd)

        r_rep = c.get(f"/api/reports/villages/{v.id}/")
        self.assertEqual(r_rep.status_code, 200)
        d_rep = json.loads(r_rep.content)
        self.assertIn("status_dimensions", d_rep)
        self.assertIn("domains", d_rep)

        r_csv = c.get(f"/api/reports/villages/{v.id}/?export=csv")
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.get("Content-Type", ""))
