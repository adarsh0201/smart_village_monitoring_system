"""
Phase 4.5 difference-raster discovery and integrity inspection service.

Strictly read-only against original GeoTIFFs. Enforces controlled media-root
path resolution, prevents path traversal, handles missing/corrupted files safely,
and preserves Mandawa (ID 3) Sentinel-1 EXCLUDED_WITH_REASON semantics.
"""

import hashlib
import os
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from django.conf import settings
import rasterio
from pyproj import Transformer

from change_detection.visualization_config import (
    EXPECTED_LAYER_IDS,
    LAYER_VISUALIZATION_CONFIGS,
    S1_LAYER_IDS,
)

EXCLUDED_S1_VILLAGE_IDS = {
    3: "EXCLUDED_WITH_REASON: Sentinel-1 SAR excluded due to 1.27% orbit-136 boundary gap (below >=99% valid-overlap gate).",
}


class RasterPathSecurityError(ValueError):
    """Raised when a requested raster path escapes the controlled change-detection root."""


def get_change_detection_media_root(media_root: Optional[str] = None) -> Path:
    """Return the controlled root directory for Phase 4.5 change-detection rasters."""
    base = Path(media_root) if media_root is not None else Path(settings.MEDIA_ROOT)
    return (base / "satellite" / "change_detection").resolve()


def get_change_detection_v2_media_root(media_root: Optional[str] = None) -> Path:
    """Return the controlled root directory for Phase 7.8 expanded change-detection rasters."""
    base = Path(media_root) if media_root is not None else Path(settings.MEDIA_ROOT)
    return (base / "satellite" / "change_detection_v2").resolve()


def get_change_detection_multiyear_media_root(media_root: Optional[str] = None) -> Path:
    """Return the controlled root directory for Phase 8.2 multi-year (2024-2025, 2025-2026) rasters."""
    base = Path(media_root) if media_root is not None else Path(settings.MEDIA_ROOT)
    return (base / "satellite" / "change_detection_multiyear").resolve()


def resolve_controlled_raster_path(
    village_id: int,
    layer_id: str,
    media_root: Optional[str] = None,
    cohort: Optional[str] = None,
    pair_id: Optional[str] = None,
) -> Path:
    """
    Resolve the exact GeoTIFF path from allowlisted village_id (int) and layer_id (enum).

    Rejects non-integer village IDs, unknown layer IDs, and any path escaping
    the controlled change-detection media root.
    """
    if isinstance(village_id, bool) or not isinstance(village_id, int) or village_id <= 0:
        raise RasterPathSecurityError(f"Invalid village_id: {village_id!r}")
    if layer_id not in LAYER_VISUALIZATION_CONFIGS:
        raise RasterPathSecurityError(f"Unsupported layer_id: {layer_id!r}")

    cfg = LAYER_VISUALIZATION_CONFIGS[layer_id]
    if pair_id in ("2024_2025", "2025_2026"):
        root = get_change_detection_multiyear_media_root(media_root=media_root)
        sensor_sub = "s1" if layer_id in S1_LAYER_IDS else "s2"
        candidate = (root / f"village_{village_id}" / pair_id / sensor_sub / cfg.filename).resolve()
    else:
        if cohort == "expanded_monitoring_100":
            root = get_change_detection_v2_media_root(media_root=media_root)
        else:
            root = get_change_detection_media_root(media_root=media_root)
        candidate = (root / f"village_{village_id}" / cfg.subfolder / cfg.filename).resolve()

    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise RasterPathSecurityError(
            f"Resolved raster path {candidate} escapes controlled root {root}"
        ) from exc

    return candidate


def _compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _transform_bounds_wgs84(src: rasterio.DatasetReader) -> Optional[Dict[str, Any]]:
    if src.crs is None:
        return None
    b = src.bounds
    tx = Transformer.from_crs(src.crs, "EPSG:4326", always_xy=True)
    west, south = tx.transform(b.left, b.bottom)
    east, north = tx.transform(b.right, b.top)
    return {
        "native": [float(b.left), float(b.bottom), float(b.right), float(b.top)],
        "wgs84_leaflet": [[round(south, 6), round(west, 6)], [round(north, 6), round(east, 6)]],
    }


