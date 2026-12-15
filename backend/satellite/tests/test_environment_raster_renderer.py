import hashlib
import io
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from pyproj import Transformer
import rasterio
from rasterio.transform import from_origin
from django.test import SimpleTestCase

from satellite.services.environment_raster_renderer import (
    FLOAT_NODATA,
    render_clipped_raster_from_path,
)


def _utm_box_to_wgs84_ring(x0, y0, x1, y1, crs="EPSG:32644"):
    tr = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return [list(tr.transform(x, y)) for x, y in pts]


class EnvironmentRasterClippingTests(SimpleTestCase):
    def _write_test_geotiff(self, path: Path, arr: np.ndarray, origin_x=500000.0, origin_y=3000000.0, res=10.0, nodata=FLOAT_NODATA):
        transform = from_origin(origin_x, origin_y, res, res)
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            height=arr.shape[0],
            width=arr.shape[1],
            count=1,
            dtype=arr.dtype,
            crs="EPSG:32644",
            transform=transform,
            nodata=nodata,
        ) as dst:
            dst.write(arr, 1)

    def test_polygon_clipping_nodata_and_source_immutability(self):
        with tempfile.TemporaryDirectory() as tmp:
            tif = Path(tmp) / "ndvi_test.tif"
            # 100x100 grid (1000m x 1000m), valid NDVI = 0.65 everywhere, except a NoData block inside polygon
            arr = np.full((100, 100), 0.65, dtype=np.float32)
            arr[45:55, 45:55] = FLOAT_NODATA
            self._write_test_geotiff(tif, arr)
            before_sha = hashlib.sha256(tif.read_bytes()).hexdigest()

            # Inner 400m x 400m polygon centered at (500500, 2999500) -> rows 30..70, cols 30..70
            ring = _utm_box_to_wgs84_ring(500300, 2999300, 500700, 2999700)
            geom = {"type": "Polygon", "coordinates": [ring]}

            png_bytes, bounds, w, h, src_crs, stats = render_clipped_raster_from_path(
                tif, geom, "ndvi", opacity=0.9
            )

            # Original file untouched
            after_sha = hashlib.sha256(tif.read_bytes()).hexdigest()
            self.assertEqual(before_sha, after_sha)
            self.assertEqual(src_crs, "EPSG:32644")
            self.assertEqual(len(bounds), 2)
            self.assertLess(bounds[0][0], bounds[1][0])
            self.assertLess(bounds[0][1], bounds[1][1])

            img = np.array(Image.open(io.BytesIO(png_bytes)).convert("RGBA"))
            # Corners outside polygon MUST be fully transparent
            self.assertEqual(img[2, 2, 3], 0)
            self.assertEqual(img[2, w - 3, 3], 0)
            self.assertEqual(img[h - 3, 2, 3], 0)
            self.assertEqual(img[h - 3, w - 3, 3], 0)
            # Center NoData block inside polygon MUST be transparent
            self.assertEqual(img[h // 2, w // 2, 3], 0)
            # Valid interior pixel MUST be visible
            self.assertGreater(img[int(h * 0.36), int(w * 0.36), 3], 0)
            # Stats exclude outside and NoData
            self.assertAlmostEqual(stats["mean"], 0.65, places=3)
            self.assertLess(stats["coverage_pct"], 100.0)

    def test_polygon_with_interior_hole_is_transparent_in_hole(self):
        with tempfile.TemporaryDirectory() as tmp:
            tif = Path(tmp) / "vv_test.tif"
            arr = np.full((100, 100), -11.5, dtype=np.float32)
            self._write_test_geotiff(tif, arr)

            outer = _utm_box_to_wgs84_ring(500100, 2999100, 500900, 2999900)
            hole = _utm_box_to_wgs84_ring(500400, 2999400, 500600, 2999600)
            geom = {"type": "Polygon", "coordinates": [outer, hole]}

            png_bytes, _, w, h, _, stats = render_clipped_raster_from_path(tif, geom, "sar_vv", opacity=0.85)
            img = np.array(Image.open(io.BytesIO(png_bytes)).convert("RGBA"))
            # Hole center must be transparent
            self.assertEqual(img[h // 2, w // 2, 3], 0)
            # Ring around hole must be visible
            self.assertGreater(img[int(h * 0.2), int(w * 0.2), 3], 0)
            self.assertAlmostEqual(stats["mean"], -11.5, places=2)

    def test_multipolygon_and_categorical_lulc_clipping(self):
        with tempfile.TemporaryDirectory() as tmp:
            tif = Path(tmp) / "lulc_test.tif"
            arr = np.full((100, 100), 40, dtype=np.uint8)  # 40 = Cropland
            self._write_test_geotiff(tif, arr, nodata=255)

            poly1 = [_utm_box_to_wgs84_ring(500100, 2999600, 500400, 2999900)]
            poly2 = [_utm_box_to_wgs84_ring(500600, 2999100, 500900, 2999400)]
            geom = {"type": "MultiPolygon", "coordinates": [poly1, poly2]}

            png_bytes, _, w, h, _, stats = render_clipped_raster_from_path(tif, geom, "lulc", opacity=0.85)
            img = np.array(Image.open(io.BytesIO(png_bytes)).convert("RGBA"))
            # Gap in center between disconnected polygons must be transparent
            self.assertEqual(img[h // 2, w // 2, 3], 0)
            # Both polygons visible
            self.assertGreater(img[int(h * 0.25), int(w * 0.25), 3], 0)
            self.assertGreater(img[int(h * 0.75), int(w * 0.75), 3], 0)
            self.assertGreater(stats["valid_pixel_count"], 0)

    def test_lulc_highlight_class_id_dims_other_classes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tif = Path(tmp) / "lulc_filter_test.tif"
            arr = np.full((100, 100), 40, dtype=np.uint8)  # Cropland
            arr[:, 50:] = 80  # Water on right half
            self._write_test_geotiff(tif, arr, nodata=255)

            ring = _utm_box_to_wgs84_ring(500100, 2999100, 500900, 2999900)
            geom = {"type": "Polygon", "coordinates": [ring]}

            png_bytes, _, w, h, _, _ = render_clipped_raster_from_path(
                tif, geom, "lulc", opacity=1.0, highlight_class_id=80
            )
            img = np.array(Image.open(io.BytesIO(png_bytes)).convert("RGBA"))
            left_alpha = int(img[h // 2, int(w * 0.25), 3])
            right_alpha = int(img[h // 2, int(w * 0.75), 3])
            self.assertGreater(right_alpha, left_alpha * 3)
            self.assertEqual(int(img[0, 0, 3]), 0)
