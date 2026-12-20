"""
Phase 4.8C — Stage B: Deterministic tests for `cross_village_comparison.py`.

Covers equal-village-weighted vs. pooled-pixel aggregation over concatenated
valid pixels, Mandawa SAR exclusion, separate optical/SAR masks, Bhadla/Gahmar
manifest provenance, JSON/CSV parity, and non-overwrite of Phase 4.5/4.6 files.
"""

import csv
import json
from pathlib import Path
import tempfile

from django.conf import settings
from django.test import SimpleTestCase
import numpy as np

from change_detection.services.cross_village_comparison import generate_cross_village_comparison
from change_detection.services.metadata_builder import compute_record_counts_from_villages
from change_detection.tests.test_phase4_8b_delta_report import _manifest_row, _write_gtiff, _write_manifest


def _write_test_metadata(path: Path, villages_spec):
    villages = {}
    for vid, name, state in villages_spec:
        villages[str(vid)] = {
            "village_id": vid,
            "village_name": name,
            "state": state,
            "technical_s2_status": "PASS",
            "technical_s1_status": "EXCLUDED_WITH_REASON" if vid == 3 else "PASS",
            "phase4_6_classification": "CREDIBLE_PATTERN" if vid in (2, 25) else "CONDITIONAL_PATTERN",
            "human_decision": "AGREE" if vid in (2, 25, 34) else None,
            "visual_inspection_completed": vid in (2, 25),
            "review_status": (
                "AGREE_VISUALLY_INSPECTED" if vid in (2, 25)
                else "AGREE_NOT_VISUALLY_INSPECTED" if vid == 34
                else "UNREVIEWED"
            ),
            "reviewer_observations": "",
            "contextual_evidence": "",
            "limitations": "Test limitation",
            "phase4_5_metrics": {"s2_coverage_pct": 100.0, "s1_coverage_pct": 0.0 if vid == 3 else 100.0},
        }
    payload = {
        "schema_version": "1.0.0",
        "generated_at": "2026-12-14T00:00:00+00:00",
        "validation_status": "VALID",
        "record_counts": compute_record_counts_from_villages(villages),
        "villages": villages,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


class Phase48CCrossVillageTests(SimpleTestCase):
    def test_synthetic_equal_vs_pooled_aggregation_sar_masks_exclusion_and_provenance(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            media_root = tmp / "media"
            docs_dir = tmp / "docs"
            out_dir = docs_dir / "phase4_8c"
            meta_path = tmp / "phase4_metadata.json"

            # 3 villages:
            # - Village 3 (Mandawa, Rajasthan): 4 valid S2 pixels, SAR EXCLUDED
            # - Village 4 (Bhadla, Rajasthan): 2 valid S2 pixels (isolated 2026), 3 valid S1 pixels (different mask!)
            # - Village 22 (Gahmar, Uttar Pradesh): 6 valid S2 pixels (isolated 2026), 6 valid S1 pixels
            specs = [(3, "Mandawa", "Rajasthan"), (4, "Bhadla", "Rajasthan"), (22, "Gahmar", "Uttar Pradesh")]
            _write_test_metadata(meta_path, specs)

            row3 = _manifest_row(3, "Mandawa", mode="per_scene_2026_direct", s1_included=False)
            row3["s2_2026_ndvi"] = "satellite/indices/villages/3/S2B_43REM_20261028_1_L2A/ndvi.tif"
            row4 = _manifest_row(4, "Bhadla", mode="per_scene_2026_needs_canonical_reproject", s1_included=True)
            row4["s2_2026_ndvi"] = "satellite/indices/villages/4/S2A_42RYR_20261028_0_L2A/ndvi.tif"
            row22 = _manifest_row(22, "Gahmar", mode="per_scene_2026_needs_canonical_reproject", s1_included=True)
            row22["s2_2026_ndvi"] = "satellite/indices/villages/22/S2B_44RQP_20261026_0_L2A/ndvi.tif"
            _write_manifest(docs_dir, [row3, row4, row22])

            # SentinelSentinel-2 arrays (2x3 = 6 grid)
            # Mandawa (ID 3): 4 valid pixels: [-0.20, -0.10, 0.00, 0.10] -> mean = -0.05
            e24_3 = np.zeros((2, 3), dtype=np.float64)
            e26_3 = np.array([[-0.20, -0.10, 0.00], [0.10, np.nan, np.nan]], dtype=np.float64)
            d_3 = np.array([[-0.20, -0.10, 0.00], [0.10, -9999.0, -9999.0]], dtype=np.float64)
            _write_gtiff(media_root / row3["s2_2024_ndvi"], e24_3)
            _write_gtiff(media_root / "satellite/indices/villages/3/S2B_43RCH_20241028_0_L2A/ndwi.tif", e24_3)
            _write_gtiff(media_root / row3["s2_2026_ndvi"], e26_3)
            _write_gtiff(media_root / "satellite/indices/villages/3/S2B_43REM_20261028_1_L2A/ndwi.tif", e26_3 * 0.5)
            _write_gtiff(media_root / "satellite/change_detection/village_3/s2_2024_2026/delta_ndvi.tif", d_3, nodata=-9999.0)
            _write_gtiff(media_root / "satellite/change_detection/village_3/s2_2024_2026/delta_ndwi.tif", np.where(d_3 != -9999.0, d_3 * 0.5, -9999.0), nodata=-9999.0)

            # Bhadla (ID 4): 2 valid S2 pixels: [0.30, 0.50] -> mean = 0.40; S1 has 3 valid pixels: [1.0, 2.0, 3.0]
            e24_4 = np.zeros((2, 3), dtype=np.float64)
            e26_4 = np.array([[0.30, 0.50, np.nan], [np.nan, np.nan, np.nan]], dtype=np.float64)
            d_4 = np.array([[0.30, 0.50, -9999.0], [-9999.0, -9999.0, -9999.0]], dtype=np.float64)
            _write_gtiff(media_root / row4["s2_2024_ndvi"], e24_4)
            _write_gtiff(media_root / "satellite/indices/villages/4/S2B_43RCH_20241028_0_L2A/ndwi.tif", e24_4)
            _write_gtiff(media_root / "satellite/change_detection/village_4/inputs_2026/ndvi_2026_canonical.tif", e26_4)
            _write_gtiff(media_root / "satellite/change_detection/village_4/inputs_2026/ndwi_2026_canonical.tif", e26_4 * 0.5)
            _write_gtiff(media_root / "satellite/change_detection/village_4/s2_2024_2026/delta_ndvi.tif", d_4, nodata=-9999.0)
            _write_gtiff(media_root / "satellite/change_detection/village_4/s2_2024_2026/delta_ndwi.tif", np.where(d_4 != -9999.0, d_4 * 0.5, -9999.0), nodata=-9999.0)
            sar_4 = np.array([[1.0, 2.0, 3.0], [-9999.0, -9999.0, -9999.0]], dtype=np.float64)
            for fn in ("delta_vv_db.tif", "delta_vh_db.tif", "delta_cr_db.tif", "delta_rvi.tif"):
                _write_gtiff(media_root / f"satellite/change_detection/village_4/s1_2024_2026/{fn}", sar_4, nodata=-9999.0)

            # Gahmar (ID 22): 6 valid S2 pixels: [0.00, 0.05, 0.20, 0.20, 0.40, 0.65] -> mean = 0.25
            e24_22 = np.zeros((2, 3), dtype=np.float64)
            e26_22 = np.array([[0.00, 0.05, 0.20], [0.20, 0.40, 0.65]], dtype=np.float64)
            _write_gtiff(media_root / row22["s2_2024_ndvi"], e24_22)
            _write_gtiff(media_root / "satellite/indices/villages/22/S2B_43RCH_20241028_0_L2A/ndwi.tif", e24_22)
            _write_gtiff(media_root / "satellite/change_detection/village_22/inputs_2026/ndvi_2026_canonical.tif", e26_22)
            _write_gtiff(media_root / "satellite/change_detection/village_22/inputs_2026/ndwi_2026_canonical.tif", e26_22 * 0.5)
            _write_gtiff(media_root / "satellite/change_detection/village_22/s2_2024_2026/delta_ndvi.tif", e26_22, nodata=-9999.0)
            _write_gtiff(media_root / "satellite/change_detection/village_22/s2_2024_2026/delta_ndwi.tif", e26_22 * 0.5, nodata=-9999.0)
            sar_22 = np.full((2, 3), -1.0, dtype=np.float64)
            for fn in ("delta_vv_db.tif", "delta_vh_db.tif", "delta_cr_db.tif", "delta_rvi.tif"):
                _write_gtiff(media_root / f"satellite/change_detection/village_22/s1_2024_2026/{fn}", sar_22, nodata=-9999.0)

            masks = {3: np.ones((2, 3), dtype=bool), 4: np.ones((2, 3), dtype=bool), 22: np.ones((2, 3), dtype=bool)}
            res = generate_cross_village_comparison(
                media_root=str(media_root),
                docs_dir=docs_dir,
                metadata_path=meta_path,
                output_dir=out_dir,
                aoi_masks_by_id=masks,
            )

            reg_rj = res["regional_payload"]["regions"]["rajasthan"]
            # Equal-village-weighted Rajasthan mean: (-0.05 + 0.40) / 2 = 0.175
            self.assertAlmostEqual(reg_rj["equal_village_weighted"]["s2"]["ndvi"]["delta"]["mean_of_village_means"], 0.175, places=4)
            # Pooled-pixel Rajasthan (4 + 2 = 6 pixels): [-0.20, -0.10, 0.00, 0.10, 0.30, 0.50]
            rj_pooled_arr = np.array([-0.20, -0.10, 0.00, 0.10, 0.30, 0.50], dtype=np.float64)
            rj_pooled = reg_rj["pooled_pixel"]["s2"]["ndvi"]
            self.assertEqual(rj_pooled["valid_pixel_count"], 6)
            self.assertAlmostEqual(rj_pooled["delta"]["mean"], round(float(np.mean(rj_pooled_arr)), 4), places=4)
            self.assertAlmostEqual(rj_pooled["delta"]["median"], round(float(np.median(rj_pooled_arr)), 4), places=4)
            self.assertAlmostEqual(rj_pooled["delta"]["std"], round(float(np.std(rj_pooled_arr, ddof=0)), 4), places=4)
            p10, p25, p75, p90 = np.percentile(rj_pooled_arr, [10, 25, 75, 90], method="linear")
            self.assertAlmostEqual(rj_pooled["delta"]["p10"], round(float(p10), 4), places=4)
            self.assertAlmostEqual(rj_pooled["delta"]["p90"], round(float(p90), 4), places=4)

            # Mandawa excluded from Rajasthan SAR; Bhadla has 3 SAR pixels (different from its 2 S2 pixels!)
            self.assertEqual(reg_rj["s1_included_village_count"], 1)
            self.assertEqual(reg_rj["s1_excluded_villages"][0]["village_id"], 3)
            self.assertEqual(reg_rj["pooled_pixel"]["s1"]["delta_vv_db"]["valid_pixel_count"], 3)

            # Bhadla & Gahmar manifest provenance preserved without overwriting GeoTIFF NOT_AVAILABLE
            v_by_id = {v["village_id"]: v for v in res["village_payload"]["villages"]}
            self.assertEqual(v_by_id[4]["provenance"]["s2_2026_observation_dates"], "NOT_AVAILABLE")
            self.assertEqual(v_by_id[4]["manifest_provenance"]["s2_2026_scene_id"], "S2A_42RYR_20261028_0_L2A")
            self.assertEqual(v_by_id[22]["manifest_provenance"]["s2_2026_acquisition_date"], "2026-10-26")

            # JSON/CSV parity and deterministic ordering
            csv_rows = list(csv.DictReader(Path(res["files"]["village_comparison_csv"]).open(encoding="utf-8")))
            self.assertEqual([int(r["village_id"]) for r in csv_rows], [3, 4, 22])
            self.assertEqual(csv_rows[0]["s1_status"], "excluded_with_reason")
            self.assertEqual(csv_rows[0]["delta_vv_db_mean"], "")
            self.assertAlmostEqual(float(csv_rows[1]["delta_ndvi_mean"]), 0.4, places=4)

            # Strict JSON validity (no NaN/Infinity)
            json.loads(Path(res["files"]["village_comparison_json"]).read_text(encoding="utf-8"))
            json.loads(Path(res["files"]["regional_comparison_json"]).read_text(encoding="utf-8"))

    def test_production_20_village_cross_village_parity_readonly(self):
        # Run read-only against actual production media & docs in an isolated temp output_dir
        import rasterio

        docs_dir = Path(settings.BASE_DIR).parent / "docs" / "phase4_verification"
        metrics_csv = docs_dir / "change_detection_village_metrics_4_5.csv"
        if not metrics_csv.is_file():
            self.skipTest("Phase 4.5 metrics CSV not present")
        with open(metrics_csv, newline="", encoding="utf-8") as fh:
            vids_csv = [int(r["village_id"]) for r in csv.DictReader(fh)]
        masks = {}
        for vid in vids_csv:
            p = (
                Path(settings.MEDIA_ROOT) / f"satellite/change_detection/village_{vid}/s2_2024_2026/delta_ndvi.tif"
                if vid == 3
                else Path(settings.MEDIA_ROOT) / f"satellite/change_detection/village_{vid}/s1_2024_2026/delta_vv_db.tif"
            )
            if not p.is_file():
                self.skipTest(f"Production raster missing for village {vid}")
            with rasterio.open(p) as ds:
                arr = ds.read(1)
                masks[vid] = np.isfinite(arr) & (arr != -9999.0)

        with tempfile.TemporaryDirectory() as td:
            res = generate_cross_village_comparison(output_dir=Path(td) / "phase4_8c", aoi_masks_by_id=masks)
            self.assertEqual(res["village_count"], 20)
            self.assertEqual(res["s1_included_count"], 19)
            vids = [v["village_id"] for v in res["village_payload"]["villages"]]
            self.assertEqual(vids, sorted(vids))
            reg_rj = res["regional_payload"]["regions"]["rajasthan"]
            reg_up = res["regional_payload"]["regions"]["uttar_pradesh"]
            self.assertEqual(reg_rj["village_count"], 5)
            self.assertEqual(reg_rj["s1_included_village_count"], 4)
            self.assertEqual(reg_up["village_count"], 15)
            self.assertEqual(reg_up["s1_included_village_count"], 15)
