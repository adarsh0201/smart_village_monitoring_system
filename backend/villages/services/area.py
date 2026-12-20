"""
Validated Projected & Equal-Area Calculation Utilities.

Ensures areas are NEVER computed directly from geographic degrees (EPSG:4326).
Uses WGS 84 / NSIDC EASE-Grid 2.0 Global Equal Area (EPSG:6933) for vector
geometries and in-boundary LULC class accounting, and validates linear units
and affine transforms for projected raster pixel area calculations.
"""

import json
import math
import numpy as np
from pyproj import CRS, Transformer
import rasterio
from rasterio.features import geometry_mask, shapes as raster_shapes
import shapely
import shapely.geometry
from shapely.ops import transform as shapely_transform, unary_union


EQUAL_AREA_CRS = "EPSG:6933"


def _to_shapely(geom):
    if geom is None:
        raise ValueError("Geometry is None; cannot compute area.")
    if hasattr(geom, "geojson"):
        if getattr(geom, "empty", False):
            raise ValueError("Geometry is empty; cannot compute area.")
        if hasattr(geom, "valid") and not geom.valid:
            reason = getattr(geom, "valid_reason", "invalid topology")
            raise ValueError(f"Geometry is topologically invalid: {reason}")
        shp = shapely.geometry.shape(json.loads(geom.geojson))
    else:
        shp = geom
    if shp is None or shp.is_empty:
        raise ValueError("Geometry is empty; cannot compute area.")
    if not shp.is_valid:
        raise ValueError("Geometry is topologically invalid; cannot compute area.")
    return shp


def _transform_geometry(geom, source_crs, target_crs):
    tx = Transformer.from_crs(source_crs, target_crs, always_xy=True)
    if hasattr(shapely, "transform"):
        out = shapely.transform(geom, lambda coords: np.column_stack(tx.transform(coords[:, 0], coords[:, 1])))
    else:
        out = shapely_transform(tx.transform, geom)
    if hasattr(shapely, "make_valid") and not out.is_valid:
        out = shapely.make_valid(out)
    return out


def calculate_geometry_area_hectares(geom, source_crs="EPSG:4326"):
    """
    Compute exact area in hectares and km^2 for a valid non-empty polygon geometry
    by projecting it into equal-area EPSG:6933 (meters^2).
    Raises ValueError on None, empty, or topologically invalid geometries or invalid CRS.
    """
    if source_crs is None:
        raise ValueError("Source CRS is missing; cannot reproject geometry for area calculation.")
    CRS.from_user_input(source_crs)
    shp = _to_shapely(geom)
    projected = _transform_geometry(shp, source_crs, EQUAL_AREA_CRS)
    area_m2 = float(projected.area)
    if not math.isfinite(area_m2) or area_m2 < 0.0:
        raise ValueError(f"Computed non-finite or negative area ({area_m2}) in {EQUAL_AREA_CRS}.")
    area_ha = area_m2 / 10000.0
    return {
        "area_hectares": round(area_ha, 4),
        "area_sq_km": round(area_ha / 100.0, 6),
        "method": EQUAL_AREA_CRS,
    }


def get_raster_pixel_area_hectares(crs, affine_transform):
    """
    Compute pixel area in hectares from a projected raster CRS and affine transform.
    Raises ValueError if the raster CRS is missing, geographic (degrees), non-projected,
    uses non-linear axis units, or has a missing/degenerate affine transform.
    """
    if crs is None:
        raise ValueError("Raster CRS is missing; cannot verify linear units for area calculation.")
    try:
        parsed_crs = CRS.from_user_input(crs)
    except Exception as exc:
        raise ValueError(f"Invalid raster CRS ({crs}): {exc}") from exc

    if parsed_crs.is_geographic or not parsed_crs.is_projected:
        raise ValueError(
            f"Cannot compute pixel area directly from non-projected/geographic CRS ({parsed_crs.to_string()}). "
            "Reproject to a projected meter-based CRS (e.g. UTM or EPSG:6933) first."
        )

    if affine_transform is None:
        raise ValueError("Raster affine transform is missing.")
    try:
        a = float(affine_transform.a)
        b = float(affine_transform.b)
        d = float(affine_transform.d)
        e = float(affine_transform.e)
    except Exception as exc:
        raise ValueError(f"Invalid raster affine transform: {exc}") from exc

    det = abs(a * e - b * d)
    if not math.isfinite(det) or det <= 0.0:
        raise ValueError(f"Degenerate or zero-resolution raster affine transform (det={det}).")

    axes = getattr(parsed_crs, "axis_info", None) or []
    if len(axes) < 2:
        raise ValueError(f"Projected CRS ({parsed_crs.to_string()}) lacks two linear axes.")
    ux = axes[0].unit_conversion_factor
    uy = axes[1].unit_conversion_factor
    if ux is None or uy is None or ux <= 0.0 or uy <= 0.0:
        raise ValueError(f"Projected CRS ({parsed_crs.to_string()}) has invalid linear axis conversion factor.")

    pixel_area_m2 = det * float(ux) * float(uy)
    if not math.isfinite(pixel_area_m2) or pixel_area_m2 <= 0.0:
        raise ValueError(f"Invalid computed pixel area in m^2: {pixel_area_m2}.")
    return pixel_area_m2 / 10000.0


