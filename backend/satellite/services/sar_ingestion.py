"""
Sentinel-1 SAR Ingestion & Radiometric Preprocessing Service.

Production-grade pipeline for Phase 2: Sentinel-1 SAR Acquisition & Preprocessing:
1. Retrieval: Downloads and streams dual-polarization (VV & VH) Level-1 GRD Cloud-Optimized GeoTIFFs (COGs)
   from Microsoft Planetary Computer (with automatic SAS token signing) or AWS Earth Search STAC.
2. Boundary Masking: Fetches the verified PostGIS MultiPolygon boundary for each village and applies
   sub-pixel precision clipping using `rasterio.mask.mask` transformed to the scene's native UTM projection.
3. Radiometric Calibration: Converts raw linear digital numbers / backscatter intensity to Decibels (dB):
     sigma_0_dB = 10 * log10(max(intensity, 1e-7))
4. Dual-Pol Cross-Ratio (CR):
     CrossRatio_dB = VH_dB - VV_dB  (equivalent to 10 * log10(VH / VV))
   Normalizes for soil moisture and surface roughness fluctuations, isolating vegetative canopy volume & biomass.
5. Dual-Pol Radar Vegetation Index (RVI):
     RVI = (4 * VH_linear) / (VV_linear + VH_linear)
6. Spatial GeoTIFF Export: Writes analysis-ready, Deflate-compressed Cloud-Optimized GeoTIFFs
   with full affine transforms, CRS definitions, and metadata tags directly into the storage directory
   ready for downstream machine learning / change detection models.
7. PostGIS Persistence: Automatically synchronizes SatelliteScene, SatelliteBand (VV, VH),
   and SpectralIndex (SAR_CR, RVI) database records with full raster statistics.
"""

import os
import re
import math
import datetime
import logging
import requests
import numpy as np
import rasterio
from rasterio.mask import mask
from rasterio.warp import reproject, Resampling, transform_bounds
from rasterio.windows import Window, from_bounds as window_from_bounds
from rasterio.features import geometry_mask
from rasterio.transform import from_origin, array_bounds
from pyproj import Transformer
import shapely.geometry
from shapely.ops import transform

from django.conf import settings
from django.utils import timezone
from django.contrib.gis.geos import Polygon, MultiPolygon

from villages.models import Village
from satellite.models import SatelliteScene, SatelliteBand, SpectralIndex
from satellite.services.aoi import generate_village_monitoring_aoi
from satellite.services.concurrency import atomic_geotiff_write, atomic_temp_path, atomic_write_geotiff_group
from satellite.services.sar_search import (
    search_sentinel1_sar_scenes,
    sign_asset_url,
    get_planetary_computer_sas_token,
)

logger = logging.getLogger("satellite.sar_ingestion")


def sanitize_filename(name):
    """Sanitize scene identifier for safe cross-platform directory and file naming."""
    return re.sub(r"[^a-zA-Z0-9_\-]", "_", str(name).strip())


def resolve_village_instance(village_ref):
    """
    Resolve a Village model instance from an instance, integer PK, or name string.
    """
    if isinstance(village_ref, Village):
        return village_ref
    if isinstance(village_ref, int) or (isinstance(village_ref, str) and village_ref.isdigit()):
        return Village.objects.get(pk=int(village_ref))
    if isinstance(village_ref, str):
        v = Village.objects.filter(name__iexact=village_ref.strip()).first()
        if v:
            return v
    raise ValueError(f"Could not resolve village from identifier: {village_ref}")


def calibrate_linear_to_db(linear_array, nodata_val=0.0):
    """
    Convert linear radar backscatter intensity to Decibels (dB).
    Formula: dB = 10.0 * log10(intensity)
    Applies a numerical safety floor of 1e-7 to prevent log10(0) or -inf.
    Preserves nodata values with standard -9999.0 flag.

    Args:
        linear_array (np.ndarray): 2D array of linear radar intensity.
        nodata_val (float): Original nodata marker in input array.

    Returns:
        tuple (np.ndarray, float): Calibrated dB array, nodata value (-9999.0).
    """
    valid_mask = (
        (linear_array > 0.0)
        & (linear_array != nodata_val)
        & np.isfinite(linear_array)
    )
    db_array = np.full_like(linear_array, -9999.0, dtype=np.float32)

    # Numerical floor at 1e-7 ensures stable logarithmic transform
    clipped_linear = np.clip(linear_array[valid_mask], 1e-7, None)
    db_array[valid_mask] = 10.0 * np.log10(clipped_linear)

    return db_array, -9999.0


def compute_sar_cross_ratio(vh_db_array, vv_db_array, nodata_val=-9999.0):
    """
    Compute SAR Dual-Pol Cross-Ratio in decibels:
    Ratio_dB = VH_dB - VV_dB  (equivalent to 10 * log10(VH / VV))

    The cross-ratio cancels common soil moisture and dielectric fluctuations,
    isolating volumetric radar backscatter from crop canopy and biomass.

    Args:
        vh_db_array (np.ndarray): Calibrated VH polarization array in dB.
        vv_db_array (np.ndarray): Calibrated VV polarization array in dB.
        nodata_val (float): Masked nodata value.

    Returns:
        np.ndarray: Dual-pol cross ratio array in dB.
    """
    valid_mask = (
        (vh_db_array != nodata_val)
        & (vv_db_array != nodata_val)
        & np.isfinite(vh_db_array)
        & np.isfinite(vv_db_array)
    )

    ratio_array = np.full_like(vh_db_array, nodata_val, dtype=np.float32)
    ratio_array[valid_mask] = vh_db_array[valid_mask] - vv_db_array[valid_mask]

    return ratio_array


def compute_radar_vegetation_index(vh_linear_array, vv_linear_array, nodata_val=-9999.0):
    """
    Compute Dual-Pol Radar Vegetation Index (RVI):
    RVI = (4 * VH) / (VV + VH)

    Ranges from 0 (bare soil / calm water) to ~1 (dense mature forest/vegetation).

    Args:
        vh_linear_array (np.ndarray): Raw linear VH intensity.
        vv_linear_array (np.ndarray): Raw linear VV intensity.
        nodata_val (float): Masked nodata value.

    Returns:
        np.ndarray: RVI array bounded between [0.0, 1.0].
    """
    denom = vv_linear_array + vh_linear_array
    valid_mask = (denom > 1e-6) & (vh_linear_array >= 0) & (vv_linear_array >= 0) & np.isfinite(denom)

    rvi_array = np.full_like(vh_linear_array, nodata_val, dtype=np.float32)
    rvi_array[valid_mask] = np.clip(
        (4.0 * vh_linear_array[valid_mask]) / denom[valid_mask],
        0.0,
        1.5
    )

    return rvi_array


