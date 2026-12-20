"""
Sentinel-2 Optical Quality Control, SCL Masking, and Temporal Compositing Service.

Centralizes Scene Classification Layer (SCL) semantics, village-AOI optical coverage
metrics, optional cloud-edge buffering, and quality-aware multi-date median compositing
with full provenance tracking.
"""

import datetime
import json
import os
import re
from contextlib import ExitStack
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.merge import merge
from rasterio.vrt import WarpedVRT
from rasterio.warp import reproject, Resampling
from scipy.ndimage import binary_dilation

from satellite.services.concurrency import atomic_temp_path

REQUIRED_SENTINEL2_BANDS = ("B02", "B03", "B04", "B08", "B11", "B12", "SCL")
EXPECTED_SCENE_INDICES = ("NDVI", "NDWI", "SAVI", "MNDWI")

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


def _transforms_match(tr_a, tr_b, tol=1e-4):
    if tr_a is None or tr_b is None:
        return True
    try:
        return bool(tr_a.almost_equals(tr_b, precision=tol))
    except Exception:
        return tuple(tr_a)[:6] == tuple(tr_b)[:6]


def validate_raster_artifact(
    path,
    require_nonzero=False,
    require_crs=True,
    expected_dtypes=None,
    expected_shape=None,
    expected_crs=None,
    expected_transform=None,
    required_tags=None,
):
    """
    Validate a GeoTIFF raster artifact for existence, readability, CRS,
    dimensions, transform alignment, pixel data type, and optional tags/values.
    """
    if not path or not os.path.isfile(path) or os.path.getsize(path) <= 0:
        return False
    try:
        with rasterio.open(path) as ds:
            if ds.width <= 0 or ds.height <= 0:
                return False
            if require_crs and ds.crs is None:
                return False
            if expected_shape is not None and (ds.height, ds.width) != tuple(expected_shape):
                return False
            if expected_crs is not None and ds.crs != expected_crs:
                return False
            if expected_transform is not None and not _transforms_match(ds.transform, expected_transform):
                return False
            if expected_dtypes is not None and str(ds.dtypes[0]) not in tuple(expected_dtypes):
                return False
            if required_tags:
                tags = ds.tags() or {}
                if not all(tags.get(k) for k in required_tags):
                    return False
            arr = ds.read(1)
            if arr.size == 0:
                return False
            if require_nonzero and np.count_nonzero(arr != 0) == 0:
                return False
        return True
    except Exception:
        return False


def is_valid_raster_file(path, require_nonzero=False):
    """Verify path exists, is non-empty, opens cleanly with rasterio, and contains readable data."""
    return validate_raster_artifact(path, require_nonzero=require_nonzero, require_crs=False)


def is_valid_png_file(path):
    """Verify path exists, starts with PNG signature, and decodes cleanly."""
    if not path or not os.path.isfile(path) or os.path.getsize(path) <= 24:
        return False
    try:
        with open(path, "rb") as fh:
            header = fh.read(8)
            if header != b"\x89PNG\r\n\x1a\n":
                return False
            fh.seek(0)
            arr = plt.imread(fh, format="png")
        return arr is not None and getattr(arr, "size", 0) > 0
    except Exception:
        return False


def is_valid_json_file(path, required_keys=None):
    """Verify path exists, parses as a JSON dict, and contains any required keys."""
    if not path or not os.path.isfile(path) or os.path.getsize(path) <= 0:
        return False
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return False
        if required_keys and not all(k in data for k in required_keys):
            return False
        return True
    except Exception:
        return False


