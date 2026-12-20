"""
Phase 7.8A — Temporal Input Reuse and Acquisition for the 82 New Administrative Villages.

Target comparison:
- Baseline (T1): October–November 2024
- Comparison (T2): October–November 2026
- Difference direction: 2026 minus 2024

Reuses verified rasters from backend/media/monitoring_100_villages/village_<id>/
when they satisfy the Phase 4 AOI valid-overlap gates (S2 >= 90%, S1 >= 99%).
Acquires missing/incomplete epoch rasters into an isolated directory:
  backend/media/satellite/change_detection_v2_inputs/village_<id>/
without modifying monitoring_100_villages/ or original Phase 4 artifacts.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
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
    compute_spectral_indices,
    scale_s2_reflectance,
)
from satellite.services.search import EARTH_SEARCH_STAC_URL, PLANETARY_COMPUTER_STAC_URL
from villages.models import Village

M100_ROOT = BACKEND_DIR / "media" / "monitoring_100_villages"
V2_INPUT_ROOT = BACKEND_DIR / "media" / "satellite" / "change_detection_v2_inputs"
DOCS_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_8"
MANIFEST_PATH = DOCS_DIR / "expanded_temporal_acquisition_manifest.json"
AVAIL_CSV_PATH = DOCS_DIR / "temporal_data_availability.csv"

LOCK = threading.Lock()
MIN_FREE_GB = 20.0
PILOT_VILLAGE_IDS = [71, 87, 48]  # Maharashtra (S2-2024), Gujarat (S2-2026), Rajasthan (S1-2024)

S2_GATE_PCT = 90.0
S1_GATE_PCT = 99.0


def check_free_disk_gb() -> float:
    free_gb = shutil.disk_usage(str(BACKEND_DIR)).free / (1024 ** 3)
    if free_gb < MIN_FREE_GB:
        raise RuntimeError(f"Low disk space: {free_gb:.2f} GB < {MIN_FREE_GB} GB required")
    return free_gb


def atomic_write_tif(path: Path, arr: np.ndarray, profile: Dict[str, Any], nodata: float = np.nan) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.tif")
    prof = dict(profile)
    prof.update({"count": 1, "dtype": "float32", "nodata": nodata, "compress": "deflate"})
    with rasterio.open(tmp, "w", **prof) as dst:
        dst.write(arr.astype(np.float32), 1)
    os.replace(tmp, path)


def with_retries(fn, max_retries: int = 3, base_delay: float = 2.0):
    for attempt in range(max_retries):
        try:
            return fn()
        except Exception:
            if attempt == max_retries - 1:
                raise
            time.sleep(base_delay * (2 ** attempt))


def compute_aoi_mask(village: Village, ref_shape: Tuple[int, int], ref_transform, ref_crs: str) -> np.ndarray:
    tx = pyproj.Transformer.from_crs("EPSG:4326", ref_crs, always_xy=True)
    poly_4326 = shapely.geometry.shape(json.loads(village.boundary.geojson))
    poly_utm = shapely.transform(poly_4326, lambda c: list(zip(*tx.transform(c[:, 0], c[:, 1]))))
    return ~geometry_mask(
        [shapely.geometry.mapping(poly_utm)],
        out_shape=ref_shape,
        transform=ref_transform,
        all_touched=False,
    )


def measure_raster_aoi_coverage(path: Path, aoi_mask: np.ndarray) -> float:
    if not path.is_file():
        return 0.0
    aoi_px = int(aoi_mask.sum())
    if aoi_px == 0:
        return 0.0
    with rasterio.open(path) as ds:
        arr = ds.read(1)
    return 100.0 * int((np.isfinite(arr) & aoi_mask).sum()) / aoi_px


def acquire_s2_epoch(
    bbox: List[float],
    dt_range: str,
    aoi_mask: np.ndarray,
    ref_shape: Tuple[int, int],
    ref_transform,
    ref_crs: str,
    ref_profile: Dict[str, Any],
    out_dir: Path,
) -> Dict[str, Any]:
    """Acquire multi-scene SCL-masked median composite for NDVI and NDWI over Oct-Nov window."""
    scenes = with_retries(
        lambda: search_stac_scenes(
            EARTH_SEARCH_STAC_URL,
            "sentinel-2-l2a",
            bbox,
            dt_range,
            query={"eo:cloud_cover": {"lt": 85}},
            limit=8,
        )
    )
    if not scenes:
        return {"ok": False, "dates": [], "scene_ids": [], "coverage_pct": 0.0, "reason": "no_stac_scenes"}

    needed_bands = ["B03", "B04", "B08"]
    stacks = {b: [] for b in needed_bands}
    any_valid = np.zeros(ref_shape, dtype=bool)
    used_dates: List[str] = []
    used_ids: List[str] = []

    for sc in scenes[:5]:
        assets = sc.get("assets", {})
        scl_h = resolve_asset_href(assets, SCL_STAC_KEYS)
        if not scl_h:
            continue
        sv = build_scl_valid_mask(
            reproject_mpc_band(scl_h, ref_shape, ref_transform, ref_crs, Resampling.nearest, np.uint8, 0)
        )
        if not np.any(sv & aoi_mask):
            continue
        any_valid |= sv
        used_dates.append(str(sc.get("properties", {}).get("datetime", ""))[:10])
        used_ids.append(str(sc.get("id", "")))
        for b in needed_bands:
            href = resolve_asset_href(assets, S2_BAND_SPECS[b]["stac_keys"])
            dn = reproject_mpc_band(href, ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, 0.0)
            stacks[b].append(np.where(sv, scale_s2_reflectance(dn, nodata_val=0.0), np.nan).astype(np.float32))
        aoi_cov = 100.0 * float((any_valid & aoi_mask).sum()) / max(1, int(aoi_mask.sum()))
        if aoi_cov >= 99.0:
            break

    if not stacks["B04"]:
        return {"ok": False, "dates": [], "scene_ids": [], "coverage_pct": 0.0, "reason": "all_scenes_masked"}

    with np.errstate(all="ignore"):
        b03 = np.nanmedian(np.stack(stacks["B03"], axis=0), axis=0).astype(np.float32)
        b04 = np.nanmedian(np.stack(stacks["B04"], axis=0), axis=0).astype(np.float32)
        b08 = np.nanmedian(np.stack(stacks["B08"], axis=0), axis=0).astype(np.float32)
        ndvi = np.where(any_valid & ((b08 + b04) != 0), (b08 - b04) / (b08 + b04), np.nan).astype(np.float32)
        ndwi = np.where(any_valid & ((b03 + b08) != 0), (b03 - b08) / (b03 + b08), np.nan).astype(np.float32)

    atomic_write_tif(out_dir / "NDVI.tif", ndvi, ref_profile, nodata=np.nan)
    atomic_write_tif(out_dir / "NDWI.tif", ndwi, ref_profile, nodata=np.nan)
    cov_pct = round(100.0 * float((np.isfinite(ndvi) & aoi_mask).sum()) / max(1, int(aoi_mask.sum())), 2)
    return {
        "ok": cov_pct >= S2_GATE_PCT,
        "dates": sorted(set(used_dates)),
        "scene_ids": used_ids,
        "coverage_pct": cov_pct,
        "reason": "acquired_composite",
    }


def acquire_s1_epoch(
    bbox: List[float],
    dt_range: str,
    aoi_mask: np.ndarray,
    ref_shape: Tuple[int, int],
    ref_transform,
    ref_crs: str,
    ref_profile: Dict[str, Any],
    out_dir: Path,
    preferred_orbit: Optional[int] = None,
) -> Dict[str, Any]:
    """Acquire full-coverage Sentinel-1 RTC scene (dB + SAR_CR) over Oct-Nov window."""
    scenes = with_retries(
        lambda: search_stac_scenes(
            PLANETARY_COMPUTER_STAC_URL,
            "sentinel-1-rtc",
            bbox,
            dt_range,
            limit=12,
        )
    )
    if not scenes:
        return {"ok": False, "date": None, "scene_id": None, "coverage_pct": 0.0, "reason": "no_stac_scenes"}

    # Sort scenes: prefer preferred_orbit if given
    def _sort_key(sc):
        orb = sc.get("properties", {}).get("sat:relative_orbit")
        dt = sc.get("properties", {}).get("datetime", "")
        return (0 if (preferred_orbit is not None and orb == preferred_orbit) else 1, dt)

    ordered = sorted(scenes, key=_sort_key)
    best_res = None

    for sc in ordered[:6]:
        assets = sc.get("assets", {})
        if "vv" not in assets or "vh" not in assets:
            continue
        vv_l = reproject_mpc_band(assets["vv"]["href"], ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, np.nan)
        vh_l = reproject_mpc_band(assets["vh"]["href"], ref_shape, ref_transform, ref_crs, Resampling.bilinear, np.float32, np.nan)
        vv_db = np.where(np.isfinite(vv_l) & (vv_l > 0), 10.0 * np.log10(np.maximum(vv_l, 1e-6)), np.nan).astype(np.float32)
        vh_db = np.where(np.isfinite(vh_l) & (vh_l > 0), 10.0 * np.log10(np.maximum(vh_l, 1e-6)), np.nan).astype(np.float32)
        cov = 100.0 * float((np.isfinite(vv_db) & np.isfinite(vh_db) & aoi_mask).sum()) / max(1, int(aoi_mask.sum()))
        props = sc.get("properties", {})
        cand = {
            "vv_db": vv_db,
            "vh_db": vh_db,
            "sar_cr": (vh_db - vv_db).astype(np.float32),
            "date": str(props.get("datetime", ""))[:10],
            "scene_id": str(sc.get("id", "")),
            "relative_orbit": props.get("sat:relative_orbit"),
            "orbit_state": props.get("sat:orbit_state"),
            "coverage_pct": round(cov, 2),
        }
        if best_res is None or cand["coverage_pct"] > best_res["coverage_pct"]:
            best_res = cand
        if cov >= S1_GATE_PCT:
            break

    if best_res is None:
        return {"ok": False, "date": None, "scene_id": None, "coverage_pct": 0.0, "reason": "no_vv_vh_assets"}

    atomic_write_tif(out_dir / "VV_db.tif", best_res["vv_db"], ref_profile, nodata=np.nan)
    atomic_write_tif(out_dir / "VH_db.tif", best_res["vh_db"], ref_profile, nodata=np.nan)
    atomic_write_tif(out_dir / "SAR_CR.tif", best_res["sar_cr"], ref_profile, nodata=np.nan)
    return {
        "ok": best_res["coverage_pct"] >= S1_GATE_PCT,
        "date": best_res["date"],
        "scene_id": best_res["scene_id"],
        "relative_orbit": best_res["relative_orbit"],
        "orbit_state": best_res["orbit_state"],
        "coverage_pct": best_res["coverage_pct"],
        "reason": "acquired_scene",
    }


def query_stac_dates_only(collection: str, stac_url: str, bbox: List[float], dt_range: str, query: Optional[Dict] = None) -> List[Dict[str, Any]]:
    try:
        scenes = with_retries(lambda: search_stac_scenes(stac_url, collection, bbox, dt_range, query=query, limit=5))
        return [
            {
                "id": sc.get("id"),
                "date": str(sc.get("properties", {}).get("datetime", ""))[:10],
                "relative_orbit": sc.get("properties", {}).get("sat:relative_orbit"),
                "orbit_state": sc.get("properties", {}).get("sat:orbit_state"),
            }
            for sc in scenes
        ]
    except Exception:
        return []


def process_village(village: Village) -> Dict[str, Any]:
    t0 = time.time()
    check_free_disk_gb()
    vd = M100_ROOT / f"village_{village.id}"
    v2_in = V2_INPUT_ROOT / f"village_{village.id}"
    meta = json.loads((vd / "acquisition_meta.json").read_text(encoding="utf-8"))

    ref_s2_24 = vd / "s2" / "NDVI.tif"
    ref_s2_26 = vd / "seasons" / "post_monsoon" / "NDVI.tif"
    ref_s1_24 = vd / "s1" / "VV_db.tif"
    ref_s1_26 = vd / "seasons" / "post_monsoon" / "VV_db.tif"

    with rasterio.open(ref_s2_24) as ds:
        ref_shape = ds.shape
        ref_transform = ds.transform
        ref_crs = str(ds.crs)
        ref_profile = dict(ds.profile)

    aoi_mask = compute_aoi_mask(village, ref_shape, ref_transform, ref_crs)
    aoi_px = int(aoi_mask.sum())

    poly_4326 = shapely.geometry.shape(json.loads(village.boundary.geojson))
    bbox = list(poly_4326.bounds)

    # Check existing coverages
    cov_s2_24 = measure_raster_aoi_coverage(ref_s2_24, aoi_mask)
    cov_s2_26 = measure_raster_aoi_coverage(ref_s2_26, aoi_mask)
    cov_s1_24 = measure_raster_aoi_coverage(ref_s1_24, aoi_mask)
    cov_s1_26 = measure_raster_aoi_coverage(ref_s1_26, aoi_mask)

    # S2 2024 resolution
    s2_24_dir = vd / "s2"
    s2_24_source = "reused_m100_s2_2024"
    s2_24_dates = [meta.get("s2_date")] if meta.get("s2_date") else []
    if cov_s2_24 < S2_GATE_PCT:
        ov_dir = v2_in / "s2_2024"
        if (ov_dir / "NDVI.tif").is_file() and measure_raster_aoi_coverage(ov_dir / "NDVI.tif", aoi_mask) >= S2_GATE_PCT:
            s2_24_dir = ov_dir
            cov_s2_24 = measure_raster_aoi_coverage(ov_dir / "NDVI.tif", aoi_mask)
            s2_24_source = "reused_v2_input_s2_2024"
        else:
            res = acquire_s2_epoch(
                bbox, "2024-10-01T00:00:00Z/2024-11-30T23:59:59Z",
                aoi_mask, ref_shape, ref_transform, ref_crs, ref_profile, ov_dir,
            )
            if res["coverage_pct"] > cov_s2_24:
                s2_24_dir = ov_dir
                cov_s2_24 = res["coverage_pct"]
                s2_24_dates = res["dates"]
                s2_24_source = "acquired_v2_s2_2024"

    # S2 2026 resolution
    s2_26_dir = vd / "seasons" / "post_monsoon"
    s2_26_source = "reused_m100_post_monsoon_2026"
    s2_26_dates: List[str] = []
    if cov_s2_26 < S2_GATE_PCT:
        ov_dir = v2_in / "s2_2026"
        if (ov_dir / "NDVI.tif").is_file() and measure_raster_aoi_coverage(ov_dir / "NDVI.tif", aoi_mask) >= S2_GATE_PCT:
            s2_26_dir = ov_dir
            cov_s2_26 = measure_raster_aoi_coverage(ov_dir / "NDVI.tif", aoi_mask)
            s2_26_source = "reused_v2_input_s2_2026"
        else:
            res = acquire_s2_epoch(
                bbox, "2026-10-01T00:00:00Z/2026-11-30T23:59:59Z",
                aoi_mask, ref_shape, ref_transform, ref_crs, ref_profile, ov_dir,
            )
            if res["coverage_pct"] > cov_s2_26:
                s2_26_dir = ov_dir
                cov_s2_26 = res["coverage_pct"]
                s2_26_dates = res["dates"]
                s2_26_source = "acquired_v2_s2_2026"
    if not s2_26_dates:
        stac_26 = query_stac_dates_only(
            "sentinel-2-l2a", EARTH_SEARCH_STAC_URL, bbox,
            "2026-10-01T00:00:00Z/2026-11-30T23:59:59Z",
            query={"eo:cloud_cover": {"lt": 75}},
        )
        s2_26_dates = sorted({s["date"] for s in stac_26[:3] if s.get("date")})

    # S1 metadata lookup (dates & orbits)
    s1_24_stac = query_stac_dates_only("sentinel-1-rtc", PLANETARY_COMPUTER_STAC_URL, bbox, "2024-10-01T00:00:00Z/2024-11-30T23:59:59Z")
    s1_26_stac = query_stac_dates_only("sentinel-1-rtc", PLANETARY_COMPUTER_STAC_URL, bbox, "2026-10-01T00:00:00Z/2026-11-30T23:59:59Z")
    s1_24_date = meta.get("s1_date") or (s1_24_stac[0]["date"] if s1_24_stac else None)
    s1_24_orbit = s1_24_stac[0]["relative_orbit"] if s1_24_stac else None
    s1_24_orbit_state = s1_24_stac[0]["orbit_state"] if s1_24_stac else None
    s1_26_date = s1_26_stac[0]["date"] if s1_26_stac else None
    s1_26_orbit = s1_26_stac[0]["relative_orbit"] if s1_26_stac else None
    s1_26_orbit_state = s1_26_stac[0]["orbit_state"] if s1_26_stac else None

    # S1 2024 resolution
    s1_24_dir = vd / "s1"
    s1_24_source = "reused_m100_s1_2024"
    if cov_s1_24 < S1_GATE_PCT:
        ov_dir = v2_in / "s1_2024"
        if (ov_dir / "VV_db.tif").is_file() and measure_raster_aoi_coverage(ov_dir / "VV_db.tif", aoi_mask) >= S1_GATE_PCT:
            s1_24_dir = ov_dir
            cov_s1_24 = measure_raster_aoi_coverage(ov_dir / "VV_db.tif", aoi_mask)
            s1_24_source = "reused_v2_input_s1_2024"
        else:
            res = acquire_s1_epoch(
                bbox, "2024-10-01T00:00:00Z/2024-11-30T23:59:59Z",
                aoi_mask, ref_shape, ref_transform, ref_crs, ref_profile, ov_dir,
                preferred_orbit=s1_26_orbit,
            )
            if res["coverage_pct"] > cov_s1_24:
                s1_24_dir = ov_dir
                cov_s1_24 = res["coverage_pct"]
                s1_24_date = res["date"]
                s1_24_orbit = res.get("relative_orbit")
                s1_24_orbit_state = res.get("orbit_state")
                s1_24_source = "acquired_v2_s1_2024"

    # S1 2026 resolution
    s1_26_dir = vd / "seasons" / "post_monsoon"
    s1_26_source = "reused_m100_post_monsoon_2026"
    if cov_s1_26 < S1_GATE_PCT:
        ov_dir = v2_in / "s1_2026"
        if (ov_dir / "VV_db.tif").is_file() and measure_raster_aoi_coverage(ov_dir / "VV_db.tif", aoi_mask) >= S1_GATE_PCT:
            s1_26_dir = ov_dir
            cov_s1_26 = measure_raster_aoi_coverage(ov_dir / "VV_db.tif", aoi_mask)
            s1_26_source = "reused_v2_input_s1_2026"
        else:
            res = acquire_s1_epoch(
                bbox, "2026-10-01T00:00:00Z/2026-11-30T23:59:59Z",
                aoi_mask, ref_shape, ref_transform, ref_crs, ref_profile, ov_dir,
                preferred_orbit=s1_24_orbit,
            )
            if res["coverage_pct"] > cov_s1_26:
                s1_26_dir = ov_dir
                cov_s1_26 = res["coverage_pct"]
                s1_26_date = res["date"]
                s1_26_orbit = res.get("relative_orbit")
                s1_26_orbit_state = res.get("orbit_state")
                s1_26_source = "acquired_v2_s1_2026"

    # Common valid intersection %
    with rasterio.open(s2_24_dir / "NDVI.tif") as d24, rasterio.open(s2_26_dir / "NDVI.tif") as d26:
        s2_common_pct = round(100.0 * float((np.isfinite(d24.read(1)) & np.isfinite(d26.read(1)) & aoi_mask).sum()) / max(1, aoi_px), 2)
    with rasterio.open(s1_24_dir / "VV_db.tif") as d24, rasterio.open(s1_26_dir / "VV_db.tif") as d26:
        s1_common_pct = round(100.0 * float((np.isfinite(d24.read(1)) & np.isfinite(d26.read(1)) & aoi_mask).sum()) / max(1, aoi_px), 2)

    s2_ready = s2_common_pct >= S2_GATE_PCT
    s1_ready = s1_common_pct >= S1_GATE_PCT

    return {
        "village_id": village.id,
        "village_name": village.name,
        "state": village.state,
        "district": village.district,
        "crs": ref_crs,
        "aoi_pixels": aoi_px,
        "s2_2024_dir": str(s2_24_dir.relative_to(REPO_ROOT)),
        "s2_2026_dir": str(s2_26_dir.relative_to(REPO_ROOT)),
        "s2_2024_source": s2_24_source,
        "s2_2026_source": s2_26_source,
        "s2_2024_dates": s2_24_dates,
        "s2_2026_dates": s2_26_dates,
        "s2_2024_cov_pct": round(cov_s2_24, 2),
        "s2_2026_cov_pct": round(cov_s2_26, 2),
        "s2_common_cov_pct": s2_common_pct,
        "s2_ready": s2_ready,
        "s1_2024_dir": str(s1_24_dir.relative_to(REPO_ROOT)),
        "s1_2026_dir": str(s1_26_dir.relative_to(REPO_ROOT)),
        "s1_2024_source": s1_24_source,
        "s1_2026_source": s1_26_source,
        "s1_2024_date": s1_24_date,
        "s1_2026_date": s1_26_date,
        "s1_2024_orbit": s1_24_orbit,
        "s1_2026_orbit": s1_26_orbit,
        "s1_orbit_match": (s1_24_orbit is not None and s1_24_orbit == s1_26_orbit),
        "s1_2024_cov_pct": round(cov_s1_24, 2),
        "s1_2026_cov_pct": round(cov_s1_26, 2),
        "s1_common_cov_pct": s1_common_pct,
        "s1_ready": s1_ready,
        "duration_s": round(time.time() - t0, 2),
    }


def save_outputs(records_by_id: Dict[int, Dict[str, Any]]) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    ordered = [records_by_id[k] for k in sorted(records_by_id.keys())]
    manifest = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "total_villages": len(ordered),
        "s2_ready_count": sum(1 for r in ordered if r["s2_ready"]),
        "s1_ready_count": sum(1 for r in ordered if r["s1_ready"]),
        "both_ready_count": sum(1 for r in ordered if r["s2_ready"] and r["s1_ready"]),
        "villages": ordered,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    cols = [
        "village_id", "village_name", "state", "district", "crs", "aoi_pixels",
        "s2_2024_dates", "s2_2026_dates", "s2_2024_cov_pct", "s2_2026_cov_pct", "s2_common_cov_pct", "s2_ready",
        "s2_2024_source", "s2_2026_source",
        "s1_2024_date", "s1_2026_date", "s1_2024_orbit", "s1_2026_orbit", "s1_orbit_match",
        "s1_2024_cov_pct", "s1_2026_cov_pct", "s1_common_cov_pct", "s1_ready",
        "s1_2024_source", "s1_2026_source", "duration_s",
    ]
    with open(AVAIL_CSV_PATH, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in ordered:
            row = {k: (";".join(r[k]) if isinstance(r[k], list) else r.get(k)) for k in cols}
            w.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true", help="Run 3-village pilot")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    records_by_id: Dict[int, Dict[str, Any]] = {}
    if MANIFEST_PATH.is_file():
        old = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        for r in old.get("villages", []):
            records_by_id[int(r["village_id"])] = r

    if args.pilot:
        targets = list(Village.objects.filter(id__in=PILOT_VILLAGE_IDS).order_by("id"))
    else:
        targets = list(Village.objects.filter(id__gt=36).order_by("id"))

    print(f"Processing {len(targets)} villages with workers={args.workers} (free={check_free_disk_gb():.2f} GB)")
    t_start = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(process_village, v): v for v in targets}
        for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            v = futs[fut]
            res = fut.result()
            with LOCK:
                records_by_id[v.id] = res
                if i % 10 == 0 or i == len(targets):
                    save_outputs(records_by_id)
            print(f"[{i}/{len(targets)}] {v.id} {v.name} ({v.state}): S2={res['s2_common_cov_pct']}% ({res['s2_ready']}) | S1={res['s1_common_cov_pct']}% ({res['s1_ready']}) in {res['duration_s']}s")

    save_outputs(records_by_id)
    print(f"Done in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    main()
