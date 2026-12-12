"""
Sentinel-2 Optical Quality Control, SCL Masking, and Temporal Compositing Service.

Centralizes Scene Classification Layer (SCL) semantics, village-AOI optical coverage
metrics, optional cloud-edge buffering, and quality-aware multi-date median compositing
with full provenance tracking.
"""

import json
import os
import datetime
import numpy as np
import rasterio
from rasterio.warp import reproject, Resampling
from scipy.ndimage import binary_dilation

# Canonical Sentinel-2 L2A Scene Classification Layer (SCL) definitions
SCL_CLASS_NAMES = {
    0: "NO_DATA",
    1: "SATURATED_OR_DEFECTIVE",
    2: "DARK_AREA_PIXELS",
    3: "CLOUD_SHADOWS",
    4: "VEGETATION",
    5: "NOT_VEGETATED",
    6: "WATER",
    7: "UNCLASSIFIED",
    8: "CLOUD_MEDIUM_PROBABILITY",
    9: "CLOUD_HIGH_PROBABILITY",
    10: "THIN_CIRRUS",
    11: "SNOW_ICE",
}

# Classes strictly invalid for optical spectral indices and RF optical features
# Note: Class 2 (DARK_AREA_PIXELS) and Class 6 (WATER) are NOT masked as cloud so
# water bodies and dark terrain are preserved; Class 11 (SNOW_ICE) is preserved as valid surface.
INVALID_OPTICAL_SCL_CLASSES = (0, 1, 3, 7, 8, 9, 10)
CLOUD_ONLY_SCL_CLASSES = (8, 9, 10)
CLOUD_SHADOW_SCL_CLASSES = (3,)
DEFECTIVE_OR_UNCLASSIFIED_SCL_CLASSES = (1, 7)
VALID_SURFACE_SCL_CLASSES = (2, 4, 5, 6, 11)


def build_scl_quality_mask(scl_array, cloud_buffer_pixels=0):
    """
    Build a boolean mask where True indicates an invalid/cloudy optical pixel.

    Args:
        scl_array (np.ndarray): 2D uint8 array of Sentinel-2 SCL classes.
        cloud_buffer_pixels (int): Optional morphological dilation radius (in pixels)
            applied strictly to cloud/shadow classes (3, 8, 9, 10) to guard against
            unmasked cloud edges. Never dilates water (6) or dark surface (2).

    Returns:
        np.ndarray[bool]: True where optical observation is invalid/masked out.
    """
    scl = np.asarray(scl_array)
    invalid_mask = np.isin(scl, INVALID_OPTICAL_SCL_CLASSES)

    if cloud_buffer_pixels and int(cloud_buffer_pixels) > 0:
        radius = int(cloud_buffer_pixels)
        cloud_core = np.isin(scl, CLOUD_ONLY_SCL_CLASSES + CLOUD_SHADOW_SCL_CLASSES)
        if np.any(cloud_core):
            y, x = np.ogrid[-radius : radius + 1, -radius : radius + 1]
            structure = (x * x + y * y) <= (radius * radius)
            buffered_clouds = binary_dilation(cloud_core, structure=structure)
            invalid_mask = invalid_mask | buffered_clouds

    return invalid_mask