def calculate_raster_area_summary(pixel_count, crs, affine_transform):
    """Compute area in hectares and km^2 for N pixels of a projected raster."""
    px_ha = get_raster_pixel_area_hectares(crs, affine_transform)
    area_ha = float(pixel_count) * px_ha
    return {
        "pixels": int(pixel_count),
        "pixel_area_hectares": round(px_ha, 6),
        "area_hectares": round(area_ha, 4),
        "area_sq_km": round(area_ha / 100.0, 6),
    }


def is_boundary_authority_unestablished(village):
    """Return True for abandoned/special sites (e.g. Kuldhara) lacking an official administrative boundary."""
    if village is None:
        return False
    return (getattr(village, "name", "") or "").strip().lower() == "kuldhara"


def get_village_boundary_authority_meta(village):
    """
    Distinguish official administrative boundaries, unverified boundaries,
    and abandoned/project-defined analysis sites (Kuldhara).
    """
    if village is None or getattr(village, "boundary", None) is None or not getattr(village.boundary, "valid", False):
        return {
            "boundary_authority": "boundary_missing",
            "is_official_administrative_boundary": False,
            "area_scope": "unclipped_raster_grid",
            "analysis_area_hectares": None,
            "official_village_area_hectares": None,
            "area_note": "No valid village boundary geometry is stored in PostGIS.",
        }

    bnd_ha = calculate_geometry_area_hectares(village.boundary)["area_hectares"]
    reg_status = (getattr(village, "registry_status", "unverified") or "unverified").lower()

    if is_boundary_authority_unestablished(village):
        return {
            "boundary_authority": "boundary_authority_not_established",
            "is_official_administrative_boundary": False,
            "area_scope": "mapped_analysis_area",
            "analysis_area_hectares": bnd_ha,
            "official_village_area_hectares": None,
            "area_note": (
                "Kuldhara is an abandoned settlement without an established official administrative "
                "village boundary. Spatial metrics apply to the project-defined mapped analysis area (EPSG:6933)."
            ),
        }

    is_verified = reg_status == "verified"
    return {
        "boundary_authority": "verified" if is_verified else "registry_unverified",
        "is_official_administrative_boundary": is_verified,
        "area_scope": "official_boundary" if is_verified else "mapped_boundary",
        "analysis_area_hectares": bnd_ha,
        "official_village_area_hectares": bnd_ha if is_verified else None,
        "area_note": (
            "Areas computed inside verified administrative boundary (EPSG:6933)."
            if is_verified
            else "Boundary geometry is valid in EPSG:6933, while official registry provenance remains unverified."
        ),
    }


def _round_hectares_preserving_sum(exact_areas_ha, decimals=2):
    """Largest-remainder (Hamilton) rounding so class hectares sum strictly to total rounded hectares."""
    scale = 10 ** decimals
    target_total = round(sum(exact_areas_ha.values()) * scale)
    floors = {k: int(math.floor(v * scale + 1e-12)) for k, v in exact_areas_ha.items()}
    remainder_units = target_total - sum(floors.values())
    remainders = sorted(
        exact_areas_ha.keys(),
        key=lambda k: (-(exact_areas_ha[k] * scale - floors[k]), k),
    )
    for k in remainders[:max(0, remainder_units)]:
        floors[k] += 1
    return {k: round(floors[k] / scale, decimals) for k in exact_areas_ha}


