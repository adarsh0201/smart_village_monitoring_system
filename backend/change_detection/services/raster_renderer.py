"""
Server-side difference raster PNG renderer for Phase 4.5 GeoTIFFs.

Implements Phase 4.7B.1 Approach B:
- Resolves rasters strictly through Stage A `raster_inventory`.
- Reprojects in memory from native UTM to EPSG:3857 using nearest-neighbour
  resampling with explicit src_nodata=-9999.0 and dst_nodata=-9999.0.
- Applies the centralized Stage A symmetric diverging color scales with
  exact #f5f5f4 at zero and alpha=0 for NoData/NaN.
- Encodes lossless RGBA PNGs without modifying original float32 GeoTIFFs.
"""

import io
import threading
from collections import OrderedDict
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from pyproj import Transformer
import rasterio
from rasterio.transform import array_bounds
from rasterio.warp import Resampling, calculate_default_transform, reproject

from change_detection.services.phase4_metadata_service import (
    Phase4MetadataError,
    get_village_change_detection_record,
    get_village_year_pair_record,
    load_phase4_metadata_artifact,
)
from change_detection.services.raster_inventory import (
    EXCLUDED_S1_VILLAGE_IDS,
    RasterPathSecurityError,
    inspect_raster_file,
    resolve_controlled_raster_path,
)
from change_detection.visualization_config import (
    COMPARISON_DESIGN,
    LAYER_VISUALIZATION_CONFIGS,
    LayerVisualizationConfig,
    NODATA_VALUE,
    S1_LAYER_IDS,
    get_layer_config,
    validate_visualization_configs,
)

RENDERING_CRS = "EPSG:3857"
RENDERER_VERSION = "1.0.0"
MAX_OUTPUT_DIMENSION = 4096
DEFAULT_OPACITY = 0.85
MAX_CACHE_ENTRIES = 128

_CACHE_LOCK = threading.Lock()
_RENDER_CACHE: "OrderedDict[Tuple[Any, ...], RenderedDifferenceMap]" = OrderedDict()


class RasterRenderError(RuntimeError):
    """Base exception for server-side difference-raster rendering errors."""


class UnknownVillageOrLayerError(RasterRenderError):
    """Raised when the requested village ID or layer ID is unknown."""


class LayerExcludedError(RasterRenderError):
    """Raised when a layer is scientifically excluded (e.g., Mandawa ID 3 Sentinel-1)."""

    def __init__(self, message: str, exclusion_reason: str):
        super().__init__(message)
        self.exclusion_reason = exclusion_reason


class RasterUnavailableError(RasterRenderError):
    """Raised when the raster is missing, corrupted, has invalid CRS, or has no valid pixels."""


