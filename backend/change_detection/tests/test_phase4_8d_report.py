"""
Phase 4.8D — Automated validation tests for `environmental_change_report.py`.

Covers all 14 required checks against the verified Phase 4.8C source outputs
using isolated temporary output directories.
"""

import csv
import json
from pathlib import Path
import tempfile

from django.conf import settings
from django.test import SimpleTestCase
import numpy as np

from change_detection.services.environmental_change_report import generate_phase4_8d_environmental_report


def _reject_const(c):
    raise ValueError(f"Invalid non-finite JSON constant: {c}")


class Phase48DEnvironmentalReportTests(SimpleTestCase):
    def test_phase4_8d_report_reconciliation_provenance_and_determinism(self):
        docs_dir = Path(settings.BASE_DIR).parent / "docs" / "phase4_verification"
        p48c_dir = docs_dir / "phase4_8c"
        if not (p48c_dir / "phase4_8c_village_comparison.json").is_file():
            self.skipTest("Phase 4.8C outputs not present")

        src_vj = json.loads((p48c_dir / "phase4_8c_village_comparison.json").read_text(encoding="utf-8"), parse_constant=_reject_const)
        src_rj = json.loads((p48c_dir / "phase4_8c_regional_comparison.json").read_text(encoding="utf-8"), parse_constant=_reject_const)

        fixed_ts = "2026-12-14T16:30:00+00:00"
        with tempfile.TemporaryDirectory() as td:
            out_a = Path(td) / "run_a"
            out_b = Path(td) / "run_b"

            res_a = generate_phase4_8d_environmental_report(phase4_8c_dir=p48c_dir, output_dir=out_a, generated_at=fixed_ts)
            res_b = generate_phase4_8d_environmental_report(phase4_8c_dir=p48c_dir, output_dir=out_b, generated_at=fixed_ts)

            # 14. Deterministic output when generated_at is fixed
            for fname in (
                "phase4_8d_environmental_change_report.md",
                "phase4_8d_village_interpretation.csv",
                "phase4_8d_regional_interpretation.json",
                "phase4_8d_report_metadata.json",
            ):
                self.assertEqual((out_a / fname).read_text(encoding="utf-8"), (out_b / fname).read_text(encoding="utf-8"))

            # 12. Strict JSON parsing (no NaN or Infinity)
            reg_out = json.loads((out_a / "phase4_8d_regional_interpretation.json").read_text(encoding="utf-8"), parse_constant=_reject_const)
            meta_out = json.loads((out_a / "phase4_8d_report_metadata.json").read_text(encoding="utf-8"), parse_constant=_reject_const)
            csv_rows = list(csv.DictReader((out_a / "phase4_8d_village_interpretation.csv").open(encoding="utf-8")))
            md_text = (out_a / "phase4_8d_environmental_change_report.md").read_text(encoding="utf-8")

            # 1 & 13. All 20 villages included exactly once
            self.assertEqual(res_a["village_count"], 20)
            self.assertEqual(len(csv_rows), 20)
            self.assertEqual(len({int(r["village_id"]) for r in csv_rows}), 20)

            # 2, 3, 4. Regional counts, equal-village mean, and pooled stats match Phase 4.8C
            for rkey in ("rajasthan", "uttar_pradesh", "all_pilot_villages"):
                r_out = reg_out["regions"][rkey]
                r_src = src_rj["regions"][rkey]
                self.assertEqual(r_out["village_count"], r_src["village_count"])
                self.assertEqual(r_out["pooled_pixel"], r_src["pooled_pixel"])

                v_subset = [v for v in src_vj["villages"] if v["village_id"] in set(r_out["included_village_ids"])]
                recomputed_eq = round(float(np.mean([v["s2"]["ndvi"]["delta"]["mean"] for v in v_subset])), 4)
                self.assertAlmostEqual(
                    r_out["equal_village"]["s2"]["ndvi"]["delta"]["mean_of_village_means"],
                    recomputed_eq,
                    places=4,
                )

            # 5, 6, 7, 9, 10, 11. Per-village category counts, denominators, Mandawa SAR missingness, caveats
            rows_by_id = {int(r["village_id"]): r for r in csv_rows}
            for row in csv_rows:
                for idx in ("ndvi", "ndwi"):
                    vc = int(row[f"{idx}_valid_px"])
                    neg_c = int(row[f"delta_{idx}_negative_count"])
                    nz_c = int(row[f"delta_{idx}_near_zero_count"])
                    pos_c = int(row[f"delta_{idx}_positive_count"])
                    self.assertEqual(neg_c + nz_c + pos_c, vc)
                    self.assertAlmostEqual(float(row[f"delta_{idx}_negative_pct"]), (neg_c / vc) * 100.0, places=2)
                    self.assertAlmostEqual(float(row[f"delta_{idx}_near_zero_pct"]), (nz_c / vc) * 100.0, places=2)
                    self.assertAlmostEqual(float(row[f"delta_{idx}_positive_pct"]), (pos_c / vc) * 100.0, places=2)
                self.assertEqual(row["boa_add_offset_corrected"], "UNKNOWN")

            # Mandawa ID 3 SAR remains missing (empty string), not zero
            self.assertEqual(rows_by_id[3]["s1_available"], "False")
            self.assertEqual(rows_by_id[3]["s1_status"], "excluded_with_reason")
            self.assertEqual(rows_by_id[3]["delta_vv_db_mean"], "")

            # Sonbarsa 92.53% coverage & Kuldhara / Bhadla caveats
            self.assertEqual(float(rows_by_id[29]["ndvi_coverage_pct"]), 92.53)
            self.assertIn("project-defined", rows_by_id[5]["caveats"])
            self.assertIn("synthetic", rows_by_id[4]["caveats"])

            # 8. Human review counts: 7 visually inspected, 1 agreed not visually inspected, 12 unreviewed
            self.assertEqual(meta_out["human_review_counts"], {
                "AGREE_VISUALLY_INSPECTED": 7,
                "AGREE_NOT_VISUALLY_INSPECTED": 1,
                "UNREVIEWED": 12,
            })
            self.assertEqual(meta_out["automated_status_counts"], {
                "CREDIBLE_PATTERN": 2,
                "CONDITIONAL_PATTERN": 18,
            })
            self.assertIn("Kothariya", md_text)
            self.assertIn("Tulsipur", md_text)
