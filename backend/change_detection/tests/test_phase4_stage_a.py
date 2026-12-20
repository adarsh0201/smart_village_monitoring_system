"""
Automated tests for Phase 4.7C Stage A: Raster Inventory, Visualization Config,
Metadata Generation/Validation, and Runtime Metadata Service.

Uses isolated temporary directories and synthetic GeoTIFFs; makes zero
production database writes and requires no external downloads.
"""

import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin
from django.conf import settings
from django.test import SimpleTestCase

from change_detection.services.metadata_builder import (
    MetadataValidationError,
    build_phase4_metadata,
    get_default_docs_dir,
    get_default_output_path,
    write_phase4_metadata_artifact,
)
from change_detection.services.phase4_metadata_service import (
    Phase4MetadataError,
    get_all_villages_phase4_inventory,
    get_village_phase4_bundle,
    load_phase4_metadata_artifact,
)
from change_detection.services.raster_inventory import (
    RasterPathSecurityError,
    build_village_raster_inventory,
    inspect_raster_file,
    resolve_controlled_raster_path,
)
from change_detection.visualization_config import (
    COMPARISON_DESIGN,
    LAYER_VISUALIZATION_CONFIGS,
    NEUTRAL_ZERO_COLOR,
    validate_visualization_configs,
)


def _create_synthetic_geotiff(path: Path, epsg: int = 32643, width: int = 10, height: int = 10) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    transform = from_origin(380000.0, 2756000.0, 10.0, 10.0)
    data = np.full((height, width), 0.12, dtype=np.float32)
    data[0, 0] = -9999.0
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype="float32",
        crs=f"EPSG:{epsg}",
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(data, 1)


class VisualizationConfigTests(SimpleTestCase):
    def test_six_approved_scales_and_neutral_color(self):
        validate_visualization_configs()
        expected = {
            "delta_ndvi": (-0.70, 0.70, "index"),
            "delta_ndwi": (-0.50, 0.50, "index"),
            "delta_vv_db": (-7.00, 7.00, "dB"),
            "delta_vh_db": (-7.00, 7.00, "dB"),
            "delta_cr_db": (-8.00, 8.00, "dB"),
            "delta_rvi": (-1.00, 1.00, "index"),
        }
        self.assertEqual(set(LAYER_VISUALIZATION_CONFIGS.keys()), set(expected.keys()))
        for lid, (lo, hi, unit) in expected.items():
            cfg = LAYER_VISUALIZATION_CONFIGS[lid]
            self.assertEqual(cfg.min_val, lo)
            self.assertEqual(cfg.max_val, hi)
            self.assertEqual(cfg.neutral_val, 0.0)
            self.assertEqual(cfg.neutral_color, NEUTRAL_ZERO_COLOR)
            self.assertEqual(cfg.unit, unit)
            self.assertEqual(cfg.nodata_value, -9999.0)

        ndvi_stats = LAYER_VISUALIZATION_CONFIGS["delta_ndvi"].clipping_statistics
        self.assertEqual(ndvi_stats["pooled_clipping_pct"], 0.09)
        self.assertEqual(ndvi_stats["village_equal_weighted_clipping_pct"], 0.22)
        self.assertEqual(ndvi_stats["worst_village_clipping_pct"], 2.92)
        self.assertEqual(COMPARISON_DESIGN["label"], "October–November 2024 vs October–November 2026")


