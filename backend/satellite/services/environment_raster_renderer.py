"""
Read-only, boundary-clipped environmental raster renderer for Environment Analytics.

Renders single-period Sentinel-2 (NDVI, NDWI), Sentinel-1 RTC (VV, VH in dB),
and exploratory Land Cover (LULC) GeoTIFFs as transparent RGBA PNG overlays
in EPSG:3857 clipped strictly to the village's mapped PostGIS geometry.

Design guarantees:
- Original source GeoTIFFs are never modified.
- Village Polygon / MultiPolygon geometries (including interior holes) are
  transformed from EPSG:4326 into the source raster CRS before masking.
- Pixels outside the polygon, inside polygon holes, or marked NoData/NaN are
  rendered fully transparent (alpha = 0).
- Reprojection to EPSG:3857 uses nearest-neighbour resampling with explicit
  src_nodata / dst_nodata to preserve crisp class labels and boundary edges.
"""

from __future__ import annotations

import io
import json
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from pyproj import Transformer
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import array_bounds
from rasterio.warp import Resampling, calculate_default_transform, reproject
from shapely.geometry import shape
from shapely.ops import transform as shapely_transform

from django.conf import settings

from ml.model_registry import get_model_spec, resolve_village_model_raster
from satellite.models import SatelliteScene, SpectralIndex
from villages.models import Village
from villages.views import LULC_COLOR_PALETTE

RENDERING_CRS = "EPSG:3857"
FLOAT_NODATA = -9999.0
UINT8_NODATA = 255
DEFAULT_OPACITY = 0.85
MAX_OUTPUT_DIMENSION = 4096
MAX_CACHE_ENTRIES = 128

SUPPORTED_ENV_LAYERS = ("ndvi", "ndwi", "sar_vv", "sar_vh", "lulc")

# Scientific display ranges & colour stops (normalized t in [0, 1] -> RGB)
LAYER_SPECS: Dict[str, Dict[str, Any]] = {
    "ndvi": {
        "label": "Vegetation — NDVI",
        "unit": "index",
        "vmin": -0.2,
        "vmax": 0.9,
        "stops": [
            (0.00, (140, 81, 10)),    # #8c510a brown (water / bare)
            (0.22, (223, 194, 125)),  # #dfc27d tan (bare / sparse)
            (0.45, (246, 232, 195)),  # #f6e8c3 light neutral
            (0.72, (166, 217, 106)),  # #a6d96a moderate green
            (1.00, (26, 150, 65)),    # #1a9641 deep green
        ],
    },
    "ndwi": {
        "label": "Surface Water — NDWI",
        "unit": "index",
        "vmin": -0.8,
        "vmax": 0.5,
        "stops": [
            (0.00, (166, 97, 26)),    # #a6611a dry land / vegetation
            (0.35, (223, 194, 125)),  # #dfc27d dry soil
            (0.62, (245, 245, 245)),  # #f5f5f5 transitional (near 0)
            (0.82, (128, 205, 193)),  # #80cdc1 moist / shallow water
            (1.00, (1, 133, 113)),    # #018571 open surface water
        ],
    },
    "sar_vv": {
        "label": "Radar — VV",
        "unit": "dB",
        "vmin": -22.0,
        "vmax": 0.0,
        "stops": [
            (0.00, (17, 24, 39)),     # #111827 smooth water / very low backscatter
            (0.35, (55, 65, 81)),     # #374151 low-mid backscatter
            (0.70, (156, 163, 175)),  # #9ca3af mid-high backscatter
            (1.00, (243, 244, 246)),  # #f3f4f6 strong urban / rough backscatter
        ],
    },
    "sar_vh": {
        "label": "Radar — VH",
        "unit": "dB",
        "vmin": -28.0,
        "vmax": -6.0,
        "stops": [
            (0.00, (30, 27, 75)),     # #1e1b4b low volume scattering
            (0.40, (67, 56, 202)),    # #4338ca moderate scattering
            (0.75, (129, 140, 248)),  # #818cf8 vegetation canopy scattering
            (1.00, (224, 231, 255)),  # #e0e7ff dense canopy / strong volume scatter
        ],
    },
    "lulc": {
        "label": "Land Cover (ML Exploratory)",
        "unit": "class",
        "vmin": None,
        "vmax": None,
        "stops": None,
    },
}

