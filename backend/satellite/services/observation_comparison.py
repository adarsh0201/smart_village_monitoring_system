"""
Phase 8.1A — Satellite Observation Comparison Service.

Discovers locally available Sentinel-2 observations (from both DB SatelliteScene
records with local indices and monitoring_100_villages/ datasets), aligns pairs
to a common UTM grid, clips to the authoritative village boundary, computes
common-valid-pixel statistics in EPSG:6933, renders Before/After/Difference PNGs
in EPSG:3857, supports native pixel probing, and exports CSV/JSON reports.

Strictly isolated from official Phase 4/7.8 Change Detection artifacts.
"""
from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import math
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
import numpy as np
from PIL import Image
from pyproj import Transformer
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, calculate_default_transform, reproject
import shapely
import shapely.geometry

from satellite.models import SatelliteScene, SpectralIndex
from villages.models import Village

NODATA_VALUE = -9999.0
DEFAULT_TOLERANCE = 0.05
MAX_COMPARE_DIM = 4096
MAX_CACHE_DIRS = 200
_CACHE_LOCK = threading.Lock()


class ObservationComparisonError(RuntimeError):
    """Base error for observation comparison."""


class InvalidComparisonRequestError(ObservationComparisonError):
    """Raised on invalid observation IDs, identical dates, or reverse chronology."""


class ObservationUnavailableError(ObservationComparisonError):
    """Raised when an observation lacks locally available analysis-ready rasters."""


def _season_from_month(month: int) -> str:
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "pre_monsoon"
    if month in (6, 7, 8, 9):
        return "monsoon"
    return "post_monsoon"


def _season_display(season: str) -> str:
    return {
        "winter": "Winter (Jan–Feb)",
        "pre_monsoon": "Pre-Monsoon (Apr–May)",
        "monsoon": "Monsoon (Jul–Sep)",
        "post_monsoon": "Post-Monsoon (Oct–Nov)",
    }.get(season, season)


def _get_media_root(media_root: Optional[str] = None) -> Path:
    return Path(media_root) if media_root is not None else Path(settings.MEDIA_ROOT)


def _get_comparison_cache_root(media_root: Optional[str] = None) -> Path:
    return (_get_media_root(media_root) / "satellite" / "observation_comparisons").resolve()


def _load_expanded_dates_lookup() -> Dict[int, Dict[str, Any]]:
    meta_path = Path(settings.BASE_DIR) / "change_detection" / "data" / "expanded_change_detection_metadata.json"
    if not meta_path.is_file():
        return {}
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        return {int(v["village_id"]): v for v in data.get("villages", []) if "village_id" in v}
    except Exception:
        return {}


