"""
Phase 4.8E — Automated tests for Read-Only Phase 4.8C/4.8D Reporting APIs.

Uses SimpleTestCase + APIClient (no DB setup or raster processing).
Covers all 20 Stage B test requirements using isolated temp copies for
missing/corrupted artifact scenarios.
"""

import csv
import json
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase
from rest_framework.test import APIClient


def _docs_root() -> Path:
    return Path(settings.BASE_DIR).parent / "docs" / "phase4_verification"


def _copy_canonical_to_temp(tmp_root: Path) -> Path:
    src = _docs_root()
    for sub in ("phase4_8c", "phase4_8d"):
        shutil.copytree(src / sub, tmp_root / sub)
    return tmp_root


class Phase48EReportApiTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.root = _docs_root()
        if not (self.root / "phase4_8d" / "phase4_8d_report_metadata.json").is_file():
            self.skipTest("Phase 4.8D deliverables not present")

    def test_01_metadata_endpoint_and_no_filesystem_paths(self):
        resp = self.client.get("/api/change-detection/phase4/reports/metadata/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["schema_version"], "1.0.0")
        self.assertEqual(data["validation_status"], "VALID")
        self.assertEqual(data["village_count"], 20)
        self.assertEqual(data["s1_eligible_count"], 19)
        self.assertEqual(data["human_review_counts"], {
            "AGREE_VISUALLY_INSPECTED": 7,
            "AGREE_NOT_VISUALLY_INSPECTED": 1,
            "UNREVIEWED": 12,
        })
        self.assertTrue(len(data["known_caveats"]) >= 14)
        for info in data["source_checksums"].values():
            self.assertNotIn("path", info)
            self.assertEqual(len(info["sha256"]), 64)

    def test_02_regional_endpoint_and_separate_aggregation_methods(self):
        resp = self.client.get("/api/change-detection/phase4/reports/regions/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        for key in ("rajasthan", "uttar_pradesh", "all_pilot_villages"):
            reg = data["regions"][key]
            self.assertIn("equal_village", reg)
            self.assertIn("pooled_pixel", reg)
        self.assertEqual(data["regions"]["rajasthan"]["village_count"], 5)
        self.assertEqual(data["regions"]["rajasthan"]["s1_included_village_count"], 4)
        self.assertEqual(data["regions"]["uttar_pradesh"]["village_count"], 15)

    def test_03_all_20_villages_unknown_404_and_specific_village_caveats(self):
        vj = json.loads((self.root / "phase4_8c" / "phase4_8c_village_comparison.json").read_text(encoding="utf-8"))
        all_ids = [v["village_id"] for v in vj["villages"]]
        self.assertEqual(len(all_ids), 20)

        for vid in all_ids:
            resp = self.client.get(f"/api/change-detection/villages/{vid}/phase4-report/")
            self.assertEqual(resp.status_code, 200)
            payload = resp.json()
            self.assertEqual(payload["village_id"], vid)
            self.assertIn("ndvi", payload["s2"])
            self.assertIn("ndwi", payload["s2"])
            self.assertIn("phase4_8d_interpretation", payload)

        # Mandawa ID 3 SAR excluded, not zero
        r3 = self.client.get("/api/change-detection/villages/3/phase4-report/").json()
        self.assertFalse(r3["s1"]["available"])
        self.assertEqual(r3["s1"]["status"], "excluded_with_reason")
        self.assertIsNone(r3["s1"]["metrics"])

        # Tulsipur ID 34 review status preserved
        r34 = self.client.get("/api/change-detection/villages/34/phase4-report/").json()
        self.assertEqual(r34["phase4_8d_interpretation"]["human_review_status"], "AGREE_NOT_VISUALLY_INSPECTED")
        self.assertFalse(r34["phase4_8d_interpretation"]["visually_inspected"])

        # Kuldhara ID 5 & Bhadla ID 4 caveats preserved
        r5 = self.client.get("/api/change-detection/villages/5/phase4-report/").json()
        self.assertIn("project-defined", r5["boundary_caveat"])
        r4 = self.client.get("/api/change-detection/villages/4/phase4-report/").json()
        self.assertIn("synthetic", r4["boundary_caveat"])

        # Sonbarsa ID 29 92.53% coverage preserved
        r29 = self.client.get("/api/change-detection/villages/29/phase4-report/").json()
        self.assertEqual(r29["s2"]["ndvi"]["valid_coverage_pct"], 92.53)

        # Unknown village ID -> 404
        r404 = self.client.get("/api/change-detection/villages/99999/phase4-report/")
        self.assertEqual(r404.status_code, 404)

    def test_04_downloads_byte_parity_mime_types_and_headers(self):
        cases = [
            (
                "/api/change-detection/phase4/reports/villages.csv",
                self.root / "phase4_8d" / "phase4_8d_village_interpretation.csv",
                "text/csv; charset=utf-8",
                "phase4_8d_village_interpretation.csv",
            ),
            (
                "/api/change-detection/phase4/reports/regional.json",
                self.root / "phase4_8d" / "phase4_8d_regional_interpretation.json",
                "application/json",
                "phase4_8d_regional_interpretation.json",
            ),
            (
                "/api/change-detection/phase4/reports/environmental-report.md",
                self.root / "phase4_8d" / "phase4_8d_environmental_change_report.md",
                "text/markdown; charset=utf-8",
                "phase4_8d_environmental_change_report.md",
            ),
        ]
        for url, canonical_path, expected_ct, expected_fn in cases:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp["Content-Type"], expected_ct)
            self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
            self.assertIn(f'filename="{expected_fn}"', resp["Content-Disposition"])
            body = b"".join(resp.streaming_content)
            self.assertEqual(body, canonical_path.read_bytes())

    def test_05_methods_traversal_and_existing_phase4_7c_compatibility(self):
        for url in (
            "/api/change-detection/phase4/reports/metadata/",
            "/api/change-detection/phase4/reports/regions/",
            "/api/change-detection/villages/2/phase4-report/",
            "/api/change-detection/phase4/reports/villages.csv",
            "/api/change-detection/phase4/reports/regional.json",
            "/api/change-detection/phase4/reports/environmental-report.md",
        ):
            self.assertEqual(self.client.post(url, {}).status_code, 405)
            self.assertEqual(self.client.delete(url).status_code, 405)

        # Path traversal attempts are not routed -> 404
        self.assertEqual(self.client.get("/api/change-detection/phase4/reports/../../settings.py").status_code, 404)
        self.assertEqual(self.client.get("/api/change-detection/phase4/reports/arbitrary.txt").status_code, 404)

        # Existing Phase 4.7C endpoints remain compatible
        self.assertEqual(self.client.get("/api/change-detection/phase4/metadata/").status_code, 200)
        self.assertEqual(self.client.get("/api/change-detection/villages/2/phase4-summary/").status_code, 200)

    def test_06_missing_malformed_checksum_csv_mismatch_and_duplicate_id_return_503_safely(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_root = _copy_canonical_to_temp(Path(td) / "docs")
            with patch("change_detection.services.phase4_report_service.get_default_verification_root", return_value=tmp_root):
                # 1. Missing artifact -> 503 without leaking filesystem path
                meta_p = tmp_root / "phase4_8d" / "phase4_8d_report_metadata.json"
                orig_meta = meta_p.read_text(encoding="utf-8")
                meta_p.unlink()
                r = self.client.get("/api/change-detection/phase4/reports/metadata/")
                self.assertEqual(r.status_code, 503)
                self.assertNotIn(str(tmp_root), r.content.decode("utf-8"))

                # 2. Malformed JSON and NaN/Infinity -> 503
                meta_p.write_text("{bad json", encoding="utf-8")
                self.assertEqual(self.client.get("/api/change-detection/phase4/reports/metadata/").status_code, 503)
                meta_p.write_text(orig_meta.replace("20,", "NaN,"), encoding="utf-8")
                self.assertEqual(self.client.get("/api/change-detection/phase4/reports/metadata/").status_code, 503)

                # 3. Checksum mismatch -> 503
                meta_obj = json.loads(orig_meta)
                meta_obj["source_files"]["phase4_8c_village_comparison.json"]["sha256"] = "0" * 64
                meta_p.write_text(json.dumps(meta_obj), encoding="utf-8")
                self.assertEqual(self.client.get("/api/change-detection/phase4/reports/metadata/").status_code, 503)
                meta_p.write_text(orig_meta, encoding="utf-8")

                # 4. Village JSON/CSV mismatch across newly checked shared parity fields -> 503
                #    (refreshing output_files checksum in temp metadata so parity check is isolated!)
                csv_p = tmp_root / "phase4_8d" / "phase4_8d_village_interpretation.csv"
                orig_csv = csv_p.read_text(encoding="utf-8")
                import hashlib

                def _sync_temp_output_sha(rel_sub: str, fname: str):
                    m = json.loads(orig_meta)
                    p = tmp_root / rel_sub / fname
                    m["output_files"][fname]["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
                    meta_p.write_text(json.dumps(m), encoding="utf-8")

                for old_val, new_val in (
                    (",Piplantri,", ",WrongName,"),
                    (",27180,", ",99999,"),
                    (",0.0942,", ",0.9999,"),
                    (",CONDITIONAL_PATTERN,", ",CREDIBLE_PATTERN,"),
                    (",AGREE_NOT_VISUALLY_INSPECTED,", ",UNREVIEWED,"),
                    (",excluded_with_reason,", ",available,"),
                ):
                    csv_p.write_text(orig_csv.replace(old_val, new_val, 1), encoding="utf-8")
                    _sync_temp_output_sha("phase4_8d", "phase4_8d_village_interpretation.csv")
                    r_par = self.client.get("/api/change-detection/villages/1/phase4-report/")
                    self.assertEqual(r_par.status_code, 503)
                    self.assertNotIn(str(tmp_root), r_par.content.decode("utf-8"))

                # Missing village row & extra village row in CSV -> 503
                csv_lines = orig_csv.splitlines(keepends=True)
                csv_p.write_text("".join(csv_lines[:-1]), encoding="utf-8")
                _sync_temp_output_sha("phase4_8d", "phase4_8d_village_interpretation.csv")
                self.assertEqual(self.client.get("/api/change-detection/villages/1/phase4-report/").status_code, 503)

                csv_p.write_text("".join(csv_lines + [csv_lines[1].replace("1,Piplantri", "999,Extra")]), encoding="utf-8")
                _sync_temp_output_sha("phase4_8d", "phase4_8d_village_interpretation.csv")
                self.assertEqual(self.client.get("/api/change-detection/villages/1/phase4-report/").status_code, 503)
                csv_p.write_text(orig_csv, encoding="utf-8")
                meta_p.write_text(orig_meta, encoding="utf-8")

                # 5. Modified Phase 4.8D output artifacts (CSV, regional JSON, Markdown) without metadata update -> 503
                for out_name, url in (
                    ("phase4_8d_village_interpretation.csv", "/api/change-detection/phase4/reports/villages.csv"),
                    ("phase4_8d_regional_interpretation.json", "/api/change-detection/phase4/reports/regional.json"),
                    ("phase4_8d_environmental_change_report.md", "/api/change-detection/phase4/reports/environmental-report.md"),
                ):
                    op = tmp_root / "phase4_8d" / out_name
                    orig_bytes = op.read_bytes()
                    op.write_bytes(orig_bytes + b"\n# tampered\n")
                    r_tamper = self.client.get(url)
                    self.assertEqual(r_tamper.status_code, 503)
                    self.assertNotIn(str(tmp_root), r_tamper.content.decode("utf-8"))
                    op.write_bytes(orig_bytes)

                # Missing output_files block or missing output checksum entry -> 503
                m_no_out = json.loads(orig_meta)
                del m_no_out["output_files"]["phase4_8d_environmental_change_report.md"]
                meta_p.write_text(json.dumps(m_no_out), encoding="utf-8")
                self.assertEqual(self.client.get("/api/change-detection/phase4/reports/metadata/").status_code, 503)
                del m_no_out["output_files"]
                meta_p.write_text(json.dumps(m_no_out), encoding="utf-8")
                self.assertEqual(self.client.get("/api/change-detection/phase4/reports/metadata/").status_code, 503)
                meta_p.write_text(orig_meta, encoding="utf-8")

                # 6. Duplicate village IDs -> 503 (need matching checksum in temp metadata)
                vj_p = tmp_root / "phase4_8c" / "phase4_8c_village_comparison.json"
                vj_obj = json.loads(vj_p.read_text(encoding="utf-8"))
                vj_obj["villages"][1]["village_id"] = vj_obj["villages"][0]["village_id"]
                vj_p.write_text(json.dumps(vj_obj), encoding="utf-8")
                import hashlib
                meta_obj2 = json.loads(orig_meta)
                meta_obj2["source_files"]["phase4_8c_village_comparison.json"]["sha256"] = hashlib.sha256(vj_p.read_bytes()).hexdigest()
                meta_p.write_text(json.dumps(meta_obj2), encoding="utf-8")
                self.assertEqual(self.client.get("/api/change-detection/villages/1/phase4-report/").status_code, 503)

    def test_07_no_raster_computation_or_db_access_during_requests(self):
        with patch("change_detection.services.delta_report_service.compute_village_delta_report", side_effect=AssertionError("Should not recompute")), \
             patch("change_detection.services.cross_village_comparison.generate_cross_village_comparison", side_effect=AssertionError("Should not regenerate")), \
             patch("django.db.backends.utils.CursorWrapper.execute", side_effect=AssertionError("Should not touch DB")):
            self.assertEqual(self.client.get("/api/change-detection/phase4/reports/metadata/").status_code, 200)
            self.assertEqual(self.client.get("/api/change-detection/phase4/reports/regions/").status_code, 200)
            self.assertEqual(self.client.get("/api/change-detection/villages/2/phase4-report/").status_code, 200)
            self.assertEqual(self.client.get("/api/change-detection/phase4/reports/villages.csv").status_code, 200)