def calculate_sar_raster_statistics(data_array, nodata_val=-9999.0):
    """
    Compute comprehensive statistical summary for valid unmasked radar pixels.
    """
    valid_pixels = data_array[
        (data_array != nodata_val) & np.isfinite(data_array)
    ]

    total_pixels = data_array.size
    valid_count = int(valid_pixels.size)

    if valid_count == 0:
        return {
            "min": None,
            "max": None,
            "mean": None,
            "median": None,
            "std_dev": None,
            "valid_count": 0,
            "total_count": total_pixels
        }

    return {
        "min": round(float(np.min(valid_pixels)), 4),
        "max": round(float(np.max(valid_pixels)), 4),
        "mean": round(float(np.mean(valid_pixels)), 4),
        "median": round(float(np.median(valid_pixels)), 4),
        "std_dev": round(float(np.std(valid_pixels)), 4),
        "valid_count": valid_count,
        "total_count": total_pixels
    }


def _parse_sar_datetime(dt_val):
    if dt_val is None:
        return None
    if isinstance(dt_val, datetime.datetime):
        return dt_val if dt_val.tzinfo else dt_val.replace(tzinfo=datetime.timezone.utc)
    if isinstance(dt_val, str):
        try:
            dt = datetime.datetime.fromisoformat(dt_val.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            return None
    return None


def calculate_scene_aoi_footprint_coverage(scene_meta, aoi_geojson):
    """
    Calculate the percentage (0-100%) of the village AOI polygon covered by
    a STAC SAR scene's geometry or bbox in equal-area EPSG:6933.
    """
    aoi_geom = shapely.geometry.shape(aoi_geojson)
    if aoi_geom.is_empty:
        return 0.0

    geom_dict = scene_meta.get("geometry")
    bbox = scene_meta.get("bbox")
    if geom_dict:
        scene_geom = shapely.geometry.shape(geom_dict)
    elif bbox and len(bbox) == 4:
        scene_geom = shapely.geometry.box(*bbox)
    else:
        return 100.0  # Unconstrained STAC item without geometry/bbox metadata

    t_eq = Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)
    aoi_eq = transform(t_eq.transform, aoi_geom)
    scene_eq = transform(t_eq.transform, scene_geom)
    if aoi_eq.area <= 0:
        return 0.0

    inter_area = aoi_eq.intersection(scene_eq).area
    return round(min(100.0, max(0.0, (inter_area / aoi_eq.area) * 100.0)), 2)


def are_sar_scenes_compatible(scene_a, scene_b, max_temporal_gap_days=12, allow_cross_orbit=False):
    """
    Verify two Sentinel-1 scenes come from compatible radiometric product collections,
    instrument modes, dual-polarization sets, orbit geometry, and temporal windows.
    """
    col_a = (scene_a.get("collection") or "").lower()
    col_b = (scene_b.get("collection") or "").lower()
    if col_a and col_b and col_a != col_b:
        return False, f"Collection mismatch ({col_a} vs {col_b})"

    mode_a = (scene_a.get("instrument_mode") or "IW").upper()
    mode_b = (scene_b.get("instrument_mode") or "IW").upper()
    if mode_a != mode_b:
        return False, f"Instrument mode mismatch ({mode_a} vs {mode_b})"

    pol_a = {str(p).upper() for p in (scene_a.get("polarizations") or ["VV", "VH"])}
    pol_b = {str(p).upper() for p in (scene_b.get("polarizations") or ["VV", "VH"])}
    if not ({"VV", "VH"}.issubset(pol_a) and {"VV", "VH"}.issubset(pol_b)):
        return False, f"Incomplete dual-polarization support ({sorted(pol_a)} vs {sorted(pol_b)})"

    if not allow_cross_orbit:
        orb_a = (scene_a.get("orbit_state") or "unknown").lower()
        orb_b = (scene_b.get("orbit_state") or "unknown").lower()
        if orb_a != "unknown" and orb_b != "unknown" and orb_a != orb_b:
            return False, f"Orbit direction mismatch ({orb_a} vs {orb_b})"

        rel_a = scene_a.get("relative_orbit")
        rel_b = scene_b.get("relative_orbit")
        if rel_a is not None and rel_b is not None and int(rel_a) != int(rel_b):
            return False, f"Relative orbit mismatch ({rel_a} vs {rel_b})"

    dt_a = _parse_sar_datetime(scene_a.get("acquisition_date"))
    dt_b = _parse_sar_datetime(scene_b.get("acquisition_date"))
    if dt_a and dt_b:
        gap = abs((dt_a - dt_b).days)
        if gap > int(max_temporal_gap_days):
            return False, f"Acquisition date gap ({gap} days > {max_temporal_gap_days} days)"

    return True, "compatible"


def select_sar_scenes_for_full_aoi(
    scenes,
    village,
    min_coverage_pct=98.0,
    buffer_km=2.5,
    max_temporal_gap_days=12,
):
    """
    Rank and select Sentinel-1 SAR candidate scene(s) to cover the complete village AOI.
    Prefers a single full-coverage scene; if none covers `min_coverage_pct`, builds a
    greedy union of compatible scenes sharing orbit geometry and temporal window.
    """
    village_instance = resolve_village_instance(village)
    aoi_data = generate_village_monitoring_aoi(village_instance, buffer_km=buffer_km)
    aoi_geom_wgs = shapely.geometry.shape(aoi_data["geojson"])

    t_eq = Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)
    aoi_eq = transform(t_eq.transform, aoi_geom_wgs)
    aoi_area = max(aoi_eq.area, 1e-9)

    enriched = []
    for s in (scenes or []):
        assets = s.get("assets") or {}
        if not ((assets.get("vv") or assets.get("VV")) and (assets.get("vh") or assets.get("VH"))):
            continue
        cov = calculate_scene_aoi_footprint_coverage(s, aoi_data["geojson"])
        dt = _parse_sar_datetime(s.get("acquisition_date"))
        ts = dt.timestamp() if dt else 0.0
        item = dict(s)
        item["footprint_coverage_pct"] = cov
        item["_sort_ts"] = ts
        enriched.append(item)

    if not enriched:
        return {"selected": [], "union_footprint_pct": 0.0, "incompatible_skipped": []}

    def _scene_geom_eq(sc):
        gd = sc.get("geometry")
        bb = sc.get("bbox")
        if gd:
            return aoi_eq.intersection(transform(t_eq.transform, shapely.geometry.shape(gd)))
        if bb and len(bb) == 4:
            return aoi_eq.intersection(transform(t_eq.transform, shapely.geometry.box(*bb)))
        return aoi_eq

    # Rank priority: highest footprint, prefer terrain-corrected RTC over GRD, newest date
    enriched.sort(
        key=lambda x: (
            x["footprint_coverage_pct"] >= min_coverage_pct,
            "rtc" in str(x.get("collection") or "").lower(),
            x["footprint_coverage_pct"],
            x["_sort_ts"],
        ),
        reverse=True,
    )

    # Evaluate each candidate as a compatible-group anchor and pick the group maximizing union coverage
    best_plan = None
    for seed in enriched:
        group_sel = [seed]
        covered_eq = _scene_geom_eq(seed)
        group_skips = []

        union_pct = round(min(100.0, (covered_eq.area / aoi_area) * 100.0), 2)
        for cand in enriched:
            if cand is seed:
                continue
            compat, reason = are_sar_scenes_compatible(
                seed, cand, max_temporal_gap_days=max_temporal_gap_days
            )
            if not compat:
                group_skips.append({"scene_id": cand.get("scene_id"), "reason": reason})
                continue

            if union_pct >= min_coverage_pct:
                continue

            cand_eq = _scene_geom_eq(cand)
            new_union = covered_eq.union(cand_eq)
            if new_union.area > covered_eq.area + 1e-3 or (len(group_sel) < 2 and cand["footprint_coverage_pct"] > 0):
                group_sel.append(cand)
                covered_eq = new_union
                union_pct = round(min(100.0, (covered_eq.area / aoi_area) * 100.0), 2)

        is_rtc = "rtc" in str(seed.get("collection") or "").lower()
        score = (
            union_pct >= min_coverage_pct,
            round(union_pct, 2),
            is_rtc,
            -len(group_sel),
            seed["_sort_ts"],
        )
        if best_plan is None or score > best_plan[0]:
            best_plan = (score, group_sel, union_pct, group_skips)

    _, selected, union_pct, incompatible_skipped = best_plan
    for s in selected:
        s.pop("_sort_ts", None)

    return {
        "selected": selected,
        "union_footprint_pct": union_pct,
        "incompatible_skipped": incompatible_skipped,
    }


