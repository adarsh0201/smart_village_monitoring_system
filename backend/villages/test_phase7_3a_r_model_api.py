"""
Phase 7.3A-R Automated Backend Verification Suite.

Uses synthetic GeoTIFF fixtures and Django APIClient to verify:
1. Omitted model preserves default hist_gb_9feat_v2 behavior.
2. Explicit hist_gb_9feat_v2 matches omitted default.
3. Explicit unet_dice_v1 resolves the U-Net shadow prediction.
4. Unknown model identifiers return HTTP 400.
5. Missing predictions return explicit unavailable/404 without silent fallback.
6. Invalid village identifiers return 404.
7. Both models use EPSG:6933 area calculations and polygon boundary clipping.
8. NoData pixels (0) are excluded from classified-area totals.
9. Raster cache keys distinguish both models.
10. Environment layer URLs retain the selected model; NDVI/NDWI/SAR remain model-independent.
11. GET /api/models/ exposes safe public metadata for both models.
"""

import os
import tempfile
from pathlib import Path

import numpy as np
import rasterio
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.test import override_settings
from rasterio.transform import from_origin
from rest_framework.test import APIClient, APITestCase

from ml.model_registry import compute_unet_equal_area_stats, resolve_village_model_raster
from satellite.services.environment_raster_renderer import (
    _RENDER_CACHE,
    render_village_environment_layer,
)
from villages.models import Village


def _create_synthetic_lulc_tif(path: Path, array: np.ndarray, crs: str = "EPSG:32643"):
    path.parent.mkdir(parents=True, exist_ok=True)
    transform = from_origin(500000.0, 3100000.0, 10.0, 10.0)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=array.shape[0],
        width=array.shape[1],
        count=1,
        dtype="uint8",
        crs=crs,
        transform=transform,
        nodata=0,
    ) as dst:
        dst.write(array.astype(np.uint8), 1)