def validate_optical_composite_artifacts(
    optical_dir,
    ref_shape=None,
    ref_crs=None,
    ref_transform=None,
    require_provenance=True,
    require_obs_count=True,
):
    """
    Validate all aligned optical composite artifacts (`NDVI.tif`, `NDWI.tif`, `SCL.tif`,
    `optical_obs_count.tif`, and `optical_provenance.json`) for integrity, shared grid/CRS,
    expected dtypes, and required metadata.
    """
    ndvi_p = os.path.join(optical_dir, "NDVI.tif")
    ndwi_p = os.path.join(optical_dir, "NDWI.tif")
    scl_p = os.path.join(optical_dir, "SCL.tif")
    obs_p = os.path.join(optical_dir, "optical_obs_count.tif")
    prov_p = os.path.join(optical_dir, "optical_provenance.json")

    if not validate_raster_artifact(
        ndvi_p,
        require_crs=True,
        expected_dtypes=("float32",),
        expected_shape=ref_shape,
        expected_crs=ref_crs,
        expected_transform=ref_transform,
    ):
        return False

    try:
        with rasterio.open(ndvi_p) as anchor:
            anchor_shape = anchor.shape
            anchor_crs = anchor.crs
            anchor_transform = anchor.transform
    except Exception:
        return False

    if not validate_raster_artifact(
        ndwi_p,
        require_crs=True,
        expected_dtypes=("float32",),
        expected_shape=anchor_shape,
        expected_crs=anchor_crs,
        expected_transform=anchor_transform,
    ):
        return False

    if not validate_raster_artifact(
        scl_p,
        require_crs=True,
        expected_dtypes=("uint8",),
        expected_shape=anchor_shape,
        expected_crs=anchor_crs,
        expected_transform=anchor_transform,
    ):
        return False

    if require_obs_count or os.path.isfile(obs_p):
        if not validate_raster_artifact(
            obs_p,
            require_crs=True,
            expected_dtypes=("uint8",),
            expected_shape=anchor_shape,
            expected_crs=anchor_crs,
            expected_transform=anchor_transform,
        ):
            return False

    req_prov_keys = ("selection_method", "source_scenes", "overall_optical_coverage_pct", "aoi_quality")
    if require_provenance or os.path.isfile(prov_p):
        if not is_valid_json_file(prov_p, required_keys=req_prov_keys):
            return False

    return True


def validate_prediction_artifacts(out_dir_or_artifacts):
    """
    Validate all required prediction outputs (`rf_predicted_lulc.tif`,
    `rf_max_probability.tif`, `rf_review_mask.tif`) including companion
    presence, raster readability, matching CRS/dimensions/transform, dtypes,
    and model provenance tags.

    Returns:
        tuple: (is_valid: bool, artifacts_dict: dict)
    """
    if isinstance(out_dir_or_artifacts, dict):
        pred_p = out_dir_or_artifacts.get("predicted_lulc_tif")
        prob_p = out_dir_or_artifacts.get("max_probability_tif")
        rev_p = out_dir_or_artifacts.get("review_mask_tif")
    elif isinstance(out_dir_or_artifacts, str) and out_dir_or_artifacts:
        base_dir = (
            os.path.dirname(out_dir_or_artifacts)
            if out_dir_or_artifacts.lower().endswith(".tif")
            else out_dir_or_artifacts
        )
        pred_p = os.path.join(base_dir, "rf_predicted_lulc.tif")
        prob_p = os.path.join(base_dir, "rf_max_probability.tif")
        rev_p = os.path.join(base_dir, "rf_review_mask.tif")
    else:
        return False, {}

    if not validate_raster_artifact(
        pred_p,
        require_nonzero=True,
        require_crs=True,
        expected_dtypes=("uint8",),
        required_tags=("MODEL", "PREDICTION_MODE"),
    ):
        return False, {}

    try:
        with rasterio.open(pred_p) as anchor:
            anchor_shape = anchor.shape
            anchor_crs = anchor.crs
            anchor_transform = anchor.transform
    except Exception:
        return False, {}

    if not validate_raster_artifact(
        prob_p,
        require_crs=True,
        expected_dtypes=("float32",),
        expected_shape=anchor_shape,
        expected_crs=anchor_crs,
        expected_transform=anchor_transform,
    ):
        return False, {}

    if not validate_raster_artifact(
        rev_p,
        require_crs=True,
        expected_dtypes=("uint8",),
        expected_shape=anchor_shape,
        expected_crs=anchor_crs,
        expected_transform=anchor_transform,
    ):
        return False, {}

    return True, {
        "predicted_lulc_tif": pred_p,
        "max_probability_tif": prob_p,
        "review_mask_tif": rev_p,
    }