def get_village_sentinel2_observations(
    village_id: int,
    media_root: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Return chronologically sorted Sentinel-2 observations for a village,
    explicitly distinguishing locally available analysis-ready rasters from
    metadata-only records.
    """
    village = Village.objects.filter(pk=village_id).first()
    if village is None:
        raise InvalidComparisonRequestError(f"Village ID {village_id} not found.")

    mroot = _get_media_root(media_root)
    observations: List[Dict[str, Any]] = []
    seen_ids = set()

    # 1. Discover DB SatelliteScene Sentinel-2 records + local indices/villages/<id>/<scene_id>/
    db_scenes = (
        SatelliteScene.objects.filter(village=village)
        .order_by("acquisition_date", "id")
    )
    for sc in db_scenes:
        sid_upper = str(sc.scene_id or "").upper()
        col_lower = str(sc.collection or "").lower()
        is_s2 = ("S2" in sid_upper or "sentinel-2" in col_lower) and ("S1" not in sid_upper and "sentinel-1" not in col_lower)
        if not is_s2:
            continue

        # Check local index files (either SpectralIndex.file_path or standard indices/villages/<id>/<scene_id>/)
        idx_dir = mroot / "satellite" / "indices" / "villages" / str(village.id) / str(sc.scene_id)
        ndvi_p = idx_dir / "ndvi.tif"
        ndwi_p = idx_dir / "ndwi.tif"
        if not ndvi_p.is_file():
            si_ndvi = SpectralIndex.objects.filter(scene=sc, index_type="ndvi").first()
            if si_ndvi and si_ndvi.file_path and (mroot / si_ndvi.file_path).is_file():
                ndvi_p = mroot / si_ndvi.file_path
        if not ndwi_p.is_file():
            si_ndwi = SpectralIndex.objects.filter(scene=sc, index_type="ndwi").first()
            if si_ndwi and si_ndwi.file_path and (mroot / si_ndwi.file_path).is_file():
                ndwi_p = mroot / si_ndwi.file_path

        analysis_ready = ndvi_p.is_file() and ndwi_p.is_file()
        acq_date = sc.acquisition_date.date() if hasattr(sc.acquisition_date, "date") else sc.acquisition_date
        obs_id = f"scene_{sc.id}"
        if obs_id in seen_ids:
            continue
        seen_ids.add(obs_id)

        observations.append({
            "observation_id": obs_id,
            "scene_id": sc.scene_id,
            "acquisition_date": acq_date.isoformat(),
            "display_date": acq_date.strftime("%d %b %Y"),
            "season": _season_from_month(acq_date.month),
            "season_label": _season_display(_season_from_month(acq_date.month)),
            "source_type": "single_scene",
            "source_label": "Sentinel-2 L2A Scene",
            "cloud_cover_pct": round(float(sc.cloud_cover), 2) if sc.cloud_cover is not None else None,
            "analysis_ready": analysis_ready,
            "availability_status": "analysis_ready" if analysis_ready else "metadata_only",
            "unavailable_reason": None if analysis_ready else "Scene metadata is registered, but local NDVI/NDWI GeoTIFF rasters are not stored.",
            "_ndvi_path": str(ndvi_p) if analysis_ready else None,
            "_ndwi_path": str(ndwi_p) if analysis_ready else None,
        })

    # 2. Discover monitoring_100_villages/village_<id>/ observations (2024 baseline + 2026 seasons)
    m100_dir = mroot / "monitoring_100_villages" / f"village_{village.id}"
    meta_p = m100_dir / "acquisition_meta.json"
    if m100_dir.is_dir() and meta_p.is_file():
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        exp_lookup = _load_expanded_dates_lookup()
        exp_rec = exp_lookup.get(village.id, {})

        # Baseline 2024
        v2_24 = mroot / "satellite" / "change_detection_v2_inputs" / f"village_{village.id}" / "s2_2024"
        s2_24_dir = v2_24 if (v2_24 / "NDVI.tif").is_file() and (v2_24 / "NDWI.tif").is_file() else (m100_dir / "s2")
        s2_24_date_str = (exp_rec.get("s2_2024_dates") or [meta.get("s2_date")])[0] if (exp_rec.get("s2_2024_dates") or meta.get("s2_date")) else None
        if s2_24_date_str and (s2_24_dir / "NDVI.tif").is_file() and (s2_24_dir / "NDWI.tif").is_file():
            d24 = datetime.date.fromisoformat(str(s2_24_date_str)[:10])
            observations.append({
                "observation_id": "m100_s2_2024",
                "scene_id": f"S2_BASELINE_{d24.strftime('%Y%m%d')}",
                "acquisition_date": d24.isoformat(),
                "display_date": d24.strftime("%d %b %Y"),
                "season": _season_from_month(d24.month),
                "season_label": _season_display(_season_from_month(d24.month)),
                "source_type": "single_scene" if s2_24_dir == (m100_dir / "s2") else "seasonal_composite",
                "source_label": "Oct–Nov 2024 Sentinel-2 Observation",
                "cloud_cover_pct": None,
                "analysis_ready": True,
                "availability_status": "analysis_ready",
                "unavailable_reason": None,
                "_ndvi_path": str(s2_24_dir / "NDVI.tif"),
                "_ndwi_path": str(s2_24_dir / "NDWI.tif"),
            })

        # 2026 Seasons
        season_defs = [
            ("winter", "2026-01-31", "Winter 2026 Composite (Jan–Feb)"),
            ("pre_monsoon", "2026-05-01", "Pre-Monsoon 2026 Composite (Apr–May)"),
            ("monsoon", "2026-08-15", "Monsoon 2026 Composite (Jul–Sep)"),
            ("post_monsoon", (exp_rec.get("s2_2026_dates") or ["2026-11-15"])[-1], "Post-Monsoon 2026 Composite (Oct–Nov)"),
        ]
        for s_key, default_dt, label in season_defs:
            v2_26 = mroot / "satellite" / "change_detection_v2_inputs" / f"village_{village.id}" / "s2_2026"
            s_dir = v2_26 if (s_key == "post_monsoon" and (v2_26 / "NDVI.tif").is_file() and (v2_26 / "NDWI.tif").is_file()) else (m100_dir / "seasons" / s_key)
            ready = (s_dir / "NDVI.tif").is_file() and (s_dir / "NDWI.tif").is_file()
            d_obj = datetime.date.fromisoformat(str(default_dt)[:10])
            observations.append({
                "observation_id": f"m100_2026_{s_key}",
                "scene_id": f"S2_2026_{s_key.upper()}",
                "acquisition_date": d_obj.isoformat(),
                "display_date": d_obj.strftime("%d %b %Y"),
                "season": s_key,
                "season_label": _season_display(s_key),
                "source_type": "seasonal_composite",
                "source_label": label,
                "cloud_cover_pct": None,
                "analysis_ready": ready,
                "availability_status": "analysis_ready" if ready else "metadata_only",
                "unavailable_reason": None if ready else f"{label} rasters are not locally available.",
                "_ndvi_path": str(s_dir / "NDVI.tif") if ready else None,
                "_ndwi_path": str(s_dir / "NDWI.tif") if ready else None,
            })

    observations.sort(key=lambda o: (o["acquisition_date"], o["observation_id"]))
    ready_count = sum(1 for o in observations if o["analysis_ready"])

    return {
        "village_id": village.id,
        "village_name": village.name,
        "district": village.district,
        "state": village.state,
        "total_observations": len(observations),
        "analysis_ready_count": ready_count,
        "comparable": ready_count >= 2,
        "observations": observations,
    }


def _sanitize_observations(obs_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{k: v for k, v in o.items() if not k.startswith("_")} for o in obs_list]


def _file_sha256_short(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _compute_aoi_geometry_and_area(village: Village, target_crs: str, shape: Tuple[int, int], transform) -> Tuple[np.ndarray, float]:
    poly_4326 = shapely.geometry.shape(json.loads(village.boundary.geojson))
    tx_6933 = Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)
    poly_6933 = shapely.transform(poly_4326, lambda c: list(zip(*tx_6933.transform(c[:, 0], c[:, 1]))))
    aoi_area_ha = float(poly_6933.area) / 10000.0

    tx_utm = Transformer.from_crs("EPSG:4326", target_crs, always_xy=True)
    poly_utm = shapely.transform(poly_4326, lambda c: list(zip(*tx_utm.transform(c[:, 0], c[:, 1]))))
    aoi_mask = ~geometry_mask(
        [shapely.geometry.mapping(poly_utm)],
        out_shape=shape,
        transform=transform,
        all_touched=False,
    )
    return aoi_mask, aoi_area_ha


def _read_and_align_pair(
    from_path: Path,
    to_path: Path,
) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
    with rasterio.open(from_path) as src_f:
        arr_f = src_f.read(1).astype(np.float32)
        f_nodata = src_f.nodata
        if f_nodata is not None and np.isfinite(f_nodata):
            arr_f = np.where(arr_f == f_nodata, np.nan, arr_f)
        arr_f = np.where((arr_f < -1.0) | (arr_f > 1.0), np.nan, arr_f)
        ref_shape = src_f.shape
        ref_transform = src_f.transform
        ref_crs = str(src_f.crs)
        ref_profile = dict(src_f.profile)

    with rasterio.open(to_path) as src_t:
        t_nodata = src_t.nodata
        if str(src_t.crs) == ref_crs and src_t.shape == ref_shape and src_t.transform == ref_transform:
            arr_t = src_t.read(1).astype(np.float32)
            if t_nodata is not None and np.isfinite(t_nodata):
                arr_t = np.where(arr_t == t_nodata, np.nan, arr_t)
        else:
            arr_t = np.full(ref_shape, np.nan, dtype=np.float32)
            raw_t = src_t.read(1).astype(np.float32)
            if t_nodata is not None and np.isfinite(t_nodata):
                raw_t = np.where(raw_t == t_nodata, np.nan, raw_t)
            reproject(
                source=raw_t,
                destination=arr_t,
                src_transform=src_t.transform,
                src_crs=src_t.crs,
                dst_transform=ref_transform,
                dst_crs=ref_crs,
                src_nodata=np.nan,
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
        arr_t = np.where((arr_t < -1.0) | (arr_t > 1.0), np.nan, arr_t)

    return arr_f, arr_t, ref_profile


def _compute_index_stats_and_distribution(
    arr_from: np.ndarray,
    arr_to: np.ndarray,
    aoi_mask: np.ndarray,
    aoi_area_ha: float,
    tolerance: float = DEFAULT_TOLERANCE,
) -> Tuple[np.ndarray, Dict[str, Any], Dict[str, Any]]:
    aoi_px = max(1, int(aoi_mask.sum()))
    pixel_area_ha = aoi_area_ha / aoi_px
    valid = np.isfinite(arr_from) & np.isfinite(arr_to) & aoi_mask
    delta = np.where(valid, arr_to - arr_from, NODATA_VALUE).astype(np.float32)

    valid_px = int(valid.sum())
    excl_px = max(0, aoi_px - valid_px)
    valid_area_ha = round(valid_px * pixel_area_ha, 2)
    excl_area_ha = round(excl_px * pixel_area_ha, 2)
    valid_pct = round(100.0 * valid_px / aoi_px, 2)

    if valid_px == 0:
        stats = {
            "baseline_mean": None,
            "comparative_mean": None,
            "mean_difference": None,
            "baseline_median": None,
            "comparative_median": None,
            "median_difference": None,
            "std_dev": None,
            "min": None,
            "max": None,
            "p05": None,
            "p25": None,
            "p75": None,
            "p95": None,
            "common_valid_pixels": 0,
            "common_valid_area_ha": 0.0,
            "common_valid_pct": 0.0,
            "excluded_pixels": excl_px,
            "excluded_area_ha": excl_area_ha,
            "aoi_pixels": aoi_px,
            "aoi_area_ha": round(aoi_area_ha, 2),
        }
        dist = {
            "tolerance": tolerance,
            "increased": {"pixels": 0, "area_ha": 0.0, "pct": 0.0},
            "relatively_stable": {"pixels": 0, "area_ha": 0.0, "pct": 0.0},
            "decreased": {"pixels": 0, "area_ha": 0.0, "pct": 0.0},
        }
        return delta, stats, dist

    vf = arr_from[valid].astype(np.float64)
    vt = arr_to[valid].astype(np.float64)
    vd = delta[valid].astype(np.float64)

    stats = {
        "baseline_mean": round(float(np.mean(vf)), 4),
        "comparative_mean": round(float(np.mean(vt)), 4),
        "mean_difference": round(float(np.mean(vd)), 4),
        "baseline_median": round(float(np.median(vf)), 4),
        "comparative_median": round(float(np.median(vt)), 4),
        "median_difference": round(float(np.median(vd)), 4),
        "std_dev": round(float(np.std(vd)), 4),
        "min": round(float(np.min(vd)), 4),
        "max": round(float(np.max(vd)), 4),
        "p05": round(float(np.percentile(vd, 5)), 4),
        "p25": round(float(np.percentile(vd, 25)), 4),
        "p75": round(float(np.percentile(vd, 75)), 4),
        "p95": round(float(np.percentile(vd, 95)), 4),
        "common_valid_pixels": valid_px,
        "common_valid_area_ha": valid_area_ha,
        "common_valid_pct": valid_pct,
        "excluded_pixels": excl_px,
        "excluded_area_ha": excl_area_ha,
        "aoi_pixels": aoi_px,
        "aoi_area_ha": round(aoi_area_ha, 2),
    }

    inc_px = int((vd > tolerance).sum())
    dec_px = int((vd < -tolerance).sum())
    stb_px = valid_px - inc_px - dec_px

    pct_inc = round(100.0 * inc_px / valid_px, 2)
    pct_dec = round(100.0 * dec_px / valid_px, 2)
    pct_stb = round(max(0.0, 100.0 - pct_inc - pct_dec), 2)

    dist = {
        "tolerance": tolerance,
        "increased": {
            "pixels": inc_px,
            "area_ha": round(inc_px * pixel_area_ha, 2),
            "pct": pct_inc,
        },
        "relatively_stable": {
            "pixels": stb_px,
            "area_ha": round(stb_px * pixel_area_ha, 2),
            "pct": pct_stb,
        },
        "decreased": {
            "pixels": dec_px,
            "area_ha": round(dec_px * pixel_area_ha, 2),
            "pct": pct_dec,
        },
    }
    return delta, stats, dist


def _atomic_write_tif(path: Path, arr: np.ndarray, profile: Dict[str, Any], nodata: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.tif")
    prof = dict(profile)
    prof.update({"count": 1, "dtype": "float32", "nodata": nodata, "compress": "deflate"})
    with rasterio.open(tmp, "w", **prof) as dst:
        dst.write(arr.astype(np.float32), 1)
    os.replace(tmp, path)


def _compute_single_obs_summary(path: Path, aoi_mask: np.ndarray, ref_shape: Tuple[int, int], ref_transform, ref_crs: str) -> Dict[str, Any]:
    with rasterio.open(path) as src:
        nd = src.nodata
        if str(src.crs) == ref_crs and src.shape == ref_shape and src.transform == ref_transform:
            arr = src.read(1).astype(np.float32)
            if nd is not None and np.isfinite(nd):
                arr = np.where(arr == nd, np.nan, arr)
        else:
            arr = np.full(ref_shape, np.nan, dtype=np.float32)
            raw = src.read(1).astype(np.float32)
            if nd is not None and np.isfinite(nd):
                raw = np.where(raw == nd, np.nan, raw)
            reproject(
                source=raw,
                destination=arr,
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=ref_transform,
                dst_crs=ref_crs,
                src_nodata=np.nan,
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
    arr = np.where((arr < -1.0) | (arr > 1.0), np.nan, arr)
    m = np.isfinite(arr) & aoi_mask
    aoi_px = max(1, int(aoi_mask.sum()))
    if not np.any(m):
        return {"mean": None, "median": None, "valid_pct": 0.0}
    vals = arr[m].astype(np.float64)
    return {
        "mean": round(float(np.mean(vals)), 4),
        "median": round(float(np.median(vals)), 4),
        "valid_pct": round(100.0 * int(m.sum()) / aoi_px, 2),
    }


def _build_plain_language_summary(
    village_name: str,
    from_obs: Dict[str, Any],
    to_obs: Dict[str, Any],
    ndvi_stats: Dict[str, Any],
    ndvi_dist: Dict[str, Any],
    ndwi_stats: Dict[str, Any],
    ndwi_dist: Dict[str, Any],
    days_between: int,
    different_seasons: bool,
) -> Dict[str, Any]:
    b_ndvi = ndvi_stats.get("baseline_mean")
    c_ndvi = ndvi_stats.get("comparative_mean")
    b_ndwi = ndwi_stats.get("baseline_mean")
    c_ndwi = ndwi_stats.get("comparative_mean")
    cov_area = ndvi_stats.get("common_valid_area_ha", 0.0)
    cov_pct = ndvi_stats.get("common_valid_pct", 0.0)

    if b_ndvi is None or c_ndvi is None:
        text = (
            f"No overlapping valid satellite pixels were available inside {village_name} "
            f"between {from_obs['display_date']} and {to_obs['display_date']}."
        )
    else:
        veg_dir = "increased" if c_ndvi >= b_ndvi else "decreased"
        wat_dir = "increased" if (c_ndwi or 0) >= (b_ndwi or 0) else "decreased"
        text = (
            f"Between {from_obs['display_date']} and {to_obs['display_date']} ({days_between} days), "
            f"the average vegetation index (NDVI) in {village_name} {veg_dir} from {b_ndvi:.3f} to {c_ndvi:.3f}. "
            f"Approximately {ndvi_dist['increased']['pct']:.1f}% of the comparable area showed an increase (> +0.05), "
            f"{ndvi_dist['relatively_stable']['pct']:.1f}% remained relatively stable, and "
            f"{ndvi_dist['decreased']['pct']:.1f}% showed a decrease (< -0.05). "
            f"Over the same comparable area, the average water-sensitive index (NDWI) {wat_dir} from "
            f"{b_ndwi:.3f} to {c_ndwi:.3f}. The comparison covers {cov_area:.2f} ha ({cov_pct:.1f}% of the monitoring boundary)."
        )

    caveats = [
        "Spectral index differences reflect surface reflectance changes between two observation dates and do not establish environmental improvement, degradation, deforestation, drought, or groundwater volume change.",
    ]
    if different_seasons:
        caveats.append(
            f"Different seasons compared ({from_obs['season_label']} vs {to_obs['season_label']}): observed differences may reflect normal seasonal crop cycles or phenology."
        )
    if cov_pct < 90.0:
        caveats.append(
            f"Incomplete spatial coverage ({cov_pct:.1f}% common valid pixels): clouded or uncovered pixels are excluded from all statistics."
        )
    return {"summary_text": text, "caveats": caveats}


def _enforce_cache_limit(cache_root: Path) -> None:
    if not cache_root.exists():
        return
    dirs = [d for d in cache_root.iterdir() if d.is_dir()]
    if len(dirs) > MAX_CACHE_DIRS:
        dirs.sort(key=lambda d: d.stat().st_mtime)
        for old in dirs[: len(dirs) - MAX_CACHE_DIRS]:
            for f in old.rglob("*"):
                if f.is_file():
                    f.unlink(missing_ok=True)
            for sub in sorted(old.rglob("*"), reverse=True):
                if sub.is_dir():
                    sub.rmdir()
            old.rmdir()


def compare_village_observations(
    village_id: int,
    from_obs_id: str,
    to_obs_id: str,
    media_root: Optional[str] = None,
    tolerance: float = DEFAULT_TOLERANCE,
) -> Dict[str, Any]:
    if not from_obs_id or not to_obs_id:
        raise InvalidComparisonRequestError("Both from_obs and to_obs are required.")
    if from_obs_id == to_obs_id:
        raise InvalidComparisonRequestError("From Date and To Date observations must be different.")

    inv = get_village_sentinel2_observations(village_id, media_root=media_root)
    obs_map = {o["observation_id"]: o for o in inv["observations"]}
    if from_obs_id not in obs_map or to_obs_id not in obs_map:
        raise InvalidComparisonRequestError("Selected observation ID was not found for this village.")

    from_obs = obs_map[from_obs_id]
    to_obs = obs_map[to_obs_id]
    d_from = datetime.date.fromisoformat(from_obs["acquisition_date"])
    d_to = datetime.date.fromisoformat(to_obs["acquisition_date"])
    if d_from >= d_to:
        raise InvalidComparisonRequestError("From Date must strictly precede To Date.")

    if not from_obs["analysis_ready"] or not to_obs["analysis_ready"]:
        raise ObservationUnavailableError(
            "One or both selected observations lack locally available NDVI/NDWI GeoTIFF rasters."
        )

    ndvi_f_path = Path(from_obs["_ndvi_path"])
    ndwi_f_path = Path(from_obs["_ndwi_path"])
    ndvi_t_path = Path(to_obs["_ndvi_path"])
    ndwi_t_path = Path(to_obs["_ndwi_path"])

    sig_src = "|".join([
        _file_sha256_short(ndvi_f_path),
        _file_sha256_short(ndwi_f_path),
        _file_sha256_short(ndvi_t_path),
        _file_sha256_short(ndwi_t_path),
        str(tolerance),
    ])
    pair_key = f"v{village_id}_{from_obs_id}__to__{to_obs_id}_{hashlib.sha256(sig_src.encode()).hexdigest()[:10]}"
    cache_dir = _get_comparison_cache_root(media_root) / pair_key
    result_json_path = cache_dir / "comparison_result.json"

    if result_json_path.is_file():
        return json.loads(result_json_path.read_text(encoding="utf-8"))

    village = Village.objects.get(pk=village_id)
    ndvi_f, ndvi_t, ref_profile = _read_and_align_pair(ndvi_f_path, ndvi_t_path)
    ndwi_f, ndwi_t, _ = _read_and_align_pair(ndwi_f_path, ndwi_t_path)

    ref_shape = (ref_profile["height"], ref_profile["width"])
    if max(ref_shape) > MAX_COMPARE_DIM:
        raise InvalidComparisonRequestError("Comparison raster exceeds safe dimension limit.")

    aoi_mask, aoi_area_ha = _compute_aoi_geometry_and_area(
        village, str(ref_profile["crs"]), ref_shape, ref_profile["transform"]
    )

    d_ndvi, ndvi_stats, ndvi_dist = _compute_index_stats_and_distribution(
        ndvi_f, ndvi_t, aoi_mask, aoi_area_ha, tolerance=tolerance
    )
    d_ndwi, ndwi_stats, ndwi_dist = _compute_index_stats_and_distribution(
        ndwi_f, ndwi_t, aoi_mask, aoi_area_ha, tolerance=tolerance
    )

    # Clip before/after rasters to common valid mask for consistent Before/After/Difference maps
    common_ndvi = np.isfinite(ndvi_f) & np.isfinite(ndvi_t) & aoi_mask
    common_ndwi = np.isfinite(ndwi_f) & np.isfinite(ndwi_t) & aoi_mask
    ndvi_f_clip = np.where(common_ndvi, ndvi_f, NODATA_VALUE).astype(np.float32)
    ndvi_t_clip = np.where(common_ndvi, ndvi_t, NODATA_VALUE).astype(np.float32)
    ndwi_f_clip = np.where(common_ndwi, ndwi_f, NODATA_VALUE).astype(np.float32)
    ndwi_t_clip = np.where(common_ndwi, ndwi_t, NODATA_VALUE).astype(np.float32)

    with _CACHE_LOCK:
        _atomic_write_tif(cache_dir / "ndvi_before.tif", ndvi_f_clip, ref_profile, NODATA_VALUE)
        _atomic_write_tif(cache_dir / "ndvi_after.tif", ndvi_t_clip, ref_profile, NODATA_VALUE)
        _atomic_write_tif(cache_dir / "ndvi_difference.tif", d_ndvi, ref_profile, NODATA_VALUE)
        _atomic_write_tif(cache_dir / "ndwi_before.tif", ndwi_f_clip, ref_profile, NODATA_VALUE)
        _atomic_write_tif(cache_dir / "ndwi_after.tif", ndwi_t_clip, ref_profile, NODATA_VALUE)
        _atomic_write_tif(cache_dir / "ndwi_difference.tif", d_ndwi, ref_profile, NODATA_VALUE)

    # Temporal trend series across all eligible observations in [from_date, to_date]
    trend_series = []
    for o in inv["observations"]:
        od = datetime.date.fromisoformat(o["acquisition_date"])
        if not (d_from <= od <= d_to):
            continue
        if not o["analysis_ready"]:
            trend_series.append({
                "observation_id": o["observation_id"],
                "acquisition_date": o["acquisition_date"],
                "display_date": o["display_date"],
                "scene_id": o["scene_id"],
                "source_label": o["source_label"],
                "analysis_ready": False,
                "mean_ndvi": None,
                "median_ndvi": None,
                "mean_ndwi": None,
                "median_ndwi": None,
                "valid_coverage_pct": 0.0,
                "is_from": o["observation_id"] == from_obs_id,
                "is_to": o["observation_id"] == to_obs_id,
            })
            continue
        s_ndvi = _compute_single_obs_summary(Path(o["_ndvi_path"]), aoi_mask, ref_shape, ref_profile["transform"], str(ref_profile["crs"]))
        s_ndwi = _compute_single_obs_summary(Path(o["_ndwi_path"]), aoi_mask, ref_shape, ref_profile["transform"], str(ref_profile["crs"]))
        trend_series.append({
            "observation_id": o["observation_id"],
            "acquisition_date": o["acquisition_date"],
            "display_date": o["display_date"],
            "scene_id": o["scene_id"],
            "source_label": o["source_label"],
            "analysis_ready": True,
            "mean_ndvi": s_ndvi["mean"],
            "median_ndvi": s_ndvi["median"],
            "mean_ndwi": s_ndwi["mean"],
            "median_ndwi": s_ndwi["median"],
            "valid_coverage_pct": s_ndvi["valid_pct"],
            "is_from": o["observation_id"] == from_obs_id,
            "is_to": o["observation_id"] == to_obs_id,
        })

    days_between = (d_to - d_from).days
    different_seasons = from_obs["season"] != to_obs["season"]
    summary_obj = _build_plain_language_summary(
        village.name, from_obs, to_obs, ndvi_stats, ndvi_dist, ndwi_stats, ndwi_dist, days_between, different_seasons
    )

    payload = {
        "cache_key": pair_key,
        "village": {
            "id": village.id,
            "name": village.name,
            "district": village.district,
            "state": village.state,
            "monitoring_area_category": village.monitoring_area_category,
            "registry_status": village.registry_status,
            "boundary_source": village.boundary_source,
            "area_crs": "EPSG:6933",
        },
        "from_observation": _sanitize_observations([from_obs])[0],
        "to_observation": _sanitize_observations([to_obs])[0],
        "days_between": days_between,
        "different_seasons": different_seasons,
        "insufficient_coverage": (ndvi_stats["common_valid_pct"] or 0.0) < 90.0,
        "indices": {
            "ndvi": {"statistics": ndvi_stats, "distribution": ndvi_dist},
            "ndwi": {"statistics": ndwi_stats, "distribution": ndwi_dist},
        },
        "temporal_trend": trend_series,
        "summary": summary_obj,
        "methodology": {
            "ndvi_formula": "(NIR - Red) / (NIR + Red)",
            "ndwi_formula": "(Green - NIR) / (Green + NIR)",
            "difference_formula": "Index(To Date) - Index(From Date)",
            "area_projection": "EPSG:6933",
            "change_tolerance": tolerance,
            "common_pixel_mask": "Intersection of finite, in-range pixels inside the authoritative boundary across both dates.",
        },
    }

    with _CACHE_LOCK:
        cache_dir.mkdir(parents=True, exist_ok=True)
        result_json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        _enforce_cache_limit(_get_comparison_cache_root(media_root))

    return payload


def _colorize_value_array(
    arr: np.ndarray,
    valid: np.ndarray,
    index_type: str,
    mode: str,
    opacity: float,
    highlight: Optional[str] = None,
    tolerance: float = DEFAULT_TOLERANCE,
) -> np.ndarray:
    h, w = arr.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    alpha_val = int(round(255.0 * opacity))

    if mode == "difference":
        min_v, max_v = (-0.70, 0.70) if index_type == "ndvi" else (-0.50, 0.50)
        neg_rgb = np.array([180, 83, 9], dtype=np.float32) if index_type == "ndvi" else np.array([194, 65, 12], dtype=np.float32)
        neu_rgb = np.array([245, 245, 244], dtype=np.float32)
        pos_rgb = np.array([21, 128, 61], dtype=np.float32) if index_type == "ndvi" else np.array([3, 105, 161], dtype=np.float32)

        clipped = np.clip(arr, min_v, max_v)
        neg_m = valid & (clipped < 0)
        pos_m = valid & (clipped >= 0)
        if np.any(neg_m):
            t = np.abs(clipped[neg_m]) / abs(min_v)
            rgba[neg_m, :3] = np.clip(np.rint(neu_rgb + t[:, None] * (neg_rgb - neu_rgb)), 0, 255).astype(np.uint8)
        if np.any(pos_m):
            t = clipped[pos_m] / max_v
            rgba[pos_m, :3] = np.clip(np.rint(neu_rgb + t[:, None] * (pos_rgb - neu_rgb)), 0, 255).astype(np.uint8)

        rgba[valid, 3] = alpha_val
        if highlight in ("increased", "relatively_stable", "decreased"):
            if highlight == "increased":
                hl = valid & (arr > tolerance)
            elif highlight == "decreased":
                hl = valid & (arr < -tolerance)
            else:
                hl = valid & (arr >= -tolerance) & (arr <= tolerance)
            dim = valid & (~hl)
            rgba[dim, 3] = int(round(alpha_val * 0.20))
    else:
        # Consistent Before/After sequential scale
        min_v, max_v = (-0.20, 0.85) if index_type == "ndvi" else (-0.60, 0.60)
        low_rgb = np.array([217, 119, 6], dtype=np.float32) if index_type == "ndvi" else np.array([180, 83, 9], dtype=np.float32)
        mid_rgb = np.array([245, 245, 244], dtype=np.float32)
        high_rgb = np.array([21, 128, 61], dtype=np.float32) if index_type == "ndvi" else np.array([3, 105, 161], dtype=np.float32)

        t_norm = np.clip((arr - min_v) / (max_v - min_v), 0.0, 1.0)
        low_m = valid & (t_norm < 0.5)
        high_m = valid & (t_norm >= 0.5)
        if np.any(low_m):
            u = t_norm[low_m] * 2.0
            rgba[low_m, :3] = np.clip(np.rint(low_rgb + u[:, None] * (mid_rgb - low_rgb)), 0, 255).astype(np.uint8)
        if np.any(high_m):
            u = (t_norm[high_m] - 0.5) * 2.0
            rgba[high_m, :3] = np.clip(np.rint(mid_rgb + u[:, None] * (high_rgb - mid_rgb)), 0, 255).astype(np.uint8)
        rgba[valid, 3] = alpha_val

    return rgba


def render_comparison_layer_png(
    village_id: int,
    from_obs_id: str,
    to_obs_id: str,
    index_type: str = "ndvi",
    mode: str = "difference",
    opacity: float = 0.85,
    highlight: Optional[str] = None,
    media_root: Optional[str] = None,
) -> Dict[str, Any]:
    if index_type not in ("ndvi", "ndwi"):
        raise InvalidComparisonRequestError("index must be 'ndvi' or 'ndwi'.")
    if mode not in ("before", "after", "difference"):
        raise InvalidComparisonRequestError("mode must be 'before', 'after', or 'difference'.")

    comp = compare_village_observations(village_id, from_obs_id, to_obs_id, media_root=media_root)
    cache_dir = _get_comparison_cache_root(media_root) / comp["cache_key"]
    tif_path = cache_dir / f"{index_type}_{mode}.tif"
    if not tif_path.is_file():
        raise ObservationUnavailableError("Comparison raster not found.")

    with rasterio.open(tif_path) as src:
        dst_crs = "EPSG:3857"
        dst_transform, dst_w, dst_h = calculate_default_transform(
            src.crs, dst_crs, src.width, src.height, *src.bounds
        )
        warped = np.full((dst_h, dst_w), NODATA_VALUE, dtype=np.float32)
        reproject(
            source=rasterio.band(src, 1),
            destination=warped,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=NODATA_VALUE,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            dst_nodata=NODATA_VALUE,
            resampling=Resampling.nearest,
        )
        tx = Transformer.from_crs(dst_crs, "EPSG:4326", always_xy=True)
        b_left, b_bottom, b_right, b_top = rasterio.transform.array_bounds(dst_h, dst_w, dst_transform)
        west, south = tx.transform(b_left, b_bottom)
        east, north = tx.transform(b_right, b_top)

    valid = np.isfinite(warped) & (warped != NODATA_VALUE)
    rgba = _colorize_value_array(warped, valid, index_type, mode, opacity, highlight=highlight)
    buf = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")
    return {
        "png_bytes": buf.getvalue(),
        "bounds_wgs84": [[round(south, 6), round(west, 6)], [round(north, 6), round(east, 6)]],
        "valid_pixels": int(valid.sum()),
        "width": dst_w,
        "height": dst_h,
    }


def probe_comparison_pixel(
    village_id: int,
    from_obs_id: str,
    to_obs_id: str,
    index_type: str,
    latitude: float,
    longitude: float,
    media_root: Optional[str] = None,
) -> Dict[str, Any]:
    if index_type not in ("ndvi", "ndwi"):
        raise InvalidComparisonRequestError("index must be 'ndvi' or 'ndwi'.")
    comp = compare_village_observations(village_id, from_obs_id, to_obs_id, media_root=media_root)
    cache_dir = _get_comparison_cache_root(media_root) / comp["cache_key"]

    def _sample(path: Path) -> Optional[float]:
        with rasterio.open(path) as src:
            tx = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
            xn, yn = tx.transform(longitude, latitude)
            r, c = src.index(xn, yn)
            if r < 0 or r >= src.height or c < 0 or c >= src.width:
                return None
            val = float(src.read(1, window=rasterio.windows.Window(c, r, 1, 1))[0, 0])
            if not math.isfinite(val) or val == NODATA_VALUE:
                return None
            return round(val, 4)

    vb = _sample(cache_dir / f"{index_type}_before.tif")
    va = _sample(cache_dir / f"{index_type}_after.tif")
    vd = _sample(cache_dir / f"{index_type}_difference.tif")

    if vd is None:
        cat = "Invalid / Excluded"
        valid = False
    elif vd > DEFAULT_TOLERANCE:
        cat = "Increased"
        valid = True
    elif vd < -DEFAULT_TOLERANCE:
        cat = "Decreased"
        valid = True
    else:
        cat = "Relatively Stable"
        valid = True

    return {
        "village_id": village_id,
        "index": index_type,
        "latitude": round(latitude, 6),
        "longitude": round(longitude, 6),
        "baseline_value": vb,
        "comparative_value": va,
        "difference": vd,
        "change_category": cat,
        "valid": valid,
    }


def export_comparison_csv(comp: Dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "village_id", "village_name", "state", "district", "monitoring_area_category",
        "from_date", "from_scene_id", "to_date", "to_scene_id", "days_between",
        "index", "baseline_mean", "comparative_mean", "mean_difference",
        "baseline_median", "comparative_median", "median_difference", "std_dev",
        "min", "max", "p05", "p25", "p75", "p95",
        "common_valid_pixels", "common_valid_area_ha", "common_valid_pct", "excluded_area_ha",
        "increased_pct", "increased_area_ha", "relatively_stable_pct", "relatively_stable_area_ha",
        "decreased_pct", "decreased_area_ha", "area_crs", "tolerance",
    ])
    v = comp["village"]
    f_obs = comp["from_observation"]
    t_obs = comp["to_observation"]
    for idx_name in ("ndvi", "ndwi"):
        st = comp["indices"][idx_name]["statistics"]
        ds = comp["indices"][idx_name]["distribution"]
        w.writerow([
            v["id"], v["name"], v["state"], v["district"], v["monitoring_area_category"],
            f_obs["acquisition_date"], f_obs["scene_id"], t_obs["acquisition_date"], t_obs["scene_id"], comp["days_between"],
            idx_name.upper(), st["baseline_mean"], st["comparative_mean"], st["mean_difference"],
            st["baseline_median"], st["comparative_median"], st["median_difference"], st["std_dev"],
            st["min"], st["max"], st["p05"], st["p25"], st["p75"], st["p95"],
            st["common_valid_pixels"], st["common_valid_area_ha"], st["common_valid_pct"], st["excluded_area_ha"],
            ds["increased"]["pct"], ds["increased"]["area_ha"],
            ds["relatively_stable"]["pct"], ds["relatively_stable"]["area_ha"],
            ds["decreased"]["pct"], ds["decreased"]["area_ha"],
            comp["methodology"]["area_projection"], ds["tolerance"],
        ])
    return buf.getvalue()
