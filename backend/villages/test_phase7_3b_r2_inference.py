"""
Phase 7.3B-R2 Stage 8 — Focused Inference & Normalization Regression Tests.
"""

import json
import tempfile
from pathlib import Path

import numpy as np
from django.test import SimpleTestCase

from ml.experiments.phase5.benchmark_classical import WORLDCOVER_CLASSES
from ml.experiments.phase6.unet_inference_service import (
    EXPECTED_FEATURE_NAMES_41,
    build_gaussian_window_2d,
    load_and_validate_normalization,
    load_frozen_unet,
    predict_full_raster_tiled,
    sha256_file,
)

FROZEN_CKPT = (
    Path(__file__).resolve().parents[1]
    / "media"
    / "experimental_phase6_unet"
    / "frozen_candidates"
    / "unet_dice_86.pt"
)
NORM_PATH = (
    Path(__file__).resolve().parents[1]
    / "media"
    / "experimental_phase6_unet"
    / "frozen_candidates"
    / "unet_dice_86_norm_v1.json"
)


class Phase73BR2InferenceTests(SimpleTestCase):
    def test_normalization_artifact_loading_and_validation(self):
        mean, std, meta = load_and_validate_normalization(
            NORM_PATH, EXPECTED_FEATURE_NAMES_41, FROZEN_CKPT
        )
        self.assertEqual(mean.shape, (41,))
        self.assertEqual(std.shape, (41,))
        self.assertTrue(np.all(np.isfinite(mean)))
        self.assertTrue(np.all(std > 0.0))
        self.assertEqual(meta["training_site_count"], 86)

    def test_missing_or_corrupted_normalization_rejected_explicitly(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            with self.assertRaises(FileNotFoundError):
                load_and_validate_normalization(td_path / "missing.json")

            bad_order = json.loads(NORM_PATH.read_text(encoding="utf-8"))
            bad_order["feature_names"] = list(reversed(bad_order["feature_names"]))
            bad_path = td_path / "bad_order.json"
            bad_path.write_text(json.dumps(bad_order), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_and_validate_normalization(bad_path, EXPECTED_FEATURE_NAMES_41)

    def test_gaussian_window_positive_everywhere(self):
        w = build_gaussian_window_2d(64)
        self.assertEqual(w.shape, (64, 64))
        self.assertGreater(float(np.min(w)), 0.0)
        self.assertAlmostEqual(float(np.max(w)), 1.0, places=5)

    def test_sliding_window_small_nondivisible_nodata_and_reproducibility(self):
        model = load_frozen_unet(FROZEN_CKPT)
        mean, std, _ = load_and_validate_normalization(
            NORM_PATH, EXPECTED_FEATURE_NAMES_41, FROZEN_CKPT
        )
        rng = np.random.default_rng(7)

        # 1. Small raster (< 64x64, e.g. 33x61)
        x_small = rng.normal(0.0, 1.0, size=(41, 33, 61)).astype(np.float32)
        p_s, pr_s, vm_s = predict_full_raster_tiled(model, x_small, mean, std, tile_size=64, stride=32)
        self.assertEqual(p_s.shape, (33, 61))
        self.assertTrue(set(np.unique(p_s).tolist()).issubset(set(WORLDCOVER_CLASSES)))
        self.assertTrue(np.all((pr_s >= 0.0) & (pr_s <= 1.0)))
        self.assertTrue(np.all(vm_s == 1))

        # 2. Non-divisible raster (75x91) with NoData column
        x_nd = rng.normal(0.0, 1.0, size=(41, 75, 91)).astype(np.float32)
        x_nd[:, :10, :10] = np.nan
        p1, pr1, vm1 = predict_full_raster_tiled(model, x_nd, mean, std, tile_size=64, stride=32)
        p2, pr2, vm2 = predict_full_raster_tiled(model, x_nd, mean, std, tile_size=64, stride=32)
        self.assertTrue(np.array_equal(p1, p2))
        self.assertTrue(np.allclose(pr1, pr2))
        self.assertTrue(np.all(vm1[:10, :10] == 0))
        self.assertTrue(np.all(p1[:10, :10] == 0))
        self.assertTrue(set(np.unique(p1).tolist()).issubset(set([0] + list(WORLDCOVER_CLASSES))))
        self.assertTrue(sha256_file(FROZEN_CKPT) == json.loads(NORM_PATH.read_text())["checkpoint_sha256"])