def validate_scene_band_artifacts(scene, media_root, required_bands=REQUIRED_SENTINEL2_BANDS):
    """
    Validate that all required Sentinel-2 band rows and GeoTIFF files exist on
    disk with valid CRS, expected dimensions, and expected dtypes.
    """
    if scene is None:
        return False
    bands_by_name = {b.band_name: b for b in scene.bands.all()}
    if not all(name in bands_by_name for name in required_bands):
        return False

    for bname in required_bands:
        band = bands_by_name[bname]
        abs_p = os.path.join(media_root, band.file_path) if not os.path.isabs(band.file_path) else band.file_path
        expected_shape = (band.height, band.width) if (band.height and band.width) else None
        expected_dtypes = ("uint8",) if bname == "SCL" else ("uint16", "int16", "uint8", "float32")
        if not validate_raster_artifact(
            abs_p,
            require_crs=True,
            expected_dtypes=expected_dtypes,
            expected_shape=expected_shape,
        ):
            return False
    return True


def validate_scene_index_artifacts(scene, media_root, expected_indices=EXPECTED_SCENE_INDICES):
    """
    Validate that all completed SpectralIndex rows (`NDVI`, `NDWI`, `SAVI`, `MNDWI`)
    have valid float32 GeoTIFFs (matching CRS/dimensions/transform) AND valid PNG previews.
    """
    if scene is None:
        return False
    completed = {
        idx.index_type: idx
        for idx in scene.indices.filter(status="completed")
    }
    if not all(name in completed for name in expected_indices):
        return False

    anchor_shape = None
    anchor_crs = None
    anchor_transform = None

    for name in expected_indices:
        idx = completed[name]
        tif_p = os.path.join(media_root, idx.file_path) if not os.path.isabs(idx.file_path) else idx.file_path
        png_p = (
            (os.path.join(media_root, idx.png_path) if not os.path.isabs(idx.png_path) else idx.png_path)
            if idx.png_path
            else None
        )
        if not validate_raster_artifact(
            tif_p,
            require_crs=True,
            expected_dtypes=("float32",),
            expected_shape=anchor_shape,
            expected_crs=anchor_crs,
            expected_transform=anchor_transform,
        ):
            return False
        if anchor_shape is None:
            try:
                with rasterio.open(tif_p) as ds:
                    anchor_shape = ds.shape
                    anchor_crs = ds.crs
                    anchor_transform = ds.transform
            except Exception:
                return False
        if not is_valid_png_file(png_p):
            return False

    return True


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
    m = re.search(r"_(20\d{2})(\d{2})(\d{2})_", str(scene_id))
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def _parse_mgrs_tile_from_id(scene_id):
    """Extract MGRS tile code like 44RLQ from Sentinel-2 scene IDs."""
    s = str(scene_id)
    m = re.search(r"_(\d{2}[A-Z]{3})_20\d{6}_", s)
    if m:
        return m.group(1)
    m_pc = re.search(r"_T(\d{2}[A-Z]{3})_", s)
    if m_pc:
        return m_pc.group(1)
    return None