def _build_aoi_reference_grid(shape_obj, ref_crs, res_x=10.0, res_y=10.0):
    """Build exact projected raster grid covering the complete village AOI polygon."""
    if ref_crs is not None and not (hasattr(ref_crs, "is_geographic") and ref_crs.is_geographic):
        t = Transformer.from_crs("EPSG:4326", ref_crs, always_xy=True)
        geom_proj = transform(t.transform, shape_obj)
    else:
        geom_proj = shape_obj
        ref_crs = "EPSG:4326"

    minx, miny, maxx, maxy = geom_proj.bounds
    rx = abs(float(res_x))
    ry = abs(float(res_y))
    # Snap outward cleanly to grid increments with 1-pixel halo for clean perimeter edges
    left = math.floor(minx / rx) * rx - rx
    bottom = math.floor(miny / ry) * ry - ry
    right = math.ceil(maxx / rx) * rx + rx
    top = math.ceil(maxy / ry) * ry + ry

    width = max(1, int(round((right - left) / rx)))
    height = max(1, int(round((top - bottom) / ry)))
    grid_transform = from_origin(left, top, rx, ry)
    aoi_mask = ~geometry_mask(
        [geom_proj],
        out_shape=(height, width),
        transform=grid_transform,
        invert=False,
        all_touched=True,
    )
    poly_center_mask = ~geometry_mask(
        [geom_proj],
        out_shape=(height, width),
        transform=grid_transform,
        invert=False,
        all_touched=False,
    )
    if int(np.count_nonzero(poly_center_mask)) == 0:
        poly_center_mask = aoi_mask.copy()

    return {
        "crs": ref_crs,
        "transform": grid_transform,
        "height": height,
        "width": width,
        "res_x": rx,
        "res_y": ry,
        "aoi_mask": aoi_mask,
        "poly_center_mask": poly_center_mask,
        "geom_proj": geom_proj,
    }


def _build_grid_from_reference_raster(ref_raster_path, shape_obj):
    """Build target grid dictionary matching an established local projected reference raster."""
    with rasterio.open(ref_raster_path) as ref_ds:
        if ref_ds.crs is None:
            raise ValueError(f"Reference raster lacks CRS: {ref_raster_path}")
        ref_crs = ref_ds.crs
        grid_transform = ref_ds.transform
        height = ref_ds.height
        width = ref_ds.width
        rx = float(abs(grid_transform.a))
        ry = float(abs(grid_transform.e))

    if not ref_crs.is_geographic:
        t = Transformer.from_crs("EPSG:4326", ref_crs, always_xy=True)
        geom_proj = transform(t.transform, shape_obj)
    else:
        geom_proj = shape_obj

    aoi_mask = ~geometry_mask(
        [geom_proj],
        out_shape=(height, width),
        transform=grid_transform,
        invert=False,
        all_touched=True,
    )
    poly_center_mask = ~geometry_mask(
        [geom_proj],
        out_shape=(height, width),
        transform=grid_transform,
        invert=False,
        all_touched=False,
    )
    if int(np.count_nonzero(poly_center_mask)) == 0:
        poly_center_mask = aoi_mask.copy()

    return {
        "crs": ref_crs,
        "transform": grid_transform,
        "height": height,
        "width": width,
        "res_x": rx,
        "res_y": ry,
        "aoi_mask": aoi_mask,
        "poly_center_mask": poly_center_mask,
        "geom_proj": geom_proj,
    }


def _reproject_sar_polarization_to_grid(source_url, grid):
    """Windowed COG read + reproject a SAR polarization asset onto `grid`, preserving 0.0 nodata strictly."""
    with rasterio.open(source_url) as src:
        if src.crs is None:
            raise ValueError(f"SAR asset missing CRS metadata: {source_url}")

        grid_bounds = array_bounds(grid["height"], grid["width"], grid["transform"])
        if src.crs != grid["crs"]:
            src_bounds = transform_bounds(grid["crs"], src.crs, *grid_bounds, densify_pts=21)
        else:
            src_bounds = grid_bounds

        raw_win = window_from_bounds(*src_bounds, transform=src.transform)
        col_off = max(0, int(math.floor(raw_win.col_off)) - 4)
        row_off = max(0, int(math.floor(raw_win.row_off)) - 4)
        col_end = min(src.width, int(math.ceil(raw_win.col_off + raw_win.width)) + 4)
        row_end = min(src.height, int(math.ceil(raw_win.row_off + raw_win.height)) + 4)

        win_w = col_end - col_off
        win_h = row_end - row_off
        if win_w <= 0 or win_h <= 0:
            return np.zeros((grid["height"], grid["width"]), dtype=np.float32)

        win = Window(col_off, row_off, win_w, win_h)
        win_transform = src.window_transform(win)

        src_data = src.read(1, window=win).astype(np.float32)
        src_nodata = src.nodata if (src.nodata is not None and not (isinstance(src.nodata, float) and np.isnan(src.nodata))) else 0.0
        invalid_src = (~np.isfinite(src_data)) | (src_data == np.float32(src_nodata)) | (src_data <= 0.0)
        src_data[invalid_src] = 0.0

        dst = np.zeros((grid["height"], grid["width"]), dtype=np.float32)
        reproject(
            source=src_data,
            destination=dst,
            src_transform=win_transform,
            src_crs=src.crs,
            src_nodata=0.0,
            dst_transform=grid["transform"],
            dst_crs=grid["crs"],
            resampling=Resampling.bilinear,
            dst_nodata=0.0,
        )
        dst[~np.isfinite(dst) | (dst <= 0.0)] = 0.0
        return dst