class RasterInventoryTests(SimpleTestCase):
    def test_synthetic_inventory_crs_nodata_missing_corrupted_and_mandawa(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media_root = Path(tmpdir)
            cd_root = media_root / "satellite" / "change_detection"
            # Village 2: complete 6 layers
            for cfg in LAYER_VISUALIZATION_CONFIGS.values():
                _create_synthetic_geotiff(cd_root / "village_2" / cfg.subfolder / cfg.filename)

            # Village 3 (Mandawa): S2 present, S1 intentionally absent/excluded
            _create_synthetic_geotiff(cd_root / "village_3" / "s2_2024_2026" / "delta_ndvi.tif")
            _create_synthetic_geotiff(cd_root / "village_3" / "s2_2024_2026" / "delta_ndwi.tif")

            # Village 99: corrupted delta_ndvi, missing others
            corrupt_path = cd_root / "village_99" / "s2_2024_2026" / "delta_ndvi.tif"
            corrupt_path.parent.mkdir(parents=True, exist_ok=True)
            corrupt_path.write_bytes(b"not-a-geotiff")

            v2_inv = build_village_raster_inventory(2, "Kothariya", media_root=str(media_root))
            self.assertEqual(len(v2_inv), 6)
            self.assertTrue(v2_inv["delta_ndvi"]["available"])
            self.assertEqual(v2_inv["delta_ndvi"]["crs"], "EPSG:32643")
            self.assertEqual(v2_inv["delta_ndvi"]["nodata"], -9999.0)
            self.assertEqual(v2_inv["delta_ndvi"]["dimensions"], {"height": 10, "width": 10})
            self.assertEqual(v2_inv["delta_ndvi"]["resolution"], {"x": 10.0, "y": 10.0})
            self.assertIsNotNone(v2_inv["delta_ndvi"]["sha256"])

            v3_inv = build_village_raster_inventory(3, "Mandawa", media_root=str(media_root))
            self.assertTrue(v3_inv["delta_ndvi"]["available"])
            self.assertTrue(v3_inv["delta_ndwi"]["available"])
            for s1_lid in ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi"):
                self.assertFalse(v3_inv[s1_lid]["available"])
                self.assertEqual(v3_inv[s1_lid]["status"], "excluded_with_reason")
                self.assertIn("EXCLUDED_WITH_REASON", v3_inv[s1_lid]["exclusion_reason"])

            corrupt_res = inspect_raster_file(99, "CorruptTest", "delta_ndvi", media_root=str(media_root))
            self.assertEqual(corrupt_res["status"], "corrupted")
            self.assertFalse(corrupt_res["available"])

            missing_res = inspect_raster_file(99, "MissingTest", "delta_ndwi", media_root=str(media_root))
            self.assertEqual(missing_res["status"], "missing")
            self.assertFalse(missing_res["available"])

    def test_path_traversal_prevention(self):
        with self.assertRaises(RasterPathSecurityError):
            resolve_controlled_raster_path(-1, "delta_ndvi")
        with self.assertRaises(RasterPathSecurityError):
            resolve_controlled_raster_path("2/../3", "delta_ndvi")  # type: ignore[arg-type]
        with self.assertRaises(RasterPathSecurityError):
            resolve_controlled_raster_path(2, "../../etc/passwd")
        with self.assertRaises(RasterPathSecurityError):
            resolve_controlled_raster_path(True, "delta_ndvi")  # type: ignore[arg-type]


class MetadataBuilderAndServiceTests(SimpleTestCase):
    def test_generated_metadata_artifact_schema_checksums_and_accounting(self):
        artifact_path = get_default_output_path()
        data = load_phase4_metadata_artifact(artifact_path)

        self.assertEqual(data["validation_status"], "VALID")
        self.assertEqual(data["record_counts"]["total_villages"], 20)
        self.assertEqual(data["record_counts"]["credible_pattern"], 2)
        self.assertEqual(data["record_counts"]["conditional_pattern"], 18)
        self.assertEqual(data["record_counts"]["agree_visually_inspected"], 7)
        self.assertEqual(data["record_counts"]["agree_not_visually_inspected"], 1)
        self.assertEqual(data["record_counts"]["unreviewed"], 12)

        self.assertIn("phase4_6_village_interpretation.csv", data["source_files"])
        self.assertIn("phase4_6_human_review.json", data["source_files"])
        self.assertIn("change_detection_village_metrics_4_5.csv", data["source_files"])
        for src_meta in data["source_files"].values():
            self.assertEqual(len(src_meta["sha256"]), 64)

        # Tulsipur ID 34 must remain AGREE_NOT_VISUALLY_INSPECTED
        tulsipur = data["villages"]["34"]
        self.assertEqual(tulsipur["human_decision"], "AGREE")
        self.assertFalse(tulsipur["visual_inspection_completed"])
        self.assertEqual(tulsipur["review_status"], "AGREE_NOT_VISUALLY_INSPECTED")

        # Unreviewed village (e.g. ID 1 Piplantri) must not have fabricated human decisions
        piplantri = data["villages"]["1"]
        self.assertIsNone(piplantri["human_decision"])
        self.assertFalse(piplantri["visual_inspection_completed"])
        self.assertEqual(piplantri["review_status"], "UNREVIEWED")

    def test_production_raster_inventory_and_bundle_service(self):
        inv = get_all_villages_phase4_inventory()
        self.assertEqual(inv["layer_counts"]["delta_ndvi"]["available"], 20)
        self.assertEqual(inv["layer_counts"]["delta_ndwi"]["available"], 20)
        for s1_lid in ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi"):
            self.assertEqual(inv["layer_counts"][s1_lid]["available"], 19)
            self.assertEqual(inv["layer_counts"][s1_lid]["excluded"], 1)

        mandawa = get_village_phase4_bundle(3)
        self.assertEqual(mandawa["scientific_audit"]["phase4_6_classification"], "CONDITIONAL_PATTERN")
        self.assertTrue(mandawa["raster_inventory"]["delta_ndvi"]["available"])
        self.assertEqual(mandawa["raster_inventory"]["delta_vv_db"]["status"], "excluded_with_reason")
        self.assertEqual(len(mandawa["exclusions"]), 1)

    def test_metadata_builder_fails_on_missing_or_corrupt_source(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_docs = Path(tmpdir)
            with self.assertRaises(MetadataValidationError):
                build_phase4_metadata(docs_dir=tmp_docs)

            # Copy canonical files, then corrupt human review JSON
            src_docs = get_default_docs_dir()
            for fname in (
                "phase4_6_village_interpretation.csv",
                "phase4_6_human_review.json",
                "change_detection_village_metrics_4_5.csv",
            ):
                shutil.copy2(src_docs / fname, tmp_docs / fname)

            (tmp_docs / "phase4_6_human_review.json").write_text("{invalid json", encoding="utf-8")
            with self.assertRaises(MetadataValidationError):
                write_phase4_metadata_artifact(docs_dir=tmp_docs, output_path=tmp_docs / "out.json")

    def test_metadata_service_fails_explicitly_on_missing_or_invalid_artifact(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_path = Path(tmpdir) / "does_not_exist.json"
            with self.assertRaises(Phase4MetadataError):
                load_phase4_metadata_artifact(metadata_path=missing_path)

            bad_path = Path(tmpdir) / "bad.json"
            bad_path.write_text(json.dumps({"schema_version": "0.0.0", "validation_status": "INVALID"}), encoding="utf-8")
            with self.assertRaises(Phase4MetadataError):
                load_phase4_metadata_artifact(metadata_path=bad_path)

    def test_runtime_record_counts_consistency_validation(self):
        base_data = load_phase4_metadata_artifact(get_default_output_path())
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_dir = Path(tmpdir)

            # 1. Valid artifact with matching counts loads successfully
            valid_copy = tmp_dir / "valid.json"
            valid_copy.write_text(json.dumps(base_data), encoding="utf-8")
            loaded = load_phase4_metadata_artifact(metadata_path=valid_copy)
            self.assertEqual(loaded["record_counts"]["total_villages"], 20)

            # 2. Modified total_villages count is detected
            bad_total = json.loads(json.dumps(base_data))
            bad_total["record_counts"]["total_villages"] = 19
            p_total = tmp_dir / "bad_total.json"
            p_total.write_text(json.dumps(bad_total), encoding="utf-8")
            with self.assertRaises(Phase4MetadataError):
                load_phase4_metadata_artifact(metadata_path=p_total)

            # 3. Modified credible_pattern count is detected
            bad_credible = json.loads(json.dumps(base_data))
            bad_credible["record_counts"]["credible_pattern"] = 5
            p_cred = tmp_dir / "bad_credible.json"
            p_cred.write_text(json.dumps(bad_credible), encoding="utf-8")
            with self.assertRaises(Phase4MetadataError):
                load_phase4_metadata_artifact(metadata_path=p_cred)

            # 4. Modified human-review count is detected
            bad_review = json.loads(json.dumps(base_data))
            bad_review["record_counts"]["unreviewed"] = 0
            p_rev = tmp_dir / "bad_review.json"
            p_rev.write_text(json.dumps(bad_review), encoding="utf-8")
            with self.assertRaises(Phase4MetadataError):
                load_phase4_metadata_artifact(metadata_path=p_rev)

            # 5. Missing record_counts is detected
            missing_counts = json.loads(json.dumps(base_data))
            missing_counts.pop("record_counts", None)
            p_miss = tmp_dir / "missing_counts.json"
            p_miss.write_text(json.dumps(missing_counts), encoding="utf-8")
            with self.assertRaises(Phase4MetadataError):
                load_phase4_metadata_artifact(metadata_path=p_miss)

            # 6. Malformed village record is handled explicitly
            bad_village = json.loads(json.dumps(base_data))
            bad_village["villages"]["2"]["phase4_6_classification"] = "UNKNOWN_STATUS"
            p_vil = tmp_dir / "bad_village.json"
            p_vil.write_text(json.dumps(bad_village), encoding="utf-8")
            with self.assertRaises(Phase4MetadataError):
                load_phase4_metadata_artifact(metadata_path=p_vil)
