"""
Phase 7.7E-R — Targeted DEM Mosaic Remediation (IDs 42, 52, 55, 115) &
Targeted Single-Scene HGB S2 Recovery (IDs 82, 87, 90, 99, 105, 106, 108, 116, 121).
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
from pathlib import Path

import django
import numpy as np
import pyproj
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import Resampling
from scipy.ndimage import uniform_filter
import shapely
import shapely.geometry

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.experiments.phase5.run_phase5_2b import write_csv
from ml.experiments.phase5.run_phase5_3 import resolve_asset_href, write_geotiff
from ml.experiments.phase5.run_phase5_6b import reproject_mpc_band
from ml.experiments.phase5.run_phase5_7a import search_stac_scenes
from ml.experiments.phase5.spectral_pipeline import (
    S2_BAND_SPECS,
    SCL_STAC_KEYS,
    SPECTRAL_BAND_ORDER,
    build_scl_valid_mask,
    compute_spectral_indices,
    scale_s2_reflectance,
)
from satellite.services.search import EARTH_SEARCH_STAC_URL, PLANETARY_COMPUTER_STAC_URL
from villages.models import Village

OUT_MEDIA = BACKEND_DIR / "media" / "monitoring_100_villages"
OUT_DOCS = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7e_r"
OUT_DOCS.mkdir(parents=True, exist_ok=True)

DEM_TARGET_IDS = [42, 52, 55, 115]
HGB_TARGET_IDS = [82, 87, 90, 99, 105, 106, 108, 116, 121]


def atomic_write_tif(path: Path, arr: np.ndarray, profile: dict) -> None:
    tmp = path.with_suffix(".tmp.tif")
    write_geotiff(tmp, arr, profile, nodata=np.nan)
    tmp.replace(path)


def interior_mask(ds: rasterio.DatasetReader, v: Village) -> np.ndarray:
    tx = pyproj.Transformer.from_crs("EPSG:4326", ds.crs, always_xy=True)
    poly_4326 = shapely.geometry.shape(json.loads(v.boundary.geojson))
    poly_utm = shapely.transform(poly_4326, lambda c: list(zip(*tx.transform(c[:, 0], c[:, 1]))))
    return ~geometry_mask([poly_utm], out_shape=ds.shape, transform=ds.transform, invert=False, all_touched=False)


def remediate_dem(v: Village) -> dict:
    v_dir = OUT_MEDIA / f"village_{v.id}"
    meta = json.loads((v_dir / "acquisition_meta.json").read_text(encoding="utf-8"))
    bbox = list(shapely.geometry.shape(meta["buffered_geojson"]).bounds)

    with rasterio.open(v_dir / "dem" / "slope.tif") as ds:
        prof = ds.profile.copy()
        ref_shape = ds.shape
        ref_crs = ds.crs
        ref_tf = ds.transform
        inside = interior_mask(ds, v)
        before_cov = round(100.0 * float(np.mean(np.isfinite(ds.read(1)[inside]))), 2)

    tiles = search_stac_scenes(PLANETARY_COMPUTER_STAC_URL, "cop-dem-glo-30", bbox, datetime_range="2010-01-01T00:00:00Z/2025-12-31T23:59:59Z", limit=10)
    elev_acc = np.full(ref_shape, np.nan, dtype=np.float32)
    tiles_used = 0
    for item in tiles:
        href = item.get("assets", {}).get("data", {}).get("href")
        if not href:
            continue
        arr = reproject_mpc_band(href, ref_shape, ref_tf, ref_crs, Resampling.bilinear, np.float32, np.nan)
        fin = np.isfinite(arr)
        if np.any(fin):
            elev_acc = np.where(np.isfinite(elev_acc), elev_acc, arr)
            tiles_used += 1

    valid_e = np.isfinite(elev_acc)
    after_cov = round(100.0 * float(np.mean(valid_e[inside])), 2)
    if after_cov > before_cov:
        med = float(np.median(elev_acc[valid_e])) if np.any(valid_e) else 0.0
        rel_e = np.where(valid_e, elev_acc - med, np.nan).astype(np.float32)
        loc_m = uniform_filter(np.where(valid_e, elev_acc, med).astype(np.float32), size=3, mode="nearest")
        tpi = np.where(valid_e, elev_acc - loc_m, np.nan).astype(np.float32)
        gy, gx = np.gradient(np.where(valid_e, elev_acc, med).astype(np.float32), 10.0, 10.0)
        slope = np.where(valid_e, np.degrees(np.arctan(np.hypot(gx, gy))), np.nan).astype(np.float32)
        atomic_write_tif(v_dir / "dem" / "elevation.tif", elev_acc, prof)
        atomic_write_tif(v_dir / "dem" / "rel_elev.tif", rel_e, prof)
        atomic_write_tif(v_dir / "dem" / "tpi.tif", tpi, prof)
        atomic_write_tif(v_dir / "dem" / "slope.tif", slope, prof)

    return {
        "village_id": v.id,
        "village_name": v.name,
        "tiles_intersecting": len(tiles),
        "tiles_mosaicked": tiles_used,
        "before_interior_cov_pct": before_cov,
        "after_interior_cov_pct": after_cov,
        "remediated": after_cov >= 99.0,
    }


def recover_hgb_s2(v: Village) -> dict:
    v_dir = OUT_MEDIA / f"village_{v.id}"
    meta = json.loads((v_dir / "acquisition_meta.json").read_text(encoding="utf-8"))
    bbox = list(shapely.geometry.shape(meta["buffered_geojson"]).bounds)

    with rasterio.open(v_dir / "s2" / "NDVI.tif") as ds:
        prof = ds.profile.copy()
        ref_shape = ds.shape
        ref_crs = ds.crs
        ref_tf = ds.transform
        inside = interior_mask(ds, v)
        before_cov = round(100.0 * float(np.mean(np.isfinite(ds.read(1)[inside]))), 2)

    best_cov = before_cov
    best_item = None
    best_scl = None
    for dt_range in [
        "2024-10-01T00:00:00Z/2024-11-30T23:59:59Z",
        "2025-10-01T00:00:00Z/2025-11-30T23:59:59Z",
        "2026-10-01T00:00:00Z/2026-11-30T23:59:59Z",
    ]:
        try:
            scenes = search_stac_scenes(EARTH_SEARCH_STAC_URL, "sentinel-2-l2a", bbox, dt_range, query={"eo:cloud_cover": {"lt": 75}}, limit=8)
        except Exception:
            scenes = []
        for sc in scenes:
            scl_h = resolve_asset_href(sc.get("assets", {}), SCL_STAC_KEYS)
            if not scl_h:
                continue
            try:
                sv = build_scl_valid_mask(reproject_mpc_band(scl_h, ref_shape, ref_tf, ref_crs, Resampling.nearest, np.uint8, 0))
            except Exception:
                continue
            cov = round(100.0 * float(np.mean(sv[inside])), 2)
            if cov > best_cov:
                best_cov = cov
                best_item = sc
                best_scl = sv
                if cov >= 98.0:
                    break
        if best_cov >= 98.0:
            break

    recovered = False
    if best_item is not None and best_cov > before_cov and best_cov >= 50.0:
        assets = best_item.get("assets", {})
        for attempt in range(1, 4):
            try:
                bands = {}
                for b in SPECTRAL_BAND_ORDER:
                    dn = reproject_mpc_band(resolve_asset_href(assets, S2_BAND_SPECS[b]["stac_keys"]), ref_shape, ref_tf, ref_crs, Resampling.bilinear, np.float32, 0.0)
                    bands[b] = np.where(best_scl, scale_s2_reflectance(dn, nodata_val=0.0), np.nan).astype(np.float32)
                    atomic_write_tif(v_dir / "s2" / f"{b}.tif", bands[b], prof)
                for iname, arr in compute_spectral_indices(bands, best_scl).items():
                    atomic_write_tif(v_dir / "s2" / f"{iname}.tif", arr, prof)
                recovered = True
                break
            except Exception:
                time.sleep(2.0 * attempt)

    return {
        "village_id": v.id,
        "village_name": v.name,
        "before_ndvi_cov_pct": before_cov,
        "after_ndvi_cov_pct": best_cov if recovered else before_cov,
        "recovered": recovered,
        "selected_scene_date": best_item.get("properties", {}).get("datetime", "")[:10] if recovered else "",
    }


def main() -> None:
    t0 = time.time()
    if not (OUT_DOCS / "dem_mosaic_remediation.csv").is_file():
        dem_rows = [remediate_dem(Village.objects.get(pk=vid)) for vid in DEM_TARGET_IDS]
        write_csv(OUT_DOCS / "dem_mosaic_remediation.csv", list(dem_rows[0].keys()), dem_rows)
        print("DEM remediation:", dem_rows)

    hgb_rows = [recover_hgb_s2(Village.objects.get(pk=vid)) for vid in HGB_TARGET_IDS]
    write_csv(OUT_DOCS / "hgb_targeted_recovery_report.csv", list(hgb_rows[0].keys()), hgb_rows)
    print(f"HGB S2 recovery: {sum(1 for r in hgb_rows if r['recovered'])}/9 recovered in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