def assess_scl_quality(scl_array, aoi_mask=None, cloud_buffer_pixels=0):
    """
    Calculate comprehensive village-AOI optical quality metrics from an SCL array.

    Args:
        scl_array (np.ndarray): 2D SCL array.
        aoi_mask (np.ndarray[bool], optional): True for pixels inside the village AOI.
            If omitted, all non-zero SCL pixels (plus any zero pixels) are evaluated.
        cloud_buffer_pixels (int): Optional cloud-edge dilation radius.

    Returns:
        dict: Pixel counts, percentages, and classified quality status.
    """
    scl = np.asarray(scl_array)
    if aoi_mask is not None:
        if aoi_mask.shape != scl.shape:
            raise ValueError(
                f"AOI mask shape {aoi_mask.shape} does not match SCL shape {scl.shape}."
            )
        eval_mask = np.asarray(aoi_mask, dtype=bool)
    else:
        eval_mask = np.ones(scl.shape, dtype=bool)

    total_aoi_pixels = int(np.count_nonzero(eval_mask))
    if total_aoi_pixels == 0:
        return {
            "total_aoi_pixels": 0,
            "valid_pixels": 0,
            "cloud_pixels": 0,
            "cloud_shadow_pixels": 0,
            "invalid_pixels": 0,
            "nodata_pixels": 0,
            "dark_area_pixels": 0,
            "valid_optical_coverage_pct": 0.0,
            "aoi_cloud_cover_pct": 100.0,
            "nodata_pct": 100.0,
            "quality_status": "optical_insufficient",
        }

    scl_aoi = scl[eval_mask]
    nodata_mask = scl_aoi == 0
    nodata_pixels = int(np.count_nonzero(nodata_mask))
    observed_pixels = total_aoi_pixels - nodata_pixels

    cloud_pixels = int(np.count_nonzero(np.isin(scl_aoi, CLOUD_ONLY_SCL_CLASSES)))
    cloud_shadow_pixels = int(np.count_nonzero(np.isin(scl_aoi, CLOUD_SHADOW_SCL_CLASSES)))
    defective_pixels = int(np.count_nonzero(np.isin(scl_aoi, DEFECTIVE_OR_UNCLASSIFIED_SCL_CLASSES)))
    dark_area_pixels = int(np.count_nonzero(scl_aoi == 2))

    # Apply full mask (including optional cloud buffer) on full 2D grid, then slice AOI
    masked_2d = build_scl_quality_mask(scl, cloud_buffer_pixels=cloud_buffer_pixels)
    valid_pixels = int(np.count_nonzero(~masked_2d[eval_mask]))
    invalid_pixels = total_aoi_pixels - valid_pixels

    valid_optical_coverage_pct = round(valid_pixels / total_aoi_pixels * 100.0, 2)
    nodata_pct = round(nodata_pixels / total_aoi_pixels * 100.0, 2)
    if observed_pixels > 0:
        aoi_cloud_cover_pct = round((cloud_pixels + cloud_shadow_pixels) / observed_pixels * 100.0, 2)
    else:
        aoi_cloud_cover_pct = 100.0

    if valid_optical_coverage_pct >= 80.0:
        quality_status = "available_validated"
    elif valid_optical_coverage_pct >= 20.0:
        quality_status = "partially_cloudy"
    else:
        quality_status = "optical_insufficient"

    return {
        "total_aoi_pixels": total_aoi_pixels,
        "valid_pixels": valid_pixels,
        "cloud_pixels": cloud_pixels,
        "cloud_shadow_pixels": cloud_shadow_pixels,
        "defective_or_unclassified_pixels": defective_pixels,
        "invalid_pixels": invalid_pixels,
        "nodata_pixels": nodata_pixels,
        "dark_area_pixels": dark_area_pixels,
        "valid_optical_coverage_pct": valid_optical_coverage_pct,
        "aoi_cloud_cover_pct": aoi_cloud_cover_pct,
        "nodata_pct": nodata_pct,
        "quality_status": quality_status,
    }