@dataclass(frozen=True)
class RenderedDifferenceMap:
    """Structured output from server-side difference raster rendering."""

    village_id: int
    village_name: str
    layer_id: str
    png_bytes: bytes
    bounds_wgs84_leaflet: List[List[float]]
    bounds_epsg3857: List[float]
    width: int
    height: int
    source_crs: str
    rendering_crs: str
    display_scale: Dict[str, Any]
    nodata_value: float
    nodata_behavior: str
    valid_pixels: int
    total_pixels: int
    clamped_negative_pixels: int
    clamped_positive_pixels: int
    layer_metadata: Dict[str, Any]
    cache_hit: bool = False

    def to_metadata_dict(self) -> Dict[str, Any]:
        """Return JSON-serializable metadata excluding raw png_bytes."""
        data = asdict(self)
        data.pop("png_bytes", None)
        return data


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"Invalid hex color: {hex_color!r}")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _colorize_array(
    arr: np.ndarray,
    cfg: LayerVisualizationConfig,
    opacity: float,
) -> Tuple[np.ndarray, int, int, int]:
    """
    Map float32 array to RGBA uint8 using the symmetric diverging ramp.

    Returns (rgba, valid_count, clamped_neg_count, clamped_pos_count).
    Original `arr` is never mutated.
    """
    valid = np.isfinite(arr) & (arr != NODATA_VALUE)
    valid_count = int(np.count_nonzero(valid))
    if valid_count == 0:
        raise RasterUnavailableError(
            f"Layer {cfg.layer_id} contains zero valid pixels after NoData/NaN masking."
        )

    neg_rgb = np.array(_hex_to_rgb(cfg.negative_color), dtype=np.float32)
    neu_rgb = np.array(_hex_to_rgb(cfg.neutral_color), dtype=np.float32)
    pos_rgb = np.array(_hex_to_rgb(cfg.positive_color), dtype=np.float32)

    h, w = arr.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)

    clamped_neg = int(np.count_nonzero(valid & (arr < cfg.min_val)))
    clamped_pos = int(np.count_nonzero(valid & (arr > cfg.max_val)))

    clipped = np.clip(arr, cfg.min_val, cfg.max_val)

    # Negative branch: [min_val, 0.0) -> interpolate negative_color .. neutral_color
    neg_mask = valid & (clipped < 0.0)
    if np.any(neg_mask):
        t_neg = (clipped[neg_mask] - cfg.min_val) / (0.0 - cfg.min_val)  # 0 at min_val, 1 at 0.0
        rgb_neg = neg_rgb + t_neg[:, None] * (neu_rgb - neg_rgb)
        rgba[neg_mask, :3] = np.clip(np.rint(rgb_neg), 0, 255).astype(np.uint8)

    # Zero exact: neutral_color (#f5f5f4)
    zero_mask = valid & (clipped == 0.0)
    if np.any(zero_mask):
        rgba[zero_mask, :3] = neu_rgb.astype(np.uint8)

    # Positive branch: (0.0, max_val] -> interpolate neutral_color .. positive_color
    pos_mask = valid & (clipped > 0.0)
    if np.any(pos_mask):
        t_pos = clipped[pos_mask] / cfg.max_val  # 0 at 0.0, 1 at max_val
        rgb_pos = neu_rgb + t_pos[:, None] * (pos_rgb - neu_rgb)
        rgba[pos_mask, :3] = np.clip(np.rint(rgb_pos), 0, 255).astype(np.uint8)

    alpha_val = int(round(255.0 * opacity))
    rgba[valid, 3] = alpha_val

    return rgba, valid_count, clamped_neg, clamped_pos


def clear_render_cache() -> None:
    """Clear the service-level rendered PNG cache (useful for isolated tests)."""
    with _CACHE_LOCK:
        _RENDER_CACHE.clear()