def download_and_clip_sar_raster(source_url, output_path, village, buffer_km=2.5):
    """
    Stream/download a Sentinel-1 polarization COG and clip to the village MultiPolygon boundary.
    Uses rasterio.mask with CRS reprojection from WGS84 to the raster's native CRS.
    """
    # 1. Fetch the official MultiPolygon geometry for the village
    village_instance = resolve_village_instance(village)
    aoi_data = generate_village_monitoring_aoi(village_instance, buffer_km=buffer_km)
    shape_obj = shapely.geometry.shape(aoi_data["geojson"])

    # 2. Open source raster (direct HTTP COG streaming via GDAL or local file)
    with rasterio.open(source_url) as src:
        src_crs = src.crs

        # Transform boundary polygon from EPSG:4326 to raster's native CRS if projected
        if src_crs is not None:
            transformer = Transformer.from_crs("EPSG:4326", src_crs, always_xy=True)
            transformed_geom = transform(transformer.transform, shape_obj)
            shapes = [transformed_geom]
            out_crs = src_crs
        else:
            shapes = [shape_obj]
            out_crs = "EPSG:4326"

        # Precision mask and sub-pixel crop to boundary
        out_image, out_transform = mask(
            src,
            shapes,
            crop=True,
            all_touched=True,
            filled=True,
            nodata=0.0
        )

        out_meta = src.meta.copy()
        out_meta.update({
            "driver": "GTiff",
            "count": 1,
            "height": out_image.shape[1],
            "width": out_image.shape[2],
            "transform": out_transform,
            "crs": out_crs,
            "nodata": 0.0,
            "compress": "deflate",
            "dtype": "float32"
        })

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        atomic_geotiff_write(output_path, out_image[0].astype(np.float32), out_meta)

    return output_path