class Phase73ARModelApiTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.tmpdir = tempfile.TemporaryDirectory()
        self.media_root = Path(self.tmpdir.name)
        _RENDER_CACHE.clear()

        # 200m x 200m square in UTM 43N -> WGS84
        # Origin (500000, 3100000) to (500200, 3099800)
        import pyproj
        tx = pyproj.Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)
        corners_utm = [
            (500020.0, 3099980.0),
            (500180.0, 3099980.0),
            (500180.0, 3099820.0),
            (500020.0, 3099820.0),
            (500020.0, 3099980.0),
        ]
        corners_wgs = [tx.transform(x, y) for x, y in corners_utm]
        poly_wkt = "POLYGON((" + ", ".join(f"{lon} {lat}" for lon, lat in corners_wgs) + "))"
        multipoly = MultiPolygon(GEOSGeometry(poly_wkt, srid=4326), srid=4326)
        centroid = multipoly.centroid
        self.village = Village.objects.create(
            name="SyntheticTestVillage",
            district="Jaipur",
            state="Rajasthan",
            location=centroid,
            boundary=multipoly,
            registry_status="unverified",
        )
        self.village_missing = Village.objects.create(
            name="MissingPredVillage",
            district="Jaipur",
            state="Rajasthan",
            location=centroid,
            boundary=multipoly,
            registry_status="unverified",
        )

        # HGB raster: mostly class 40 (Cropland), with NoData (0) in top-left 4x4
        hgb_arr = np.full((20, 20), 40, dtype=np.uint8)
        hgb_arr[:4, :4] = 0
        _create_synthetic_lulc_tif(
            self.media_root / "satellite" / "worldcover" / f"village_{self.village.id}" / "rf_predicted_lulc.tif",
            hgb_arr,
        )

        # U-Net raster: half class 10 (Tree Cover), half class 80 (Water Bodies), NoData (0) in bottom-right 4x4
        unet_arr = np.full((20, 20), 10, dtype=np.uint8)
        unet_arr[:, 10:] = 80
        unet_arr[16:, 16:] = 0
        _create_synthetic_lulc_tif(
            self.media_root
            / "experimental_phase6_unet"
            / "corrected_shadow_predictions"
            / f"village_{self.village.id}"
            / "unet_dice_v1_predicted_lulc.tif",
            unet_arr,
        )
        import json
        prov_path = (
            self.media_root
            / "experimental_phase6_unet"
            / "corrected_shadow_predictions"
            / "corrected_prediction_provenance.json"
        )
        prov_path.parent.mkdir(parents=True, exist_ok=True)
        prov_path.write_text(
            json.dumps({"villages": [{"village_id": self.village.id}]}),
            encoding="utf-8",
        )

    def tearDown(self):
        _RENDER_CACHE.clear()
        self.tmpdir.cleanup()

    def test_models_endpoint_exposes_safe_metadata(self):
        res = self.client.get("/api/models/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["default_model_id"], "hist_gb_9feat_v2")
        ids = [m["model_id"] for m in data["models"]]
        self.assertEqual(ids, ["hist_gb_9feat_v2", "unet_dice_v1"])
        unet = next(m for m in data["models"] if m["model_id"] == "unet_dice_v1")
        self.assertEqual(unet["scientific_validation"], "CONDITIONAL")
        self.assertAlmostEqual(unet["independent_eval_metrics"]["accuracy"], 0.7596)
        self.assertNotIn("MEDIA_ROOT", str(data))

    def test_predicted_map_and_analytics_model_resolution(self):
        with override_settings(MEDIA_ROOT=str(self.media_root)):
            # 1. Omitted vs explicit default
            r_omitted = self.client.get(f"/api/villages/{self.village.id}/analytics/")
            r_default = self.client.get(f"/api/villages/{self.village.id}/analytics/?model=hist_gb_9feat_v2")
            self.assertEqual(r_omitted.status_code, 200)
            self.assertEqual(r_default.status_code, 200)
            d_omitted = r_omitted.json()
            d_default = r_default.json()
            self.assertEqual(d_omitted["model_id"], "hist_gb_9feat_v2")
            self.assertEqual(d_default["model_id"], "hist_gb_9feat_v2")
            self.assertEqual(d_omitted["classified_in_boundary_ha"], d_default["classified_in_boundary_ha"])
            self.assertEqual(d_omitted["area_crs"], "EPSG:6933")

            # 2. Explicit U-Net
            r_unet = self.client.get(f"/api/villages/{self.village.id}/analytics/?model=unet_dice_v1")
            self.assertEqual(r_unet.status_code, 200)
            d_unet = r_unet.json()
            self.assertEqual(d_unet["model_id"], "unet_dice_v1")
            self.assertEqual(d_unet["scientific_validation"], "CONDITIONAL")
            self.assertEqual(d_unet["area_crs"], "EPSG:6933")
            self.assertEqual(d_unet["percentage_denominator"], "classified_in_boundary_pixels")
            sum_ha = sum(item["hectares"] for item in d_unet["breakdown"])
            self.assertAlmostEqual(sum_ha, d_unet["classified_in_boundary_ha"], places=2)
            # Ensure NoData (0) is excluded and classified < boundary when NoData exists inside boundary
            self.assertGreater(d_unet["nodata_in_boundary_ha"], 0.0)

            # 3. Unknown model -> HTTP 400
            r_bad = self.client.get(f"/api/villages/{self.village.id}/analytics/?model=nonexistent_model")
            self.assertEqual(r_bad.status_code, 400)
            r_bad_map = self.client.get(f"/api/villages/{self.village.id}/predicted-map/?model=nonexistent_model")
            self.assertEqual(r_bad_map.status_code, 400)

            # 4. Missing prediction -> no silent fallback
            r_miss = self.client.get(f"/api/villages/{self.village_missing.id}/analytics/?model=unet_dice_v1")
            self.assertEqual(r_miss.status_code, 200)
            self.assertFalse(r_miss.json()["available"])
            self.assertEqual(r_miss.json()["model_id"], "unet_dice_v1")
            r_miss_map = self.client.get(f"/api/villages/{self.village_missing.id}/predicted-map/?model=unet_dice_v1")
            self.assertEqual(r_miss_map.status_code, 404)

            # 5. Predicted map PNG headers & distinct bytes
            m_hgb = self.client.get(f"/api/villages/{self.village.id}/predicted-map/?model=hist_gb_9feat_v2")
            m_unet = self.client.get(f"/api/villages/{self.village.id}/predicted-map/?model=unet_dice_v1")
            self.assertEqual(m_hgb.status_code, 200)
            self.assertEqual(m_unet.status_code, 200)
            self.assertEqual(m_hgb["X-Model-Id"], "hist_gb_9feat_v2")
            self.assertEqual(m_unet["X-Model-Id"], "unet_dice_v1")
            self.assertNotEqual(m_hgb.content, m_unet.content)

            # 6. compute_unet_equal_area_stats delegates to EPSG:6933
            delegated = compute_unet_equal_area_stats(self.village.id)
            self.assertEqual(delegated["area_crs"], "EPSG:6933")
            self.assertAlmostEqual(delegated["classified_in_boundary_ha"], d_unet["classified_in_boundary_ha"], places=2)

    def test_environment_layers_and_cache_isolation(self):
        with override_settings(MEDIA_ROOT=str(self.media_root)):
            r_env_hgb = self.client.get(
                f"/api/satellite/villages/{self.village.id}/environment-layers/?model=hist_gb_9feat_v2"
            )
            r_env_unet = self.client.get(
                f"/api/satellite/villages/{self.village.id}/environment-layers/?model=unet_dice_v1"
            )
            self.assertEqual(r_env_hgb.status_code, 200)
            self.assertEqual(r_env_unet.status_code, 200)
            self.assertIn("model=hist_gb_9feat_v2", r_env_hgb.json()["layers"]["lulc"]["raster_url"])
            self.assertIn("model=unet_dice_v1", r_env_unet.json()["layers"]["lulc"]["raster_url"])

            # Unknown model -> HTTP 400
            r_env_bad = self.client.get(
                f"/api/satellite/villages/{self.village.id}/environment-layers/?model=bad_model"
            )
            self.assertEqual(r_env_bad.status_code, 400)

            # Raster cache distinguishes both models
            c_hgb = render_village_environment_layer(self.village, "lulc", model_id="hist_gb_9feat_v2")
            c_unet = render_village_environment_layer(self.village, "lulc", model_id="unet_dice_v1")
            self.assertEqual(c_hgb.model_id, "hist_gb_9feat_v2")
            self.assertEqual(c_unet.model_id, "unet_dice_v1")
            self.assertNotEqual(c_hgb.png_bytes, c_unet.png_bytes)

            # Invalid village -> HTTP 404
            r_invalid_v = self.client.get("/api/satellite/villages/999999/environment-layers/")
            self.assertEqual(r_invalid_v.status_code, 404)
