"""
Automated tests for Phase 4.7C Stage B: Server-Side Difference Raster PNG Renderer.

Covers color mapping, NoData/NaN transparency, EPSG:3857 nearest-neighbour
reprojection, Mandawa S1 exclusion, error handling, 9 representative villages
across all 4 UTM zones, all 6 layers, and caching.
"""

import io
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image
from pyproj import Transformer
import rasterio
from rasterio.transform import from_origin
from django.test import SimpleTestCase

from change_detection.services.raster_renderer import (
    LayerExcludedError,
    RasterUnavailableError,
    UnknownVillageOrLayerError,
    clear_render_cache,
    render_difference_layer_png,
)
from change_detection.visualization_config import (
    EXPECTED_LAYER_IDS,
    LAYER_VISUALIZATION_CONFIGS,
    S1_LAYER_IDS,
    S2_LAYER_IDS,
)


def _write_synthetic_raster(
    path: Path,
    data: np.ndarray,
    epsg: Optional[int] = 32643,
    nodata: float = -9999.0,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = data.shape
    transform = from_origin(380000.0, 2756000.0, 10.0, 10.0)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype="float32",
        crs=f"EPSG:{epsg}" if epsg else None,
        transform=transform,
        nodata=nodata,
    ) as dst:
        dst.write(data.astype(np.float32), 1)