def render_difference_layer_png(
    village_id: int,
    layer_id: str,
    opacity: float = DEFAULT_OPACITY,
    media_root: Optional[str] = None,
    metadata_path: Optional[Path] = None,
    use_cache: bool = True,
    pair_id: Optional[str] = None,
) -> RenderedDifferenceMap:
    """
    Render a Phase 4.5 difference GeoTIFF as an EPSG:3857 transparent RGBA PNG.

    Resolves paths strictly through Stage A `raster_inventory`, warps in memory
    using nearest-neighbour resampling, preserves NoData transparency, and
    applies the centralized Stage A diverging visualization scales.
    """
    validate_visualization_configs()

    if isinstance(opacity, bool) or not isinstance(opacity, (int, float)) or not (0.0 <= float(opacity) <= 1.0):
        raise ValueError(f"Opacity must be a float in [0.0, 1.0], got {opacity!r}")
    opacity_f = float(opacity)

    try:
        cfg = get_layer_config(layer_id)
    except KeyError as exc:
        raise UnknownVillageOrLayerError(f"Unknown layer identifier: {layer_id!r}") from exc

    if isinstance(village_id, bool) or not isinstance(village_id, int) or village_id <= 0:
        raise UnknownVillageOrLayerError(f"Invalid village_id: {village_id!r}")

    # Resolve village metadata (name, cohort, optional exclusions) if metadata artifact exists
    village_name = f"Village {village_id}"
    cohort = None
    exclusion_reason = None
    if pair_id in ("2024_2025", "2025_2026"):
        yr_rec = get_village_year_pair_record(village_id, pair_id)
        if yr_rec is None:
            raise UnknownVillageOrLayerError(f"Unsupported year pair {pair_id} for village {village_id}")
        village_name = yr_rec["village_entry"]["village_name"]
        cohort = yr_rec["village_entry"]["cohort"]
        pdata = yr_rec["pair_data"]
        exclusion_reason = pdata.get("s1_exclusion_reason") if layer_id in S1_LAYER_IDS else pdata.get("s2_exclusion_reason")
    elif metadata_path is not None or Path(__file__).resolve().parents[1].joinpath("data", "phase4_metadata.json").is_file():
        try:
            if metadata_path is not None:
                artifact = load_phase4_metadata_artifact(metadata_path=metadata_path)
                vrec = artifact["villages"].get(str(village_id))
                if vrec is None:
                    raise UnknownVillageOrLayerError(f"Unknown village_id: {village_id}")
                village_name = vrec["village_name"]
                cohort = "original_pilot_20"
            else:
                resolved = get_village_change_detection_record(village_id)
                if resolved is None:
                    raise UnknownVillageOrLayerError(f"Unknown village_id: {village_id}")
                cohort = resolved["cohort"]
                vrec = resolved["record"]
                village_name = vrec["village_name"]
                if cohort == "expanded_monitoring_100":
                    exclusion_reason = (
                        vrec.get("s1_exclusion_reason")
                        if layer_id in S1_LAYER_IDS
                        else vrec.get("s2_exclusion_reason")
                    )
        except Phase4MetadataError:
            pass

    if exclusion_reason is None and pair_id in (None, "2024_2026") and village_id in EXCLUDED_S1_VILLAGE_IDS and layer_id in S1_LAYER_IDS:
        exclusion_reason = EXCLUDED_S1_VILLAGE_IDS[village_id]

    if exclusion_reason is not None:
        raise LayerExcludedError(
            f"Layer {layer_id} is excluded for {village_name} (ID {village_id}): {exclusion_reason}",
            exclusion_reason=exclusion_reason,
        )

    try:
        inv = inspect_raster_file(
            village_id=village_id,
            village_name=village_name,
            layer_id=layer_id,
            media_root=media_root,
            cohort=cohort,
            exclusion_reason=exclusion_reason,
            pair_id=pair_id,
        )
        raster_path = resolve_controlled_raster_path(
            village_id=village_id,
            layer_id=layer_id,
            media_root=media_root,
            cohort=cohort,
            pair_id=pair_id,
        )
    except RasterPathSecurityError as exc:
        raise UnknownVillageOrLayerError(str(exc)) from exc

    if not inv.get("available"):
        status = inv.get("status", "unavailable")
        if status == "excluded_with_reason":
            raise LayerExcludedError(
                inv.get("exclusion_reason", "Layer excluded"),
                exclusion_reason=inv.get("exclusion_reason", "EXCLUDED_WITH_REASON"),
            )
        raise RasterUnavailableError(inv.get("error") or f"Raster unavailable ({status}) for village {village_id}, layer {layer_id}")

    source_sha256 = inv["sha256"]
    config_sig = f"{cfg.min_val}:{cfg.max_val}:{cfg.negative_color}:{cfg.neutral_color}:{cfg.positive_color}"
    cache_key = (village_id, pair_id or "2024_2026", layer_id, source_sha256, config_sig, RENDERER_VERSION, round(opacity_f, 4))

    if use_cache:
        with _CACHE_LOCK:
            cached = _RENDER_CACHE.get(cache_key)
            if cached is not None:
                _RENDER_CACHE.move_to_end(cache_key)
                return RenderedDifferenceMap(
                    village_id=cached.village_id,
                    village_name=cached.village_name,
                    layer_id=cached.layer_id,
                    png_bytes=cached.png_bytes,
                    bounds_wgs84_leaflet=cached.bounds_wgs84_leaflet,
                    bounds_epsg3857=cached.bounds_epsg3857,
                    width=cached.width,
                    height=cached.height,
                    source_crs=cached.source_crs,
                    rendering_crs=cached.rendering_crs,
                    display_scale=cached.display_scale,
                    nodata_value=cached.nodata_value,
                    nodata_behavior=cached.nodata_behavior,
                    valid_pixels=cached.valid_pixels,
                    total_pixels=cached.total_pixels,
                    clamped_negative_pixels=cached.clamped_negative_pixels,
                    clamped_positive_pixels=cached.clamped_positive_pixels,
                    layer_metadata=cached.layer_metadata,
                    cache_hit=True,
                )

    try:
        with rasterio.open(raster_path) as src:
            if src.crs is None:
                raise RasterUnavailableError(f"Raster {raster_path} has no CRS.")
            source_crs_str = src.crs.to_string()
            src_arr = src.read(1).astype(np.float32, copy=False)
            src_nodata = float(src.nodata) if src.nodata is not None and np.isfinite(src.nodata) else NODATA_VALUE

            dst_transform, dst_w, dst_h = calculate_default_transform(
                src.crs, RENDERING_CRS, src.width, src.height, *src.bounds
            )
            if dst_w <= 0 or dst_h <= 0:
                raise RasterUnavailableError(f"Invalid warped dimensions ({dst_w}x{dst_h}) for {raster_path}.")
            if dst_w > MAX_OUTPUT_DIMENSION or dst_h > MAX_OUTPUT_DIMENSION:
                scale = max(dst_w / MAX_OUTPUT_DIMENSION, dst_h / MAX_OUTPUT_DIMENSION)
                dst_w = max(1, int(round(dst_w / scale)))
                dst_h = max(1, int(round(dst_h / scale)))
                dst_transform, dst_w, dst_h = calculate_default_transform(
                    src.crs, RENDERING_CRS, src.width, src.height, *src.bounds, dst_width=dst_w, dst_height=dst_h
                )

            dst_arr = np.full((dst_h, dst_w), NODATA_VALUE, dtype=np.float32)
            reproject(
                source=src_arr,
                destination=dst_arr,
                src_transform=src.transform,
                src_crs=src.crs,
                src_nodata=src_nodata,
                dst_transform=dst_transform,
                dst_crs=RENDERING_CRS,
                dst_nodata=NODATA_VALUE,
                resampling=Resampling.nearest,
            )
    except RasterRenderError:
        raise
    except Exception as exc:
        raise RasterUnavailableError(f"Reprojection failed for village {village_id}, layer {layer_id}: {exc}") from exc

    rgba, valid_count, clamped_neg, clamped_pos = _colorize_array(dst_arr, cfg, opacity_f)

    try:
        img = Image.fromarray(rgba, mode="RGBA")
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        png_bytes = buf.getvalue()
    except Exception as exc:
        raise RasterRenderError(f"PNG encoding failed for village {village_id}, layer {layer_id}: {exc}") from exc

    # Bounds derived directly from the actual destination EPSG:3857 transform (xmin, ymin, xmax, ymax)
    left_3857, bottom_3857, right_3857, top_3857 = array_bounds(dst_h, dst_w, dst_transform)
    tx_wgs84 = Transformer.from_crs(RENDERING_CRS, "EPSG:4326", always_xy=True)
    west, south = tx_wgs84.transform(left_3857, bottom_3857)
    east, north = tx_wgs84.transform(right_3857, top_3857)

    result = RenderedDifferenceMap(
        village_id=village_id,
        village_name=village_name,
        layer_id=layer_id,
        png_bytes=png_bytes,
        bounds_wgs84_leaflet=[[round(south, 6), round(west, 6)], [round(north, 6), round(east, 6)]],
        bounds_epsg3857=[float(left_3857), float(bottom_3857), float(right_3857), float(top_3857)],
        width=int(dst_w),
        height=int(dst_h),
        source_crs=source_crs_str,
        rendering_crs=RENDERING_CRS,
        display_scale={
            "min_val": cfg.min_val,
            "max_val": cfg.max_val,
            "neutral_val": cfg.neutral_val,
            "unit": cfg.unit,
            "negative_color": cfg.negative_color,
            "neutral_color": cfg.neutral_color,
            "positive_color": cfg.positive_color,
            "clipping_statistics": cfg.clipping_statistics,
        },
        nodata_value=NODATA_VALUE,
        nodata_behavior=cfg.nodata_behavior,
        valid_pixels=valid_count,
        total_pixels=int(dst_h * dst_w),
        clamped_negative_pixels=clamped_neg,
        clamped_positive_pixels=clamped_pos,
        layer_metadata={
            "display_name": cfg.display_name,
            "formula": cfg.formula,
            "sensor": cfg.sensor,
            "pole_clamping_disclosure": cfg.pole_clamping_disclosure,
            "scientific_caveat": cfg.scientific_caveat,
            "comparison_design": COMPARISON_DESIGN,
            "source_sha256": source_sha256,
            "opacity": opacity_f,
        },
        cache_hit=False,
    )

    if use_cache:
        with _CACHE_LOCK:
            _RENDER_CACHE[cache_key] = result
            _RENDER_CACHE.move_to_end(cache_key)
            while len(_RENDER_CACHE) > MAX_CACHE_ENTRIES:
                _RENDER_CACHE.popitem(last=False)

    return result