def inspect_raster_file(
    village_id: int,
    village_name: str,
    layer_id: str,
    media_root: Optional[str] = None,
    valid_coverage_pct: Optional[float] = None,
    cohort: Optional[str] = None,
    exclusion_reason: Optional[str] = None,
    pair_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Inspect a single Phase 4.5 / 7.8 / 8.2 difference raster safely without modifying it.

    Returns explicit status ('available', 'excluded_with_reason', 'missing', or 'corrupted').
    Never substitutes another village's raster.
    """
    effective_exclusion = exclusion_reason
    if effective_exclusion is None and pair_id in (None, "2024_2026") and village_id in EXCLUDED_S1_VILLAGE_IDS and layer_id in S1_LAYER_IDS:
        effective_exclusion = EXCLUDED_S1_VILLAGE_IDS[village_id]

    if effective_exclusion is not None:
        return {
            "village_id": village_id,
            "village_name": village_name,
            "layer_id": layer_id,
            "status": "excluded_with_reason",
            "available": False,
            "exclusion_reason": effective_exclusion,
            "raster_path": None,
            "exists": False,
            "crs": None,
            "dimensions": None,
            "resolution": None,
            "dtype": None,
            "nodata": None,
            "bounds": None,
            "valid_coverage_pct": valid_coverage_pct,
            "sha256": None,
        }

    path = resolve_controlled_raster_path(village_id, layer_id, media_root=media_root, cohort=cohort, pair_id=pair_id)
    if pair_id in ("2024_2025", "2025_2026"):
        sensor_sub = "s1" if layer_id in S1_LAYER_IDS else "s2"
        rel_path = f"satellite/change_detection_multiyear/village_{village_id}/{pair_id}/{sensor_sub}/{LAYER_VISUALIZATION_CONFIGS[layer_id].filename}"
    else:
        folder_name = "change_detection_v2" if cohort == "expanded_monitoring_100" else "change_detection"
        rel_path = f"satellite/{folder_name}/village_{village_id}/{LAYER_VISUALIZATION_CONFIGS[layer_id].subfolder}/{LAYER_VISUALIZATION_CONFIGS[layer_id].filename}"

    if not path.is_file():
        return {
            "village_id": village_id,
            "village_name": village_name,
            "layer_id": layer_id,
            "status": "missing",
            "available": False,
            "error": f"Expected raster file not found: {rel_path}",
            "raster_path": rel_path,
            "exists": False,
            "crs": None,
            "dimensions": None,
            "resolution": None,
            "dtype": None,
            "nodata": None,
            "bounds": None,
            "valid_coverage_pct": valid_coverage_pct,
            "sha256": None,
        }

    try:
        sha256 = _compute_sha256(path)
        with rasterio.open(path) as src:
            crs_str = src.crs.to_string() if src.crs else None
            dims = {"height": int(src.height), "width": int(src.width)}
            res = {
                "x": round(abs(float(src.transform.a)), 4),
                "y": round(abs(float(src.transform.e)), 4),
            }
            dtype = str(src.dtypes[0]) if src.dtypes else None
            nodata = float(src.nodata) if src.nodata is not None else None
            bounds = _transform_bounds_wgs84(src)
            if crs_str is None or dims["height"] <= 0 or dims["width"] <= 0:
                raise ValueError("Invalid raster CRS or zero dimensions")
    except Exception as exc:
        return {
            "village_id": village_id,
            "village_name": village_name,
            "layer_id": layer_id,
            "status": "corrupted",
            "available": False,
            "error": f"Failed to read GeoTIFF {rel_path}: {exc}",
            "raster_path": rel_path,
            "exists": True,
            "crs": None,
            "dimensions": None,
            "resolution": None,
            "dtype": None,
            "nodata": None,
            "bounds": None,
            "valid_coverage_pct": valid_coverage_pct,
            "sha256": None,
        }

    return {
        "village_id": village_id,
        "village_name": village_name,
        "layer_id": layer_id,
        "status": "available",
        "available": True,
        "raster_path": rel_path,
        "exists": True,
        "crs": crs_str,
        "dimensions": dims,
        "resolution": res,
        "dtype": dtype,
        "nodata": nodata,
        "bounds": bounds,
        "valid_coverage_pct": valid_coverage_pct,
        "sha256": sha256,
    }


def build_village_raster_inventory(
    village_id: int,
    village_name: str,
    media_root: Optional[str] = None,
    s2_coverage_pct: Optional[float] = None,
    s1_coverage_pct: Optional[float] = None,
    cohort: Optional[str] = None,
    s2_exclusion_reason: Optional[str] = None,
    s1_exclusion_reason: Optional[str] = None,
    pair_id: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Inspect all 6 difference layers for a single village."""
    inventory: Dict[str, Dict[str, Any]] = {}
    for layer_id in EXPECTED_LAYER_IDS:
        is_s1 = layer_id in S1_LAYER_IDS
        cov = s1_coverage_pct if is_s1 else s2_coverage_pct
        excl = s1_exclusion_reason if is_s1 else s2_exclusion_reason
        inventory[layer_id] = inspect_raster_file(
            village_id=village_id,
            village_name=village_name,
            layer_id=layer_id,
            media_root=media_root,
            valid_coverage_pct=cov,
            cohort=cohort,
            exclusion_reason=excl,
            pair_id=pair_id,
        )
    return inventory


def build_full_raster_inventory(
    villages: Iterable[Dict[str, Any]],
    media_root: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Inventory all 6 layers across all provided villages and summarize availability.

    Each item in `villages` must provide `village_id`, `village_name`, and optional
    `s2_coverage_pct` / `s1_coverage_pct`.
    """
    by_village: Dict[int, Dict[str, Dict[str, Any]]] = {}
    counts = {lid: {"available": 0, "excluded": 0, "missing": 0, "corrupted": 0} for lid in EXPECTED_LAYER_IDS}

    for v in villages:
        vid = int(v["village_id"])
        vname = str(v["village_name"])
        v_inv = build_village_raster_inventory(
            village_id=vid,
            village_name=vname,
            media_root=media_root,
            s2_coverage_pct=v.get("s2_coverage_pct"),
            s1_coverage_pct=v.get("s1_coverage_pct"),
        )
        by_village[vid] = v_inv
        for lid, rec in v_inv.items():
            st = rec["status"]
            if st == "available":
                counts[lid]["available"] += 1
            elif st == "excluded_with_reason":
                counts[lid]["excluded"] += 1
            elif st == "missing":
                counts[lid]["missing"] += 1
            else:
                counts[lid]["corrupted"] += 1

    return {
        "villages": by_village,
        "layer_counts": counts,
    }