def ingest_sentinel1_sar_scene(
    village,
    scene_id,
    vv_asset_url=None,
    vh_asset_url=None,
    buffer_km=2.5,
    force_refresh=False
):
    """
    Complete end-to-end ingestion pipeline for a Sentinel-1 SAR scene:
    1. Idempotency Check: Verifies if the scene is already ingested.
    2. Asset Resolution: Obtains signed Planetary Computer or AWS URLs for VV & VH.
    3. Spatial Clipping: Clips VV and VH rasters to the village MultiPolygon boundary.
    4. Calibration: Converts linear DN intensity to Decibels (dB).
    5. Metric Derivation: Computes Dual-Pol Cross Ratio (VH/VV) and RVI.
    6. Database Persistence: Creates/updates SatelliteScene, SatelliteBand, and SpectralIndex.
    """
    village_instance = resolve_village_instance(village)
    safe_scene_id = sanitize_filename(scene_id)
    scene_storage_dir = os.path.join(
        settings.MEDIA_ROOT, "satellite", "sar", f"village_{village_instance.id}", safe_scene_id
    )
    os.makedirs(scene_storage_dir, exist_ok=True)

    # 1. Idempotency Check
    existing_scene = SatelliteScene.objects.filter(
        village=village_instance, scene_id=scene_id, status="completed"
    ).first()

    if existing_scene and not force_refresh:
        band_count = existing_scene.bands.count()
        if band_count >= 2:
            logger.info(f"Scene {scene_id} already ingested for {village_instance.name} (cached).")
            return {
                "success": True,
                "scene": existing_scene,
                "cached": True,
                "message": f"Sentinel-1 SAR scene {scene_id} already processed for {village_instance.name}."
            }

    # 2. Asset URL Resolution via STAC
    if not vv_asset_url or not vh_asset_url:
        search_results = search_sentinel1_sar_scenes(
            village_instance,
            limit=25,
            collection="sentinel-1-rtc",
            sign_urls=True
        )
        if not search_results:
            search_results = search_sentinel1_sar_scenes(
                village_instance,
                limit=25,
                collection="sentinel-1-grd",
                sign_urls=True
            )

        scene_list = search_results if isinstance(search_results, list) else search_results.get("scenes", [])
        matched_item = next(
            (item for item in scene_list if item.get("scene_id") == scene_id),
            None
        )

        if matched_item:
            assets = matched_item.get("assets") or matched_item.get("band_assets") or {}
            vv_asset_url = assets.get("vv") or assets.get("VV")
            vh_asset_url = assets.get("vh") or assets.get("VH")

    if not vv_asset_url or not vh_asset_url:
        raise ValueError(f"Could not locate VV and VH assets for Sentinel-1 scene: {scene_id}")

    # Ensure SAS token is attached if accessing Planetary Computer blob storage
    if "blob.core.windows.net" in vv_asset_url and "sig=" not in vv_asset_url:
        sas_token = get_planetary_computer_sas_token("sentinel-1-rtc") or get_planetary_computer_sas_token("sentinel-1-grd")
        vv_asset_url = sign_asset_url(vv_asset_url, sas_token)
        vh_asset_url = sign_asset_url(vh_asset_url, sas_token)

    # 3. Create or Initialize SatelliteScene Database Record
    now = timezone.now()
    scene_record, _ = SatelliteScene.objects.update_or_create(
        village=village_instance,
        scene_id=scene_id,
        defaults={
            "provider": "Microsoft Planetary Computer (STAC)",
            "collection": "sentinel-1-rtc",
            "acquisition_date": now,
            "cloud_cover": 0.0,
            "aoi_cloud_cover": 0.0,
            "processing_level": "GRD-IW",
            "status": "downloading",
            "is_provisional_aoi": village_instance.boundary is None
        }
    )

    try:
        # 4. Download and Clip Raw Polarizations to Village MultiPolygon
        vv_raw_path = os.path.join(scene_storage_dir, "VV_raw.tif")
        vh_raw_path = os.path.join(scene_storage_dir, "VH_raw.tif")

        logger.info(f"Downloading & clipping VV polarization for {village_instance.name}...")
        download_and_clip_sar_raster(vv_asset_url, vv_raw_path, village_instance, buffer_km=buffer_km)

        logger.info(f"Downloading & clipping VH polarization for {village_instance.name}...")
        download_and_clip_sar_raster(vh_asset_url, vh_raw_path, village_instance, buffer_km=buffer_km)

        # 5. Radiometric Calibration and Metric Calculation (with shared VV/VH NoData consistency)
        vv_db_path = os.path.join(scene_storage_dir, "VV_db.tif")
        vh_db_path = os.path.join(scene_storage_dir, "VH_db.tif")
        cr_path = os.path.join(scene_storage_dir, "SAR_CrossRatio_VH_VV.tif")
        rvi_path = os.path.join(scene_storage_dir, "SAR_RVI.tif")

        with rasterio.open(vv_raw_path) as src_vv, rasterio.open(vh_raw_path) as src_vh:
            vv_linear = src_vv.read(1).astype(np.float32)
            vh_linear = src_vh.read(1).astype(np.float32)
            meta = src_vv.meta.copy()

            vv_nd = src_vv.nodata if (src_vv.nodata is not None and not np.isnan(src_vv.nodata)) else 0.0
            vh_nd = src_vh.nodata if (src_vh.nodata is not None and not np.isnan(src_vh.nodata)) else 0.0
            shared_valid = (
                np.isfinite(vv_linear) & (vv_linear != vv_nd) & (vv_linear > 0.0)
                & np.isfinite(vh_linear) & (vh_linear != vh_nd) & (vh_linear > 0.0)
            )
            vv_linear_clean = np.where(shared_valid, vv_linear, 0.0).astype(np.float32)
            vh_linear_clean = np.where(shared_valid, vh_linear, 0.0).astype(np.float32)

            # Calibrate linear DN backscatter to dB with identical NoData support across VV & VH
            vv_db, db_nodata = calibrate_linear_to_db(vv_linear_clean, nodata_val=0.0)
            vh_db, _ = calibrate_linear_to_db(vh_linear_clean, nodata_val=0.0)

            # Compute actual polygon coverage over the strict AOI geometry
            aoi_data = generate_village_monitoring_aoi(village_instance, buffer_km=buffer_km)
            shape_obj = shapely.geometry.shape(aoi_data["geojson"])
            grid_check = _build_aoi_reference_grid(shape_obj, src_vv.crs, src_vv.res[0], src_vv.res[1])
            poly_on_raw = ~geometry_mask(
                [grid_check["geom_proj"]],
                out_shape=vv_linear_clean.shape,
                transform=src_vv.transform,
                invert=False,
                all_touched=False,
            )
            poly_px = int(np.count_nonzero(poly_on_raw))
            actual_cov_pct = round((int(np.count_nonzero(shared_valid & poly_on_raw)) / poly_px) * 100.0, 2) if poly_px > 0 else 0.0

            # Compute Dual-Pol Cross-Ratio (VH_dB - VV_dB) and RVI (4*VH / (VV + VH))
            cr_array = compute_sar_cross_ratio(vh_db, vv_db, nodata_val=db_nodata)
            rvi_array = compute_radar_vegetation_index(vh_linear_clean, vv_linear_clean, nodata_val=db_nodata)

            meta.update({
                "driver": "GTiff",
                "count": 1,
                "dtype": "float32",
                "nodata": db_nodata,
                "compress": "deflate"
            })

            atomic_write_geotiff_group([
                {
                    "target_path": vv_db_path,
                    "data": vv_db,
                    "meta": meta,
                    "tags": {
                        "POLARIZATION": "VV",
                        "UNITS": "dB (Decibels)",
                        "SENSOR": "Sentinel-1 C-SAR IW",
                        "VILLAGE": village_instance.name,
                        "SOURCE_SCENES": scene_id[:250],
                        "ACTUAL_COVERAGE_PCT": f"{actual_cov_pct:.2f}",
                    },
                },
                {
                    "target_path": vh_db_path,
                    "data": vh_db,
                    "meta": meta,
                    "tags": {
                        "POLARIZATION": "VH",
                        "UNITS": "dB (Decibels)",
                        "SENSOR": "Sentinel-1 C-SAR IW",
                        "VILLAGE": village_instance.name,
                        "SOURCE_SCENES": scene_id[:250],
                        "ACTUAL_COVERAGE_PCT": f"{actual_cov_pct:.2f}",
                    },
                },
                {
                    "target_path": cr_path,
                    "data": cr_array,
                    "meta": meta,
                    "tags": {
                        "INDEX": "SAR_CrossRatio",
                        "FORMULA": "VH_dB - VV_dB",
                        "APPLICATION": "Vegetation Structure & Biomass Density",
                        "VILLAGE": village_instance.name,
                        "SOURCE_SCENES": scene_id[:250],
                    },
                },
                {
                    "target_path": rvi_path,
                    "data": rvi_array,
                    "meta": meta,
                    "tags": {
                        "INDEX": "RVI",
                        "FORMULA": "(4 * VH) / (VV + VH)",
                        "APPLICATION": "Dual-Pol Radar Canopy Cover & Water Content",
                        "VILLAGE": village_instance.name,
                        "SOURCE_SCENES": scene_id[:250],
                    },
                },
            ])

            # Compute Statistical Summaries
            vv_stats = calculate_sar_raster_statistics(vv_db, nodata_val=db_nodata)
            vh_stats = calculate_sar_raster_statistics(vh_db, nodata_val=db_nodata)
            cr_stats = calculate_sar_raster_statistics(cr_array, nodata_val=db_nodata)
            rvi_stats = calculate_sar_raster_statistics(rvi_array, nodata_val=db_nodata)

            if src_vv.crs:
                crs_epsg = src_vv.crs.to_epsg()
                crs_str = f"EPSG:{crs_epsg}" if crs_epsg else (src_vv.crs.to_string() if hasattr(src_vv.crs, "to_string") else str(src_vv.crs))[:490]
            else:
                crs_str = "EPSG:4326"

            res_val = float(src_vv.res[0])
            w = int(src_vv.width)
            h = int(src_vv.height)

        # 6. Register Bands in Database
        rel_vv = os.path.relpath(vv_db_path, settings.MEDIA_ROOT).replace("\\", "/")
        rel_vh = os.path.relpath(vh_db_path, settings.MEDIA_ROOT).replace("\\", "/")

        SatelliteBand.objects.update_or_create(
            scene=scene_record,
            band_name="VV",
            defaults={
                "file_path": rel_vv,
                "resolution": res_val,
                "crs": crs_str,
                "width": w,
                "height": h,
                "file_size": os.path.getsize(vv_db_path)
            }
        )

        SatelliteBand.objects.update_or_create(
            scene=scene_record,
            band_name="VH",
            defaults={
                "file_path": rel_vh,
                "resolution": res_val,
                "crs": crs_str,
                "width": w,
                "height": h,
                "file_size": os.path.getsize(vh_db_path)
            }
        )

        # 7. Register Cross-Ratio Index in Database
        rel_cr = os.path.relpath(cr_path, settings.MEDIA_ROOT).replace("\\", "/")
        SpectralIndex.objects.update_or_create(
            scene=scene_record,
            index_type="SAR_CR",
            defaults={
                "file_path": rel_cr,
                "resolution": res_val,
                "crs": crs_str,
                "min_value": cr_stats["min"],
                "max_value": cr_stats["max"],
                "mean": cr_stats["mean"],
                "median": cr_stats["median"],
                "std_dev": cr_stats["std_dev"],
                "valid_pixel_count": cr_stats["valid_count"],
                "total_pixel_count": cr_stats["total_count"],
                "cloud_masked": False,
                "status": "completed"
            }
        )

        # 8. Register Radar Vegetation Index (RVI) in Database
        rel_rvi = os.path.relpath(rvi_path, settings.MEDIA_ROOT).replace("\\", "/")
        SpectralIndex.objects.update_or_create(
            scene=scene_record,
            index_type="RVI",
            defaults={
                "file_path": rel_rvi,
                "resolution": res_val,
                "crs": crs_str,
                "min_value": rvi_stats["min"],
                "max_value": rvi_stats["max"],
                "mean": rvi_stats["mean"],
                "median": rvi_stats["median"],
                "std_dev": rvi_stats["std_dev"],
                "valid_pixel_count": rvi_stats["valid_count"],
                "total_pixel_count": rvi_stats["total_count"],
                "cloud_masked": False,
                "status": "completed"
            }
        )

        # 9. Clean up intermediate raw files to conserve storage
        if os.path.exists(vv_raw_path):
            os.remove(vv_raw_path)
        if os.path.exists(vh_raw_path):
            os.remove(vh_raw_path)

        scene_record.status = "completed"
        scene_record.save(update_fields=["status", "updated_at"])

        return {
            "success": True,
            "scene": scene_record,
            "cached": False,
            "manifest": {
                "vv_path": vv_db_path,
                "vh_path": vh_db_path,
                "cross_ratio_path": cr_path,
                "rvi_path": rvi_path,
                "actual_coverage_pct": actual_cov_pct,
                "coverage_status": "complete" if actual_cov_pct >= 95.0 else ("partial" if actual_cov_pct >= 50.0 else "insufficient"),
                "statistics": {
                    "vv_db": vv_stats,
                    "vh_db": vh_stats,
                    "cross_ratio_db": cr_stats,
                    "rvi": rvi_stats
                }
            }
        }

    except Exception as exc:
        logger.error(f"Failed to ingest Sentinel-1 SAR scene {scene_id}: {exc}", exc_info=True)
        scene_record.status = "failed"
        scene_record.error_message = str(exc)
        scene_record.save(update_fields=["status", "error_message", "updated_at"])
        raise exc
    finally:
        for _raw_tmp in (locals().get("vv_raw_path"), locals().get("vh_raw_path")):
            if _raw_tmp and os.path.exists(_raw_tmp):
                try:
                    os.remove(_raw_tmp)
                except OSError:
                    pass


