"""Phase 8.2 Multi-Year (2024-2025, 2025-2026, 2024-2026) API & Scientific Tests."""

import json
from pathlib import Path

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from change_detection.services.phase4_metadata_service import load_supported_year_pairs_registry


class Phase82MultiYearApiTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def test_year_pairs_registry_endpoint(self):
        resp = self.client.get("/api/change-detection/year-pairs/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["available_years"], [2024, 2025, 2026])
        self.assertEqual(
            [p["pair_id"] if isinstance(p, dict) else p for p in data["supported_year_pairs"]],
            ["2024_2025", "2025_2026", "2024_2026"],
        )
        self.assertEqual(data["total_locations"], 102)

        resp_v2 = self.client.get("/api/change-detection/year-pairs/?village_id=2")
        self.assertEqual(resp_v2.status_code, 200)
        vdata = resp_v2.json()["village"]
        self.assertEqual(vdata["village_id"], 2)
        self.assertIn("2024_2025", vdata["pairs"])
        self.assertIn("2025_2026", vdata["pairs"])
        self.assertIn("2024_2026", vdata["pairs"])
        self.assertIsNotNone(vdata["three_year_trend"])

    def test_phase4_metadata_includes_multiyear_fields(self):
        resp = self.client.get("/api/change-detection/phase4/metadata/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["available_years"], [2024, 2025, 2026])
        self.assertEqual(
            [p["pair_id"] if isinstance(p, dict) else p for p in data["supported_year_pairs"]],
            ["2024_2025", "2025_2026", "2024_2026"],
        )

    def test_invalid_and_reverse_year_pairs_return_400(self):
        for qs in [
            "from_year=2025&to_year=2024",
            "from_year=2025&to_year=2025",
            "from_year=2023&to_year=2025",
            "from_year=2024",
            "from_year=abc&to_year=2025",
        ]:
            resp = self.client.get(f"/api/change-detection/villages/2/phase4-summary/?{qs}")
            self.assertEqual(resp.status_code, 400, f"Expected 400 for {qs}, got {resp.status_code}")

    def test_summary_and_report_for_2024_2025_and_2025_2026_unreviewed(self):
        for fy, ty in [(2024, 2025), (2025, 2026)]:
            resp = self.client.get(f"/api/change-detection/villages/2/phase4-summary/?from_year={fy}&to_year={ty}")
            self.assertEqual(resp.status_code, 200)
            payload = resp.json()
            self.assertEqual(payload["pair_id"], f"{fy}_{ty}")
            self.assertEqual(payload["from_year"], fy)
            self.assertEqual(payload["to_year"], ty)
            self.assertEqual(payload["human_review"]["review_status"], "UNREVIEWED")
            self.assertFalse(payload["human_review"]["visual_inspection_completed"])
            self.assertTrue(payload["optical_layers"]["available"])
            self.assertTrue(payload["sar_layers"]["available"])
            self.assertIsNotNone(payload["three_year_trend"])

            rep = self.client.get(f"/api/change-detection/villages/2/phase4-report/?from_year={fy}&to_year={ty}")
            self.assertEqual(rep.status_code, 200)
            rdata = rep.json()
            self.assertEqual(rdata["pair_id"], f"{fy}_{ty}")
            self.assertEqual(rdata["human_review_status"], "UNREVIEWED")
            self.assertIn("delta_ndvi", rdata["layers"])

    def test_delta_map_and_probe_multiyear(self):
        for fy, ty in [(2024, 2025), (2025, 2026), (2024, 2026)]:
            png_resp = self.client.get(
                f"/api/change-detection/villages/2/delta-map/?layer=delta_ndvi&from_year={fy}&to_year={ty}"
            )
            self.assertEqual(png_resp.status_code, 200)
            self.assertEqual(png_resp["Content-Type"], "image/png")
            bounds = json.loads(png_resp["X-Bounds-WGS84-Leaflet"])
            center_lat = (bounds[0][0] + bounds[1][0]) / 2.0
            center_lon = (bounds[0][1] + bounds[1][1]) / 2.0

            probe_resp = self.client.get(
                f"/api/change-detection/villages/2/delta-probe/?layer=delta_ndvi&lat={center_lat}&lon={center_lon}&from_year={fy}&to_year={ty}"
            )
            self.assertEqual(probe_resp.status_code, 200)
            pdata = probe_resp.json()
            self.assertEqual(pdata["layer"], "delta_ndvi")

    def test_sensor_exclusions_across_year_pairs(self):
        # Mandawa (3): S1 excluded in 2024_2025 and 2025_2026
        r_m_2425 = self.client.get("/api/change-detection/villages/3/delta-map/?layer=delta_vv_db&from_year=2024&to_year=2025")
        self.assertEqual(r_m_2425.status_code, 409)
        r_m_2526 = self.client.get("/api/change-detection/villages/3/delta-map/?layer=delta_vv_db&from_year=2025&to_year=2026")
        self.assertEqual(r_m_2526.status_code, 409)

        # Sipur (87): S2 available in 2024_2025, excluded in 2025_2026
        r_s_2425 = self.client.get("/api/change-detection/villages/87/delta-map/?layer=delta_ndvi&from_year=2024&to_year=2025")
        self.assertEqual(r_s_2425.status_code, 200)
        r_s_2526 = self.client.get("/api/change-detection/villages/87/delta-map/?layer=delta_ndvi&from_year=2025&to_year=2026")
        self.assertEqual(r_s_2526.status_code, 409)

        # Sodvadar (84): S1 available in 2024_2025, excluded in 2025_2026
        r_sv_2425 = self.client.get("/api/change-detection/villages/84/delta-map/?layer=delta_vv_db&from_year=2024&to_year=2025")
        self.assertEqual(r_sv_2425.status_code, 200)
        r_sv_2526 = self.client.get("/api/change-detection/villages/84/delta-map/?layer=delta_vv_db&from_year=2025&to_year=2026")
        self.assertEqual(r_sv_2526.status_code, 409)

    def test_three_year_common_mask_registry_consistency(self):
        reg = load_supported_year_pairs_registry()
        self.assertIsNotNone(reg)
        v2 = reg["villages"]["2"]
        trend = v2["three_year_trend"]
        self.assertIsNotNone(trend)
        y24 = trend["years"]["2024"]["ndvi_mean"]
        y25 = trend["years"]["2025"]["ndvi_mean"]
        y26 = trend["years"]["2026"]["ndvi_mean"]
        self.assertAlmostEqual((y25 - y24) + (y26 - y25), (y26 - y24), places=6)
