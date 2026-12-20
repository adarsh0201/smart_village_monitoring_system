"""
Phase 4.8B — Read-Only Native GeoTIFF Delta Statistics Service.

Computes reproducible village-level NDVI, NDWI, and SAR (Sentinel-1) summary
statistics directly from existing native Phase 4 GeoTIFFs.

Statistical definitions:
- All statistics use float64 accumulators over a shared finite valid-pixel mask.
- Standard deviation: population standard deviation (`np.std(..., ddof=0)`).
- Percentiles (P10, P25, P75, P90): `np.percentile(..., method="linear")`.
- Three-category change distribution (`near_zero_threshold`, default `0.05`):
  - negative: `delta < -threshold`
  - near_zero: `abs(delta) <= threshold`
  - positive: `delta > threshold`
  Note: The near-zero threshold is a descriptive display and summary convention,
  not a universal scientific threshold or proof of no environmental change.

Strictly read-only: never modifies rasters, metadata artifacts, or database records.
"""

import csv
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.features import geometry_mask
from shapely import wkb
from shapely.ops import transform as shapely_transform

from change_detection.services.metadata_builder import get_default_docs_dir
from change_detection.services.phase4_metadata_service import (
    Phase4MetadataError,
    get_village_phase4_bundle,
)
from change_detection.services.raster_inventory import (
    EXCLUDED_S1_VILLAGE_IDS,
    RasterPathSecurityError,
    resolve_controlled_raster_path,
)
from change_detection.visualization_config import NODATA_VALUE

ISOLATED_2026_INPUT_VILLAGE_IDS = frozenset({4, 22})
DELTA_CONSISTENCY_ATOL = 1e-5
PERCENTILE_METHOD = "linear"
NEAR_ZERO_NOTE = (
    "The near-zero threshold is a descriptive display and summary convention, "
    "not a universal scientific threshold or proof of no environmental change."
)

SCIENTIFIC_GUARDRAILS = [
    "NDVI and NDWI differences are spectral index differences.",
    "They do not establish yield, biomass productivity or crop-health diagnosis.",
    "NDWI does not directly measure water volume or groundwater.",
    "These two epochs (October-November 2024 vs October-November 2026) do not establish a long-term trend.",
    "A spectral index difference is not a confirmed LULC transition.",
]


class DeltaReportError(RuntimeError):
    """Base error for Phase 4.8B native-GeoTIFF delta statistics."""


class DeltaReportFileNotFoundError(DeltaReportError, FileNotFoundError):
    """Raised when a required native GeoTIFF or manifest source is missing."""


class DeltaReportValidationError(DeltaReportError, ValueError):
    """Raised when raster grids, dtypes, NoData, or delta consistency checks fail."""


def _validate_village_id(village_id: int) -> int:
    if isinstance(village_id, bool) or not isinstance(village_id, int) or village_id <= 0:
        raise DeltaReportValidationError(f"Invalid village_id: {village_id!r}")
    return village_id


def _validate_threshold(near_zero_threshold: float) -> float:
    if isinstance(near_zero_threshold, bool) or not isinstance(near_zero_threshold, (int, float)):
        raise DeltaReportValidationError(
            f"near_zero_threshold must be numeric, got {type(near_zero_threshold).__name__}"
        )
    thr = float(near_zero_threshold)
    if not math.isfinite(thr) or thr < 0.0 or thr >= 1.0:
        raise DeltaReportValidationError(
            f"near_zero_threshold must be finite and in [0.0, 1.0), got {thr!r}"
        )
    return thr


def _resolve_under_media_root(rel_path: str, media_root_path: Path) -> Path:
    candidate = (media_root_path / rel_path).resolve()
    try:
        candidate.relative_to(media_root_path)
    except ValueError as exc:
        raise RasterPathSecurityError(
            f"Resolved raster path {candidate} escapes permitted media root {media_root_path}"
        ) from exc
    return candidate


def _assert_geotiff_path(path: Path) -> None:
    if path.suffix.lower() == ".png":
        raise DeltaReportValidationError(
            f"Rendered PNGs are not permitted for statistics computation: {path}"
        )
    if path.suffix.lower() not in {".tif", ".tiff"}:
        raise DeltaReportValidationError(f"Expected a GeoTIFF path (.tif/.tiff), got: {path}")
    if not path.is_file():
        raise DeltaReportFileNotFoundError(f"Required native GeoTIFF not found: {path}")


