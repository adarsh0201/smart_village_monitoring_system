"""
Phase 8.1A — Synthetic and Integration Tests for Satellite Observation Comparison.
"""
from __future__ import annotations

import datetime
import json
import tempfile
from pathlib import Path

from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.test import TestCase
import numpy as np
import rasterio
from rasterio.transform import from_origin
from rest_framework.test import APIClient

from satellite.models import SatelliteScene
from satellite.services.observation_comparison import (
    InvalidComparisonRequestError,
    compare_village_observations,
    export_comparison_csv,
    get_village_sentinel2_observations,
    probe_comparison_pixel,
    render_comparison_layer_png,
)
from villages.models import Village


def _write_test_tif(path: Path, arr: np.ndarray, crs: str = "EPSG:32643") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    transform = from_origin(500000.0, 2900000.0, 10.0, 10.0)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=arr.shape[0],
        width=arr.shape[1],
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=np.nan,
    ) as dst:
        dst.write(arr.astype(np.float32), 1)


class SyntheticObservationComparisonTests(TestCase):
    def setUp(self):
        # 100m x 100m polygon inside EPSG:32643 (500000..500100, 2899900..2900000)
        from pyproj import Transformer

        tx = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)
        ring_utm = [
            (500000.0, 2900000.0),
            (500100.0, 2900000.0),
            (500100.0, 2899900.0),
            (500000.0, 2899900.0),
            (500000.0, 2900000.0),
        ]
        ring_4326 = [tx.transform(x, y) for x, y in ring_utm]
        poly = Polygon(ring_4326, srid=4326)
        self.village = Village.objects.create(
            name="__SyntheticCompare__",
            district="TestDist",
            state="Rajasthan",
            location=Point(ring_4326[0][0], ring_4326[0][1], srid=4326),
            boundary=MultiPolygon(poly, srid=4326),
        )
        self.sc1 = SatelliteScene.objects.create(
            village=self.village,
            scene_id="S2A_SYNTH_20240301",
            collection="sentinel-2-l2a",
            acquisition_date=datetime.datetime(2024, 3, 1, 5, 0, tzinfo=datetime.timezone.utc),
            cloud_cover=0.0,
            status="completed",
        )
        self.sc2 = SatelliteScene.objects.create(
            village=self.village,
            scene_id="S2B_SYNTH_20241101",
            collection="sentinel-2-l2a",
            acquisition_date=datetime.datetime(2024, 11, 1, 5, 0, tzinfo=datetime.timezone.utc),
            cloud_cover=0.0,
            status="completed",
        )

    def test_synthetic_known_values_and_validation_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            mroot = Path(tmp)
            # 10x10 grid: top 5 rows = +0.30 increase (0.20 -> 0.50),
            # rows 5..7 = stable (0.20 -> 0.20),
            # row 8 = -0.10 decrease (0.20 -> 0.10),
            # row 9 = NaN (cloud/NoData excluded)
            ndvi_1 = np.full((10, 10), 0.20, dtype=np.float32)
            ndvi_2 = np.full((10, 10), 0.20, dtype=np.float32)
            ndvi_2[:5, :] = 0.50
            ndvi_2[8, :] = 0.10
            ndvi_2[9, :] = np.nan

            ndwi_1 = np.full((10, 10), -0.10, dtype=np.float32)
            ndwi_2 = np.full((10, 10), -0.10, dtype=np.float32)
            ndwi_2[9, :] = np.nan

            d1 = mroot / "satellite" / "indices" / "villages" / str(self.village.id) / self.sc1.scene_id
            d2 = mroot / "satellite" / "indices" / "villages" / str(self.village.id) / self.sc2.scene_id
            _write_test_tif(d1 / "ndvi.tif", ndvi_1)
            _write_test_tif(d1 / "ndwi.tif", ndwi_1)
            _write_test_tif(d2 / "ndvi.tif", ndvi_2)
            _write_test_tif(d2 / "ndwi.tif", ndwi_2)

            inv = get_village_sentinel2_observations(self.village.id, media_root=str(mroot))
            self.assertEqual(inv["analysis_ready_count"], 2)
            self.assertEqual(inv["observations"][0]["acquisition_date"], "2024-03-01")

            # Identical and reverse dates rejected
            with self.assertRaises(InvalidComparisonRequestError):
                compare_village_observations(self.village.id, f"scene_{self.sc1.id}", f"scene_{self.sc1.id}", media_root=str(mroot))
            with self.assertRaises(InvalidComparisonRequestError):
                compare_village_observations(self.village.id, f"scene_{self.sc2.id}", f"scene_{self.sc1.id}", media_root=str(mroot))

            res = compare_village_observations(
                self.village.id, f"scene_{self.sc1.id}", f"scene_{self.sc2.id}", media_root=str(mroot)
            )
            st = res["indices"]["ndvi"]["statistics"]
            dist = res["indices"]["ndvi"]["distribution"]

            self.assertEqual(st["common_valid_pixels"], 90)
            self.assertEqual(st["excluded_pixels"], 10)
            self.assertAlmostEqual(st["baseline_mean"], 0.20, places=3)
            # 50*0.30 + 30*0.00 + 10*(-0.10) = 14.0 / 90 = 0.1556
            self.assertAlmostEqual(st["mean_difference"], 0.1556, places=3)
            self.assertAlmostEqual(
                dist["increased"]["pct"] + dist["relatively_stable"]["pct"] + dist["decreased"]["pct"],
                100.0,
                places=1,
            )

            # Map PNG rendering (Before / After / Difference)
            for mode in ("before", "after", "difference"):
                png_res = render_comparison_layer_png(
                    self.village.id, f"scene_{self.sc1.id}", f"scene_{self.sc2.id}",
                    index_type="ndvi", mode=mode, media_root=str(mroot)
                )
                self.assertTrue(png_res["png_bytes"].startswith(b"\x89PNG"))

            # Pixel probe & CSV export
            cx, cy = self.village.boundary.centroid.x, self.village.boundary.centroid.y
            probe = probe_comparison_pixel(
                self.village.id, f"scene_{self.sc1.id}", f"scene_{self.sc2.id}", "ndvi", cy, cx, media_root=str(mroot)
            )
            self.assertTrue(probe["valid"])
            csv_txt = export_comparison_csv(res)
            self.assertIn("NDVI", csv_txt)
            self.assertIn("NDWI", csv_txt)