def _load_masked_granule_bands(scene_path, cloud_buffer_pixels=0):
    """Load B08, B04, B03 masked to NaN outside clear/valid SCL pixels, plus clear-only SCL."""
    req_files = [os.path.join(scene_path, f) for f in ("B08.tif", "B04.tif", "B03.tif", "SCL.tif")]
    if not all(os.path.isfile(p) for p in req_files):
        return None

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

        # Align B04 and B03 to B08 grid when needed (standard S2 L2A 10m bands already share B08 grid)
        if f_b4.shape != b8.shape or f_b4.transform != f_b8.transform or f_b4.crs != f_b8.crs:
            b4_on_b8 = np.full(b8.shape, np.nan, dtype=np.float32)
            reproject(
                source=b4,
                destination=b4_on_b8,
                src_transform=f_b4.transform,
                src_crs=f_b4.crs,
                src_nodata=np.nan,
                dst_transform=f_b8.transform,
                dst_crs=f_b8.crs,
                resampling=Resampling.bilinear,
                dst_nodata=np.nan,
            )
            b4 = b4_on_b8

        if f_b3.shape != b8.shape or f_b3.transform != f_b8.transform or f_b3.crs != f_b8.crs:
            b3_on_b8 = np.full(b8.shape, np.nan, dtype=np.float32)
            reproject(
                source=b3,
                destination=b3_on_b8,
                src_transform=f_b3.transform,
                src_crs=f_b3.crs,
                src_nodata=np.nan,
                dst_transform=f_b8.transform,
                dst_crs=f_b8.crs,
                resampling=Resampling.bilinear,
                dst_nodata=np.nan,
            )
            b3 = b3_on_b8

        source_invalid = build_scl_quality_mask(scl_on_b8, cloud_buffer_pixels=cloud_buffer_pixels)
        b8[source_invalid] = np.nan
        b4[source_invalid] = np.nan
        b3[source_invalid] = np.nan

        return {
            "scene_id": os.path.basename(scene_path),
            "observation_date": _parse_scene_date_from_id(os.path.basename(scene_path)),
            "mgrs_tile": _parse_mgrs_tile_from_id(os.path.basename(scene_path)),
            "b8": b8,
            "b4": b4,
            "b3": b3,
            "scl": scl_on_b8,
            "transform": f_b8.transform,
            "crs": f_b8.crs,
        }


def _compute_indices_and_align_to_ref(
    b8,
    b4,
    b3,
    scl_src,
    src_transform,
    src_crs,
    ref_shape,
    ref_transform,
    ref_crs,
    cloud_buffer_pixels=0,
):
    """Compute NDVI/NDWI on masked bands and reproject cleanly onto ref_grid."""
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
        src_transform=src_transform,
        src_crs=src_crs,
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
        src_transform=src_transform,
        src_crs=src_crs,
        src_nodata=np.nan,
        dst_transform=ref_transform,
        dst_crs=ref_crs,
        resampling=Resampling.bilinear,
        dst_nodata=np.nan,
    )

    scl_aligned = np.zeros(ref_shape, dtype=np.uint8)
    reproject(
        source=scl_src,
        destination=scl_aligned,
        src_transform=src_transform,
        src_crs=src_crs,
        src_nodata=0,
        dst_transform=ref_transform,
        dst_crs=ref_crs,
        resampling=Resampling.nearest,
        dst_nodata=0,
    )

    aligned_invalid = build_scl_quality_mask(scl_aligned, cloud_buffer_pixels=cloud_buffer_pixels)
    ndvi_aligned[aligned_invalid] = np.nan
    ndwi_aligned[aligned_invalid] = np.nan
    return ndvi_aligned, ndwi_aligned, scl_aligned


