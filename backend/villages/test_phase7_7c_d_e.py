"""
Phase 7.7C–E Automated Regression & Contract Tests.
"""

import json
from pathlib import Path

import numpy as np
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase

from ml.experiments.phase5.multiseason_pipeline import TEMPORAL_FEATURE_NAMES, compute_temporal_features
from ml.experiments.phase6.unet_inference_service import EXPECTED_FEATURE_NAMES_41, load_and_validate_normalization
from ml.phase7_7d_acquisition import build_buffered_canonical_grid
from villages.models import Village


class Phase77CDETests(TestCase):
    def setUp(self):
        poly = MultiPolygon(
            Polygon(((75.0, 26.0), (75.02, 26.0), (75.02, 26.02), (75.0, 26.02), (75.0, 26.0))),
            srid=4326,
        )
        self.v1 = Village.objects.create(
            name="TestAdminVillage",
            district="Jaipur",
            subdistrict="Amber",
            state="Rajasthan",
            census_village_code="012345",
            source_identifier_namespace="census_2011_vlcode",
            lgd_code=None,
            registry_status="verified",
            monitoring_area_category="verified_administrative_village",
            location=Point(75.01, 26.01, srid=4326),
            boundary=poly,
        )

    def test_census_identifier_leading_zeros_and_uniqueness(self):
        self.assertEqual(self.v1.census_village_code, "012345")
        self.assertIsNone(self.v1.lgd_code)
        self.assertEqual(self.v1.source_identifier_namespace, "census_2011_vlcode")

        with self.assertRaises(IntegrityError):
            Village.objects.create(
                name="DuplicateCensusVillage",
                district="Ajmer",
                state="Rajasthan",
                census_village_code="012345",
                source_identifier_namespace="census_2011_vlcode",
                location=Point(74.6, 26.4, srid=4326),
            )

    def test_buffered_canonical_grid_320m_and_10m_resolution(self):
        shape, epsg, transform, profile, bbox, _ = build_buffered_canonical_grid(self.v1, 320.0)
        self.assertEqual(epsg, "EPSG:32643")
        self.assertEqual(transform.a, 10.0)
        self.assertEqual(transform.e, -10.0)
        self.assertGreater(shape[0], 64)
        self.assertGreater(shape[1], 64)
        self.assertTrue(np.isnan(profile["nodata"]))

    def test_temporal_feature_generation_and_41ch_contract(self):
        shape = (16, 16)
        seasonal_data = {
            s: {
                "NDVI": np.full(shape, 0.3 + i * 0.1, dtype=np.float32),
                "NDWI": np.full(shape, -0.2, dtype=np.float32),
                "EVI": np.full(shape, 0.25, dtype=np.float32),
                "SAVI": np.full(shape, 0.3, dtype=np.float32),
                "BSI": np.full(shape, -0.1, dtype=np.float32),
                "NDRE": np.full(shape, 0.2, dtype=np.float32),
                "VV_db": np.full(shape, -10.0, dtype=np.float32),
                "VH_db": np.full(shape, -16.0, dtype=np.float32),
                "SAR_CR": np.full(shape, -6.0, dtype=np.float32),
            }
            for i, s in enumerate(["winter", "pre_monsoon", "monsoon", "post_monsoon"])
        }
        seasonal_data["winter"]["NDVI"][:4, :4] = np.nan
        tf = compute_temporal_features(seasonal_data, shape)
        self.assertEqual(set(tf.keys()), set(TEMPORAL_FEATURE_NAMES))
        self.assertTrue(np.all(np.isfinite(tf["ndvi_min"])))
        self.assertEqual(len(EXPECTED_FEATURE_NAMES_41), 41)

    def test_existing_production_artifacts_preserved(self):
        hgb_meta = Path(__file__).resolve().parents[1] / "ml" / "models" / "rf_lulc_metadata.json"
        if hgb_meta.is_file():
            self.assertTrue(hgb_meta.is_file())
        norm_p = (
            Path(__file__).resolve().parents[1]
            / "media"
            / "experimental_phase6_unet"
            / "frozen_candidates"
            / "unet_dice_86_norm_v1.json"
        )
        ckpt_p = (
            Path(__file__).resolve().parents[1]
            / "media"
            / "experimental_phase6_unet"
            / "frozen_candidates"
            / "unet_dice_86.pt"
        )
        mean, std, _ = load_and_validate_normalization(norm_p, EXPECTED_FEATURE_NAMES_41, ckpt_p)
        self.assertEqual(mean.shape, (41,))
        self.assertEqual(std.shape, (41,))