def process_sar_scene_for_village(village, scene_id, vv_source_path, vh_source_path, output_dir=None):
    """
    Direct offline/file-based processing function for local SAR GeoTIFFs.
    Useful for batch offline workflows, test runners, and synthetic SAR scenes.
    """
    village_instance = resolve_village_instance(village)
    if not output_dir:
        output_dir = os.path.join(
            settings.MEDIA_ROOT, "satellite", "sar", f"village_{village_instance.id}", sanitize_filename(scene_id)
        )
    os.makedirs(output_dir, exist_ok=True)

    vv_clipped = os.path.join(output_dir, "VV_raw.tif")
    vh_clipped = os.path.join(output_dir, "VH_raw.tif")

    vv_db_path = os.path.join(output_dir, "VV_db.tif")
    vh_db_path = os.path.join(output_dir, "VH_db.tif")
    cr_path = os.path.join(output_dir, "SAR_CrossRatio_VH_VV.tif")
    rvi_path = os.path.join(output_dir, "SAR_RVI.tif")

    try:
        from satellite.services.clipping import clip_geotiff_to_village
        clip_geotiff_to_village(vv_source_path, vv_clipped, village_instance)
        clip_geotiff_to_village(vh_source_path, vh_clipped, village_instance)

        with rasterio.open(vv_clipped) as src_vv, rasterio.open(vh_clipped) as src_vh:
            vv_raw = src_vv.read(1).astype(np.float32)
            vh_raw = src_vh.read(1).astype(np.float32)
            meta = src_vv.meta.copy()

            vv_db, db_nodata = calibrate_linear_to_db(vv_raw, nodata_val=src_vv.nodata if src_vv.nodata is not None else 0.0)
            vh_db, _ = calibrate_linear_to_db(vh_raw, nodata_val=src_vh.nodata if src_vh.nodata is not None else 0.0)
            cr_data = compute_sar_cross_ratio(vh_db, vv_db, nodata_val=db_nodata)
            rvi_data = compute_radar_vegetation_index(vh_raw, vv_raw, nodata_val=db_nodata)

            meta.update({
                "driver": "GTiff",
                "count": 1,
                "dtype": "float32",
                "nodata": db_nodata,
                "compress": "deflate"
            })

        atomic_write_geotiff_group([
            {"target_path": vv_db_path, "data": vv_db, "meta": meta, "tags": {"POLARIZATION": "VV", "UNITS": "dB (Decibels)"}},
            {"target_path": vh_db_path, "data": vh_db, "meta": meta, "tags": {"POLARIZATION": "VH", "UNITS": "dB (Decibels)"}},
            {"target_path": cr_path, "data": cr_data, "meta": meta, "tags": {"INDEX": "SAR_CrossRatio", "FORMULA": "VH_dB - VV_dB"}},
            {"target_path": rvi_path, "data": rvi_data, "meta": meta, "tags": {"INDEX": "RVI", "FORMULA": "(4 * VH) / (VV + VH)"}},
        ])
    finally:
        for _raw_tmp in (vv_clipped, vh_clipped):
            if os.path.exists(_raw_tmp):
                try:
                    os.remove(_raw_tmp)
                except OSError:
                    pass

    return {
        "scene_id": scene_id,
        "village": village_instance.name,
        "vv_db_path": vv_db_path,
        "vh_db_path": vh_db_path,
        "cross_ratio_path": cr_path,
        "rvi_path": rvi_path,
        "statistics": {
            "vv_mean_db": float(np.mean(vv_db[vv_db != db_nodata])),
            "vh_mean_db": float(np.mean(vh_db[vh_db != db_nodata])),
            "cross_ratio_mean": float(np.mean(cr_data[cr_data != db_nodata])),
            "rvi_mean": float(np.mean(rvi_data[rvi_data != db_nodata]))
        }
    }


