import unittest

import numpy as np

from ml.train_random_forest import (
    FEATURE_NAMES,
    build_optical_valid_mask,
    impute_optical_features,
)


class Sentinel2CloudMaskTests(unittest.TestCase):
    def test_cloud_shadow_and_invalid_scl_classes_are_rejected(self):
        scl = np.array([4, 0, 1, 3, 7, 8, 9, 10, 11], dtype=np.uint8)
        ndvi = np.full(scl.shape, 0.4, dtype=np.float32)
        ndwi = np.full(scl.shape, 0.1, dtype=np.float32)

        valid = build_optical_valid_mask(scl, ndvi, ndwi)

        np.testing.assert_array_equal(
            valid,
            np.array([True, False, False, False, False, False, False, False, True]),
        )

    def test_non_finite_and_out_of_range_indices_are_rejected(self):
        scl = np.full(4, 4, dtype=np.uint8)
        ndvi = np.array([0.3, np.nan, 1.2, -0.5], dtype=np.float32)
        ndwi = np.array([0.2, 0.1, 0.1, np.inf], dtype=np.float32)

        valid = build_optical_valid_mask(scl, ndvi, ndwi)

        np.testing.assert_array_equal(valid, np.array([True, False, False, False]))

    def test_mask_requires_matching_array_shapes(self):
        with self.assertRaises(ValueError):
            build_optical_valid_mask(
                np.array([4, 4]), np.array([0.2]), np.array([0.1, 0.2])
            )

    def test_imputation_uses_supplied_training_medians_and_keeps_validity_flag(self):
        features = np.array(
            [
                [-10, -15, 100, 2, 0.2, 0.1, 1],
                [-11, -16, 101, 3, np.nan, np.nan, 0],
                [-12, -17, 102, 4, 0.8, 0.3, 1],
            ],
            dtype=np.float32,
        )

        result, medians = impute_optical_features(features, medians=[0.25, 0.15])

        self.assertEqual(result.shape[1], len(FEATURE_NAMES))
        self.assertEqual(medians, [0.25, 0.15])
        self.assertAlmostEqual(float(result[1, 4]), 0.25)
        self.assertAlmostEqual(float(result[1, 5]), 0.15)
        self.assertEqual(float(result[1, 6]), 0.0)
        self.assertTrue(np.isfinite(result).all())

    def test_empty_clear_optical_sample_uses_neutral_fallback(self):
        features = np.array([[0, 0, 1, 1, np.nan, np.nan, 0]], dtype=np.float32)

        result, medians = impute_optical_features(features)

        self.assertEqual(medians, [0.0, 0.0])
        self.assertTrue(np.isfinite(result).all())


if __name__ == "__main__":
    unittest.main()
