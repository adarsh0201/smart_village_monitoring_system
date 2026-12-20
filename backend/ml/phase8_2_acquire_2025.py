"""
Phase 8.2 (Stages B, C, D) — October–November 2025 Sentinel-2 & Sentinel-1 Acquisition
and Environmental Index Generation across all 102 monitoring locations.

Writes strictly to:
  backend/media/satellite/observations_2025/village_<id>/{s2,s1}/
Never overwrites existing 2024 or 2026 products.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import json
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
from rasterio.features import geometry_mask
from rasterio.warp import Resampling
import shapely
import shapely.geometry

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.experiments.phase5.run_phase5_3 import resolve_asset_href
from ml.experiments.phase5.run_phase5_6b import reproject_mpc_band
from ml.experiments.phase5.run_phase5_7a import search_stac_scenes
from ml.experiments.phase5.spectral_pipeline import (
    S2_BAND_SPECS,
    SCL_STAC_KEYS,
    build_scl_valid_mask,
    scale_s2_reflectance,
)
from satellite.services.search import EARTH_SEARCH_STAC_URL, PLANETARY_COMPUTER_STAC_URL
from villages.models import Village

OUT_2025_ROOT = BACKEND_DIR / "media" / "satellite" / "observations_2025"
DOCS_DIR = REPO_ROOT / "docs" / "phase8_deployment" / "phase8_2_multiyear"
MANIFEST_PATH = DOCS_DIR / "satellite_2025_acquisition_manifest.json"
REPORT_PATH = DOCS_DIR / "satellite_2025_acquisition_report.md"

PILOT_IDS = [2, 3, 22, 42, 84, 87]  # Kothariya, Mandawa, Gahmar, Neemra, Sodvadar, Sipur
DT_2025 = "2025-10-01T00:00:00Z/2025-11-30T23:59:59Z"
S2_GATE_PCT = 90.0
S1_GATE_PCT = 99.0
MIN_FREE_GB = 20.0
LOCK = threading.Lock()


def check_free_gb() -> float:
    gb = shutil.disk_usage(str(BACKEND_DIR)).free / (1024 ** 3)
    if gb < MIN_FREE_GB:
        raise RuntimeError(f"Low disk space: {gb:.2f} GB < {MIN_FREE_GB} GB")
    return gb


def with_retries(fn, max_retries: int = 3, base_delay: float = 2.0):
    for i in range(max_retries):
        try:
            return fn()
        except Exception:
            if i == max_retries - 1:
                raise
            time.sleep(base_delay * (2 ** i))


def atomic_write_tif(path: Path, arr: np.ndarray, profile: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.tif")
    prof = dict(profile)
    prof.update({"count": 1, "dtype": "float32", "nodata": np.nan, "compress": "deflate"})
    with rasterio.open(tmp, "w", **prof) as dst:
        dst.write(arr.astype(np.float32), 1)
    os.replace(tmp, path)


def resolve_canonical_grid(village: Village) -> Path:
    m100 = BACKEND_DIR / "media" / "monitoring_100_villages" / f"village_{village.id}" / "s2" / "NDVI.tif"
    if m100.is_file():
        return m100
    cd1 = BACKEND_DIR / "media" / "satellite" / "change_detection" / f"village_{village.id}" / "s2_2024_2026" / "delta_ndvi.tif"
    if cd1.is_file():
        return cd1
    dem1 = BACKEND_DIR / "media" / "satellite" / "dem" / f"village_{village.id}" / "elevation_aligned.tif"
    if dem1.is_file():
        return dem1
    raise FileNotFoundError(f"No canonical 10m grid found for village {village.id}")


def compute_aoi_mask(village: Village, shape: Tuple[int, int], transform, crs: str) -> Tuple[np.ndarray, float]:
    poly_4326 = shapely.geometry.shape(json.loads(village.boundary.geojson))
    tx_6933 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)
    poly_6933 = shapely.transform(poly_4326, lambda c: list(zip(*tx_6933.transform(c[:, 0], c[:, 1]))))
    aoi_area_ha = float(poly_6933.area) / 10000.0

    tx_utm = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    poly_utm = shapely.transform(poly_4326, lambda c: list(zip(*tx_utm.transform(c[:, 0], c[:, 1]))))
    aoi_mask = ~geometry_mask([shapely.geometry.mapping(poly_utm)], out_shape=shape, transform=transform, all_touched=False)
    return aoi_mask, aoi_area_ha


def summarize_arr(arr: np.ndarray, aoi_mask: np.ndarray) -> Dict[str, Any]:
    m = np.isfinite(arr) & aoi_mask
    if not np.any(m):
        return {"mean": None, "median": None, "std": None}
    v = arr[m].astype(np.float64)
    return {
        "mean": round(float(np.mean(v)), 5),
        "median": round(float(np.median(v)), 5),
        "std": round(float(np.std(v)), 5),
    }


def acquire_village_2025(village: Village) -> Dict[str, Any]:
    t0 = time.time()
    check_free_gb()
    v_dir = OUT_2025_ROOT / f"village_{village.id}"
    meta_path = v_dir / "meta_2025.json"

    if meta_path.is_file():
        old = json.loads(meta_path.read_text(encoding="utf-8"))
        if old.get("s2_ok") and old.get("s1_ok"):
            return old

    grid_path = resolve_canonical_grid(village)
    with rasterio.open(grid_path) as gds:
        ref_shape = gds.shape
        ref_transform = gds.transform
        ref_crs = str(gds.crs)
        ref_profile = dict(gds.profile)

    aoi_mask, aoi_area_ha = compute_aoi_mask(village, ref_shape, ref_transform, ref_crs)
    aoi_px = max(1, int(aoi_mask.sum()))
    poly_4326 = shapely.geometry.shape(json.loads(village.boundary.geojson))
    bbox = list(poly_4326.bounds)

    # 1. Sentinel-2 L2A (Oct-Nov 2025 multi-scene SCL-masked median composite)
    s2_dir = v_dir / "s2"
    s2_dates: List[str] = []
    s2_scene_ids: List[str] = []
    s2_cov = 0.0
    s2_stats: Dict[str, Any] = {}
    s2_reason = None

    if (s2_dir / "NDVI.tif").is_file() and (s2_dir / "NDWI.tif").is_file() and meta_path.is_file():
        old = json.loads(meta_path.read_text(encoding="utf-8"))
        s2_dates = old.get("s2_dates", [])
        s2_scene_ids = old.get("s2_scene_ids", [])
        s2_cov = old.get("s2_coverage_pct", 0.0)
        s2_stats = old.get("s2_stats", {})
        s2_ok = bool(old.get("s2_ok"))
    else:
        scenes = with_retries(
            lambda: search_stac_scenes(
                EARTH_SEARCH_STAC_URL, "sentinel-2-l2a", bbox, DT_2025,
                query={"eo:cloud_cover": {"lt": 85}}, limit=8,
            )
        )
        stacks = {"B03": [], "B04": [], "B08": []}
        any_v = np.zeros(ref_shape, dtype=bool)
        for sc in scenes[:5]:
            assets = sc.get("assets", {})
            scl_h = resolve_asset_href(assets, SCL_STAC_KEYS)
            if not scl_h:
                continue
            sv = build_scl_valid_mask(with_retries(lambda h=scl_h: reproject_mpc_band(h, ref_shape, ref_transform, ref_crs, Resampling.nearest, np.uint8, 0)))
            if not np.any(sv & aoi_mask):
                continue
            any_v |= sv
            s2_dates.append(str(sc.get("properties", {}).get("datetime", ""))[:10])
            s2_scene_ids.append(str(sc.get("id", "")))
            for b in ("B03", "B04", "B08"):
                href = resolve_asset_href(assets, S2_BAND_SPECS[b]["stac_keys"])
                dn = with_retries(lambda h=href: reproject_mpc_band(h, ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, 0.0))
                stacks[b].append(np.where(sv, scale_s2_reflectance(dn, nodata_val=0.0), np.nan).astype(np.float32))
            if 100.0 * float((any_v & aoi_mask).sum()) / aoi_px >= 99.0:
                break

        if stacks["B04"]:
            with np.errstate(all="ignore"):
                b03 = np.nanmedian(np.stack(stacks["B03"], axis=0), axis=0).astype(np.float32)
                b04 = np.nanmedian(np.stack(stacks["B04"], axis=0), axis=0).astype(np.float32)
                b08 = np.nanmedian(np.stack(stacks["B08"], axis=0), axis=0).astype(np.float32)
                ndvi = np.where(any_v & ((b08 + b04) != 0), (b08 - b04) / (b08 + b04), np.nan).astype(np.float32)
                ndwi = np.where(any_v & ((b03 + b08) != 0), (b03 - b08) / (b03 + b08), np.nan).astype(np.float32)
            atomic_write_tif(s2_dir / "NDVI.tif", ndvi, ref_profile)
            atomic_write_tif(s2_dir / "NDWI.tif", ndwi, ref_profile)
            s2_cov = round(100.0 * float((np.isfinite(ndvi) & aoi_mask).sum()) / aoi_px, 2)
            s2_stats = {"ndvi": summarize_arr(ndvi, aoi_mask), "ndwi": summarize_arr(ndwi, aoi_mask)}
            s2_ok = s2_cov >= S2_GATE_PCT
            if not s2_ok:
                s2_reason = f"Optical coverage {s2_cov}% < {S2_GATE_PCT}% gate"
        else:
            s2_ok = False
            s2_reason = "No clear Sentinel-2 scenes in Oct-Nov 2025"

    # 2. Sentinel-1 RTC (Oct-Nov 2025)
    s1_dir = v_dir / "s1"
    s1_date = None
    s1_scene_id = None
    s1_orbit = None
    s1_orbit_state = None
    s1_cov = 0.0
    s1_stats: Dict[str, Any] = {}
    s1_reason = None

    if (s1_dir / "VV_db.tif").is_file() and (s1_dir / "VH_db.tif").is_file() and meta_path.is_file():
        old = json.loads(meta_path.read_text(encoding="utf-8"))
        s1_date = old.get("s1_date")
        s1_scene_id = old.get("s1_scene_id")
        s1_orbit = old.get("s1_relative_orbit")
        s1_orbit_state = old.get("s1_orbit_state")
        s1_cov = old.get("s1_coverage_pct", 0.0)
        s1_stats = old.get("s1_stats", {})
        s1_ok = bool(old.get("s1_ok"))
    else:
        s1_scenes = with_retries(
            lambda: search_stac_scenes(PLANETARY_COMPUTER_STAC_URL, "sentinel-1-rtc", bbox, DT_2025, limit=10)
        )
        best = None
        for sc in s1_scenes[:6]:
            assets = sc.get("assets", {})
            if "vv" not in assets or "vh" not in assets:
                continue
            vv_l = with_retries(lambda u=assets["vv"]["href"]: reproject_mpc_band(u, ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, np.nan))
            vh_l = with_retries(lambda u=assets["vh"]["href"]: reproject_mpc_band(u, ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, np.nan))
            valid_lin = np.isfinite(vv_l) & np.isfinite(vh_l) & (vv_l > 0) & (vh_l > 0)
            vv_db = np.where(valid_lin, 10.0 * np.log10(np.maximum(vv_l, 1e-6)), np.nan).astype(np.float32)
            vh_db = np.where(valid_lin, 10.0 * np.log10(np.maximum(vh_l, 1e-6)), np.nan).astype(np.float32)
            sar_cr = np.where(valid_lin, vh_db - vv_db, np.nan).astype(np.float32)
            denom = vv_l + vh_l
            sar_rvi = np.where(valid_lin & (denom > 0), (4.0 * vh_l) / denom, np.nan).astype(np.float32)
            cov = round(100.0 * float((valid_lin & aoi_mask).sum()) / aoi_px, 2)
            props = sc.get("properties", {})
            cand = {
                "vv_db": vv_db, "vh_db": vh_db, "sar_cr": sar_cr, "sar_rvi": sar_rvi,
                "cov": cov, "date": str(props.get("datetime", ""))[:10], "scene_id": str(sc.get("id", "")),
                "orbit": props.get("sat:relative_orbit"), "orbit_state": props.get("sat:orbit_state"),
            }
            if best is None or cand["cov"] > best["cov"]:
                best = cand
            if cov >= S1_GATE_PCT:
                break

        if best is not None:
            atomic_write_tif(s1_dir / "VV_db.tif", best["vv_db"], ref_profile)
            atomic_write_tif(s1_dir / "VH_db.tif", best["vh_db"], ref_profile)
            atomic_write_tif(s1_dir / "SAR_CR.tif", best["sar_cr"], ref_profile)
            atomic_write_tif(s1_dir / "SAR_RVI.tif", best["sar_rvi"], ref_profile)
            s1_date = best["date"]
            s1_scene_id = best["scene_id"]
            s1_orbit = best["orbit"]
            s1_orbit_state = best["orbit_state"]
            s1_cov = best["cov"]
            s1_stats = {
                "vv_db": summarize_arr(best["vv_db"], aoi_mask),
                "vh_db": summarize_arr(best["vh_db"], aoi_mask),
                "sar_cr": summarize_arr(best["sar_cr"], aoi_mask),
                "sar_rvi": summarize_arr(best["sar_rvi"], aoi_mask),
            }
            s1_ok = s1_cov >= S1_GATE_PCT
            if not s1_ok:
                s1_reason = f"SAR coverage {s1_cov}% < {S1_GATE_PCT}% gate"
        else:
            s1_ok = False
            s1_reason = "No Sentinel-1 RTC scenes in Oct-Nov 2025"

    rec = {
        "village_id": village.id,
        "village_name": village.name,
        "state": village.state,
        "district": village.district,
        "crs": ref_crs,
        "aoi_pixels": aoi_px,
        "aoi_area_ha_6933": round(aoi_area_ha, 2),
        "s2_ok": s2_ok,
        "s2_dates": sorted(set(s2_dates)),
        "s2_scene_ids": s2_scene_ids,
        "s2_coverage_pct": s2_cov,
        "s2_reason": s2_reason,
        "s2_stats": s2_stats,
        "s1_ok": s1_ok,
        "s1_date": s1_date,
        "s1_scene_id": s1_scene_id,
        "s1_relative_orbit": s1_orbit,
        "s1_orbit_state": s1_orbit_state,
        "s1_coverage_pct": s1_cov,
        "s1_reason": s1_reason,
        "s1_stats": s1_stats,
        "duration_s": round(time.time() - t0, 2),
    }
    v_dir.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rec


def save_manifest(records_by_id: Dict[int, Dict[str, Any]]) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    ordered = [records_by_id[k] for k in sorted(records_by_id.keys())]
    manifest = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "window": "2025-10-01 to 2025-11-30",
        "total_locations": len(ordered),
        "s2_ok_count": sum(1 for r in ordered if r["s2_ok"]),
        "s1_ok_count": sum(1 for r in ordered if r["s1_ok"]),
        "both_ok_count": sum(1 for r in ordered if r["s2_ok"] and r["s1_ok"]),
        "villages": ordered,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    records_by_id: Dict[int, Dict[str, Any]] = {}
    if MANIFEST_PATH.is_file():
        old = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        for r in old.get("villages", []):
            records_by_id[int(r["village_id"])] = r

    targets = list(
        (Village.objects.filter(id__in=PILOT_IDS) if args.pilot else Village.objects.all()).order_by("id")
    )
    print(f"Acquiring Oct-Nov 2025 for {len(targets)} locations (workers={args.workers}, free={check_free_gb():.2f} GB)")
    t_start = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(acquire_village_2025, v): v for v in targets}
        for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            v = futs[fut]
            res = fut.result()
            with LOCK:
                records_by_id[v.id] = res
                if i % 10 == 0 or i == len(targets):
                    save_manifest(records_by_id)
            print(f"[{i}/{len(targets)}] {v.id} {v.name} ({v.state}): S2={res['s2_coverage_pct']}% ({res['s2_ok']}) | S1={res['s1_coverage_pct']}% ({res['s1_ok']}) in {res['duration_s']}s")

    save_manifest(records_by_id)
    print(f"Completed {len(targets)} locations in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    main()