_CACHE_LOCK = threading.Lock()
_RENDER_CACHE: "OrderedDict[Tuple[Any, ...], RenderedEnvironmentMap]" = OrderedDict()


class EnvironmentRasterError(RuntimeError):
    """Base error for environment raster rendering."""


class EnvironmentLayerUnavailableError(EnvironmentRasterError):
    """Raised when a requested village or layer has no valid raster on disk."""


class InvalidEnvironmentModelError(EnvironmentRasterError):
    """Raised when an unknown or invalid classification model_id is requested."""


@dataclass(frozen=True)
class RenderedEnvironmentMap:
    village_id: int
    village_name: str
    layer_id: str
    png_bytes: bytes
    bounds_wgs84_leaflet: List[List[float]]
    width: int
    height: int
    source_crs: str
    rendering_crs: str
    observation_date: Optional[str]
    scene_id: Optional[str]
    unit: str
    display_min: Optional[float]
    display_max: Optional[float] = None
    stats: Optional[Dict[str, Any]] = None
    source_path: Optional[str] = None
    model_id: Optional[str] = None
    display_max: Optional[float]
    stats: Dict[str, Any]
    source_path: str


def clear_environment_render_cache() -> None:
    with _CACHE_LOCK:
        _RENDER_CACHE.clear()


def _safe_media_path(path: Path) -> Path:
    media_root = Path(settings.MEDIA_ROOT).resolve()
    resolved = path.resolve()
    try:
        resolved.relative_to(media_root)
    except ValueError as exc:
        raise EnvironmentRasterError(f"Raster path escapes MEDIA_ROOT: {resolved}") from exc
    return resolved


def _transform_geojson_to_crs(geojson_dict: Dict[str, Any], target_crs) -> Any:
    geom_wgs84 = shape(geojson_dict)
    transformer = Transformer.from_crs("EPSG:4326", target_crs, always_xy=True)
    return shapely_transform(transformer.transform, geom_wgs84)