class StageBSyntheticColorAndGeoTests(SimpleTestCase):
    def setUp(self):
        clear_render_cache()

    def test_color_ramp_zero_endpoints_clamping_and_nodata_nan_transparency(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media_root = Path(tmpdir)
            cd_root = media_root / "satellite" / "change_detection"
            # 1x7 synthetic delta_ndvi (EPSG:3857-friendly or 32644 near central meridian)
            arr = np.array(
                [[-1.20, -0.70, -0.35, 0.0, 0.35, 0.70, -9999.0],
                 [np.nan, 1.50, 0.0, -0.70, 0.70, -9999.0, np.nan]],
                dtype=np.float32,
            )
            src_path = cd_root / "village_25" / "s2_2024_2026" / "delta_ndvi.tif"
            # Use EPSG:3857 or UTM 44N near central meridian (500000, 3000000)
            transform = from_origin(500000.0, 3000000.0, 10.0, 10.0)
            src_path.parent.mkdir(parents=True, exist_ok=True)
            with rasterio.open(
                src_path, "w", driver="GTiff", height=2, width=7, count=1,
                dtype="float32", crs="EPSG:32644", transform=transform, nodata=-9999.0,
            ) as dst:
                dst.write(arr, 1)

            before_bytes = src_path.read_bytes()
            res = render_difference_layer_png(25, "delta_ndvi", opacity=1.0, media_root=str(media_root), use_cache=False)

            # Float32 source file remains completely unmodified
            self.assertEqual(src_path.read_bytes(), before_bytes)
            self.assertEqual(res.rendering_crs, "EPSG:3857")
            self.assertEqual(res.source_crs, "EPSG:32644")
            self.assertGreater(res.clamped_negative_pixels, 0)
            self.assertGreater(res.clamped_positive_pixels, 0)

            img = Image.open(io.BytesIO(res.png_bytes))
            self.assertEqual(img.mode, "RGBA")
            rgba = np.array(img)
            self.assertEqual(rgba.shape[0], res.height)
            self.assertEqual(rgba.shape[1], res.width)

            # Verify exact neutral color (#f5f5f4 -> 245, 245, 244) is present for zero pixels
            opaque = rgba[rgba[..., 3] == 255]
            self.assertTrue(np.any((opaque[:, 0] == 245) & (opaque[:, 1] == 245) & (opaque[:, 2] == 244)))
            # Verify negative endpoint (#b45309 -> 180, 83, 9) and positive endpoint (#15803d -> 21, 128, 61)
            self.assertTrue(np.any((opaque[:, 0] == 180) & (opaque[:, 1] == 83) & (opaque[:, 2] == 9)))
            self.assertTrue(np.any((opaque[:, 0] == 21) & (opaque[:, 1] == 128) & (opaque[:, 2] == 61)))
            # Verify transparent NoData/NaN pixels exist with alpha == 0
            self.assertTrue(np.any(rgba[..., 3] == 0))

    def test_error_handling_unknown_missing_corrupt_empty_and_invalid_crs(self):
        with self.assertRaises(UnknownVillageOrLayerError):
            render_difference_layer_png(99999, "delta_ndvi")
        with self.assertRaises(UnknownVillageOrLayerError):
            render_difference_layer_png(2, "unknown_layer")
        with self.assertRaises(ValueError):
            render_difference_layer_png(2, "delta_ndvi", opacity=1.5)

        with tempfile.TemporaryDirectory() as tmpdir:
            media_root = Path(tmpdir)
            cd_root = media_root / "satellite" / "change_detection"

            # Missing raster
            with self.assertRaises(RasterUnavailableError):
                render_difference_layer_png(2, "delta_ndvi", media_root=str(media_root), use_cache=False)

            # Corrupted raster
            corrupt = cd_root / "village_2" / "s2_2024_2026" / "delta_ndvi.tif"
            corrupt.parent.mkdir(parents=True, exist_ok=True)
            corrupt.write_bytes(b"corrupt")
            with self.assertRaises(RasterUnavailableError):
                render_difference_layer_png(2, "delta_ndvi", media_root=str(media_root), use_cache=False)

            # Empty valid-data mask (all -9999.0)
            empty_arr = np.full((5, 5), -9999.0, dtype=np.float32)
            _write_synthetic_raster(cd_root / "village_2" / "s2_2024_2026" / "delta_ndwi.tif", empty_arr)
            with self.assertRaises(RasterUnavailableError):
                render_difference_layer_png(2, "delta_ndwi", media_root=str(media_root), use_cache=False)

            # Invalid/missing CRS
            valid_arr = np.full((5, 5), 0.1, dtype=np.float32)
            _write_synthetic_raster(cd_root / "village_4" / "s2_2024_2026" / "delta_ndvi.tif", valid_arr, epsg=None)
            with self.assertRaises(RasterUnavailableError):
                render_difference_layer_png(4, "delta_ndvi", media_root=str(media_root), use_cache=False)


class StageBProductionRepresentativeTests(SimpleTestCase):
    def setUp(self):
        clear_render_cache()

    def test_representative_villages_across_all_four_utm_zones_and_all_six_layers(self):
        # 9 villages covering UTM 42N (5), 43N (2, 4), 44N (25, 27, 28, 29, 32), 45N (22)
        rep_villages = [2, 4, 5, 22, 25, 27, 28, 29, 32]
        for vid in rep_villages:
            for lid in EXPECTED_LAYER_IDS:
                res = render_difference_layer_png(vid, lid)
                self.assertEqual(res.village_id, vid)
                self.assertEqual(res.layer_id, lid)
                self.assertEqual(res.rendering_crs, "EPSG:3857")
                self.assertGreater(res.width, 0)
                self.assertGreater(res.height, 0)
                self.assertGreater(res.valid_pixels, 0)
                self.assertTrue(res.png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
                # Bounds sanity: [south, west], [north, east] in India
                (south, west), (north, east) = res.bounds_wgs84_leaflet
                self.assertLess(south, north)
                self.assertLess(west, east)
                self.assertTrue(20.0 < south < 35.0)
                self.assertTrue(68.0 < west < 90.0)

        # Verify Mandawa (ID 3): S2 succeeds, S1 raises LayerExcludedError
        for s2_lid in S2_LAYER_IDS:
            m_s2 = render_difference_layer_png(3, s2_lid)
            self.assertEqual(m_s2.village_id, 3)
            self.assertGreater(m_s2.valid_pixels, 0)
        for s1_lid in S1_LAYER_IDS:
            with self.assertRaises(LayerExcludedError) as ctx:
                render_difference_layer_png(3, s1_lid)
            self.assertIn("EXCLUDED_WITH_REASON", ctx.exception.exclusion_reason)

    def test_cache_hit_on_repeated_render_and_ndvi_clipping_metadata(self):
        r1 = render_difference_layer_png(28, "delta_ndvi")
        self.assertFalse(r1.cache_hit)
        self.assertGreater(r1.clamped_positive_pixels, 0)
        stats = r1.display_scale["clipping_statistics"]
        self.assertEqual(stats["pooled_clipping_pct"], 0.09)
        self.assertEqual(stats["village_equal_weighted_clipping_pct"], 0.22)
        self.assertEqual(stats["worst_village_clipping_pct"], 2.92)

        r2 = render_difference_layer_png(28, "delta_ndvi")
        self.assertTrue(r2.cache_hit)
        self.assertEqual(r1.png_bytes, r2.png_bytes)