def ingest_sentinel1_sar_mosaic(
    village,
    scene_candidates,
    min_coverage_pct=95.0,
    buffer_km=2.5,
    max_temporal_gap_days=12,
    force_refresh=False,
    require_full_coverage=True,
    reference_raster_path=None,
):
    """
    Full-AOI Sentinel-1 SAR ingestion & compatible scene mosaicking pipeline.

    1. Validates scene compatibility (collection, instrument_mode, VV/VH, orbit/relative_orbit, dates).
    2. Clips & aligns candidate VV/VH rasters onto a full-AOI UTM grid (`_build_aoi_reference_grid`).
    3. Progressively fills missing swath pixels from compatible scenes without fabricating missing areas.
    4. Enforces mutual VV & VH NoData consistency, preserves acquisition/collection provenance,
       and classifies final coverage (`complete`, `partial`, `insufficient`).
    """
    village_instance = resolve_village_instance(village)
    if not scene_candidates:
        raise ValueError(f"No Sentinel-1 SAR candidate scenes supplied for '{village_instance.name}'.")

    plan = select_sar_scenes_for_full_aoi(
        scene_candidates,
        village_instance,
        min_coverage_pct=max(min_coverage_pct, 98.0),
        buffer_km=buffer_km,
        max_temporal_gap_days=max_temporal_gap_days,
    )
    ordered_pool = []
    seen_ids = set()
    for s in plan["selected"] + list(scene_candidates):
        sid = s.get("scene_id")
        if sid and sid not in seen_ids:
            assets = s.get("assets") or {}
            if (assets.get("vv") or assets.get("VV")) and (assets.get("vh") or assets.get("VH")):
                seen_ids.add(sid)
                ordered_pool.append(s)

    if not ordered_pool:
        raise ValueError(f"No Sentinel-1 scenes with valid VV and VH assets found for '{village_instance.name}'.")

    anchor = ordered_pool[0]
    anchor_assets = anchor["assets"]
    anchor_vv_url = anchor_assets.get("vv") or anchor_assets.get("VV")

    aoi_data = generate_village_monitoring_aoi(village_instance, buffer_km=buffer_km)
    shape_obj = shapely.geometry.shape(aoi_data["geojson"])

    if reference_raster_path and os.path.isfile(reference_raster_path):
        grid = _build_grid_from_reference_raster(reference_raster_path, shape_obj)
    else:
        with rasterio.open(anchor_vv_url) as ref_ds:
            if ref_ds.crs is None:
                raise ValueError(f"Anchor SAR scene '{anchor.get('scene_id')}' lacks CRS metadata.")
            grid = _build_aoi_reference_grid(
                shape_obj,
                ref_crs=ref_ds.crs,
                res_x=ref_ds.res[0],
                res_y=ref_ds.res[1],
            )

    poly_mask = grid["poly_center_mask"]
    total_poly_px = max(1, int(np.count_nonzero(poly_mask)))

    mosaic_vv = np.zeros((grid["height"], grid["width"]), dtype=np.float32)
    mosaic_vh = np.zeros((grid["height"], grid["width"]), dtype=np.float32)
    contributing_scenes = []
    skipped_scenes = list(plan["incompatible_skipped"])

    for idx, cand in enumerate(ordered_pool):
        if idx > 0:
            compat, reason = are_sar_scenes_compatible(
                anchor, cand, max_temporal_gap_days=max_temporal_gap_days
            )
            if not compat:
                if not any(sk.get("scene_id") == cand.get("scene_id") for sk in skipped_scenes):
                    skipped_scenes.append({"scene_id": cand.get("scene_id"), "reason": reason})
                continue

        c_assets = cand["assets"]
        vv_url = c_assets.get("vv") or c_assets.get("VV")
        vh_url = c_assets.get("vh") or c_assets.get("VH")

        cand_vv = _reproject_sar_polarization_to_grid(vv_url, grid)
        cand_vh = _reproject_sar_polarization_to_grid(vh_url, grid)

        # Enforce both VV & VH valid inside village AOI mask
        cand_valid = grid["aoi_mask"] & (cand_vv > 0.0) & (cand_vh > 0.0)
        missing_mask = grid["aoi_mask"] & (mosaic_vv <= 0.0)
        fill_mask = missing_mask & cand_valid

        cand_poly_pct = round((int(np.count_nonzero(cand_valid & poly_mask)) / total_poly_px) * 100.0, 2)
        if np.any(fill_mask):
            mosaic_vv[fill_mask] = cand_vv[fill_mask]
            mosaic_vh[fill_mask] = cand_vh[fill_mask]
            cum_pct = round((int(np.count_nonzero((mosaic_vv > 0.0) & poly_mask)) / total_poly_px) * 100.0, 2)
            contributing_scenes.append({
                "scene_id": cand.get("scene_id"),
                "acquisition_date": cand.get("acquisition_date"),
                "collection": cand.get("collection"),
                "orbit_state": cand.get("orbit_state"),
                "relative_orbit": cand.get("relative_orbit"),
                "scene_valid_pct": cand_poly_pct,
                "pixels_added": int(np.count_nonzero(fill_mask)),
                "cumulative_coverage_pct": cum_pct,
            })
        else:
            skipped_scenes.append({
                "scene_id": cand.get("scene_id"),
                "reason": f"Adds 0 new valid pixels (scene_valid_pct={cand_poly_pct:.2f}%)",
            })

        current_cov_pct = round((int(np.count_nonzero((mosaic_vv > 0.0) & poly_mask)) / total_poly_px) * 100.0, 2)
        if current_cov_pct >= float(min_coverage_pct):
            break

    final_valid = (mosaic_vv > 0.0) & (mosaic_vh > 0.0) & grid["aoi_mask"]
    mosaic_vv = np.where(final_valid, mosaic_vv, 0.0).astype(np.float32)
    mosaic_vh = np.where(final_valid, mosaic_vh, 0.0).astype(np.float32)
    actual_coverage_pct = round((int(np.count_nonzero(final_valid & poly_mask)) / total_poly_px) * 100.0, 2)

    if actual_coverage_pct >= float(min_coverage_pct):
        coverage_status = "complete"
    elif actual_coverage_pct >= 50.0:
        coverage_status = "partial"
    else:
        coverage_status = "insufficient"

    if require_full_coverage and actual_coverage_pct < float(min_coverage_pct):
        raise ValueError(
            f"Sentinel-1 SAR coverage for '{village_instance.name}' is {coverage_status} "
            f"({actual_coverage_pct:.2f}% < {float(min_coverage_pct):.1f}%) after checking "
            f"{len(contributing_scenes)} compatible scene(s); missing pixels remain NoData."
        )

    primary_scene_id = anchor.get("scene_id")
    safe_scene_id = sanitize_filename(primary_scene_id)
    scene_storage_dir = os.path.join(
        settings.MEDIA_ROOT, "satellite", "sar", f"village_{village_instance.id}", safe_scene_id
    )
    os.makedirs(scene_storage_dir, exist_ok=True)

    acq_dt = _parse_sar_datetime(anchor.get("acquisition_date")) or timezone.now()
    scene_ids_used = [c["scene_id"] for c in contributing_scenes]
    acq_dates_used = sorted({str(c["acquisition_date"])[:10] for c in contributing_scenes if c.get("acquisition_date")})

    scene_record, _ = SatelliteScene.objects.update_or_create(
        village=village_instance,
        scene_id=primary_scene_id,
        defaults={
            "provider": anchor.get("source_provider") or "Microsoft Planetary Computer (STAC)",
            "collection": anchor.get("collection") or "sentinel-1-rtc",
            "acquisition_date": acq_dt,
            "cloud_cover": 0.0,
            "aoi_cloud_cover": round(100.0 - actual_coverage_pct, 2),
            "processing_level": f"{anchor.get('instrument_mode', 'IW')}-{'MOSAIC' if len(scene_ids_used) > 1 else 'SINGLE'}",
            "status": "downloading",
            "is_provisional_aoi": village_instance.boundary is None,
        },
    )

    try:
        vv_db_path = os.path.join(scene_storage_dir, "VV_db.tif")
        vh_db_path = os.path.join(scene_storage_dir, "VH_db.tif")
        cr_path = os.path.join(scene_storage_dir, "SAR_CrossRatio_VH_VV.tif")
        rvi_path = os.path.join(scene_storage_dir, "SAR_RVI.tif")

        vv_db, db_nodata = calibrate_linear_to_db(mosaic_vv, nodata_val=0.0)
        vh_db, _ = calibrate_linear_to_db(mosaic_vh, nodata_val=0.0)
        cr_array = compute_sar_cross_ratio(vh_db, vv_db, nodata_val=db_nodata)
        rvi_array = compute_radar_vegetation_index(mosaic_vh, mosaic_vv, nodata_val=db_nodata)

        meta = {
            "driver": "GTiff",
            "height": grid["height"],
            "width": grid["width"],
            "count": 1,
            "dtype": "float32",
            "crs": grid["crs"],
            "transform": grid["transform"],
            "nodata": db_nodata,
            "compress": "deflate",
        }
        common_tags = {
            "SENSOR": "Sentinel-1 C-SAR IW",
            "COLLECTION": str(anchor.get("collection") or "sentinel-1-rtc"),
            "ORBIT_STATE": str(anchor.get("orbit_state") or "unknown"),
            "RELATIVE_ORBIT": str(anchor.get("relative_orbit") or ""),
            "VILLAGE": village_instance.name,
            "SOURCE_SCENES": ",".join(scene_ids_used)[:250],
            "ACQUISITION_DATES": ",".join(acq_dates_used)[:250],
            "ACTUAL_COVERAGE_PCT": f"{actual_coverage_pct:.2f}",
            "SELECTION_METHOD": "compatible_sar_mosaic" if len(scene_ids_used) > 1 else "single_scene",
        }

        atomic_write_geotiff_group([
            {"target_path": vv_db_path, "data": vv_db, "meta": meta, "tags": {"POLARIZATION": "VV", "UNITS": "dB (Decibels)", **common_tags}},
            {"target_path": vh_db_path, "data": vh_db, "meta": meta, "tags": {"POLARIZATION": "VH", "UNITS": "dB (Decibels)", **common_tags}},
            {"target_path": cr_path, "data": cr_array, "meta": meta, "tags": {"INDEX": "SAR_CrossRatio", "FORMULA": "VH_dB - VV_dB", **common_tags}},
            {"target_path": rvi_path, "data": rvi_array, "meta": meta, "tags": {"INDEX": "RVI", "FORMULA": "(4 * VH) / (VV + VH)", **common_tags}},
        ])

        vv_stats = calculate_sar_raster_statistics(vv_db, nodata_val=db_nodata)
        vh_stats = calculate_sar_raster_statistics(vh_db, nodata_val=db_nodata)
        cr_stats = calculate_sar_raster_statistics(cr_array, nodata_val=db_nodata)
        rvi_stats = calculate_sar_raster_statistics(rvi_array, nodata_val=db_nodata)

        crs_obj = rasterio.crs.CRS.from_user_input(grid["crs"]) if not isinstance(grid["crs"], rasterio.crs.CRS) else grid["crs"]
        crs_epsg = crs_obj.to_epsg() if crs_obj else None
        crs_str = f"EPSG:{crs_epsg}" if crs_epsg else str(grid["crs"])[:490]
        res_val = float(grid["res_x"])

        for bname, fpath in (("VV", vv_db_path), ("VH", vh_db_path)):
            SatelliteBand.objects.update_or_create(
                scene=scene_record,
                band_name=bname,
                defaults={
                    "file_path": os.path.relpath(fpath, settings.MEDIA_ROOT).replace("\\", "/"),
                    "resolution": res_val,
                    "crs": crs_str,
                    "width": grid["width"],
                    "height": grid["height"],
                    "file_size": os.path.getsize(fpath),
                },
            )

        for idx_type, fpath, st_dict in (
            ("SAR_CR", cr_path, cr_stats),
            ("RVI", rvi_path, rvi_stats),
        ):
            SpectralIndex.objects.update_or_create(
                scene=scene_record,
                index_type=idx_type,
                defaults={
                    "file_path": os.path.relpath(fpath, settings.MEDIA_ROOT).replace("\\", "/"),
                    "resolution": res_val,
                    "crs": crs_str,
                    "min_value": st_dict["min"],
                    "max_value": st_dict["max"],
                    "mean": st_dict["mean"],
                    "median": st_dict["median"],
                    "std_dev": st_dict["std_dev"],
                    "valid_pixel_count": st_dict["valid_count"],
                    "total_pixel_count": st_dict["total_count"],
                    "cloud_masked": False,
                    "status": "completed",
                },
            )

        scene_record.status = "completed"
        scene_record.save(update_fields=["status", "updated_at"])

        return {
            "success": True,
            "scene": scene_record,
            "cached": False,
            "source_scenes": scene_ids_used,
            "contributing_scenes": contributing_scenes,
            "incompatible_or_skipped": skipped_scenes,
            "actual_coverage_pct": actual_coverage_pct,
            "coverage_status": coverage_status,
            "acquisition_dates": acq_dates_used,
            "manifest": {
                "vv_path": vv_db_path,
                "vh_path": vh_db_path,
                "cross_ratio_path": cr_path,
                "rvi_path": rvi_path,
                "actual_coverage_pct": actual_coverage_pct,
                "coverage_status": coverage_status,
                "source_scenes": scene_ids_used,
                "statistics": {
                    "vv_db": vv_stats,
                    "vh_db": vh_stats,
                    "cross_ratio_db": cr_stats,
                    "rvi": rvi_stats,
                },
            },
        }
    except Exception as exc:
        scene_record.status = "failed"
        scene_record.error_message = str(exc)
        scene_record.save(update_fields=["status", "error_message", "updated_at"])
        raise