def _interpolate_rgb(
    arr: np.ndarray,
    valid_mask: np.ndarray,
    vmin: float,
    vmax: float,
    stops: List[Tuple[float, Tuple[int, int, int]]],
    opacity: float,
) -> np.ndarray:
    rgba = np.zeros((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
    if not np.any(valid_mask):
        return rgba

    vals = arr[valid_mask]
    norm = np.clip((vals - vmin) / (vmax - vmin), 0.0, 1.0)
    xp = np.array([s[0] for s in stops], dtype=np.float32)
    r = np.interp(norm, xp, [s[1][0] for s in stops]).astype(np.uint8)
    g = np.interp(norm, xp, [s[1][1] for s in stops]).astype(np.uint8)
    b = np.interp(norm, xp, [s[1][2] for s in stops]).astype(np.uint8)
    alpha = int(round(max(0.0, min(1.0, opacity)) * 255))

    rgba[valid_mask, 0] = r
    rgba[valid_mask, 1] = g
    rgba[valid_mask, 2] = b
    rgba[valid_mask, 3] = alpha
    return rgba


def _colorize_lulc(
    arr: np.ndarray,
    valid_mask: np.ndarray,
    opacity: float,
    highlight_class_id: Optional[int] = None,
) -> np.ndarray:
    rgba = np.zeros((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
    if not np.any(valid_mask):
        return rgba
    alpha_scale = max(0.0, min(1.0, opacity))
    for class_val, color in LULC_COLOR_PALETTE.items():
        if class_val == 0:
            continue
        cls_mask = valid_mask & (arr == class_val)
        if np.any(cls_mask):
            dim_factor = 1.0 if (highlight_class_id is None or class_val == highlight_class_id) else 0.14
            rgba[cls_mask, 0] = color[0]
            rgba[cls_mask, 1] = color[1]
            rgba[cls_mask, 2] = color[2]
            rgba[cls_mask, 3] = int(round(color[3] * alpha_scale * dim_factor))
    return rgba


def _compute_masked_stats(
    arr: np.ndarray,
    valid_in_aoi: np.ndarray,
    inside_aoi: np.ndarray,
    is_categorical: bool,
) -> Dict[str, Any]:
    aoi_px = int(np.sum(inside_aoi))
    valid_px = int(np.sum(valid_in_aoi))
    coverage_pct = round((valid_px / aoi_px) * 100.0, 2) if aoi_px > 0 else None

    if is_categorical or valid_px == 0:
        return {
            "mean": None,
            "median": None,
            "min": None,
            "max": None,
            "std": None,
            "valid_pixel_count": valid_px,
            "aoi_pixel_count": aoi_px,
            "coverage_pct": coverage_pct,
        }

    vals = arr[valid_in_aoi].astype(np.float64)
    return {
        "mean": round(float(np.mean(vals)), 4),
        "median": round(float(np.median(vals)), 4),
        "min": round(float(np.min(vals)), 4),
        "max": round(float(np.max(vals)), 4),
        "std": round(float(np.std(vals)), 4),
        "valid_pixel_count": valid_px,
        "aoi_pixel_count": aoi_px,
        "coverage_pct": coverage_pct,
    }


def resolve_environment_raster_source(
    village: Village,
    layer_id: str,
    scene_id: Optional[str] = None,
    model_id: Optional[str] = None,
) -> Tuple[Optional[Path], Optional[str], Optional[str]]:
    """
    Resolve (raster_path, observation_date_iso, scene_identifier) for a village + layer.
    Returns (None, None, None) if genuinely unavailable.
    """
    media_root = Path(settings.MEDIA_ROOT)

    if layer_id in ("ndvi", "ndwi"):
        idx_type = layer_id.upper()
        qs = SpectralIndex.objects.select_related("scene").filter(
            scene__village=village,
            index_type=idx_type,
        )
        if scene_id:
            qs = qs.filter(scene_id=scene_id)
        rec = qs.order_by("-scene__acquisition_date").first()
        if not rec or not rec.file_path:
            # Expanded monitoring_100_villages fallback (manifest-backed)
            exp_dir = media_root / "monitoring_100_villages" / f"village_{village.id}"
            exp_idx = exp_dir / "s2" / f"{idx_type}.tif"
            if (exp_dir / "acquisition_meta.json").is_file() and exp_idx.is_file():
                meta = json.loads((exp_dir / "acquisition_meta.json").read_text(encoding="utf-8"))
                return _safe_media_path(exp_idx), meta.get("s2_date") or None, f"s2_{village.id}"
            return None, None, None
        candidate = _safe_media_path(media_root / rec.file_path)
        if not candidate.is_file():
            return None, None, None
        obs_date = (
            rec.scene.acquisition_date.date().isoformat()
            if rec.scene and rec.scene.acquisition_date
            else None
        )
        return candidate, obs_date, rec.scene.scene_id if rec.scene else None

    if layer_id in ("sar_vv", "sar_vh"):
        tif_name = "VV_db.tif" if layer_id == "sar_vv" else "VH_db.tif"
        qs = SatelliteScene.objects.filter(
            village=village,
            collection__icontains="sentinel-1",
        )
        if scene_id:
            qs = qs.filter(id=scene_id)
        for scene in qs.order_by("-acquisition_date"):
            candidate = media_root / "satellite" / "sar" / f"village_{village.id}" / scene.scene_id / tif_name
            if candidate.is_file():
                obs_date = scene.acquisition_date.date().isoformat() if scene.acquisition_date else None
                return _safe_media_path(candidate), obs_date, scene.scene_id
        # Fallback scan of village SAR directory for latest matching VV_db.tif / VH_db.tif
        sar_dir = media_root / "satellite" / "sar" / f"village_{village.id}"
        if sar_dir.is_dir():
            matches = sorted(sar_dir.glob(f"*/{tif_name}"), reverse=True)
            if matches:
                return _safe_media_path(matches[0]), None, matches[0].parent.name

        # Expanded monitoring_100_villages fallback (manifest-backed)
        exp_dir = media_root / "monitoring_100_villages" / f"village_{village.id}"
        exp_sar = exp_dir / "s1" / tif_name
        if (exp_dir / "acquisition_meta.json").is_file() and exp_sar.is_file():
            meta = json.loads((exp_dir / "acquisition_meta.json").read_text(encoding="utf-8"))
            return _safe_media_path(exp_sar), meta.get("s1_date") or None, f"s1_{village.id}"
        return None, None, None

    if layer_id == "lulc":
        try:
            resolved = resolve_village_model_raster(village.id, model_id=model_id)
        except ValueError as exc:
            raise InvalidEnvironmentModelError(str(exc)) from exc

        if not resolved["available"] or not resolved["raster_path"]:
            return None, None, None
        candidate = _safe_media_path(resolved["raster_path"])
        if not candidate.is_file():
            return None, None, None
        if resolved["model_id"] == "unet_dice_v1":
            obs_label = "2026 (U-Net Experimental)"
        elif resolved["is_ml_prediction"]:
            obs_label = "2026 (ML Exploratory)"
        else:
            obs_label = "2021 (ESA WorldCover)"
        return candidate, obs_label, candidate.stem

    raise EnvironmentRasterError(f"Unsupported environmental layer: {layer_id!r}")


def render_clipped_raster_from_path(
    raster_path: Path,
    boundary_geojson: Dict[str, Any],
    layer_id: str,
    opacity: float = DEFAULT_OPACITY,
    highlight_class_id: Optional[int] = None,
) -> Tuple[bytes, List[List[float]], int, int, str, Dict[str, Any]]:
    """
    Core pure-geospatial masking + EPSG:3857 reprojection + RGBA PNG encoding.
    Works directly on any GeoTIFF path + WGS84 GeoJSON geometry (Polygon or MultiPolygon
    with optional interior holes), without mutating the source GeoTIFF.
    """
    if layer_id not in LAYER_SPECS:
        raise EnvironmentRasterError(f"Unsupported layer_id: {layer_id!r}")

    spec = LAYER_SPECS[layer_id]
    is_categorical = layer_id == "lulc"

    with rasterio.open(raster_path) as src:
        if src.crs is None:
            raise EnvironmentRasterError(f"Source raster has no CRS: {raster_path}")
        source_crs_str = src.crs.to_string()
        geom_proj = _transform_geojson_to_crs(boundary_geojson, src.crs)

        # True where pixel is OUTSIDE polygon (or INSIDE a polygon hole)
        outside_mask = geometry_mask(
            [geom_proj],
            out_shape=(src.height, src.width),
            transform=src.transform,
            invert=False,
            all_touched=False,
        )
        inside_mask = ~outside_mask

        if is_categorical:
            raw = src.read(1).astype(np.uint8)
            valid_in_aoi = inside_mask & (raw != 0) & (raw != UINT8_NODATA)
            if src.nodata is not None:
                valid_in_aoi &= raw != int(src.nodata)
            masked_src = np.where(valid_in_aoi, raw, UINT8_NODATA).astype(np.uint8)
            src_nd = UINT8_NODATA
            dst_nd = UINT8_NODATA
            dst_dtype = np.uint8
        else:
            raw = src.read(1).astype(np.float32)
            valid_in_aoi = inside_mask & np.isfinite(raw) & (raw != FLOAT_NODATA)
            if src.nodata is not None and not np.isnan(src.nodata):
                valid_in_aoi &= raw != float(src.nodata)
            masked_src = np.where(valid_in_aoi, raw, FLOAT_NODATA).astype(np.float32)
            src_nd = FLOAT_NODATA
            dst_nd = FLOAT_NODATA
            dst_dtype = np.float32

        stats = _compute_masked_stats(raw, valid_in_aoi, inside_mask, is_categorical)

        dst_transform, dst_width, dst_height = calculate_default_transform(
            src.crs,
            RENDERING_CRS,
            src.width,
            src.height,
            *src.bounds,
        )
        if dst_width > MAX_OUTPUT_DIMENSION or dst_height > MAX_OUTPUT_DIMENSION:
            scale = MAX_OUTPUT_DIMENSION / float(max(dst_width, dst_height))
            dst_width = max(1, int(round(dst_width * scale)))
            dst_height = max(1, int(round(dst_height * scale)))
            dst_transform, dst_width, dst_height = calculate_default_transform(
                src.crs,
                RENDERING_CRS,
                src.width,
                src.height,
                *src.bounds,
                dst_width=dst_width,
                dst_height=dst_height,
            )

        dst_arr = np.full((dst_height, dst_width), dst_nd, dtype=dst_dtype)
        reproject(
            source=masked_src,
            destination=dst_arr,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=src_nd,
            dst_transform=dst_transform,
            dst_crs=RENDERING_CRS,
            dst_nodata=dst_nd,
            resampling=Resampling.nearest,
        )

    if is_categorical:
        valid_dst = (dst_arr != 0) & (dst_arr != UINT8_NODATA)
        rgba = _colorize_lulc(dst_arr, valid_dst, opacity, highlight_class_id=highlight_class_id)
    else:
        valid_dst = np.isfinite(dst_arr) & (dst_arr != FLOAT_NODATA)
        rgba = _interpolate_rgb(
            dst_arr,
            valid_dst,
            vmin=float(spec["vmin"]),
            vmax=float(spec["vmax"]),
            stops=spec["stops"],
            opacity=opacity,
        )

    buf = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG", optimize=False)
    png_bytes = buf.getvalue()

    minx, miny, maxx, maxy = array_bounds(dst_height, dst_width, dst_transform)
    to_wgs84 = Transformer.from_crs(RENDERING_CRS, "EPSG:4326", always_xy=True)
    west, south = to_wgs84.transform(minx, miny)
    east, north = to_wgs84.transform(maxx, maxy)
    bounds_wgs84 = [[float(south), float(west)], [float(north), float(east)]]

    return png_bytes, bounds_wgs84, int(dst_width), int(dst_height), source_crs_str, stats


def render_village_environment_layer(
    village: Village,
    layer_id: str,
    scene_id: Optional[str] = None,
    opacity: float = DEFAULT_OPACITY,
    highlight_class_id: Optional[int] = None,
    model_id: Optional[str] = None,
) -> RenderedEnvironmentMap:
    if layer_id not in SUPPORTED_ENV_LAYERS:
        raise EnvironmentRasterError(f"Unsupported layer_id: {layer_id!r}")

    resolved_model_id: Optional[str] = None
    if layer_id == "lulc":
        try:
            resolved_model_id = str(get_model_spec(model_id)["model_id"])
        except ValueError as exc:
            raise InvalidEnvironmentModelError(str(exc)) from exc

    if not village.boundary:
        raise EnvironmentLayerUnavailableError(f"Village {village.id} has no registered boundary geometry.")

    raster_path, obs_date, resolved_scene_id = resolve_environment_raster_source(
        village, layer_id, scene_id=scene_id, model_id=resolved_model_id
    )
    if raster_path is None:
        if layer_id == "lulc" and resolved_model_id:
            raise EnvironmentLayerUnavailableError(
                f"Layer 'lulc' for model '{resolved_model_id}' is not available for village {village.name} (ID {village.id})."
            )
        raise EnvironmentLayerUnavailableError(
            f"Layer {layer_id!r} is not available for village {village.name} (ID {village.id})."
        )

    mtime_ns = raster_path.stat().st_mtime_ns
    opacity_key = round(max(0.0, min(1.0, float(opacity))), 3)
    class_key = int(highlight_class_id) if (layer_id == "lulc" and highlight_class_id is not None) else None
    cache_key = (
        village.id,
        layer_id,
        resolved_model_id if layer_id == "lulc" else None,
        str(raster_path),
        mtime_ns,
        opacity_key,
        class_key,
    )

    with _CACHE_LOCK:
        cached = _RENDER_CACHE.get(cache_key)
        if cached is not None:
            _RENDER_CACHE.move_to_end(cache_key)
            return cached

    boundary_dict = json.loads(village.boundary.geojson)
    png_bytes, bounds_wgs84, width, height, source_crs, stats = render_clipped_raster_from_path(
        raster_path=raster_path,
        boundary_geojson=boundary_dict,
        layer_id=layer_id,
        opacity=opacity_key,
        highlight_class_id=class_key,
    )

    spec = LAYER_SPECS[layer_id]
    rendered = RenderedEnvironmentMap(
        village_id=village.id,
        village_name=village.name,
        layer_id=layer_id,
        png_bytes=png_bytes,
        bounds_wgs84_leaflet=bounds_wgs84,
        width=width,
        height=height,
        source_crs=source_crs,
        rendering_crs=RENDERING_CRS,
        observation_date=obs_date,
        scene_id=resolved_scene_id,
        unit=spec["unit"],
        display_min=spec["vmin"],
        display_max=spec["vmax"],
        stats=stats,
        source_path=str(raster_path.relative_to(Path(settings.MEDIA_ROOT).resolve())),
        model_id=resolved_model_id,
    )

    with _CACHE_LOCK:
        _RENDER_CACHE[cache_key] = rendered
        if len(_RENDER_CACHE) > MAX_CACHE_ENTRIES:
            _RENDER_CACHE.popitem(last=False)

    return rendered


def get_village_environment_layers_summary(
    village: Village,
    scene_id: Optional[str] = None,
    model_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Return single-period availability, observation dates, display ranges,
    and polygon-masked interior statistics for all 5 environmental layers.
    Model selection applies strictly to 'lulc'; NDVI, NDWI, VV, and VH are model-independent.
    """
    try:
        model_spec = get_model_spec(model_id)
    except ValueError as exc:
        raise InvalidEnvironmentModelError(str(exc)) from exc

    resolved_model_id = str(model_spec["model_id"])
    layers_out: Dict[str, Any] = {}
    for layer_id in SUPPORTED_ENV_LAYERS:
        spec = LAYER_SPECS[layer_id]
        try:
            rendered = render_village_environment_layer(
                village=village,
                layer_id=layer_id,
                scene_id=scene_id if layer_id in ("ndvi", "ndwi") else None,
                opacity=DEFAULT_OPACITY,
                model_id=resolved_model_id if layer_id == "lulc" else None,
            )
            layer_entry: Dict[str, Any] = {
                "available": True,
                "layer_id": layer_id,
                "label": spec["label"],
                "unit": rendered.unit,
                "observation_date": rendered.observation_date,
                "scene_id": rendered.scene_id,
                "source_crs": rendered.source_crs,
                "rendering_crs": rendered.rendering_crs,
                "bounds_wgs84_leaflet": rendered.bounds_wgs84_leaflet,
                "display_range": (
                    {"min": rendered.display_min, "max": rendered.display_max}
                    if rendered.display_min is not None
                    else None
                ),
                "stats": rendered.stats,
                "reason": None,
            }
            if layer_id == "lulc":
                layer_entry["model_id"] = resolved_model_id
                layer_entry["model_display_name"] = model_spec["display_name"]
                layer_entry["scientific_validation"] = model_spec["scientific_validation"]
                layer_entry["raster_url"] = (
                    f"/api/satellite/villages/{village.id}/environment-raster/?layer=lulc&model={resolved_model_id}"
                )
            layers_out[layer_id] = layer_entry
        except EnvironmentLayerUnavailableError as exc:
            layer_entry = {
                "available": False,
                "layer_id": layer_id,
                "label": spec["label"],
                "unit": spec["unit"],
                "observation_date": None,
                "scene_id": None,
                "source_crs": None,
                "rendering_crs": RENDERING_CRS,
                "bounds_wgs84_leaflet": None,
                "display_range": (
                    {"min": spec["vmin"], "max": spec["vmax"]}
                    if spec["vmin"] is not None
                    else None
                ),
                "stats": None,
                "reason": str(exc),
            }
            if layer_id == "lulc":
                layer_entry["model_id"] = resolved_model_id
                layer_entry["model_display_name"] = model_spec["display_name"]
                layer_entry["scientific_validation"] = model_spec["scientific_validation"]
                layer_entry["raster_url"] = None
            layers_out[layer_id] = layer_entry

    return {
        "village_id": village.id,
        "village_name": village.name,
        "district": village.district,
        "state": village.state,
        "selected_model_id": resolved_model_id,
        "layers": layers_out,
    }
