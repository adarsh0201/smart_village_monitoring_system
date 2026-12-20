"""
Phase 7.7D — Controlled, Resumable Satellite Data Acquisition for the 82 New Authoritative Villages.

Acquires:
- Single-period Sentinel-2 L2A (Oct-Nov 2024, fallback Oct-Nov 2025): 10 spectral bands + SCL + indices
- Single-period Sentinel-1 RTC (Oct-Nov 2024, fallback Oct-Nov 2025/2026): VV_db, VH_db, SAR_CR
- DEM (Copernicus GLO-30): elevation, rel_elev, tpi, slope
- 4-Season 2026 Sentinel-2 & Sentinel-1 composites (winter, pre_monsoon, monsoon, post_monsoon)
over each village's authoritative polygon + 320m metric context buffer on a canonical 10m UTM grid.

Writes strictly to backend/media/monitoring_100_villages/village_<id>/.
Does NOT acquire reference datasets (ESA WorldCover, Esri, Dynamic World).
Does NOT modify existing 20 pilot rasters or ML datasets.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import hashlib
import json
import math
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import django
import numpy as np
import pyproj
import rasterio
from rasterio.warp import Resampling
from scipy.ndimage import uniform_filter
import shapely
import shapely.geometry

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.experiments.phase5.multiseason_pipeline import SEASON_WINDOWS_2026
from ml.experiments.phase5.run_phase5_3 import resolve_asset_href, write_geotiff
from ml.experiments.phase5.run_phase5_6b import reproject_mpc_band, search_stac_first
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
OUT_DOCS = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7d"
MANIFEST_PATH = OUT_DOCS / "satellite_acquisition_manifest.json"
RETRY_LOG_PATH = OUT_DOCS / "satellite_acquisition_retry_log.csv"

MANIFEST_LOCK = threading.Lock()
MIN_FREE_GB = 20.0


def build_buffered_canonical_grid(village: Village, buffer_m: float = 320.0):
    lon, lat = village.longitude, village.latitude
    utm_zone = int((lon + 180.0) // 6.0) + 1
    epsg = f"EPSG:326{utm_zone:02d}"
    tx = pyproj.Transformer.from_crs("EPSG:4326", epsg, always_xy=True)
    tx_inv = pyproj.Transformer.from_crs(epsg, "EPSG:4326", always_xy=True)

    poly_4326 = shapely.geometry.shape(json.loads(village.boundary.geojson))
    poly_utm = shapely.transform(poly_4326, lambda c: list(zip(*tx.transform(c[:, 0], c[:, 1]))))
    buf_utm = poly_utm.buffer(buffer_m)
    minx, miny, maxx, maxy = buf_utm.bounds

    # Snap to 10m grid
    minx = math.floor(minx / 10.0) * 10.0
    miny = math.floor(miny / 10.0) * 10.0
    maxx = math.ceil(maxx / 10.0) * 10.0
    maxy = math.ceil(maxy / 10.0) * 10.0

    w = max(1, int(round((maxx - minx) / 10.0)))
    h = max(1, int(round((maxy - miny) / 10.0)))
    transform = rasterio.transform.from_origin(minx, maxy, 10.0, 10.0)
    profile = {
        "driver": "GTiff",
        "height": h,
        "width": w,
        "count": 1,
        "dtype": "float32",
        "crs": epsg,
        "transform": transform,
        "nodata": np.nan,
        "compress": "deflate",
    }
    buf_4326 = shapely.transform(buf_utm, lambda c: list(zip(*tx_inv.transform(c[:, 0], c[:, 1]))))
    bbox_wgs84 = list(buf_4326.bounds)
    return (h, w), epsg, transform, profile, bbox_wgs84, buf_4326


def atomic_write_tif(path: Path, arr: np.ndarray, profile: Dict[str, Any], nodata=np.nan) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.tif")
    write_geotiff(tmp, arr, profile, nodata=nodata)
    tmp.replace(path)


def with_retries(fn, label: str, retry_logs: List[Dict[str, Any]], max_tries: int = 3):
    for attempt in range(1, max_tries + 1):
        try:
            return fn()
        except Exception as exc:
            retry_logs.append({
                "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "target": label,
                "attempt": attempt,
                "error": str(exc)[:200],
            })
            if attempt < max_tries:
                time.sleep(1.5 * (2 ** (attempt - 1)))
    return None


def acquire_one_village(village: Village) -> Dict[str, Any]:
    free_gb = shutil.disk_usage("C:/").free / 1e9
    if free_gb < MIN_FREE_GB:
        raise RuntimeError(f"Low disk space ({free_gb:.2f} GB < {MIN_FREE_GB} GB threshold)")

    v_dir = OUT_MEDIA / f"village_{village.id}"
    meta_path = v_dir / "acquisition_meta.json"
    if meta_path.is_file():
        existing = json.loads(meta_path.read_text(encoding="utf-8"))
        if existing.get("status") == "VERIFIED":
            return existing

    t0 = time.time()
    retry_logs: List[Dict[str, Any]] = []
    ref_shape, ref_crs, ref_transform, ref_profile, bbox, buf_4326 = build_buffered_canonical_grid(village, 320.0)

    # 1. Single-period Sentinel-2 (Oct-Nov 2024, fallback Oct-Nov 2025)
    s2_ok = (v_dir / "s2" / "B04.tif").is_file() and (v_dir / "s2" / "NDVI.tif").is_file()
    s2_date = None
    if not s2_ok:
        def _fetch_s2():
            item = search_stac_first(
                EARTH_SEARCH_STAC_URL, "sentinel-2-l2a", bbox,
                datetime_range="2024-10-01T00:00:00Z/2024-11-30T23:59:59Z",
                query={"eo:cloud_cover": {"lt": 35}},
            ) or search_stac_first(
                EARTH_SEARCH_STAC_URL, "sentinel-2-l2a", bbox,
                datetime_range="2025-10-01T00:00:00Z/2025-11-30T23:59:59Z",
                query={"eo:cloud_cover": {"lt": 60}},
            ) or search_stac_first(
                EARTH_SEARCH_STAC_URL, "sentinel-2-l2a", bbox,
                datetime_range="2026-10-01T00:00:00Z/2026-11-30T23:59:59Z",
                query={"eo:cloud_cover": {"lt": 60}},
            )
            if not item:
                return None
            assets = item.get("assets", {})
            scl_arr = reproject_mpc_band(resolve_asset_href(assets, SCL_STAC_KEYS), ref_shape, ref_transform, ref_crs, Resampling.nearest, np.uint8, 0)
            scl_valid = build_scl_valid_mask(scl_arr)
            bands = {}
            for b in SPECTRAL_BAND_ORDER:
                dn = reproject_mpc_band(resolve_asset_href(assets, S2_BAND_SPECS[b]["stac_keys"]), ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, 0.0)
                bands[b] = np.where(scl_valid, scale_s2_reflectance(dn, nodata_val=0.0), np.nan).astype(np.float32)
                atomic_write_tif(v_dir / "s2" / f"{b}.tif", bands[b], ref_profile, nodata=np.nan)
            for iname, arr in compute_spectral_indices(bands, scl_valid).items():
                atomic_write_tif(v_dir / "s2" / f"{iname}.tif", arr, ref_profile, nodata=np.nan)
            return item.get("properties", {}).get("datetime", "")[:10]

        s2_date = with_retries(_fetch_s2, f"v{village.id}_s2_base", retry_logs)
        s2_ok = (v_dir / "s2" / "B04.tif").is_file() and (v_dir / "s2" / "NDVI.tif").is_file()

    # 2. Single-period Sentinel-1 RTC
    s1_ok = (v_dir / "s1" / "VV_db.tif").is_file() and (v_dir / "s1" / "VH_db.tif").is_file()
    s1_date = None
    if not s1_ok:
        def _fetch_s1():
            item = search_stac_first(
                PLANETARY_COMPUTER_STAC_URL, "sentinel-1-rtc", bbox,
                datetime_range="2024-10-01T00:00:00Z/2024-11-30T23:59:59Z",
            ) or search_stac_first(
                PLANETARY_COMPUTER_STAC_URL, "sentinel-1-rtc", bbox,
                datetime_range="2025-10-01T00:00:00Z/2025-11-30T23:59:59Z",
            ) or search_stac_first(
                PLANETARY_COMPUTER_STAC_URL, "sentinel-1-rtc", bbox,
                datetime_range="2026-10-01T00:00:00Z/2026-11-30T23:59:59Z",
            )
            if not item or "vv" not in item.get("assets", {}) or "vh" not in item.get("assets", {}):
                return None
            vv_l = reproject_mpc_band(item["assets"]["vv"]["href"], ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, np.nan)
            vh_l = reproject_mpc_band(item["assets"]["vh"]["href"], ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, np.nan)
            vv_db = np.where(np.isfinite(vv_l) & (vv_l > 0), 10.0 * np.log10(np.maximum(vv_l, 1e-6)), np.nan).astype(np.float32)
            vh_db = np.where(np.isfinite(vh_l) & (vh_l > 0), 10.0 * np.log10(np.maximum(vh_l, 1e-6)), np.nan).astype(np.float32)
            atomic_write_tif(v_dir / "s1" / "VV_db.tif", vv_db, ref_profile, nodata=np.nan)
            atomic_write_tif(v_dir / "s1" / "VH_db.tif", vh_db, ref_profile, nodata=np.nan)
            atomic_write_tif(v_dir / "s1" / "SAR_CR.tif", (vh_db - vv_db).astype(np.float32), ref_profile, nodata=np.nan)
            return item.get("properties", {}).get("datetime", "")[:10]

        s1_date = with_retries(_fetch_s1, f"v{village.id}_s1_base", retry_logs)
        s1_ok = (v_dir / "s1" / "VV_db.tif").is_file() and (v_dir / "s1" / "VH_db.tif").is_file()

    # 3. DEM (Copernicus GLO-30)
    dem_ok = (v_dir / "dem" / "slope.tif").is_file() and (v_dir / "dem" / "rel_elev.tif").is_file()
    if not dem_ok:
        def _fetch_dem():
            item = search_stac_first(PLANETARY_COMPUTER_STAC_URL, "cop-dem-glo-30", bbox)
            if not item or "data" not in item.get("assets", {}):
                return False
            elev = reproject_mpc_band(item["assets"]["data"]["href"], ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, np.nan)
            valid_e = np.isfinite(elev)
            med = float(np.median(elev[valid_e])) if np.any(valid_e) else 0.0
            rel_e = np.where(valid_e, elev - med, np.nan).astype(np.float32)
            loc_m = uniform_filter(np.where(valid_e, elev, med).astype(np.float32), size=3, mode="nearest")
            tpi = np.where(valid_e, elev - loc_m, np.nan).astype(np.float32)
            gy, gx = np.gradient(np.where(valid_e, elev, med).astype(np.float32), 10.0, 10.0)
            slope = np.where(valid_e, np.degrees(np.arctan(np.hypot(gx, gy))), np.nan).astype(np.float32)
            atomic_write_tif(v_dir / "dem" / "elevation.tif", elev, ref_profile, nodata=np.nan)
            atomic_write_tif(v_dir / "dem" / "rel_elev.tif", rel_e, ref_profile, nodata=np.nan)
            atomic_write_tif(v_dir / "dem" / "tpi.tif", tpi, ref_profile, nodata=np.nan)
            atomic_write_tif(v_dir / "dem" / "slope.tif", slope, ref_profile, nodata=np.nan)
            return True

        with_retries(_fetch_dem, f"v{village.id}_dem", retry_logs)
        dem_ok = (v_dir / "dem" / "slope.tif").is_file() and (v_dir / "dem" / "rel_elev.tif").is_file()

    # 4. 4-Season 2026 S2 + S1 composites (for U-Net temporal features)
    season_summary = {}
    for season, (sd, ed) in SEASON_WINDOWS_2026.items():
        dt_range = f"{sd}T00:00:00Z/{ed}T23:59:59Z"
        sea_dir = v_dir / "seasons" / season
        s2_sea_ok = (sea_dir / "NDVI.tif").is_file()
        if not s2_sea_ok:
            def _fetch_s2_season():
                scenes = search_stac_scenes(EARTH_SEARCH_STAC_URL, "sentinel-2-l2a", bbox, dt_range, query={"eo:cloud_cover": {"lt": 75}}, limit=5)[:3]
                if not scenes:
                    return False
                stacks = {b: [] for b in SPECTRAL_BAND_ORDER}
                any_v = np.zeros(ref_shape, dtype=bool)
                for sc in scenes:
                    assets = sc.get("assets", {})
                    scl_h = resolve_asset_href(assets, SCL_STAC_KEYS)
                    if not scl_h:
                        continue
                    sv = build_scl_valid_mask(reproject_mpc_band(scl_h, ref_shape, ref_transform, ref_crs, Resampling.nearest, np.uint8, 0))
                    if not np.any(sv):
                        continue
                    any_v |= sv
                    for b in SPECTRAL_BAND_ORDER:
                        dn = reproject_mpc_band(resolve_asset_href(assets, S2_BAND_SPECS[b]["stac_keys"]), ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, 0.0)
                        stacks[b].append(np.where(sv, scale_s2_reflectance(dn, nodata_val=0.0), np.nan).astype(np.float32))
                    if float(np.mean(any_v)) >= 0.99:
                        break
                if not any_v.any() or not stacks["B04"]:
                    return False
                with np.errstate(all="ignore"):
                    med_b = {b: np.nanmedian(np.stack(stacks[b], axis=0), axis=0).astype(np.float32) for b in SPECTRAL_BAND_ORDER}
                idx_d = compute_spectral_indices(med_b, any_v)
                for k, arr in idx_d.items():
                    atomic_write_tif(sea_dir / f"{k}.tif", arr, ref_profile, nodata=np.nan)
                return True

            s2_sea_ok = bool(with_retries(_fetch_s2_season, f"v{village.id}_s2_{season}", retry_logs))

        s1_sea_ok = (sea_dir / "VV_db.tif").is_file()
        if not s1_sea_ok:
            def _fetch_s1_season():
                s1_sc = search_stac_first(PLANETARY_COMPUTER_STAC_URL, "sentinel-1-rtc", bbox, datetime_range=dt_range)
                if not s1_sc or "vv" not in s1_sc.get("assets", {}) or "vh" not in s1_sc.get("assets", {}):
                    return False
                vv_l = reproject_mpc_band(s1_sc["assets"]["vv"]["href"], ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, np.nan)
                vh_l = reproject_mpc_band(s1_sc["assets"]["vh"]["href"], ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, np.nan)
                vv_db = np.where(np.isfinite(vv_l) & (vv_l > 0), 10.0 * np.log10(np.maximum(vv_l, 1e-6)), np.nan).astype(np.float32)
                vh_db = np.where(np.isfinite(vh_l) & (vh_l > 0), 10.0 * np.log10(np.maximum(vh_l, 1e-6)), np.nan).astype(np.float32)
                atomic_write_tif(sea_dir / "VV_db.tif", vv_db, ref_profile, nodata=np.nan)
                atomic_write_tif(sea_dir / "VH_db.tif", vh_db, ref_profile, nodata=np.nan)
                atomic_write_tif(sea_dir / "SAR_CR.tif", (vh_db - vv_db).astype(np.float32), ref_profile, nodata=np.nan)
                return True

            s1_sea_ok = bool(with_retries(_fetch_s1_season, f"v{village.id}_s1_{season}", retry_logs))

        season_summary[season] = {"s2_ok": s2_sea_ok, "s1_ok": s1_sea_ok}

    valid_seasons = sum(1 for v in season_summary.values() if v["s2_ok"])
    status = "VERIFIED" if (s2_ok and s1_ok and dem_ok and valid_seasons >= 2) else (
        "PARTIAL" if (s2_ok or s1_ok or dem_ok) else "FAILED"
    )
    meta = {
        "village_id": village.id,
        "village_name": village.name,
        "state": village.state,
        "status": status,
        "crs": ref_crs,
        "shape": list(ref_shape),
        "transform": list(ref_transform)[:6],
        "s2_ok": s2_ok,
        "s2_date": s2_date,
        "s1_ok": s1_ok,
        "s1_date": s1_date,
        "dem_ok": dem_ok,
        "seasons": season_summary,
        "valid_s2_seasons": valid_seasons,
        "duration_s": round(time.time() - t0, 2),
        "retry_logs": retry_logs,
        "buffered_geojson": shapely.geometry.mapping(buf_4326),
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    OUT_DOCS.mkdir(parents=True, exist_ok=True)
    OUT_MEDIA.mkdir(parents=True, exist_ok=True)

    new_villages = list(
        Village.objects.filter(monitoring_area_category="verified_administrative_village", id__gt=36).order_by("id")
    )
    if args.pilot:
        # 3 diverse pilot villages: 1 Rajasthan, 1 Madhya Pradesh, 1 Assam
        targets = []
        for st in ("Rajasthan", "Madhya Pradesh", "Assam"):
            v = next((x for x in new_villages if x.state == st), None)
            if v:
                targets.append(v)
    elif args.all:
        targets = new_villages
    else:
        raise SystemExit("Specify --pilot or --all")

    t0 = time.time()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(3, args.workers)) as ex:
        futs = {ex.submit(acquire_one_village, v): v for v in targets}
        for fut in concurrent.futures.as_completed(futs):
            v = futs[fut]
            res = fut.result()
            results.append(res)
            print(f"[7.7D] {v.id} {v.name} ({v.state}): {res['status']} | s2={res['s2_ok']} s1={res['s1_ok']} dem={res['dem_ok']} seasons={res['valid_s2_seasons']}/4 | {res['duration_s']}s")

    print(f"Batch complete ({len(results)} villages) in {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    main()