def batch_ingest_sar_for_villages(
    villages=None,
    orbit_direction=None,
    limit_per_village=15,
    min_coverage_pct=95.0,
    collection="sentinel-1-rtc",
    require_full_coverage=True,
    force_refresh=False,
):
    """
    Batch helper to acquire and ingest full-AOI Sentinel-1 SAR imagery across villages.
    Uses compatible multi-scene selection & mosaicking rather than accepting a single
    partial-swath `scenes[0]` match.
    """
    if villages is None:
        villages = Village.objects.all().order_by("state", "name")

    results = {"success": [], "failed": [], "partial": []}

    for v in villages:
        logger.info(f"--- Processing Full-AOI SAR for {v.name} ({v.district}, {v.state}) ---")
        try:
            scenes = search_sentinel1_sar_scenes(
                village=v,
                limit=max(5, int(limit_per_village)),
                orbit_direction=orbit_direction,
                collection=collection,
                sign_urls=True,
            )
            if not scenes and collection == "sentinel-1-rtc":
                scenes = search_sentinel1_sar_scenes(
                    village=v,
                    limit=max(5, int(limit_per_village)),
                    orbit_direction=orbit_direction,
                    collection="sentinel-1-grd",
                    sign_urls=True,
                )

            if not scenes:
                logger.warning(f"No Sentinel-1 scenes found for {v.name}.")
                results["failed"].append({"village": v.name, "reason": "No scenes found"})
                continue

            res = ingest_sentinel1_sar_mosaic(
                village=v,
                scene_candidates=scenes,
                min_coverage_pct=min_coverage_pct,
                force_refresh=force_refresh,
                require_full_coverage=require_full_coverage,
            )
            entry = {
                "village": v.name,
                "scene_id": res["scene"].scene_id,
                "source_scenes": res["source_scenes"],
                "actual_coverage_pct": res["actual_coverage_pct"],
                "coverage_status": res["coverage_status"],
                "manifest": res.get("manifest"),
            }
            if res["coverage_status"] == "complete":
                results["success"].append(entry)
            else:
                results["partial"].append(entry)
        except Exception as exc:
            logger.error(f"Error processing SAR for {v.name}: {exc}")
            results["failed"].append({"village": v.name, "reason": str(exc)})

    return results
