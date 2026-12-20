"""
Phase 4.8B — Unit and parity tests for `delta_report_service.py`.

All synthetic tests run in isolated temporary directories without database writes.
The Phase 4.5 CSV parity test is strictly read-only against existing artifacts.
"""

import csv
import json
from pathlib import Path
import tempfile

from django.conf import settings
from django.test import SimpleTestCase
import numpy as np
import rasterio
from rasterio.transform import from_origin

from change_detection.services.delta_report_service import (
    DeltaReportFileNotFoundError,
    DeltaReportValidationError,
    _assert_geotiff_path,
    compute_village_delta_report,
    resolve_village_source_paths,
)


def _write_gtiff(path: Path, arr: np.ndarray, crs="EPSG:32643", transform=None, nodata=np.nan):
    path.parent.mkdir(parents=True, exist_ok=True)
    if transform is None:
        transform = from_origin(500000.0, 2800000.0, 10.0, 10.0)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=arr.shape[0],
        width=arr.shape[1],
        count=1,
        dtype=str(arr.dtype),
        crs=crs,
        transform=transform,
        nodata=nodata,
    ) as dst:
        dst.write(arr, 1)


def _write_manifest(docs_dir: Path, rows):
    docs_dir.mkdir(parents=True, exist_ok=True)
    manifest = docs_dir / "change_detection_execution_manifest_4_4.csv"
    fieldnames = [
        "village_id", "village_name", "canonical_crs", "canonical_shape",
        "s2_2024_ndvi", "s2_2024_ndvi_sha256", "s2_2026_source_mode",
        "s2_2026_ndvi", "s2_2026_ndvi_sha256", "s2_output_dir",
        "s2_min_valid_overlap_pct", "s1_included", "s1_2024_dir",
        "s1_2026_dir", "s1_output_dir", "s1_min_valid_overlap_pct",
        "output_nodata", "output_dtype",
    ]
    with open(manifest, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _manifest_row(vid, name, mode="optical_composite_2026", s1_included=True):
    return {
        "village_id": str(vid),
        "village_name": name,
        "canonical_crs": "EPSG:32643",
        "canonical_shape": "2x5",
        "s2_2024_ndvi": f"satellite/indices/villages/{vid}/S2B_43RCH_20241028_0_L2A/ndvi.tif",
        "s2_2024_ndvi_sha256": "0" * 64,
        "s2_2026_source_mode": mode,
        "s2_2026_ndvi": f"satellite/optical/village_{vid}/NDVI.tif",
        "s2_2026_ndvi_sha256": "0" * 64,
        "s2_output_dir": f"satellite/change_detection/village_{vid}/s2_2024_2026",
        "s2_min_valid_overlap_pct": "90.0",
        "s1_included": "True" if s1_included else "False",
        "s1_2024_dir": f"satellite/sar/village_{vid}/S1A_2024" if s1_included else "",
        "s1_2026_dir": f"satellite/sar/village_{vid}/S1D_2026" if s1_included else "",
        "s1_output_dir": f"satellite/change_detection/village_{vid}/s1_2024_2026" if s1_included else "EXCLUDED",
        "s1_min_valid_overlap_pct": "99.0" if s1_included else "",
        "output_nodata": "-9999.0",
        "output_dtype": "float32",
    }


def _populate_synthetic_village(media_root: Path, vid: int, isolated_2026: bool = False, include_s1: bool = True):
    # 2x5 grid = 10 pixels; AOI mask will cover 8 pixels (2 outside AOI),
    # and 2 inside-AOI pixels will be NaN / -9999.0 -> 6 valid S2 pixels (75.0% coverage)
    # Use float64 with 0.0 baseline so -0.05 and +0.05 are bit-exact in delta
    e24 = np.array(
        [
            [0.00, 0.00, 0.00, 0.00, 0.00],
            [0.00, 0.00, np.nan, 0.00, 0.00],
        ],
        dtype=np.float64,
    )
    # Deltas on the 6 valid pixels: -0.20, -0.05, 0.00, +0.05, +0.20, +0.40
    e26 = np.array(
        [
            [-0.20, -0.05, 0.00, 0.05, 0.20],
            [0.40, 0.10, 0.00, 0.00, 0.00],
        ],
        dtype=np.float64,
    )
    delta = (e26 - e24).astype(np.float64)
    delta[1, 1] = -9999.0  # declared NoData inside AOI
    delta[1, 2] = np.nan

    _write_gtiff(media_root / f"satellite/indices/villages/{vid}/S2B_43RCH_20241028_0_L2A/ndvi.tif", e24)
    _write_gtiff(media_root / f"satellite/indices/villages/{vid}/S2B_43RCH_20241028_0_L2A/ndwi.tif", e24 * 0.5)

    if isolated_2026:
        _write_gtiff(media_root / f"satellite/change_detection/village_{vid}/inputs_2026/ndvi_2026_canonical.tif", e26)
        _write_gtiff(media_root / f"satellite/change_detection/village_{vid}/inputs_2026/ndwi_2026_canonical.tif", e26 * 0.5)
    else:
        _write_gtiff(media_root / f"satellite/optical/village_{vid}/NDVI.tif", e26)
        _write_gtiff(media_root / f"satellite/optical/village_{vid}/NDWI.tif", e26 * 0.5)

    _write_gtiff(media_root / f"satellite/change_detection/village_{vid}/s2_2024_2026/delta_ndvi.tif", delta, nodata=-9999.0)
    _write_gtiff(
        media_root / f"satellite/change_detection/village_{vid}/s2_2024_2026/delta_ndwi.tif",
        np.where(np.isfinite(delta) & (delta != -9999.0), delta * 0.5, -9999.0).astype(np.float32),
        nodata=-9999.0,
    )

    if include_s1:
        sar = np.full((2, 5), -0.5, dtype=np.float32)
        sar[1, 3:] = -9999.0
        for fname in ("delta_vv_db.tif", "delta_vh_db.tif", "delta_cr_db.tif", "delta_rvi.tif"):
            _write_gtiff(media_root / f"satellite/change_detection/village_{vid}/s1_2024_2026/{fname}", sar, nodata=-9999.0)


class Phase48BDeltaReportServiceTests(SimpleTestCase):
    def test_exact_synthetic_stats_nodata_nan_threshold_boundaries_and_json(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            media_root = tmp / "media"
            docs_dir = tmp / "docs"
            _write_manifest(docs_dir, [_manifest_row(1, "Piplantri")])
            _populate_synthetic_village(media_root, 1, isolated_2026=False, include_s1=True)

            # AOI covers first 8 pixels (row 0 all 5, row 1 cols 0..2) -> denom = 8
            aoi_mask = np.array(
                [
                    [True, True, True, True, True],
                    [True, True, True, False, False],
                ],
                dtype=bool,
            )
            rep = compute_village_delta_report(
                1,
                near_zero_threshold=0.05,
                media_root=str(media_root),
                docs_dir=docs_dir,
                metadata_path=tmp / "nonexistent_meta.json",
                aoi_mask=aoi_mask,
            )

            self.assertEqual(rep["aoi_denominator_px"], 8)
            ndvi = rep["s2"]["ndvi"]
            # Valid pixels inside AOI: [0,0]..[0,4] and [1,0] -> 6 pixels (75.0% of 8)
            self.assertEqual(ndvi["valid_pixel_count"], 6)
            self.assertEqual(ndvi["valid_coverage_pct"], 75.0)
            self.assertLessEqual(ndvi["delta_consistency_max_abs_err"], 1e-6)

            # Deltas: [-0.20, -0.05, 0.00, 0.05, 0.20, 0.40]
            expected_deltas = np.array([-0.20, -0.05, 0.00, 0.05, 0.20, 0.40], dtype=np.float64)
            self.assertAlmostEqual(ndvi["delta"]["mean"], float(np.mean(expected_deltas)), places=4)
            self.assertAlmostEqual(ndvi["delta"]["median"], float(np.median(expected_deltas)), places=4)
            self.assertAlmostEqual(ndvi["delta"]["std"], float(np.std(expected_deltas, ddof=0)), places=4)
            self.assertAlmostEqual(ndvi["delta"]["min"], -0.2, places=4)
            self.assertAlmostEqual(ndvi["delta"]["max"], 0.4, places=4)
            p10, p25, p75, p90 = np.percentile(expected_deltas, [10, 25, 75, 90], method="linear")
            self.assertAlmostEqual(ndvi["delta"]["p10"], round(float(p10), 4), places=4)
            self.assertAlmostEqual(ndvi["delta"]["p25"], round(float(p25), 4), places=4)
            self.assertAlmostEqual(ndvi["delta"]["p75"], round(float(p75), 4), places=4)
            self.assertAlmostEqual(ndvi["delta"]["p90"], round(float(p90), 4), places=4)

            # Boundary check: -0.05 and +0.05 are both in near_zero (3/6 = 50%), 1 negative (16.67%), 2 positive (33.33%)
            dist = ndvi["distribution"]
            self.assertEqual(dist["negative_count"], 1)
            self.assertEqual(dist["near_zero_count"], 3)
            self.assertEqual(dist["positive_count"], 2)
            self.assertAlmostEqual(dist["negative_pct"] + dist["near_zero_pct"] + dist["positive_pct"], 100.0, places=2)
            self.assertIn("not a universal scientific threshold", dist["note"])

            self.assertEqual(rep["provenance"]["boa_add_offset_corrected"], "UNKNOWN")
            self.assertTrue(rep["s1"]["available"])
            self.assertEqual(rep["s1"]["metrics"]["delta_vv_db"]["valid_pixel_count"], 8)

            # Strict JSON serialization check
            serialized = json.dumps(rep, allow_nan=False)
            self.assertIn("Piplantri", serialized)

    def test_grid_crs_transform_mismatch_stored_delta_inconsistency_and_png_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            media_root = tmp / "media"
            docs_dir = tmp / "docs"
            _write_manifest(docs_dir, [_manifest_row(1, "Piplantri")])
            _populate_synthetic_village(media_root, 1)
            aoi_mask = np.ones((2, 5), dtype=bool)
            aoi_mask[1, 1:3] = False

            # PNG rejection
            png_path = tmp / "rendered.png"
            png_path.write_bytes(b"fake")
            with self.assertRaises(DeltaReportValidationError):
                _assert_geotiff_path(png_path)

            # Stored-delta inconsistency
            bad_delta = np.full((2, 5), 0.99, dtype=np.float32)
            _write_gtiff(media_root / "satellite/change_detection/village_1/s2_2024_2026/delta_ndvi.tif", bad_delta, nodata=-9999.0)
            with self.assertRaises(DeltaReportValidationError):
                compute_village_delta_report(1, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=aoi_mask)

            # Restore delta, break transform
            _populate_synthetic_village(media_root, 1)
            _write_gtiff(
                media_root / "satellite/optical/village_1/NDVI.tif",
                np.full((2, 5), 0.5, dtype=np.float32),
                transform=from_origin(500100.0, 2800000.0, 10.0, 10.0),
            )
            with self.assertRaises(DeltaReportValidationError):
                compute_village_delta_report(1, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=aoi_mask)

            # Break CRS
            _populate_synthetic_village(media_root, 1)
            _write_gtiff(media_root / "satellite/optical/village_1/NDVI.tif", np.full((2, 5), 0.5, dtype=np.float32), crs="EPSG:32644")
            with self.assertRaises(DeltaReportValidationError):
                compute_village_delta_report(1, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=aoi_mask)

            # Break shape
            _populate_synthetic_village(media_root, 1)
            _write_gtiff(media_root / "satellite/optical/village_1/NDVI.tif", np.full((3, 5), 0.5, dtype=np.float32))
            with self.assertRaises(DeltaReportValidationError):
                compute_village_delta_report(1, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=aoi_mask)

    def test_bhadla_gahmar_isolated_routing_fail_closed_and_mandawa_s1_exclusion(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            media_root = tmp / "media"
            docs_dir = tmp / "docs"
            _write_manifest(
                docs_dir,
                [
                    _manifest_row(3, "Mandawa", mode="per_scene_2026_direct", s1_included=False),
                    _manifest_row(4, "Bhadla", mode="per_scene_2026_needs_canonical_reproject", s1_included=True),
                    _manifest_row(22, "Gahmar", mode="per_scene_2026_needs_canonical_reproject", s1_included=True),
                ],
            )
            # Populate Mandawa (no S1)
            _populate_synthetic_village(media_root, 3, isolated_2026=False, include_s1=False)
            aoi_mask = np.ones((2, 5), dtype=bool)
            aoi_mask[1, 1:3] = False
            rep_mandawa = compute_village_delta_report(3, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=aoi_mask)
            self.assertEqual(rep_mandawa["s1"]["status"], "excluded_with_reason")
            self.assertFalse(rep_mandawa["s1"]["available"])
            self.assertIsNone(rep_mandawa["s1"]["metrics"])
            self.assertIn("1.27%", rep_mandawa["s1"]["exclusion_reason"])

            # Populate Bhadla & Gahmar WITH isolated inputs AND decoys in optical/
            for vid in (4, 22):
                _populate_synthetic_village(media_root, vid, isolated_2026=True, include_s1=True)
                _write_gtiff(media_root / f"satellite/optical/village_{vid}/NDVI.tif", np.full((2, 5), 0.99, dtype=np.float32))
                paths = resolve_village_source_paths(vid, media_root=str(media_root), docs_dir=docs_dir)
                self.assertIn("inputs_2026", paths["s2_2026_ndvi"].as_posix())
                self.assertIn("inputs_2026", paths["s2_2026_ndwi"].as_posix())

                # Remove isolated input -> must fail closed, never fall back to optical/
                paths["s2_2026_ndvi"].unlink()
                with self.assertRaises(DeltaReportFileNotFoundError):
                    resolve_village_source_paths(vid, media_root=str(media_root), docs_dir=docs_dir)

    def test_phase4_5_csv_parity_readonly(self):
        docs_dir = Path(settings.BASE_DIR).parent / "docs" / "phase4_verification"
        metrics_csv = docs_dir / "change_detection_village_metrics_4_5.csv"
        if not metrics_csv.is_file():
            self.skipTest("Phase 4.5 metrics CSV not present")

        with open(metrics_csv, newline="", encoding="utf-8") as fh:
            csv_by_id = {int(r["village_id"]): r for r in csv.DictReader(fh)}

        # Verify representative villages across all three 2026 source modes + Bhadla/Gahmar
        for vid in (1, 2, 3, 4, 22):
            delta_ndvi_p = Path(settings.MEDIA_ROOT) / f"satellite/change_detection/village_{vid}/s2_2024_2026/delta_ndvi.tif"
            if not delta_ndvi_p.is_file():
                self.skipTest(f"Production raster missing for village {vid}")
            if vid == 3:
                # Mandawa has 100.0% valid S2 pixels matching aoi_denominator_px
                with rasterio.open(delta_ndvi_p) as ds:
                    arr = ds.read(1)
                    aoi_mask = np.isfinite(arr) & (arr != -9999.0)
            else:
                vv_p = Path(settings.MEDIA_ROOT) / f"satellite/change_detection/village_{vid}/s1_2024_2026/delta_vv_db.tif"
                with rasterio.open(vv_p) as ds:
                    arr = ds.read(1)
                    aoi_mask = np.isfinite(arr) & (arr != -9999.0)

            rep = compute_village_delta_report(vid, aoi_mask=aoi_mask)
            row = csv_by_id[vid]
            self.assertEqual(rep["aoi_denominator_px"], int(row["aoi_denominator_px"]))
            self.assertEqual(rep["s2"]["ndvi"]["valid_pixel_count"], int(row["s2_valid_px"]))
            self.assertAlmostEqual(rep["s2"]["ndvi"]["delta"]["mean"], float(row["delta_ndvi_mean"]), delta=1e-4)
            self.assertAlmostEqual(rep["s2"]["ndvi"]["delta"]["median"], float(row["delta_ndvi_median"]), delta=1e-4)
            self.assertAlmostEqual(rep["s2"]["ndvi"]["delta"]["std"], float(row["delta_ndvi_std"]), delta=1e-4)
            self.assertAlmostEqual(rep["s2"]["ndvi"]["delta"]["min"], float(row["delta_ndvi_min"]), delta=1e-4)
            self.assertAlmostEqual(rep["s2"]["ndvi"]["delta"]["max"], float(row["delta_ndvi_max"]), delta=1e-4)


class Phase48BEdgeCaseTests(SimpleTestCase):
    def test_all_nodata_nan_inf_and_custom_declared_nodata(self):
        from change_detection.services.raster_inventory import RasterPathSecurityError

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            media_root = tmp / "media"
            docs_dir = tmp / "docs"
            _write_manifest(docs_dir, [_manifest_row(1, "Piplantri")])
            aoi_mask = np.ones((2, 5), dtype=bool)

            # 1. All-NoData input -> DeltaReportValidationError
            _populate_synthetic_village(media_root, 1)
            _write_gtiff(
                media_root / "satellite/change_detection/village_1/s2_2024_2026/delta_ndvi.tif",
                np.full((2, 5), -9999.0, dtype=np.float32),
                nodata=-9999.0,
            )
            with self.assertRaises(DeltaReportValidationError):
                compute_village_delta_report(1, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=aoi_mask)

            # 2. NaN, +inf, -inf, and custom declared nodata (-32768.0) are excluded cleanly
            e24 = np.array(
                [
                    [0.20, 0.20, np.inf, -np.inf, -32768.0],
                    [0.40, 0.40, 0.40, np.nan, -32768.0],
                ],
                dtype=np.float32,
            )
            e26 = np.array(
                [
                    [0.30, 0.50, 0.20, 0.20, 0.20],
                    [0.30, 0.60, 0.40, 0.40, 0.40],
                ],
                dtype=np.float32,
            )
            delta = (e26 - e24).astype(np.float32)
            delta[0, 2:5] = -32768.0
            delta[1, 3:] = -32768.0
            _write_gtiff(media_root / "satellite/indices/villages/1/S2B_43RCH_20241028_0_L2A/ndvi.tif", e24, nodata=-32768.0)
            _write_gtiff(media_root / "satellite/indices/villages/1/S2B_43RCH_20241028_0_L2A/ndwi.tif", e24, nodata=-32768.0)
            _write_gtiff(media_root / "satellite/optical/village_1/NDVI.tif", e26, nodata=-32768.0)
            _write_gtiff(media_root / "satellite/optical/village_1/NDWI.tif", e26, nodata=-32768.0)
            _write_gtiff(media_root / "satellite/change_detection/village_1/s2_2024_2026/delta_ndvi.tif", delta, nodata=-32768.0)
            _write_gtiff(media_root / "satellite/change_detection/village_1/s2_2024_2026/delta_ndwi.tif", delta, nodata=-32768.0)

            rep = compute_village_delta_report(1, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=aoi_mask)
            # 5 valid pixels: [0,0], [0,1], [1,0], [1,1], [1,2]
            self.assertEqual(rep["s2"]["ndvi"]["valid_pixel_count"], 5)
            self.assertEqual(rep["s2"]["ndvi"]["valid_coverage_pct"], 50.0)
            json.dumps(rep, allow_nan=False)

            # 3. Path traversal outside MEDIA_ROOT -> RasterPathSecurityError
            bad_row = _manifest_row(1, "Piplantri")
            bad_row["s2_2024_ndvi"] = "../../outside.tif"
            _write_manifest(docs_dir, [bad_row])
            with self.assertRaises(RasterPathSecurityError):
                resolve_village_source_paths(1, media_root=str(media_root), docs_dir=docs_dir)

    def test_invalid_thresholds_aoi_masks_missing_isolated_ndwi_and_sar_per_layer_masks(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            media_root = tmp / "media"
            docs_dir = tmp / "docs"
            _write_manifest(
                docs_dir,
                [
                    _manifest_row(1, "Piplantri"),
                    _manifest_row(4, "Bhadla", mode="per_scene_2026_needs_canonical_reproject"),
                ],
            )
            _populate_synthetic_village(media_root, 1)
            aoi_mask = np.ones((2, 5), dtype=bool)
            aoi_mask[1, 1:3] = False

            # Invalid near_zero_threshold values
            for bad_thr in (-0.1, 1.0, 1.5, float("nan"), float("inf"), True, "0.05"):
                with self.assertRaises(DeltaReportValidationError):
                    compute_village_delta_report(1, near_zero_threshold=bad_thr, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=aoi_mask)

            # AOI mask shape mismatch
            with self.assertRaises(DeltaReportValidationError):
                compute_village_delta_report(1, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=np.ones((3, 5), dtype=bool))

            # All-False AOI mask
            with self.assertRaises(DeltaReportValidationError):
                compute_village_delta_report(1, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=np.zeros((2, 5), dtype=bool))

            # Different valid masks across SAR layers
            vh_arr = np.full((2, 5), -0.25, dtype=np.float32)
            vh_arr[0, 0] = -9999.0
            vh_arr[0, 1] = np.nan
            vh_arr[1, 3:] = -9999.0
            _write_gtiff(media_root / "satellite/change_detection/village_1/s1_2024_2026/delta_vh_db.tif", vh_arr, nodata=-9999.0)
            rep_sar = compute_village_delta_report(1, media_root=str(media_root), docs_dir=docs_dir, metadata_path=tmp / "none.json", aoi_mask=np.ones((2, 5), dtype=bool))
            self.assertEqual(rep_sar["s1"]["metrics"]["delta_vv_db"]["valid_pixel_count"], 8)
            self.assertEqual(rep_sar["s1"]["metrics"]["delta_vh_db"]["valid_pixel_count"], 6)
            self.assertEqual(rep_sar["s1"]["metrics"]["delta_vv_db"]["valid_coverage_pct"], 80.0)
            self.assertEqual(rep_sar["s1"]["metrics"]["delta_vh_db"]["valid_coverage_pct"], 60.0)

            # Missing isolated NDWI for Bhadla fails closed even if optical/NDWI.tif exists
            _populate_synthetic_village(media_root, 4, isolated_2026=True)
            _write_gtiff(media_root / "satellite/optical/village_4/NDWI.tif", np.full((2, 5), 0.1, dtype=np.float32))
            (media_root / "satellite/change_detection/village_4/inputs_2026/ndwi_2026_canonical.tif").unlink()
            with self.assertRaises(DeltaReportFileNotFoundError):
                resolve_village_source_paths(4, media_root=str(media_root), docs_dir=docs_dir)

    def test_float32_threshold_boundaries_mutually_exclusive_and_exhaustive(self):
        # Documents float64-promoted comparison of float32 GeoTIFF values:
        # float32(-0.05) == -0.05000000074505806 < -0.05 (negative),
        # float32(+0.05) == +0.05000000074505806 > +0.05 (positive),
        # while -0.0499, 0.0, +0.0499 fall in near_zero.
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            media_root = tmp / "media"
            docs_dir = tmp / "docs"
            _write_manifest(docs_dir, [_manifest_row(1, "Piplantri", s1_included=False)])

            e24 = np.zeros((2, 4), dtype=np.float32)
            e26 = np.array(
                [
                    [-0.10, -0.05, -0.0499, 0.0],
                    [0.0499, 0.05, 0.10, -9999.0],
                ],
                dtype=np.float32,
            )
            delta = (e26 - e24).astype(np.float32)
            delta[1, 3] = -9999.0
            e26[1, 3] = np.nan

            _write_gtiff(media_root / "satellite/indices/villages/1/S2B_43RCH_20241028_0_L2A/ndvi.tif", e24)
            _write_gtiff(media_root / "satellite/indices/villages/1/S2B_43RCH_20241028_0_L2A/ndwi.tif", e24)
            _write_gtiff(media_root / "satellite/optical/village_1/NDVI.tif", e26)
            _write_gtiff(media_root / "satellite/optical/village_1/NDWI.tif", e26)
            _write_gtiff(media_root / "satellite/change_detection/village_1/s2_2024_2026/delta_ndvi.tif", delta, nodata=-9999.0)
            _write_gtiff(media_root / "satellite/change_detection/village_1/s2_2024_2026/delta_ndwi.tif", delta, nodata=-9999.0)

            rep = compute_village_delta_report(
                1,
                near_zero_threshold=0.05,
                media_root=str(media_root),
                docs_dir=docs_dir,
                metadata_path=tmp / "none.json",
                aoi_mask=np.ones((2, 4), dtype=bool),
            )
            dist = rep["s2"]["ndvi"]["distribution"]
            self.assertEqual(rep["s2"]["ndvi"]["valid_pixel_count"], 7)
            self.assertEqual(dist["negative_count"], 2)   # -0.10, float32(-0.05)
            self.assertEqual(dist["near_zero_count"], 3)  # -0.0499, 0.0, +0.0499
            self.assertEqual(dist["positive_count"], 2)   # float32(+0.05), +0.10
            self.assertEqual(dist["negative_count"] + dist["near_zero_count"] + dist["positive_count"], 7)