def _mosaic_same_date_granules_to_ref(granules, ref_shape, ref_transform, ref_crs, cloud_buffer_pixels=0):
    """
    Mosaic multiple intersecting MGRS granules acquired on the same date in ref_crs BEFORE
    computing NDVI/NDWI and bilinear resampling onto ref_grid, eliminating edge seam NaNs
    and preventing same-day tile overlap zones from double-counting in optical_obs_count.
    """
    if len(granules) == 1:
        g = granules[0]
        return _compute_indices_and_align_to_ref(
            g["b8"], g["b4"], g["b3"], g["scl"],
            g["transform"], g["crs"],
            ref_shape, ref_transform, ref_crs,
            cloud_buffer_pixels=cloud_buffer_pixels,
        )

    mem_resources = []
    try:
        band_sources = {"b8": [], "b4": [], "b3": [], "scl": []}
        for g in granules:
            g_crs = g["crs"]
            for key in ("b8", "b4", "b3"):
                mf = MemoryFile()
                mem_resources.append(mf)
                arr = g[key].astype(np.float32)
                with mf.open(
                    driver="GTiff",
                    height=arr.shape[0],
                    width=arr.shape[1],
                    count=1,
                    dtype="float32",
                    crs=g_crs,
                    transform=g["transform"],
                    nodata=np.nan,
                ) as tmp_dst:
                    tmp_dst.write(arr, 1)
                ds = mf.open()
                mem_resources.append(ds)
                if g_crs != ref_crs:
                    vrt = WarpedVRT(ds, crs=ref_crs, resampling=Resampling.bilinear, src_nodata=np.nan, nodata=np.nan)
                    vrt.__enter__()
                    mem_resources.append(vrt)
                    band_sources[key].append(vrt)
                else:
                    band_sources[key].append(ds)

            # For SCL mosaic, temporarily zero invalid classes so valid clear pixels from adjacent MGRS fill cloudy overlaps
            scl_clear_only = np.where(build_scl_quality_mask(g["scl"], cloud_buffer_pixels=cloud_buffer_pixels), 0, g["scl"]).astype(np.uint8)
            mf_s = MemoryFile()
            mem_resources.append(mf_s)
            with mf_s.open(
                driver="GTiff",
                height=scl_clear_only.shape[0],
                width=scl_clear_only.shape[1],
                count=1,
                dtype="uint8",
                crs=g_crs,
                transform=g["transform"],
                nodata=0,
            ) as tmp_dst:
                tmp_dst.write(scl_clear_only, 1)
            ds_s = mf_s.open()
            mem_resources.append(ds_s)
            if g_crs != ref_crs:
                vrt_s = WarpedVRT(ds_s, crs=ref_crs, resampling=Resampling.nearest, src_nodata=0, nodata=0)
                vrt_s.__enter__()
                mem_resources.append(vrt_s)
                band_sources["scl"].append(vrt_s)
            else:
                band_sources["scl"].append(ds_s)

        m_b8, m_tr = merge(band_sources["b8"], nodata=np.nan, method="first")
        m_b4, _ = merge(band_sources["b4"], nodata=np.nan, method="first")
        m_b3, _ = merge(band_sources["b3"], nodata=np.nan, method="first")
        m_scl, m_scl_tr = merge(band_sources["scl"], nodata=0, method="first")

        merged_b8 = m_b8[0].astype(np.float32)
        merged_b4 = m_b4[0].astype(np.float32)
        merged_b3 = m_b3[0].astype(np.float32)
        merged_scl = m_scl[0].astype(np.uint8)

        if m_scl.shape[1:] != merged_b8.shape or m_scl_tr != m_tr:
            scl_regrid = np.zeros(merged_b8.shape, dtype=np.uint8)
            reproject(
                source=merged_scl,
                destination=scl_regrid,
                src_transform=m_scl_tr,
                src_crs=ref_crs,
                src_nodata=0,
                dst_transform=m_tr,
                dst_crs=ref_crs,
                resampling=Resampling.nearest,
                dst_nodata=0,
            )
            merged_scl = scl_regrid

        return _compute_indices_and_align_to_ref(
            merged_b8, merged_b4, merged_b3, merged_scl,
            m_tr, ref_crs,
            ref_shape, ref_transform, ref_crs,
            cloud_buffer_pixels=cloud_buffer_pixels,
        )
    finally:
        for res in reversed(mem_resources):
            try:
                res.close()
            except Exception:
                pass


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

    if not force and validate_optical_composite_artifacts(
        optical_dir,
        ref_shape=ref_shape,
        ref_crs=ref_crs,
        ref_transform=ref_transform,
        require_provenance=True,
        require_obs_count=True,
    ):
        return {
            "ndvi": ndvi_out,
            "ndwi": ndwi_out,
            "scl": scl_out,
            "obs_count": obs_count_out,
            "provenance": provenance_out,
        }

    meta_float.update(dtype="float32", nodata=np.nan, count=1, compress="deflate")
    meta_byte.update(dtype="uint8", nodata=0, count=1, compress="deflate")

    granules_by_group = {}
    scene_records = []

    for scene_path in scene_dirs:
        g = _load_masked_granule_bands(scene_path, cloud_buffer_pixels=cloud_buffer_pixels)
        if g is None:
            continue

        # Audit each individual granule cleanly on the reference grid
        g_ndvi, g_ndwi, g_scl = _compute_indices_and_align_to_ref(
            g["b8"], g["b4"], g["b3"], g["scl"],
            g["transform"], g["crs"],
            ref_shape, ref_transform, ref_crs,
            cloud_buffer_pixels=cloud_buffer_pixels,
        )
        q_granule = assess_scl_quality(g_scl, aoi_mask=aoi_mask, cloud_buffer_pixels=cloud_buffer_pixels)
        scene_records.append({
            "scene_id": g["scene_id"],
            "mgrs_tile": g["mgrs_tile"],
            "observation_date": g["observation_date"],
            **q_granule,
        })

        grp_key = ("date", g["observation_date"]) if g["observation_date"] else ("scene", g["scene_id"])
        granules_by_group.setdefault(grp_key, []).append(g)

    if not granules_by_group:
        raise FileNotFoundError("No complete Sentinel-2 granules (B08, B04, B03, SCL) available for compositing.")

    # Mosaic adjacent MGRS granules acquired on the same date BEFORE temporal median compositing
    ndvi_stack = []
    ndwi_stack = []
    scl_candidates = []
    date_group_records = []

    for grp_key, grp_granules in granules_by_group.items():
        if len(grp_granules) >= 2:
            d_ndvi, d_ndwi, d_scl = _mosaic_same_date_granules_to_ref(
                grp_granules,
                ref_shape=ref_shape,
                ref_transform=ref_transform,
                ref_crs=ref_crs,
                cloud_buffer_pixels=cloud_buffer_pixels,
            )
        else:
            # Already computed single granule
            single = grp_granules[0]
            d_ndvi, d_ndwi, d_scl = _compute_indices_and_align_to_ref(
                single["b8"], single["b4"], single["b3"], single["scl"],
                single["transform"], single["crs"],
                ref_shape, ref_transform, ref_crs,
                cloud_buffer_pixels=cloud_buffer_pixels,
            )

        q_group = assess_scl_quality(d_scl, aoi_mask=aoi_mask, cloud_buffer_pixels=cloud_buffer_pixels)
        date_group_records.append({
            "observation_date": grp_granules[0]["observation_date"],
            "source_scenes": [gg["scene_id"] for gg in grp_granules],
            "mgrs_tiles": sorted({gg["mgrs_tile"] for gg in grp_granules if gg["mgrs_tile"]}),
            "is_multi_tile_mosaic": len(grp_granules) > 1,
            **q_group,
        })
        ndvi_stack.append(d_ndvi)
        ndwi_stack.append(d_ndwi)
        scl_candidates.append((q_group["valid_optical_coverage_pct"], d_scl))

    # Prefer observation date mosaics within the same seasonal window as the cleanest recent mosaic
    dated_indices = [
        (i, datetime.date.fromisoformat(rec["observation_date"]))
        for i, rec in enumerate(date_group_records)
        if rec["observation_date"]
    ]

    selected_indices = list(range(len(date_group_records)))
    season_warning = None

    if len(dated_indices) > 1:
        anchor_idx = max(
            range(len(date_group_records)),
            key=lambda i: (date_group_records[i]["valid_optical_coverage_pct"], date_group_records[i]["observation_date"] or ""),
        )
        anchor_date_str = date_group_records[anchor_idx]["observation_date"]
        if anchor_date_str:
            anchor_dt = datetime.date.fromisoformat(anchor_date_str)
            in_season = [
                i for i, rec in enumerate(date_group_records)
                if not rec["observation_date"]
                or abs((datetime.date.fromisoformat(rec["observation_date"]) - anchor_dt).days) <= max_season_span_days
            ]
            if in_season:
                selected_indices = in_season
                excluded_scenes = [
                    sid
                    for i in range(len(date_group_records)) if i not in in_season
                    for sid in date_group_records[i]["source_scenes"]
                ]
                if excluded_scenes:
                    season_warning = (
                        f"Excluded {len(excluded_scenes)} out-of-season scene(s) (> {max_season_span_days} days from "
                        f"{anchor_date_str}) from median composite: {', '.join(excluded_scenes)}"
                    )

    sel_ndvi = np.stack([ndvi_stack[i] for i in selected_indices], axis=0)
    sel_ndwi = np.stack([ndwi_stack[i] for i in selected_indices], axis=0)

    # Pixel-wise median across distinct date observations (same-day adjacent MGRS tiles count as 1 obs)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        ndvi_comp = np.nanmedian(sel_ndvi, axis=0).astype(np.float32)
        ndwi_comp = np.nanmedian(sel_ndwi, axis=0).astype(np.float32)

    obs_count = np.sum(np.isfinite(sel_ndvi) & np.isfinite(sel_ndwi), axis=0).astype(np.uint8)

    # Composite SCL: start from best-coverage date mosaic, fill cloudy/nodata pixels from other selected dates
    ordered_by_cov = sorted(selected_indices, key=lambda i: date_group_records[i]["valid_optical_coverage_pct"], reverse=True)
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
    used_groups = [date_group_records[i] for i in selected_indices]
    used_scenes = []
    for grp in used_groups:
        used_scenes.extend(grp["source_scenes"])
    used_tiles = sorted({t for grp in used_groups for t in grp.get("mgrs_tiles", [])})

    has_multi_tile = any(grp["is_multi_tile_mosaic"] for grp in used_groups) or len(used_tiles) > 1
    if len(selected_indices) > 1 and has_multi_tile:
        selection_method = "multi_tile_temporal_median_composite"
    elif has_multi_tile:
        selection_method = "multi_tile_mosaic"
    elif len(selected_indices) > 1:
        selection_method = "temporal_median_composite"
    else:
        selection_method = "single_scene"

    dates_used = sorted([r["observation_date"] for r in used_groups if r["observation_date"]])
    season_span = (
        (datetime.date.fromisoformat(dates_used[-1]) - datetime.date.fromisoformat(dates_used[0])).days
        if len(dates_used) >= 2
        else 0
    )

    provenance = {
        "selection_method": selection_method,
        "source_scenes": used_scenes,
        "mgrs_tiles": used_tiles,
        "observation_dates": dates_used,
        "season_span_days": season_span,
        "cloud_buffer_pixels": int(cloud_buffer_pixels),
        "overall_optical_coverage_pct": comp_quality["valid_optical_coverage_pct"],
        "aoi_quality": comp_quality,
        "per_date_mosaics": date_group_records,
        "per_scene_audit": scene_records,
        "season_warning": season_warning,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }

    source_tag = ",".join(provenance["source_scenes"])[:250]
    with atomic_temp_path(ndvi_out) as tmp_ndvi, \
         atomic_temp_path(ndwi_out) as tmp_ndwi, \
         atomic_temp_path(scl_out) as tmp_scl, \
         atomic_temp_path(obs_count_out) as tmp_obs, \
         atomic_temp_path(provenance_out) as tmp_prov:
        with rasterio.open(tmp_ndvi, "w", **meta_float) as dst:
            dst.write(ndvi_comp, 1)
            dst.update_tags(VARIABLE="NDVI", METHOD=selection_method, SOURCE=source_tag)

        with rasterio.open(tmp_ndwi, "w", **meta_float) as dst:
            dst.write(ndwi_comp, 1)
            dst.update_tags(VARIABLE="NDWI", METHOD=selection_method, SOURCE=source_tag)

        with rasterio.open(tmp_scl, "w", **meta_byte) as dst:
            dst.write(scl_comp, 1)
            dst.update_tags(VARIABLE="SCL", METHOD=selection_method, SOURCE=source_tag)

        with rasterio.open(tmp_obs, "w", **meta_byte) as dst:
            dst.write(obs_count, 1)
            dst.update_tags(VARIABLE="OPTICAL_OBS_COUNT", METHOD=selection_method, SOURCE=source_tag)

        with open(tmp_prov, "w", encoding="utf-8") as f:
            json.dump(provenance, f, indent=2)

    return {
        "ndvi": ndvi_out,
        "ndwi": ndwi_out,
        "scl": scl_out,
        "obs_count": obs_count_out,
        "provenance": provenance_out,
        "provenance_data": provenance,
    }