def _read_manifest_row(village_id: int, docs_dir: Optional[Path] = None) -> Dict[str, str]:
    docs_path = Path(docs_dir) if docs_dir is not None else get_default_docs_dir()
    manifest_path = docs_path / "change_detection_execution_manifest_4_4.csv"
    if not manifest_path.is_file():
        raise DeltaReportFileNotFoundError(f"Phase 4.4 execution manifest not found: {manifest_path}")
    with open(manifest_path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if int(row["village_id"]) == village_id:
                return row
    raise DeltaReportValidationError(f"Village ID {village_id} not found in {manifest_path.name}")


def _parse_scene_date(scene_id: Optional[str]) -> Optional[str]:
    if not scene_id:
        return None
    m = re.search(r"_(20\d{2})(\d{2})(\d{2})(?:_|T)", str(scene_id))
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def _derive_ndwi_rel_path(ndvi_rel_path: str) -> str:
    p = Path(ndvi_rel_path)
    ndwi_name = "NDWI.tif" if p.name == "NDVI.tif" else "ndwi.tif"
    return (p.parent / ndwi_name).as_posix()


def resolve_village_source_paths(
    village_id: int,
    media_root: Optional[str] = None,
    docs_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Resolve all native GeoTIFF source paths for one village per Phase 4.8A rules.

    Enforces isolated pure Oct-Nov 2026 inputs for Bhadla (ID 4) and Gahmar (ID 22)
    without falling back to mixed optical composites, and enforces Mandawa (ID 3)
    SAR exclusion.
    """
    vid = _validate_village_id(village_id)
    media_root_path = Path(media_root if media_root is not None else settings.MEDIA_ROOT).resolve()
    row = _read_manifest_row(vid, docs_dir=docs_dir)

    s2_2024_ndvi = _resolve_under_media_root(row["s2_2024_ndvi"], media_root_path)
    s2_2024_ndwi = _resolve_under_media_root(_derive_ndwi_rel_path(row["s2_2024_ndvi"]), media_root_path)

    mode = row["s2_2026_source_mode"].strip()
    if vid in ISOLATED_2026_INPUT_VILLAGE_IDS or mode == "per_scene_2026_needs_canonical_reproject":
        s2_2026_ndvi = _resolve_under_media_root(
            f"satellite/change_detection/village_{vid}/inputs_2026/ndvi_2026_canonical.tif",
            media_root_path,
        )
        s2_2026_ndwi = _resolve_under_media_root(
            f"satellite/change_detection/village_{vid}/inputs_2026/ndwi_2026_canonical.tif",
            media_root_path,
        )
    else:
        s2_2026_ndvi = _resolve_under_media_root(row["s2_2026_ndvi"], media_root_path)
        s2_2026_ndwi = _resolve_under_media_root(_derive_ndwi_rel_path(row["s2_2026_ndvi"]), media_root_path)

    delta_ndvi = resolve_controlled_raster_path(vid, "delta_ndvi", media_root=str(media_root_path))
    delta_ndwi = resolve_controlled_raster_path(vid, "delta_ndwi", media_root=str(media_root_path))

    for p in (s2_2024_ndvi, s2_2024_ndwi, s2_2026_ndvi, s2_2026_ndwi, delta_ndvi, delta_ndwi):
        _assert_geotiff_path(p)

    s1_included = (vid not in EXCLUDED_S1_VILLAGE_IDS) and (
        str(row.get("s1_included", "")).strip().lower() == "true"
    )
    sar_paths: Dict[str, Path] = {}
    if s1_included:
        for layer_id in ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi"):
            sp = resolve_controlled_raster_path(vid, layer_id, media_root=str(media_root_path))
            _assert_geotiff_path(sp)
            sar_paths[layer_id] = sp

    return {
        "village_id": vid,
        "village_name": row["village_name"].strip(),
        "canonical_crs": row["canonical_crs"].strip(),
        "canonical_shape": row["canonical_shape"].strip(),
        "s2_2026_source_mode": mode,
        "s2_2024_ndvi": s2_2024_ndvi,
        "s2_2024_ndwi": s2_2024_ndwi,
        "s2_2026_ndvi": s2_2026_ndvi,
        "s2_2026_ndwi": s2_2026_ndwi,
        "delta_ndvi": delta_ndvi,
        "delta_ndwi": delta_ndwi,
        "s1_included": s1_included,
        "s1_2024_dir": row.get("s1_2024_dir") or None,
        "s1_2026_dir": row.get("s1_2026_dir") or None,
        "sar_paths": sar_paths,
        "media_root_path": media_root_path,
    }


def _read_float_raster(path: Path) -> Tuple[np.ndarray, Dict[str, Any]]:
    _assert_geotiff_path(path)
    with rasterio.open(path) as ds:
        if ds.driver != "GTiff":
            raise DeltaReportValidationError(f"Expected GTiff driver for {path}, got {ds.driver!r}")
        if ds.crs is None:
            raise DeltaReportValidationError(f"Raster missing CRS: {path}")
        arr = ds.read(1)
        if not np.issubdtype(arr.dtype, np.floating):
            raise DeltaReportValidationError(
                f"Expected floating-point raster dtype for {path}, got {arr.dtype}"
            )
        meta = {
            "shape": (int(ds.height), int(ds.width)),
            "crs": ds.crs,
            "transform": ds.transform,
            "nodata": ds.nodata,
            "dtype": str(arr.dtype),
            "tags": ds.tags() or {},
        }
        return arr, meta


def _assert_same_grid(ref_meta: Dict[str, Any], other_meta: Dict[str, Any], label: str) -> None:
    if other_meta["shape"] != ref_meta["shape"]:
        raise DeltaReportValidationError(
            f"Grid shape mismatch for {label}: {other_meta['shape']} != {ref_meta['shape']}"
        )
    if other_meta["crs"] != ref_meta["crs"]:
        raise DeltaReportValidationError(
            f"CRS mismatch for {label}: {other_meta['crs']} != {ref_meta['crs']}"
        )
    if not ref_meta["transform"].almost_equals(other_meta["transform"], precision=1e-4):
        raise DeltaReportValidationError(
            f"Affine transform mismatch for {label}: {other_meta['transform']} != {ref_meta['transform']}"
        )


def _valid_value_mask(arr: np.ndarray, declared_nodata: Optional[float]) -> np.ndarray:
    mask = np.isfinite(arr) & (arr != float(NODATA_VALUE))
    if declared_nodata is not None and not (isinstance(declared_nodata, float) and math.isnan(declared_nodata)):
        mask &= arr != float(declared_nodata)
    return mask


def _build_aoi_mask_from_postgis(
    village_id: int,
    ref_shape: Tuple[int, int],
    ref_transform: Any,
    ref_crs: Any,
) -> np.ndarray:
    from villages.models import Village

    village = Village.objects.filter(pk=village_id).first()
    if village is None or village.boundary is None:
        raise DeltaReportValidationError(
            f"Cannot derive AOI denominator: Village {village_id} or its boundary is missing in PostGIS."
        )
    geom = wkb.loads(bytes(village.boundary.wkb))
    transformer = Transformer.from_crs("EPSG:4326", ref_crs, always_xy=True)
    geom_proj = shapely_transform(transformer.transform, geom)
    return ~geometry_mask(
        [geom_proj],
        out_shape=ref_shape,
        transform=ref_transform,
        invert=False,
        all_touched=False,
    )


def _json_safe_float(val: float, digits: int = 6) -> float:
    fval = float(val)
    if not math.isfinite(fval):
        raise DeltaReportValidationError(f"Non-finite statistic produced: {fval!r}")
    return round(fval, digits)


def _summarize_values(vals: np.ndarray) -> Dict[str, float]:
    vals_f64 = vals.astype(np.float64, copy=False)
    p10, p25, p75, p90 = np.percentile(vals_f64, [10, 25, 75, 90], method=PERCENTILE_METHOD)
    return {
        "mean": _json_safe_float(float(np.mean(vals_f64)), 4),
        "median": _json_safe_float(float(np.median(vals_f64)), 4),
        "std": _json_safe_float(float(np.std(vals_f64, ddof=0)), 4),
        "min": _json_safe_float(float(np.min(vals_f64)), 4),
        "max": _json_safe_float(float(np.max(vals_f64)), 4),
        "p10": _json_safe_float(float(p10), 4),
        "p25": _json_safe_float(float(p25), 4),
        "p75": _json_safe_float(float(p75), 4),
        "p90": _json_safe_float(float(p90), 4),
    }


def _compute_s2_index_stats(
    index_name: str,
    path_2024: Path,
    path_2026: Path,
    path_delta: Path,
    aoi_mask: np.ndarray,
    ref_meta: Dict[str, Any],
    near_zero_threshold: float,
) -> Dict[str, Any]:
    arr_24, meta_24 = _read_float_raster(path_2024)
    arr_26, meta_26 = _read_float_raster(path_2026)
    arr_d, meta_d = _read_float_raster(path_delta)

    _assert_same_grid(ref_meta, meta_24, f"{index_name}_2024")
    _assert_same_grid(ref_meta, meta_26, f"{index_name}_2026")
    _assert_same_grid(ref_meta, meta_d, f"delta_{index_name}")

    valid = (
        aoi_mask
        & _valid_value_mask(arr_24, meta_24["nodata"])
        & _valid_value_mask(arr_26, meta_26["nodata"])
        & _valid_value_mask(arr_d, meta_d["nodata"])
    )
    valid_count = int(np.sum(valid))
    if valid_count == 0:
        raise DeltaReportValidationError(
            f"No valid common pixels in AOI for {index_name} delta computation."
        )

    v24 = arr_24[valid].astype(np.float64)
    v26 = arr_26[valid].astype(np.float64)
    vd = arr_d[valid].astype(np.float64)

    max_abs_err = float(np.max(np.abs(vd - (v26 - v24))))
    if not math.isfinite(max_abs_err) or max_abs_err > DELTA_CONSISTENCY_ATOL:
        raise DeltaReportValidationError(
            f"Stored {index_name} delta deviates from (epoch_2026 - epoch_2024): "
            f"max_abs_err={max_abs_err:.6e} > {DELTA_CONSISTENCY_ATOL:.1e}"
        )

    aoi_denom = int(np.sum(aoi_mask))
    neg_count = int(np.sum(vd < -near_zero_threshold))
    near_zero_count = int(np.sum(np.abs(vd) <= near_zero_threshold))
    pos_count = int(np.sum(vd > near_zero_threshold))

    neg_pct_raw = (neg_count / valid_count) * 100.0
    near_zero_pct_raw = (near_zero_count / valid_count) * 100.0
    pos_pct_raw = (pos_count / valid_count) * 100.0
    if abs((neg_pct_raw + near_zero_pct_raw + pos_pct_raw) - 100.0) > 1e-6:
        raise DeltaReportValidationError(f"Distribution percentages do not sum to 100% for {index_name}.")

    return {
        "valid_pixel_count": valid_count,
        "valid_coverage_pct": _json_safe_float((valid_count / aoi_denom) * 100.0, 2),
        "delta_consistency_max_abs_err": float(max_abs_err),
        "epoch_2024": {
            "mean": _json_safe_float(float(np.mean(v24)), 4),
            "median": _json_safe_float(float(np.median(v24)), 4),
        },
        "epoch_2026": {
            "mean": _json_safe_float(float(np.mean(v26)), 4),
            "median": _json_safe_float(float(np.median(v26)), 4),
        },
        "delta": _summarize_values(vd),
        "distribution": {
            "near_zero_threshold": float(near_zero_threshold),
            "negative_count": neg_count,
            "near_zero_count": near_zero_count,
            "positive_count": pos_count,
            "negative_pct": _json_safe_float(neg_pct_raw, 2),
            "near_zero_pct": _json_safe_float(near_zero_pct_raw, 2),
            "positive_pct": _json_safe_float(pos_pct_raw, 2),
            "note": NEAR_ZERO_NOTE,
        },
    }


def _read_optical_provenance(
    village_id: int,
    media_root_path: Path,
    s2_2024_path: Path,
    s2_2026_path: Path,
) -> Dict[str, Any]:
    s2_2024_scene_id = s2_2024_path.parent.name if s2_2024_path.parent.name.startswith("S2") else "UNKNOWN"
    s2_2024_date = _parse_scene_date(s2_2024_scene_id) or "NOT_AVAILABLE"

    prov_path = media_root_path / "satellite" / "optical" / f"village_{village_id}" / "optical_provenance.json"
    obs_path = media_root_path / "satellite" / "optical" / f"village_{village_id}" / "optical_obs_count.tif"

    s2_2026_scenes: Any = "NOT_AVAILABLE"
    s2_2026_dates: Any = "NOT_AVAILABLE"
    obs_stats: Any = "NOT_AVAILABLE"

    if village_id in ISOLATED_2026_INPUT_VILLAGE_IDS:
        # Bhadla & Gahmar use isolated pure Oct-Nov 2026 single-scene canonical inputs
        with rasterio.open(s2_2026_path) as ds:
            src_tag = (ds.tags() or {}).get("SOURCE_SCENE") or (ds.tags() or {}).get("SCENE_ID")
        s2_2026_scenes = [src_tag] if src_tag else "NOT_AVAILABLE"
        d = _parse_scene_date(src_tag) if src_tag else None
        s2_2026_dates = [d] if d else "NOT_AVAILABLE"
    else:
        if s2_2026_path.parent.name.startswith("S2"):
            sid = s2_2026_path.parent.name
            s2_2026_scenes = [sid]
            d = _parse_scene_date(sid)
            s2_2026_dates = [d] if d else "NOT_AVAILABLE"
        elif prov_path.is_file():
            try:
                prov = json.loads(prov_path.read_text(encoding="utf-8"))
                s2_2026_scenes = prov.get("source_scenes") or "NOT_AVAILABLE"
                s2_2026_dates = prov.get("observation_dates") or "NOT_AVAILABLE"
            except (OSError, json.JSONDecodeError):
                pass
        if obs_path.is_file():
            try:
                with rasterio.open(obs_path) as ods:
                    oarr = ods.read(1)
                    pos = oarr[oarr > 0]
                    if pos.size > 0:
                        obs_stats = {
                            "min_obs": int(pos.min()),
                            "median_obs": float(np.median(pos)),
                            "max_obs": int(pos.max()),
                        }
            except Exception:
                pass

    return {
        "s2_2024_scene_id": s2_2024_scene_id,
        "s2_2024_acquisition_date": s2_2024_date,
        "s2_2026_scene_ids": s2_2026_scenes,
        "s2_2026_observation_dates": s2_2026_dates,
        "s2_2026_observation_count_stats": obs_stats,
        "boa_add_offset_corrected": "UNKNOWN",
    }


def compute_village_delta_report(
    village_id: int,
    near_zero_threshold: float = 0.05,
    media_root: Optional[str] = None,
    docs_dir: Optional[Path] = None,
    metadata_path: Optional[Path] = None,
    aoi_mask: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """
    Compute complete, reproducible village-level NDVI, NDWI, and SAR delta statistics
    from native Phase 4 GeoTIFFs.
    """
    vid = _validate_village_id(village_id)
    thr = _validate_threshold(near_zero_threshold)
    sources = resolve_village_source_paths(vid, media_root=media_root, docs_dir=docs_dir)

    _, ref_meta = _read_float_raster(sources["delta_ndvi"])
    ref_shape = ref_meta["shape"]

    if aoi_mask is not None:
        mask_arr = np.asarray(aoi_mask, dtype=bool)
        if mask_arr.shape != ref_shape:
            raise DeltaReportValidationError(
                f"Supplied aoi_mask shape {mask_arr.shape} != raster shape {ref_shape}"
            )
    else:
        mask_arr = _build_aoi_mask_from_postgis(
            vid,
            ref_shape=ref_shape,
            ref_transform=ref_meta["transform"],
            ref_crs=ref_meta["crs"],
        )

    aoi_denom = int(np.sum(mask_arr))
    if aoi_denom <= 0:
        raise DeltaReportValidationError(f"AOI denominator must be positive for village {vid}, got {aoi_denom}")

    ndvi_stats = _compute_s2_index_stats(
        "ndvi",
        sources["s2_2024_ndvi"],
        sources["s2_2026_ndvi"],
        sources["delta_ndvi"],
        mask_arr,
        ref_meta,
        thr,
    )
    ndwi_stats = _compute_s2_index_stats(
        "ndwi",
        sources["s2_2024_ndwi"],
        sources["s2_2026_ndwi"],
        sources["delta_ndwi"],
        mask_arr,
        ref_meta,
        thr,
    )

    if not sources["s1_included"]:
        sar_block: Dict[str, Any] = {
            "status": "excluded_with_reason",
            "available": False,
            "exclusion_reason": EXCLUDED_S1_VILLAGE_IDS.get(
                vid,
                "EXCLUDED_WITH_REASON: Sentinel-1 SAR excluded for failing valid-overlap gate.",
            ),
            "metrics": None,
        }
    else:
        sar_metrics: Dict[str, Any] = {}
        for layer_id, spath in sources["sar_paths"].items():
            sarr, smeta = _read_float_raster(spath)
            _assert_same_grid(ref_meta, smeta, layer_id)
            svalid = mask_arr & _valid_value_mask(sarr, smeta["nodata"])
            scount = int(np.sum(svalid))
            if scount == 0:
                raise DeltaReportValidationError(f"No valid AOI pixels for {layer_id} in village {vid}")
            svals = sarr[svalid].astype(np.float64)
            sar_metrics[layer_id] = {
                "valid_pixel_count": scount,
                "valid_coverage_pct": _json_safe_float((scount / aoi_denom) * 100.0, 2),
                **_summarize_values(svals),
            }
        sar_block = {
            "status": "available",
            "available": True,
            "exclusion_reason": None,
            "metrics": sar_metrics,
        }

    opt_prov = _read_optical_provenance(
        vid,
        sources["media_root_path"],
        sources["s2_2024_ndvi"],
        sources["s2_2026_ndvi"],
    )

    state = "UNKNOWN"
    scientific_audit: Any = "NOT_AVAILABLE"
    human_review: Any = "NOT_AVAILABLE"
    limitations: List[str] = []
    try:
        bundle = get_village_phase4_bundle(
            vid,
            metadata_path=metadata_path,
            media_root=str(sources["media_root_path"]),
        )
        state = bundle.get("state", "UNKNOWN")
        scientific_audit = bundle.get("scientific_audit", "NOT_AVAILABLE")
        human_review = bundle.get("human_review", "NOT_AVAILABLE")
        hr_lim = (human_review or {}).get("limitations") if isinstance(human_review, dict) else None
        if hr_lim:
            limitations.append(str(hr_lim))
        limitations.extend(str(x) for x in (bundle.get("review_limitations") or []))
    except Phase4MetadataError:
        pass

    return {
        "village_id": vid,
        "village_name": sources["village_name"],
        "state": state,
        "canonical_crs": str(ref_meta["crs"]),
        "canonical_shape": [ref_shape[0], ref_shape[1]],
        "aoi_denominator_px": aoi_denom,
        "statistical_definitions": {
            "accumulator_dtype": "float64",
            "std_ddof": 0,
            "percentile_method": PERCENTILE_METHOD,
            "delta_consistency_atol": DELTA_CONSISTENCY_ATOL,
            "near_zero_threshold": float(thr),
            "near_zero_note": NEAR_ZERO_NOTE,
        },
        "provenance": {
            **opt_prov,
            "s2_2026_source_mode": sources["s2_2026_source_mode"],
            "s1_2024_scene_id": Path(sources["s1_2024_dir"]).name if sources["s1_2024_dir"] else "NOT_AVAILABLE",
            "s1_2026_scene_id": Path(sources["s1_2026_dir"]).name if sources["s1_2026_dir"] else "NOT_AVAILABLE",
        },
        "s2": {
            "ndvi": ndvi_stats,
            "ndwi": ndwi_stats,
        },
        "s1": sar_block,
        "scientific_audit": scientific_audit,
        "human_review": human_review,
        "limitations": limitations,
        "scientific_guardrails": list(SCIENTIFIC_GUARDRAILS),
    }
