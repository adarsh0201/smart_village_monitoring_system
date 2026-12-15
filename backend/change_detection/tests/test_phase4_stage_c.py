"""
Automated tests for Phase 4.7C Stage C: Read-Only Phase 4 Metadata and Summary API.

Uses SimpleTestCase + APIClient (no test DB setup or production DB writes required).
Covers all 14 Stage C test requirements.
"""

from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from change_detection.services.phase4_metadata_service import Phase4MetadataError
from change_detection.visualization_config import LAYER_VISUALIZATION_CONFIGS


class StageCMetadataAndSummaryApiTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def test_01_valid_village_summary_and_no_filesystem_paths(self):
        resp = self.client.get("/api/change-detection/villages/2/phase4-summary/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertEqual(data["village_identity"]["village_id"], 2)
        self.assertEqual(data["village_identity"]["village_name"], "Kothariya")
        self.assertEqual(data["temporal_comparison"]["baseline_period"], "October–November 2024")
        self.assertEqual(data["temporal_comparison"]["comparison_period"], "October–November 2026")
        self.assertEqual(data["temporal_comparison"]["difference_convention"], "2026 minus 2024")
        self.assertTrue(data["temporal_comparison"]["two_period_only"])

        # Optical & SAR availability
        self.assertTrue(data["optical_layers"]["available"])
        self.assertTrue(data["sar_layers"]["available"])
        self.assertEqual(data["sar_layers"]["status"], "AVAILABLE")
        for lid in ("delta_ndvi", "delta_ndwi"):
            self.assertNotIn("raster_path", data["optical_layers"]["layers"][lid])
            self.assertTrue(data["optical_layers"]["layers"][lid]["available"])
        for lid in ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi"):
            self.assertNotIn("raster_path", data["sar_layers"]["layers"][lid])
            self.assertTrue(data["sar_layers"]["layers"][lid]["available"])

        # Automated vs Human Review separation
        self.assertEqual(data["automated_scientific_interpretation"]["phase4_6_classification"], "CREDIBLE_PATTERN")
        self.assertEqual(data["human_review"]["review_status"], "AGREE_VISUALLY_INSPECTED")
        self.assertTrue(data["human_review"]["visual_inspection_completed"])
        self.assertEqual(data["human_review"]["cohort_accounting"]["reviewed_villages"], 8)
        self.assertEqual(data["human_review"]["cohort_accounting"]["unreviewed_villages"], 12)

    def test_02_unknown_village_returns_404(self):
        resp = self.client.get("/api/change-detection/villages/99999/phase4-summary/")
        self.assertEqual(resp.status_code, 404)
        self.assertIn("error", resp.json())

    def test_03_get_only_enforced(self):
        resp_post = self.client.post("/api/change-detection/villages/2/phase4-summary/", {})
        self.assertEqual(resp_post.status_code, 405)
        resp_meta_post = self.client.post("/api/change-detection/phase4/metadata/", {})
        self.assertEqual(resp_meta_post.status_code, 405)

    def test_04_metadata_overview_represents_all_20_villages_and_accounting(self):
        resp = self.client.get("/api/change-detection/phase4/metadata/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertEqual(len(data["villages"]), 20)
        self.assertEqual(data["record_counts"]["credible_pattern"], 2)
        self.assertEqual(data["record_counts"]["conditional_pattern"], 18)
        self.assertEqual(data["record_counts"]["agree_visually_inspected"], 7)
        self.assertEqual(data["record_counts"]["agree_not_visually_inspected"], 1)
        self.assertEqual(data["record_counts"]["unreviewed"], 12)

        credible_ids = {v["village_id"] for v in data["villages"] if v["phase4_6_classification"] == "CREDIBLE_PATTERN"}
        self.assertEqual(credible_ids, {2, 25})

        unreviewed = [v for v in data["villages"] if v["review_status"] == "UNREVIEWED"]
        self.assertEqual(len(unreviewed), 12)

    def test_05_mandawa_sar_exclusion_and_s2_availability(self):
        resp = self.client.get("/api/change-detection/villages/3/phase4-summary/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertTrue(data["optical_layers"]["available"])
        self.assertFalse(data["sar_layers"]["available"])
        self.assertEqual(data["sar_layers"]["status"], "EXCLUDED_WITH_REASON")
        self.assertIn("EXCLUDED_WITH_REASON", data["sar_layers"]["exclusion_reason"])
        for lid in ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi"):
            self.assertFalse(data["sar_layers"]["layers"][lid]["available"])
            self.assertEqual(data["sar_layers"]["layers"][lid]["status"], "excluded_with_reason")

    def test_06_tulsipur_agree_not_visually_inspected_and_unreviewed_village(self):
        resp_t = self.client.get("/api/change-detection/villages/34/phase4-summary/")
        self.assertEqual(resp_t.status_code, 200)
        dt = resp_t.json()
        self.assertEqual(dt["automated_scientific_interpretation"]["phase4_6_classification"], "CONDITIONAL_PATTERN")
        self.assertEqual(dt["human_review"]["human_decision"], "AGREE")
        self.assertFalse(dt["human_review"]["visual_inspection_completed"])
        self.assertEqual(dt["human_review"]["review_status"], "AGREE_NOT_VISUALLY_INSPECTED")

        resp_u = self.client.get("/api/change-detection/villages/1/phase4-summary/")
        self.assertEqual(resp_u.status_code, 200)
        du = resp_u.json()
        self.assertIsNone(du["human_review"]["human_decision"])
        self.assertFalse(du["human_review"]["visual_inspection_completed"])
        self.assertEqual(du["human_review"]["review_status"], "UNREVIEWED")

    def test_07_sonbarsa_coverage_caveat_preserved(self):
        resp = self.client.get("/api/change-detection/villages/29/phase4-summary/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["coverage_and_quality_caveats"]["s2_coverage_pct"], 92.53)
        self.assertTrue(
            any("92.53" in c for c in data["coverage_and_quality_caveats"]["caveats"])
        )

    def test_08_display_scales_come_from_centralized_config(self):
        resp = self.client.get("/api/change-detection/villages/28/phase4-summary/")
        self.assertEqual(resp.status_code, 200)
        layers = resp.json()["display_configuration"]["layers"]
        self.assertEqual(set(layers.keys()), set(LAYER_VISUALIZATION_CONFIGS.keys()))
        self.assertEqual(layers["delta_ndvi"]["min_val"], -0.70)
        self.assertEqual(layers["delta_ndvi"]["max_val"], 0.70)
        self.assertEqual(layers["delta_ndvi"]["neutral_color"], "#f5f5f4")

    def test_09_missing_or_corrupt_metadata_fails_explicitly_with_503(self):
        with patch(
            "change_detection.phase4_views.load_phase4_metadata_artifact",
            side_effect=Phase4MetadataError("Corrupt metadata"),
        ):
            r1 = self.client.get("/api/change-detection/phase4/metadata/")
            self.assertEqual(r1.status_code, 503)
            self.assertIn("error", r1.json())
            self.assertNotIn("Traceback", r1.content.decode("utf-8"))

            r2 = self.client.get("/api/change-detection/villages/2/phase4-summary/")
            self.assertEqual(r2.status_code, 503)
            self.assertIn("error", r2.json())