def compute_in_boundary_lulc_breakdown(raster_path, village, classes_meta):
    """
    Compute class-wise LULC area breakdown strictly inside the village boundary in EPSG:6933.
    Excludes exterior all_touched=True raster cells from village totals and separates NoData.
    Falls back to projected pixel accounting only when `village` has no boundary geometry,
    still validating projected CRS & affine transform (rejecting EPSG:4326).
    """
    with rasterio.open(raster_path) as src:
        arr = src.read(1)
        crs = src.crs
        raster_transform = src.transform
        bounds = src.bounds
        tags = src.tags()

    px_ha_native = get_raster_pixel_area_hectares(crs, raster_transform)
    res_x_m = round(abs(float(raster_transform.a)), 2)
    res_y_m = round(abs(float(raster_transform.e)), 2)

    if CRS.from_user_input(crs) == CRS.from_user_input("EPSG:4326"):
        leaflet_bounds = [
            [round(bounds.bottom, 6), round(bounds.left, 6)],
            [round(bounds.top, 6), round(bounds.right, 6)],
        ]
    else:
        tx_wgs = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
        west, south = tx_wgs.transform(bounds.left, bounds.bottom)
        east, north = tx_wgs.transform(bounds.right, bounds.top)
        leaflet_bounds = [[round(south, 6), round(west, 6)], [round(north, 6), round(east, 6)]]

    total_grid_pixels = int(arr.size)
    grid_valid_pixels = int(np.count_nonzero(arr != 0))
    auth_meta = get_village_boundary_authority_meta(village)
    has_boundary = bool(village is not None and getattr(village, "boundary", None) is not None and getattr(village.boundary, "valid", False))

    if has_boundary:
        shp_wgs = shapely.geometry.shape(json.loads(village.boundary.geojson))
        shp_6933 = _transform_geometry(shp_wgs, "EPSG:4326", EQUAL_AREA_CRS)
        boundary_area_m2 = float(shp_6933.area)
        boundary_area_ha = round(boundary_area_m2 / 10000.0, 4)

        shp_proj = _transform_geometry(shp_wgs, "EPSG:4326", crs)
        aoi_centre_mask = ~geometry_mask([shp_proj], out_shape=arr.shape, transform=raster_transform, invert=False, all_touched=False)
        aoi_touched_mask = ~geometry_mask([shp_proj], out_shape=arr.shape, transform=raster_transform, invert=False, all_touched=True)

        exterior_pixels_excluded = int(np.count_nonzero((arr != 0) & (~aoi_touched_mask)))
        arr_in_poly = np.where(aoi_touched_mask, arr, 0).astype(np.uint8)

        by_cls_geoms = {}
        for g, val in raster_shapes(arr_in_poly, mask=(arr_in_poly != 0), transform=raster_transform):
            by_cls_geoms.setdefault(int(val), []).append(shapely.geometry.shape(g))

        seg_len = max(float(res_x_m), float(res_y_m), 25.0)
        exact_cls_ha = {}
        for cls_int, gl in by_cls_geoms.items():
            merged = unary_union(gl)
            if hasattr(shapely, "make_valid") and not merged.is_valid:
                merged = shapely.make_valid(merged)
            if hasattr(shapely, "segmentize") and not merged.is_empty:
                merged = shapely.segmentize(merged, max_segment_length=seg_len)
            merged_6933 = _transform_geometry(merged, crs, EQUAL_AREA_CRS)
            inter_m2 = max(0.0, float(shp_6933.intersection(merged_6933).area))
            exact_cls_ha[cls_int] = inter_m2 / 10000.0

        # Clamp slight floating overshoot if intersection sum exceeds boundary by 1e-9
        total_exact_ha = min(boundary_area_m2 / 10000.0, sum(exact_cls_ha.values()))
        rounded_cls_ha = _round_hectares_preserving_sum(exact_cls_ha, decimals=2) if exact_cls_ha else {}
        total_area_hectares = round(sum(rounded_cls_ha.values()), 2)
        classified_ha_exact = round(total_exact_ha, 4)
        nodata_in_boundary_ha = round(max(0.0, boundary_area_ha - classified_ha_exact), 4)

        valid_centre_pixels = int(np.count_nonzero((arr != 0) & aoi_centre_mask))
        all_touched_valid_pixels = int(np.count_nonzero((arr != 0) & aoi_touched_mask))

        breakdown = []
        for cls_int in sorted(exact_cls_ha.keys()):
            centre_px = int(np.count_nonzero((arr == cls_int) & aoi_centre_mask))
            touched_px = int(np.count_nonzero((arr == cls_int) & aoi_touched_mask))
            cls_ha_2 = rounded_cls_ha[cls_int]
            cls_ha_4 = round(exact_cls_ha[cls_int], 4)
            pct = round((exact_cls_ha[cls_int] / total_exact_ha) * 100.0, 2) if total_exact_ha > 0 else 0.0
            bnd_pct = round((exact_cls_ha[cls_int] / (boundary_area_m2 / 10000.0)) * 100.0, 2) if boundary_area_m2 > 0 else 0.0
            meta = classes_meta.get(cls_int, {
                "name": f"Class {cls_int}",
                "color": "#607d8b",
                "description": "Unclassified Land Cover",
            })
            breakdown.append({
                "class_id": cls_int,
                "name": meta["name"],
                "pixels": centre_px,
                "all_touched_pixels": touched_px,
                "hectares": cls_ha_2,
                "area_hectares_exact": cls_ha_4,
                "percentage": pct,
                "boundary_percentage": bnd_pct,
                "color": meta["color"],
                "description": meta["description"],
            })
        breakdown.sort(key=lambda x: x["hectares"], reverse=True)
        return {
            "area_crs": EQUAL_AREA_CRS,
            "total_area_hectares": total_area_hectares,
            "classified_in_boundary_ha": classified_ha_exact,
            "boundary_area_hectares": boundary_area_ha,
            "nodata_in_boundary_ha": nodata_in_boundary_ha,
            "valid_pixels": valid_centre_pixels,
            "all_touched_valid_pixels": all_touched_valid_pixels,
            "grid_classified_pixels": grid_valid_pixels,
            "exterior_pixels_excluded": exterior_pixels_excluded,
            "total_grid_pixels": total_grid_pixels,
            "pixel_resolution_m": [res_x_m, res_y_m],
            "pixel_area_hectares": round(px_ha_native, 6),
            "bounds": leaflet_bounds,
            "tags": tags,
            "breakdown": breakdown,
            **auth_meta,
        }

    # Unclipped fallback when no polygon boundary exists (test / provisional grid)
    unique_classes, counts = np.unique(arr[arr != 0], return_counts=True)
    exact_cls_ha = {int(c): float(cnt) * px_ha_native for c, cnt in zip(unique_classes, counts)}
    rounded_cls_ha = _round_hectares_preserving_sum(exact_cls_ha, decimals=2) if exact_cls_ha else {}
    total_exact_ha = sum(exact_cls_ha.values())
    total_area_hectares = round(sum(rounded_cls_ha.values()), 2)

    breakdown = []
    for cls_int in sorted(exact_cls_ha.keys()):
        cnt = int(np.count_nonzero(arr == cls_int))
        meta = classes_meta.get(cls_int, {
            "name": f"Class {cls_int}",
            "color": "#607d8b",
            "description": "Unclassified Land Cover",
        })
        breakdown.append({
            "class_id": cls_int,
            "name": meta["name"],
            "pixels": cnt,
            "all_touched_pixels": cnt,
            "hectares": rounded_cls_ha[cls_int],
            "area_hectares_exact": round(exact_cls_ha[cls_int], 4),
            "percentage": round((exact_cls_ha[cls_int] / total_exact_ha) * 100.0, 2) if total_exact_ha > 0 else 0.0,
            "boundary_percentage": None,
            "color": meta["color"],
            "description": meta["description"],
        })
    breakdown.sort(key=lambda x: x["hectares"], reverse=True)
    return {
        "area_crs": str(crs),
        "total_area_hectares": total_area_hectares,
        "classified_in_boundary_ha": round(total_exact_ha, 4),
        "boundary_area_hectares": None,
        "nodata_in_boundary_ha": None,
        "valid_pixels": grid_valid_pixels,
        "all_touched_valid_pixels": grid_valid_pixels,
        "grid_classified_pixels": grid_valid_pixels,
        "exterior_pixels_excluded": 0,
        "total_grid_pixels": total_grid_pixels,
        "pixel_resolution_m": [res_x_m, res_y_m],
        "pixel_area_hectares": round(px_ha_native, 6),
        "bounds": leaflet_bounds,
        "tags": tags,
        "breakdown": breakdown,
        **auth_meta,
    }