def _parse_scene_date_from_id(scene_id):
    """Extract YYYY-MM-DD from Sentinel-2 scene IDs like S2A_44RQP_20240315_0_L2A."""
    import re
    m = re.search(r"_(20\d{2})(\d{2})(\d{2})_", str(scene_id))
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def build_optical_temporal_composite(
    scene_dirs,
    ref_raster_path,
    optical_dir,
    cloud_buffer_pixels=0,
    max_season_span_days=120,
    force=False,
):
    """
    Build quality-aware, cloud-masked NDVI, NDWI, and SCL rasters aligned to
    ref_raster_path using one or more Sentinel-2 scene directories.

    - Masks invalid/cloudy/zero source pixels BEFORE resampling so nodata/clouds
      never leak into bilinear index interpolation.
    - Combines multiple observations via pixel-wise median over clear pixels.
    - Tracks per-pixel valid observation count and writes optical_provenance.json.
    """
    os.makedirs(optical_dir, exist_ok=True)
    ndvi_out = os.path.join(optical_dir, "NDVI.tif")
    ndwi_out = os.path.join(optical_dir, "NDWI.tif")
    scl_out = os.path.join(optical_dir, "SCL.tif")
    obs_count_out = os.path.join(optical_dir, "optical_obs_count.tif")
    provenance_out = os.path.join(optical_dir, "optical_provenance.json")

    if (
        not force
        and os.path.isfile(ndvi_out)
        and os.path.isfile(ndwi_out)
        and os.path.isfile(scl_out)
        and os.path.isfile(provenance_out)
    ):
        return {
            "ndvi": ndvi_out,
            "ndwi": ndwi_out,
            "scl": scl_out,
            "obs_count": obs_count_out if os.path.isfile(obs_count_out) else None,
            "provenance": provenance_out,
        }

    with rasterio.open(ref_raster_path) as ref:
        ref_shape = ref.shape
        ref_crs = ref.crs
        ref_transform = ref.transform
        ref_arr = ref.read(1)
        ref_nodata = ref.nodata
        if np.issubdtype(ref_arr.dtype, np.floating):
            aoi_mask = np.isfinite(ref_arr) & (ref_arr != -9999.0)
            if ref_nodata is not None and not np.isnan(ref_nodata):
                aoi_mask &= ref_arr != ref_nodata
        else:
            aoi_mask = ref_arr != (ref_nodata if ref_nodata is not None else 0)
        meta_float = ref.meta.copy()
        meta_byte = ref.meta.copy()

    meta_float.update(dtype="float32", nodata=np.nan, count=1, compress="deflate")
    meta_byte.update(dtype="uint8", nodata=0, count=1, compress="deflate")

    ndvi_stack = []
    ndwi_stack = []
    scl_candidates = []
    scene_records = []

    for scene_path in scene_dirs:
        scene_name = os.path.basename(scene_path)
        req_files = [os.path.join(scene_path, f) for f in ("B08.tif", "B04.tif", "B03.tif", "SCL.tif")]
        if not all(os.path.isfile(p) for p in req_files):
            continue

        with rasterio.open(req_files[0]) as f_b8, \
             rasterio.open(req_files[1]) as f_b4, \
             rasterio.open(req_files[2]) as f_b3, \
             rasterio.open(req_files[3]) as f_scl:

            b8_m = f_b8.read(1, masked=True)
            b4_m = f_b4.read(1, masked=True)
            b3_m = f_b3.read(1, masked=True)

            b8 = b8_m.astype(np.float32).filled(np.nan)
            b4 = b4_m.astype(np.float32).filled(np.nan)
            b3 = b3_m.astype(np.float32).filled(np.nan)

            b8[(b8_m.data == 0) | np.ma.getmaskarray(b8_m)] = np.nan
            b4[(b4_m.data == 0) | np.ma.getmaskarray(b4_m)] = np.nan
            b3[(b3_m.data == 0) | np.ma.getmaskarray(b3_m)] = np.nan

            scl = f_scl.read(1, masked=True).filled(0).astype(np.uint8)

            # Resample SCL (20m -> 10m B08 grid) using NEAREST before masking source bands
            scl_on_b8 = np.zeros(b8.shape, dtype=np.uint8)
            reproject(
                source=scl,
                destination=scl_on_b8,
                src_transform=f_scl.transform,
                src_crs=f_scl.crs,
                src_nodata=0,
                dst_transform=f_b8.transform,
                dst_crs=f_b8.crs,
                resampling=Resampling.nearest,
                dst_nodata=0,
            )

            source_invalid = build_scl_quality_mask(scl_on_b8, cloud_buffer_pixels=cloud_buffer_pixels)
            b8[source_invalid] = np.nan
            b4[source_invalid] = np.nan
            b3[source_invalid] = np.nan

            denom_ndvi = b8 + b4
            with np.errstate(divide="ignore", invalid="ignore"):
                ndvi_raw = np.where((denom_ndvi > 0) & np.isfinite(denom_ndvi), (b8 - b4) / denom_ndvi, np.nan)
                ndvi_raw = np.clip(ndvi_raw, -1.0, 1.0).astype(np.float32)
                ndvi_raw[~np.isfinite(ndvi_raw)] = np.nan

            denom_ndwi = b3 + b8
            with np.errstate(divide="ignore", invalid="ignore"):
                ndwi_raw = np.where((denom_ndwi > 0) & np.isfinite(denom_ndwi), (b3 - b8) / denom_ndwi, np.nan)
                ndwi_raw = np.clip(ndwi_raw, -1.0, 1.0).astype(np.float32)
                ndwi_raw[~np.isfinite(ndwi_raw)] = np.nan

            ndvi_aligned = np.full(ref_shape, np.nan, dtype=np.float32)
            reproject(
                source=ndvi_raw,
                destination=ndvi_aligned,
                src_transform=f_b8.transform,
                src_crs=f_b8.crs,
                src_nodata=np.nan,
                dst_transform=ref_transform,
                dst_crs=ref_crs,
                resampling=Resampling.bilinear,
                dst_nodata=np.nan,
            )

            ndwi_aligned = np.full(ref_shape, np.nan, dtype=np.float32)
            reproject(
                source=ndwi_raw,
                destination=ndwi_aligned,
                src_transform=f_b3.transform,
                src_crs=f_b3.crs,
                src_nodata=np.nan,
                dst_transform=ref_transform,
                dst_crs=ref_crs,
                resampling=Resampling.bilinear,
                dst_nodata=np.nan,
            )

            scl_aligned = np.zeros(ref_shape, dtype=np.uint8)
            reproject(
                source=scl,
                destination=scl_aligned,
                src_transform=f_scl.transform,
                src_crs=f_scl.crs,
                src_nodata=0,
                dst_transform=ref_transform,
                dst_crs=ref_crs,
                resampling=Resampling.nearest,
                dst_nodata=0,
            )

            # Enforce aligned SCL validity mask after resampling
            aligned_invalid = build_scl_quality_mask(scl_aligned, cloud_buffer_pixels=cloud_buffer_pixels)
            ndvi_aligned[aligned_invalid] = np.nan
            ndwi_aligned[aligned_invalid] = np.nan

            q = assess_scl_quality(scl_aligned, aoi_mask=aoi_mask, cloud_buffer_pixels=cloud_buffer_pixels)
            obs_date = _parse_scene_date_from_id(scene_name)

            scene_records.append({
                "scene_id": scene_name,
                "observation_date": obs_date,
                **q,
            })
            ndvi_stack.append(ndvi_aligned)
            ndwi_stack.append(ndwi_aligned)
            scl_candidates.append((q["valid_optical_coverage_pct"], scl_aligned))

    if not ndvi_stack:
        raise FileNotFoundError("No complete Sentinel-2 granules (B08, B04, B03, SCL) available for compositing.")

    # Prefer scenes within the same seasonal window as the cleanest recent scene
    # so we don't blindly average across different agricultural seasons unless necessary.
    dated_indices = [
        (i, datetime.date.fromisoformat(rec["observation_date"]))
        for i, rec in enumerate(scene_records)
        if rec["observation_date"]
    ]

    selected_indices = list(range(len(scene_records)))
    season_warning = None

    if len(dated_indices) > 1:
        # Pick anchor = scene with highest valid optical coverage (tie-break: latest date)
        anchor_idx = max(
            range(len(scene_records)),
            key=lambda i: (scene_records[i]["valid_optical_coverage_pct"], scene_records[i]["observation_date"] or ""),
        )
        anchor_date_str = scene_records[anchor_idx]["observation_date"]
        if anchor_date_str:
            anchor_dt = datetime.date.fromisoformat(anchor_date_str)
            in_season = [
                i for i, rec in enumerate(scene_records)
                if not rec["observation_date"]
                or abs((datetime.date.fromisoformat(rec["observation_date"]) - anchor_dt).days) <= max_season_span_days
            ]
            if in_season:
                selected_indices = in_season
                excluded = [scene_records[i]["scene_id"] for i in range(len(scene_records)) if i not in in_season]
                if excluded:
                    season_warning = (
                        f"Excluded {len(excluded)} out-of-season scene(s) (> {max_season_span_days} days from "
                        f"{anchor_date_str}) from median composite: {', '.join(excluded)}"
                    )

    sel_ndvi = np.stack([ndvi_stack[i] for i in selected_indices], axis=0)
    sel_ndwi = np.stack([ndwi_stack[i] for i in selected_indices], axis=0)

    # Pixel-wise median across valid (non-NaN) observations
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        ndvi_comp = np.nanmedian(sel_ndvi, axis=0).astype(np.float32)
        ndwi_comp = np.nanmedian(sel_ndwi, axis=0).astype(np.float32)

    obs_count = np.sum(np.isfinite(sel_ndvi) & np.isfinite(sel_ndwi), axis=0).astype(np.uint8)

    # Composite SCL: start from best-coverage scene, fill cloudy/nodata pixels from other selected scenes
    ordered_by_cov = sorted(selected_indices, key=lambda i: scene_records[i]["valid_optical_coverage_pct"], reverse=True)
    scl_comp = scl_candidates[ordered_by_cov[0]][1].copy()
    for idx in ordered_by_cov[1:]:
        comp_invalid = build_scl_quality_mask(scl_comp, cloud_buffer_pixels=cloud_buffer_pixels)
        cand_scl = scl_candidates[idx][1]
        cand_valid = ~build_scl_quality_mask(cand_scl, cloud_buffer_pixels=cloud_buffer_pixels)
        fill_mask = comp_invalid & cand_valid
        scl_comp[fill_mask] = cand_scl[fill_mask]

    # Ensure pixels with 0 valid observations are strictly NaN
    no_obs = obs_count == 0
    ndvi_comp[no_obs] = np.nan
    ndwi_comp[no_obs] = np.nan

    comp_quality = assess_scl_quality(scl_comp, aoi_mask=aoi_mask, cloud_buffer_pixels=cloud_buffer_pixels)
    selection_method = "temporal_median_composite" if len(selected_indices) > 1 else "single_scene"
    used_records = [scene_records[i] for i in selected_indices]
    dates_used = sorted([r["observation_date"] for r in used_records if r["observation_date"]])
    season_span = (
        (datetime.date.fromisoformat(dates_used[-1]) - datetime.date.fromisoformat(dates_used[0])).days
        if len(dates_used) >= 2
        else 0
    )

    provenance = {
        "selection_method": selection_method,
        "source_scenes": [r["scene_id"] for r in used_records],
        "observation_dates": dates_used,
        "season_span_days": season_span,
        "cloud_buffer_pixels": int(cloud_buffer_pixels),
        "overall_optical_coverage_pct": comp_quality["valid_optical_coverage_pct"],
        "aoi_quality": comp_quality,
        "per_scene_audit": scene_records,
        "season_warning": season_warning,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }

    source_tag = ",".join(provenance["source_scenes"])[:250]
    with rasterio.open(ndvi_out, "w", **meta_float) as dst:
        dst.write(ndvi_comp, 1)
        dst.update_tags(VARIABLE="NDVI", METHOD=selection_method, SOURCE=source_tag)

    with rasterio.open(ndwi_out, "w", **meta_float) as dst:
        dst.write(ndwi_comp, 1)
        dst.update_tags(VARIABLE="NDWI", METHOD=selection_method, SOURCE=source_tag)

    with rasterio.open(scl_out, "w", **meta_byte) as dst:
        dst.write(scl_comp, 1)
        dst.update_tags(VARIABLE="SCL", METHOD=selection_method, SOURCE=source_tag)

    with rasterio.open(obs_count_out, "w", **meta_byte) as dst:
        dst.write(obs_count, 1)
        dst.update_tags(VARIABLE="OPTICAL_OBS_COUNT", METHOD=selection_method, SOURCE=source_tag)

    with open(provenance_out, "w", encoding="utf-8") as f:
        json.dump(provenance, f, indent=2)

    return {
        "ndvi": ndvi_out,
        "ndwi": ndwi_out,
        "scl": scl_out,
        "obs_count": obs_count_out,
        "provenance": provenance_out,
        "provenance_data": provenance,
    }
