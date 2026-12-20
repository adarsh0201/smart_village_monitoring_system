"""
Automated tests for Phase 4.7C Stage D: Difference Raster PNG & Native Pixel-Probe APIs.

Covers all 24 Stage D requirements using APIClient, synthetic GeoTIFFs in temporary
directories, and real Phase 4.5 GeoTIFF verification across representative UTM zones.
"""

import io
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
from pyproj import Transformer
import rasterio
from rasterio.transform import from_origin
from rasterio.windows import Window
from django.test import SimpleTestCase
from rest_framework.test import APIClient

from change_detection.services.pixel_probe import probe_difference_pixel
from change_detection.services.raster_renderer import (
    RasterUnavailableError,
    clear_render_cache,
    render_difference_layer_png,
)


def _create_probe_test_raster(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # 2x3 raster in UTM 44N (EPSG:32644)
    # [0,0] = -0.85 (outside -0.70 display clip), [0,1] = +0.88 (outside +0.70), [0,2] = 0.0
    # [1,0] = -9999.0 (nodata), [1,1] = NaN, [1,2] = +0.2345
    arr = np.array(
        [[-0.85, 0.88, 0.0],
         [-9999.0, np.nan, 0.2345]],
        dtype=np.float32,
    )
    transform = from_origin(500000.0, 3000000.0, 10.0, 10.0)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=2,
        width=3,
        count=1,
        dtype="float32",
        crs="EPSG:32644",
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(arr, 1)


class StageDPngEndpointTests(SimpleTestCase):
    def setUp(self):
        clear_render_cache()
        self.client = APIClient()

    def test_01_valid_optical_chainpur_and_parasana_and_bounds_match(self):
        # Chainpur ID 28 delta_ndvi (UTM 45N)
        r_chainpur = self.client.get("/api/change-detection/villages/28/delta-map/?layer=delta_ndvi")
        self.assertEqual(r_chainpur.status_code, 200)
        self.assertEqual(r_chainpur["Content-Type"], "image/png")
        self.assertEqual(r_chainpur["X-Rendering-CRS"], "EPSG:3857")
        self.assertTrue(r_chainpur.content.startswith(b"\x89PNG\r\n\x1a\n"))

        rendered = render_difference_layer_png(28, "delta_ndvi")
        self.assertEqual(json.loads(r_chainpur["X-Bounds-EPSG3857"]), rendered.bounds_epsg3857)
        self.assertEqual(json.loads(r_chainpur["X-Bounds-WGS84-Leaflet"]), rendered.bounds_wgs84_leaflet)
        scale = json.loads(r_chainpur["X-Display-Scale"])
        self.assertEqual(scale["min"], -0.70)
        self.assertEqual(scale["max"], 0.70)
        self.assertEqual(scale["neutral"], 0.0)

        # Conditional ETag 304 check
        etag = r_chainpur["ETag"]
        r_304 = self.client.get(
            "/api/change-detection/villages/28/delta-map/?layer=delta_ndvi",
            HTTP_IF_NONE_MATCH=etag,
        )
        self.assertEqual(r_304.status_code, 304)

        # Parasana ID 32 delta_ndwi (UTM 44N)
        r_parasana = self.client.get("/api/change-detection/villages/32/delta-map/?layer=delta_ndwi")
        self.assertEqual(r_parasana.status_code, 200)
        self.assertEqual(r_parasana["Content-Type"], "image/png")
        img = Image.open(io.BytesIO(r_parasana.content))
        self.assertEqual(img.mode, "RGBA")
        rgba = np.array(img)
        self.assertTrue(np.any(rgba[..., 3] == 0))  # NoData transparency preserved

    def test_02_valid_sar_layer_kothariya(self):
        r = self.client.get("/api/change-detection/villages/2/delta-map/?layer=delta_vv_db")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/png")
        scale = json.loads(r["X-Display-Scale"])
        self.assertEqual(scale["min"], -7.0)
        self.assertEqual(scale["max"], 7.0)

    def test_03_invalid_village_and_layer_and_mandawa_exclusion(self):
        self.assertEqual(
            self.client.get("/api/change-detection/villages/99999/delta-map/?layer=delta_ndvi").status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/api/change-detection/villages/2/delta-map/?layer=bad_layer").status_code,
            400,
        )
        # Mandawa S1 excluded (409), S2 available (200)
        r_m_s1 = self.client.get("/api/change-detection/villages/3/delta-map/?layer=delta_vv_db")
        self.assertEqual(r_m_s1.status_code, 409)
        self.assertEqual(r_m_s1.json()["status"], "EXCLUDED_WITH_REASON")

        r_m_s2 = self.client.get("/api/change-detection/villages/3/delta-map/?layer=delta_ndvi")
        self.assertEqual(r_m_s2.status_code, 200)

    def test_04_corrupt_or_unavailable_raster_returns_503(self):
        with patch(
            "change_detection.phase4_views.render_difference_layer_png",
            side_effect=RasterUnavailableError("Corrupt raster"),
        ):
            r = self.client.get("/api/change-detection/villages/2/delta-map/?layer=delta_ndvi")
            self.assertEqual(r.status_code, 503)
            self.assertIn("error", r.json())


class StageDPixelProbeTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def test_05_synthetic_probe_unclipped_nodata_nan_outside_and_window_only(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media_root = Path(tmpdir)
            tif_path = media_root / "satellite" / "change_detection" / "village_25" / "s2_2024_2026" / "delta_ndvi.tif"
            _create_probe_test_raster(tif_path)

            tx = Transformer.from_crs("EPSG:32644", "EPSG:4326", always_xy=True)

            # Sample [0,0] = -0.85 (negative, outside -0.70 display clip -> preserved!)
            lon00, lat00 = tx.transform(500005.0, 2999995.0)
            res00 = probe_difference_pixel(25, "delta_ndvi", lat00, lon00, media_root=str(media_root))
            self.assertTrue(res00["source_pixel"]["valid"])
            self.assertEqual(res00["source_pixel"]["row"], 0)
            self.assertEqual(res00["source_pixel"]["col"], 0)
            self.assertAlmostEqual(res00["source_pixel"]["value"], -0.85, places=5)
            self.assertEqual(res00["interpretation"]["unit"], "unitless index difference")

            # Sample [0,1] = +0.88 (positive, outside +0.70 display clip -> preserved!)
            lon01, lat01 = tx.transform(500015.0, 2999995.0)
            res01 = probe_difference_pixel(25, "delta_ndvi", lat01, lon01, media_root=str(media_root))
            self.assertAlmostEqual(res01["source_pixel"]["value"], 0.88, places=5)

            # Sample [1,0] = -9999.0 -> structured nodata
            lon10, lat10 = tx.transform(500005.0, 2999985.0)
            res10 = probe_difference_pixel(25, "delta_ndvi", lat10, lon10, media_root=str(media_root))
            self.assertFalse(res10["source_pixel"]["valid"])
            self.assertEqual(res10["source_pixel"]["status"], "nodata")
            self.assertIsNone(res10["source_pixel"]["value"])

            # Sample [1,1] = NaN -> structured nodata
            lon11, lat11 = tx.transform(500015.0, 2999985.0)
            res11 = probe_difference_pixel(25, "delta_ndvi", lat11, lon11, media_root=str(media_root))
            self.assertFalse(res11["source_pixel"]["valid"])
            self.assertEqual(res11["source_pixel"]["status"], "nodata")
            self.assertIsNone(res11["source_pixel"]["value"])

            # Outside raster -> structured outside_raster
            lon_out, lat_out = tx.transform(500500.0, 3000500.0)
            res_out = probe_difference_pixel(25, "delta_ndvi", lat_out, lon_out, media_root=str(media_root))
            self.assertFalse(res_out["source_pixel"]["valid"])
            self.assertEqual(res_out["source_pixel"]["status"], "outside_raster")
            self.assertIsNone(res_out["source_pixel"]["value"])

            # Verify windowed 1x1 read only and dataset handle closed
            opened_datasets = []
            orig_open = rasterio.open

            def spy_open(*args, **kwargs):
                ds = orig_open(*args, **kwargs)
                orig_read = ds.read

                def spy_read(indexes, *r_args, **r_kwargs):
                    win = r_kwargs.get("window")
                    self.assertIsInstance(win, Window)
                    self.assertEqual((win.width, win.height), (1, 1))
                    return orig_read(indexes, *r_args, **r_kwargs)

                ds.read = spy_read  # type: ignore[method-assign]
                opened_datasets.append(ds)
                return ds

            with patch("change_detection.services.pixel_probe.rasterio.open", side_effect=spy_open):
                lon12, lat12 = tx.transform(500025.0, 2999985.0)
                res12 = probe_difference_pixel(25, "delta_ndvi", lat12, lon12, media_root=str(media_root))
                self.assertAlmostEqual(res12["source_pixel"]["value"], 0.2345, places=4)
                self.assertTrue(all(ds.closed for ds in opened_datasets))

    def test_06_probe_endpoint_real_geotiff_validation_and_error_cases(self):
        # Test real Chainpur (ID 28, UTM 45N) pixel at center of valid raster
        from django.conf import settings
        tif_28 = Path(settings.MEDIA_ROOT) / "satellite" / "change_detection" / "village_28" / "s2_2024_2026" / "delta_ndvi.tif"
        with rasterio.open(tif_28) as src:
            arr = src.read(1)
            valid_coords = np.argwhere(np.isfinite(arr) & (arr != -9999.0))
            r_idx, c_idx = int(valid_coords[len(valid_coords) // 2, 0]), int(valid_coords[len(valid_coords) // 2, 1])
            expected_val = float(arr[r_idx, c_idx])
            x_u, y_u = rasterio.transform.xy(src.transform, r_idx, c_idx, offset="center")
            lon, lat = Transformer.from_crs(src.crs, "EPSG:4326", always_xy=True).transform(x_u, y_u)

        resp = self.client.get(
            f"/api/change-detection/villages/28/delta-probe/?layer=delta_ndvi&lat={lat:.6f}&lon={lon:.6f}"
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["source_pixel"]["valid"])
        self.assertEqual(body["source_pixel"]["row"], r_idx)
        self.assertEqual(body["source_pixel"]["col"], c_idx)
        self.assertAlmostEqual(body["source_pixel"]["value"], expected_val, places=5)
        self.assertEqual(body["interpretation"]["comparison"], "2026 minus 2024")
        self.assertEqual(body["interpretation"]["unit"], "unitless index difference")

        # Invalid lat/lon/numeric values -> 400
        self.assertEqual(
            self.client.get("/api/change-detection/villages/28/delta-probe/?layer=delta_ndvi&lat=95&lon=83").status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/api/change-detection/villages/28/delta-probe/?layer=delta_ndvi&lat=26&lon=190").status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/api/change-detection/villages/28/delta-probe/?layer=delta_ndvi&lat=abc&lon=83").status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/api/change-detection/villages/28/delta-probe/?layer=delta_ndvi&lat=nan&lon=83").status_code,
            400,
        )

        # Mandawa SAR exclusion -> 409
        r_m = self.client.get("/api/change-detection/villages/3/delta-probe/?layer=delta_vv_db&lat=28.05&lon=75.15")
        self.assertEqual(r_m.status_code, 409)
        self.assertEqual(r_m.json()["status"], "EXCLUDED_WITH_REASON")
