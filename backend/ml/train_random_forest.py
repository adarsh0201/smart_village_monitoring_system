"""
Pixel-Wise Random Forest Classifier for Land Use / Land Cover (LULC).
Phase 8: Optical Feature Fusion (SAR + DEM + Sentinel-2 Optical NDVI / NDWI / SCL).

Integrates multi-sensor feature rasters and ground truth masks:
1. Feature Layers:
   - Sentinel-1 SAR Dual-Pol Backscatter (VV_db.tif, VH_db.tif in dB)
   - Copernicus DEM 30m Elevation (elevation_aligned.tif in meters)
   - Topographic Slope (slope_aligned.tif in degrees)
   - Sentinel-2 Optical Indices (NDVI.tif, NDWI.tif in [-1.0, 1.0])
   - Sentinel-2 Scene Classification Layer (SCL.tif for cloud/shadow masking)
2. Ground Truth Target Mask:
   - ESA WorldCover 10m Ground Truth (worldcover_aligned.tif)
3. Cloud Masking (-9999 Strategy):
   - Identifies pixels where SCL indicates clouds, cloud shadows, or defective pixels (0, 3, 8, 9, 10).
   - Overwrites NDVI and NDWI with -9999.0 at these indices.
   - Keeps these rows intact so Random Forest learns to fall back to SAR and DEM.
4. Preprocessing:
   - Spatial unrolling / flattening to tabular matrix: X in R^{N x 6}, y in R^{N}
   - Data cleaning: Filters out nodata cells (y == 0, background outside village boundary)
5. Training & Validation:
   - Stratified Train / Test split (80/20)
   - Multi-class Random Forest with 6-feature stack: [VV_db, VH_db, Elevation, Slope, NDVI, NDWI]
6. Model Persistence & Map Inference:
   - Saves trained model to backend/ml/models/rf_lulc.joblib
   - Generates full-coverage prediction GeoTIFF rf_predicted_lulc.tif
"""

import os
import re
import sys
import json
import math
import datetime
import logging
import argparse
from types import SimpleNamespace

import joblib
import numpy as np
import rasterio
from rasterio.warp import reproject, Resampling

from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, accuracy_score, confusion_matrix

# Ensure backend root is importable when invoked as a standalone script
_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from satellite.services.quality import (
    INVALID_OPTICAL_SCL_CLASSES,
    build_optical_temporal_composite,
)

# Ensure rasterio PROJ data directory takes precedence over system/postgis PROJ
RASTERIO_PROJ_DATA = os.path.join(os.path.dirname(rasterio.__file__), "proj_data")
if os.path.isdir(RASTERIO_PROJ_DATA):
    os.environ["PROJ_LIB"] = RASTERIO_PROJ_DATA
    os.environ["PROJ_DATA"] = RASTERIO_PROJ_DATA

logger = logging.getLogger("ml.train_rf")

# Official ESA WorldCover Class Legend
LULC_CLASS_NAMES = {
    10: "Tree cover",
    20: "Shrubland",
    30: "Grassland",
    40: "Cropland",
    50: "Built-up",
    60: "Bare / sparse veg",
    70: "Snow and ice",
    80: "Permanent water",
    90: "Herbaceous wetland",
    95: "Mangroves",
    100: "Moss and lichen",
}

# 7-Feature Stack: SAR Dual-Pol, Topography, Optical Spectral Indices & Optical Validity Flag
FEATURE_NAMES = ["VV_db", "VH_db", "Elevation", "Slope", "NDVI", "NDWI", "OpticalValid"]
CLOUD_SCL_CLASSES = INVALID_OPTICAL_SCL_CLASSES


def build_optical_valid_mask(scl, ndvi, ndwi):
    """Return True only where Sentinel-2 indices are finite and SCL is not cloud/invalid."""
    scl = np.asarray(scl)
    ndvi = np.asarray(ndvi, dtype=np.float32)
    ndwi = np.asarray(ndwi, dtype=np.float32)
    if scl.shape != ndvi.shape or ndvi.shape != ndwi.shape:
        raise ValueError("SCL, NDVI and NDWI arrays must have identical shapes.")
    return (
        ~np.isin(scl, CLOUD_SCL_CLASSES)
        & np.isfinite(ndvi) & np.isfinite(ndwi)
        & (ndvi >= -1.0) & (ndvi <= 1.0)
        & (ndwi >= -1.0) & (ndwi <= 1.0)
    )


def impute_optical_features(features, medians=None):
    """Replace missing NDVI/NDWI using training-only medians; preserve OpticalValid flag."""
    result = np.asarray(features, dtype=np.float32).copy()
    if result.ndim != 2 or result.shape[1] != len(FEATURE_NAMES):
        raise ValueError(f"Expected feature matrix with {len(FEATURE_NAMES)} columns.")
    if medians is None:
        medians = []
        for col in range(4, 6):
            finite = result[:, col][np.isfinite(result[:, col])]
            medians.append(float(np.median(finite)) if finite.size else 0.0)
    medians = np.asarray(medians, dtype=np.float32)
    if medians.shape != (2,) or not np.isfinite(medians).all():
        raise ValueError("Optical imputation medians must contain two finite values.")
    for offset, col in enumerate(range(4, 6)):
        result[~np.isfinite(result[:, col]), col] = medians[offset]
    return result, medians.tolist()


def get_base_and_media_dirs():
    """Resolve BASE_DIR and MEDIA_ROOT safely with or without Django settings configured."""
    try:
        from django.conf import settings
        if settings.configured:
            return settings.BASE_DIR, settings.MEDIA_ROOT
    except Exception:
        pass

    # Fallback to filesystem hierarchy relative to this script
    script_dir = os.path.dirname(os.path.abspath(__file__))
    backend_dir = os.path.abspath(os.path.join(script_dir, ".."))
    media_dir = os.path.join(backend_dir, "media")
    return backend_dir, media_dir


def resolve_village_instance(village_ref):
    """
    Resolve a Village instance from an object, integer PK, or name string.
    Gracefully falls back to a proxy instance when the database is unreachable.
    """
    if hasattr(village_ref, "id") and hasattr(village_ref, "name"):
        return village_ref

    base_dir, media_dir = get_base_and_media_dirs()

    # Attempt Django ORM lookup first
    try:
        from villages.models import Village
        if isinstance(village_ref, int) or (isinstance(village_ref, str) and str(village_ref).isdigit()):
            return Village.objects.get(pk=int(village_ref))
        if isinstance(village_ref, str):
            v = Village.objects.filter(name__iexact=village_ref.strip()).first()
            if v:
                return v
    except Exception as exc:
        logger.debug(f"Django ORM lookup failed ({exc}), falling back to filesystem proxy.")

    # Filesystem / Directory proxy fallback
    target_str = str(village_ref).strip()
    dem_parent = os.path.join(media_dir, "satellite", "dem")

    if target_str.isdigit():
        v_id = int(target_str)
        return SimpleNamespace(id=v_id, name=f"Village_{v_id}", district="Unknown", state="Uttar Pradesh")

    if target_str.lower() == "gahmar":
        return SimpleNamespace(id=22, name="Gahmar", district="Ghazipur", state="Uttar Pradesh")

    # Search media/satellite/dem/village_<id>
    if os.path.isdir(dem_parent):
        for folder in os.listdir(dem_parent):
            if folder.startswith("village_"):
                v_id = int(folder.replace("village_", ""))
                return SimpleNamespace(id=v_id, name=target_str, district="Unknown", state="Uttar Pradesh")

    raise ValueError(f"Could not resolve village from identifier: {village_ref}")


def read_and_align_band(src_ds, ref_shape, ref_transform, ref_crs, is_categorical=False):
    """
    Read raster data from an open rasterio dataset and align it to reference dimensions and CRS.
    Uses nearest-neighbor for categorical masks (SCL) and bilinear for continuous indices (NDVI, NDWI).
    """
    if src_ds.shape == ref_shape and src_ds.crs == ref_crs and src_ds.transform == ref_transform:
        return src_ds.read(1)

    dst_nodata = 0 if is_categorical else np.nan
    dst_dtype = np.uint8 if is_categorical else np.float32
    aligned = np.full(ref_shape, dst_nodata, dtype=dst_dtype)

    # Read as a masked array so source nodata is not interpolated into valid pixels.
    source = src_ds.read(1, masked=True)
    source_nodata = src_ds.nodata
    if is_categorical:
        source_data = source.astype(np.uint8).filled(0)
    else:
        source_nodata = np.nan if source_nodata is None else float(source_nodata)
        source_data = source.astype(np.float32).filled(source_nodata)
    reproject(
        source=source_data,
        destination=aligned,
        src_transform=src_ds.transform,
        src_crs=src_ds.crs,
        src_nodata=source_nodata,
        dst_transform=ref_transform,
        dst_crs=ref_crs,
        resampling=Resampling.nearest if is_categorical else Resampling.bilinear,
        dst_nodata=dst_nodata
    )
    if not is_categorical:
        aligned[~np.isfinite(aligned)] = np.nan
    return aligned


def derive_and_align_optical_indices(
    village,
    s2_raw_dir,
    ref_raster_path,
    optical_dir,
    force=False,
    cloud_buffer_pixels=0,
):
    """
    Derive cloud-masked Sentinel-2 NDVI.tif, NDWI.tif, SCL.tif, and provenance metadata
    using quality-aware temporal median compositing across available granules, aligned
    precisely to the village reference grid (10m UTM).
    """
    resolve_village_instance(village)
    os.makedirs(optical_dir, exist_ok=True)

    candidate_scenes = []
    if os.path.isdir(s2_raw_dir):
        for entry in sorted(os.listdir(s2_raw_dir), reverse=True):
            full_p = os.path.join(s2_raw_dir, entry)
            if os.path.isdir(full_p):
                files = os.listdir(full_p)
                if all(b in files for b in ("B08.tif", "B04.tif", "B03.tif", "SCL.tif")):
                    candidate_scenes.append(full_p)

    if not candidate_scenes:
        raise FileNotFoundError(
            f"No complete Sentinel-2 granule (B08, B04, B03, SCL) found in {s2_raw_dir}."
        )

    result = build_optical_temporal_composite(
        scene_dirs=candidate_scenes,
        ref_raster_path=ref_raster_path,
        optical_dir=optical_dir,
        cloud_buffer_pixels=cloud_buffer_pixels,
        force=force,
    )
    logger.info(f"Derived and saved optical rasters in {optical_dir}")
    return result


def find_village_raster_assets(village, require_optical=True):
    """
    Locate the required feature rasters and ground truth mask for a village:
    - worldcover_aligned.tif (ESA WorldCover 10m Ground Truth)
    - elevation_aligned.tif & slope_aligned.tif (Copernicus DEM 30m)
    - VV_db.tif & VH_db.tif (Sentinel-1 SAR)
    - NDVI.tif, NDWI.tif & SCL.tif (Sentinel-2 Optical & Cloud Mask)
    """
    v = resolve_village_instance(village)
    base_dir, media_dir = get_base_and_media_dirs()

    # 1. WorldCover Target Mask
    wc_candidates = [
        os.path.join(media_dir, "satellite", "worldcover", f"village_{v.id}", "worldcover_aligned.tif"),
        os.path.join(media_dir, "satellite", "dem", f"village_{v.id}", "worldcover_aligned.tif"),
    ]
    wc_path = next((p for p in wc_candidates if os.path.isfile(p)), None)

    # 2. Topography: Elevation & Slope
    dem_dir = os.path.join(media_dir, "satellite", "dem", f"village_{v.id}")
    elev_path = os.path.join(dem_dir, "elevation_aligned.tif")
    slope_path = os.path.join(dem_dir, "slope_aligned.tif")

    # 3. Sentinel-1 SAR: VV & VH
    sar_dir = os.path.join(media_dir, "satellite", "sar", f"village_{v.id}")
    vv_path, vh_path = None, None
    if os.path.isdir(sar_dir):
        for root, _, files in os.walk(sar_dir):
            if "VV_db.tif" in files and "VH_db.tif" in files:
                vv_path = os.path.join(root, "VV_db.tif")
                vh_path = os.path.join(root, "VH_db.tif")
                break

    # 4. Sentinel-2 Optical: NDVI, NDWI, SCL
    optical_dir = os.path.join(media_dir, "satellite", "optical", f"village_{v.id}")
    indices_dir = os.path.join(media_dir, "satellite", "indices", "villages", f"{v.id}")
    s2_raw_dir = os.path.join(media_dir, "satellite", "villages", f"{v.id}")

    ndvi_path, ndwi_path, scl_path = None, None, None

    # Check dedicated optical directory first
    if os.path.isdir(optical_dir):
        for f in os.listdir(optical_dir):
            fl = f.lower()
            if fl in ("ndvi.tif", "ndvi_aligned.tif") and not ndvi_path:
                ndvi_path = os.path.join(optical_dir, f)
            elif fl in ("ndwi.tif", "ndwi_aligned.tif") and not ndwi_path:
                ndwi_path = os.path.join(optical_dir, f)
            elif fl in ("scl.tif", "scl_aligned.tif") and not scl_path:
                scl_path = os.path.join(optical_dir, f)

    # Check indices directory
    if os.path.isdir(indices_dir) and (not ndvi_path or not ndwi_path):
        for root, _, files in os.walk(indices_dir):
            for f in files:
                fl = f.lower()
                if fl in ("ndvi.tif", "ndvi_aligned.tif") and not ndvi_path:
                    ndvi_path = os.path.join(root, f)
                elif fl in ("ndwi.tif", "ndwi_aligned.tif") and not ndwi_path:
                    ndwi_path = os.path.join(root, f)

    # Check raw Sentinel-2 directory for pre-computed files
    if os.path.isdir(s2_raw_dir):
        for root, _, files in os.walk(s2_raw_dir):
            for f in files:
                fl = f.lower()
                if fl in ("scl.tif", "scl_aligned.tif") and not scl_path:
                    scl_path = os.path.join(root, f)
                elif fl in ("ndvi.tif", "ndvi_aligned.tif") and not ndvi_path:
                    ndvi_path = os.path.join(root, f)
                elif fl in ("ndwi.tif", "ndwi_aligned.tif") and not ndwi_path:
                    ndwi_path = os.path.join(root, f)

    # If NDVI/NDWI/SCL are not pre-computed but raw bands exist, derive them automatically
    if (not ndvi_path or not ndwi_path or not scl_path) and os.path.isdir(s2_raw_dir) and os.path.isfile(elev_path):
        derived = derive_and_align_optical_indices(v, s2_raw_dir, elev_path, optical_dir)
        if not ndvi_path: ndvi_path = derived.get("ndvi")
        if not ndwi_path: ndwi_path = derived.get("ndwi")
        if not scl_path: scl_path = derived.get("scl")

    # Verify required files exist
    missing = []
    if not wc_path: missing.append("worldcover_aligned.tif")
    if not os.path.isfile(elev_path): missing.append("elevation_aligned.tif")
    if not os.path.isfile(slope_path): missing.append("slope_aligned.tif")
    if not vv_path: missing.append("VV_db.tif")
    if not vh_path: missing.append("VH_db.tif")
    if require_optical:
        if not ndvi_path: missing.append("NDVI.tif")
        if not ndwi_path: missing.append("NDWI.tif")
        if not scl_path: missing.append("SCL.tif")

    if missing:
        raise FileNotFoundError(
            f"Missing required rasters for village '{v.name}' (ID: {v.id}): {', '.join(missing)}. "
            f"Please run acquire_sentinel1_sar, acquire_sentinel2_optical, acquire_dem, and acquire_labels first."
        )

    return {
        "worldcover": wc_path,
        "elevation": elev_path,
        "slope": slope_path,
        "vv": vv_path,
        "vh": vh_path,
        "ndvi": ndvi_path,
        "ndwi": ndwi_path,
        "scl": scl_path,
    }


def load_pixel_dataset(village):
    """
    Load aligned multi-modal rasters (SAR + DEM + Optical + SCL + Ground Truth) for a village,
    preserve optical missingness, flatten to 1D, and clean out background/nodata pixels.

    Returns:
        tuple: (X_clean, y_clean, metadata_dict)
    """
    v = resolve_village_instance(village)
    assets = find_village_raster_assets(v)

    with rasterio.open(assets["vv"]) as f_vv, \
         rasterio.open(assets["vh"]) as f_vh, \
         rasterio.open(assets["elevation"]) as f_el, \
         rasterio.open(assets["slope"]) as f_sl, \
         rasterio.open(assets["ndvi"]) as f_ndvi, \
         rasterio.open(assets["ndwi"]) as f_ndwi, \
         rasterio.open(assets["scl"]) as f_scl, \
         rasterio.open(assets["worldcover"]) as f_wc:

        ref_shape = f_vv.shape
        ref_crs = f_vv.crs
        ref_transform = f_vv.transform

        # 1. SAR & Topography features
        vv_flat = f_vv.read(1).flatten()
        vh_flat = f_vh.read(1).flatten()
        elev_flat = f_el.read(1).flatten()
        slope_flat = f_sl.read(1).flatten()

        # 2. Optical NDVI & NDWI features (resampled to ref grid if needed)
        ndvi_arr = read_and_align_band(f_ndvi, ref_shape, ref_transform, ref_crs, is_categorical=False)
        ndwi_arr = read_and_align_band(f_ndwi, ref_shape, ref_transform, ref_crs, is_categorical=False)
        scl_arr = read_and_align_band(f_scl, ref_shape, ref_transform, ref_crs, is_categorical=True)

        ndvi_flat = ndvi_arr.flatten().astype(np.float32)
        ndwi_flat = ndwi_arr.flatten().astype(np.float32)
        scl_flat = scl_arr.flatten().astype(np.uint8)

        # 3. Ground Truth Labels
        y_flat = f_wc.read(1).flatten()

    # Treat cloud/shadow/invalid optical observations as missing, never as a numeric class signal.
    optical_valid = build_optical_valid_mask(scl_flat, ndvi_flat, ndwi_flat)
    ndvi_flat[~optical_valid] = np.nan
    ndwi_flat[~optical_valid] = np.nan

    # Seven-feature stack: SAR + terrain + optical indices + explicit optical-validity flag.
    X_raw = np.column_stack([
        vv_flat, vh_flat, elev_flat, slope_flat,
        ndvi_flat, ndwi_flat, optical_valid.astype(np.float32)
    ])

    # Keep pixels with valid SAR/terrain even when Sentinel-2 is cloudy.
    valid_mask = (
        (y_flat != 0) &
        np.isfinite(elev_flat) & (elev_flat != -9999.0) &
        np.isfinite(slope_flat) & (slope_flat != -9999.0) &
        np.isfinite(vv_flat) & (vv_flat != -9999.0) &
        np.isfinite(vh_flat) & (vh_flat != -9999.0)
    )

    X_clean = X_raw[valid_mask].astype(np.float32)
    y_clean = y_flat[valid_mask].astype(np.uint8)

    # 2x2 geographic quadrant IDs for leakage-free spatial block validation
    h, w = ref_shape
    rows, cols = np.indices(ref_shape)
    quadrants = ((rows >= (h // 2)).astype(np.uint8) * 2 + (cols >= (w // 2)).astype(np.uint8)).flatten()
    spatial_blocks_clean = quadrants[valid_mask]

    meta = {
        "village_id": v.id,
        "village_name": v.name,
        "district": getattr(v, "district", "Unknown"),
        "total_raster_cells": int(y_flat.size),
        "valid_labeled_cells": int(len(y_clean)),
        "clouded_cells_flagged": int(np.count_nonzero(~optical_valid)),
        "optical_valid_cells": int(np.count_nonzero(optical_valid)),
        "optical_valid_fraction": float(np.mean(optical_valid)) if optical_valid.size else 0.0,
        "background_cells": int(np.count_nonzero(y_flat == 0)),
        "raster_shape": ref_shape,
        "crs": ref_crs.to_string() if hasattr(ref_crs, "to_string") else str(ref_crs),
        "transform": ref_transform,
        "assets": assets,
        "feature_names": FEATURE_NAMES,
        "spatial_blocks": spatial_blocks_clean,
    }

    return X_clean, y_clean, meta


def train_random_forest_model(
    X,
    y,
    test_size=0.2,
    n_estimators=100,
    max_depth=20,
    random_state=42,
    export_path=None,
    spatial_blocks=None,
):
    """
    Train and evaluate a pixel-wise Random Forest classifier on the 7-feature tabular spatial dataset.
    """
    base_dir, media_dir = get_base_and_media_dirs()
    trained_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    # 1. Stratified Train / Test Split
    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=random_state,
        stratify=y
    )

    # Learn optical imputation values from training data only (avoid test-set leakage).
    X_train, optical_medians = impute_optical_features(X_train)
    X_test, _ = impute_optical_features(X_test, medians=optical_medians)

    # 2. Model Initialization & Training
    rf = RandomForestClassifier(
        n_estimators=n_estimators,
        max_depth=max_depth,
        random_state=random_state,
        n_jobs=-1,
        class_weight="balanced"
    )
    rf.fit(X_train, y_train)

    # 3. Model Evaluation
    y_pred = rf.predict(X_test)
    accuracy = float(accuracy_score(y_test, y_pred))

    # Determine unique classes present in test set for readable report
    unique_labels = sorted(list(np.unique(np.concatenate([y_test, y_pred]))))
    target_names = [f"{LULC_CLASS_NAMES.get(int(cls), f'Class {cls}')} ({cls})" for cls in unique_labels]

    report_str = classification_report(
        y_test,
        y_pred,
        labels=unique_labels,
        target_names=target_names,
        digits=4,
        zero_division=0
    )
    report_dict = classification_report(
        y_test,
        y_pred,
        labels=unique_labels,
        target_names=target_names,
        output_dict=True,
        zero_division=0
    )

    # 4. Feature Importances across all 7 features
    importances = {name: round(float(imp), 4) for name, imp in zip(FEATURE_NAMES, rf.feature_importances_)}
    sorted_importances = dict(sorted(importances.items(), key=lambda item: item[1], reverse=True))

    # Optional spatial-block cross-check (held-out geographic quadrant, zero spatial leakage)
    spatial_block_accuracy = None
    if spatial_blocks is not None:
        sb = np.asarray(spatial_blocks)
        unique_blocks = np.unique(sb)
        if unique_blocks.size >= 2:
            # Hold out the largest quadrant with < 40% of samples, or the last quadrant
            counts = {int(b): int(np.count_nonzero(sb == b)) for b in unique_blocks}
            holdout_block = sorted(counts.keys(), key=lambda b: counts[b])[len(counts) // 2]
            sb_train_mask = sb != holdout_block
            sb_test_mask = sb == holdout_block
            if np.any(sb_train_mask) and np.any(sb_test_mask):
                X_sb_tr, sb_medians = impute_optical_features(X[sb_train_mask])
                X_sb_te, _ = impute_optical_features(X[sb_test_mask], medians=sb_medians)
                rf_sb = RandomForestClassifier(
                    n_estimators=min(n_estimators, 60),
                    max_depth=max_depth,
                    random_state=random_state,
                    n_jobs=-1,
                    class_weight="balanced",
                )
                rf_sb.fit(X_sb_tr, y[sb_train_mask])
                spatial_block_accuracy = float(accuracy_score(y[sb_test_mask], rf_sb.predict(X_sb_te)))

    # 5. Export Model Artifact
    if not export_path:
        model_dir = os.path.join(base_dir, "ml", "models")
        os.makedirs(model_dir, exist_ok=True)
        export_path = os.path.join(model_dir, "rf_lulc.joblib")
    else:
        os.makedirs(os.path.dirname(export_path), exist_ok=True)

    # Persist model along with metadata for production inference
    payload = {
        "model": rf,
        "feature_names": FEATURE_NAMES,
        "optical_imputation_medians": optical_medians,
        "cloud_mask_scl_classes": list(CLOUD_SCL_CLASSES),
        "classes": unique_labels,
        "class_names": LULC_CLASS_NAMES,
        "accuracy": accuracy,
        "spatial_block_accuracy": spatial_block_accuracy,
        "feature_importances": sorted_importances,
        "n_samples": int(len(y)),
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_test)),
        "trained_at": trained_at,
    }
    joblib.dump(payload, export_path)

    # Also save human-readable JSON summary alongside joblib
    meta_json_path = export_path.replace(".joblib", "_metadata.json")
    with open(meta_json_path, "w", encoding="utf-8") as f:
        json.dump({
            "accuracy": accuracy,
            "spatial_block_accuracy": spatial_block_accuracy,
            "feature_importances": sorted_importances,
            "feature_names": FEATURE_NAMES,
            "optical_imputation_medians": optical_medians,
            "cloud_mask_scl_classes": list(CLOUD_SCL_CLASSES),
            "n_samples": int(len(y)),
            "train_samples": int(len(y_train)),
            "test_samples": int(len(y_test)),
            "classes_present": {int(c): LULC_CLASS_NAMES.get(int(c), f"Class {c}") for c in unique_labels},
            "classification_report": report_dict,
            "trained_at": trained_at,
        }, f, indent=2)

    return {
        "model": rf,
        "accuracy": accuracy,
        "spatial_block_accuracy": spatial_block_accuracy,
        "report_str": report_str,
        "report_dict": report_dict,
        "feature_importances": sorted_importances,
        "export_path": export_path,
        "metadata_path": meta_json_path,
        "n_train": len(y_train),
        "n_test": len(y_test),
    }


def predict_village_lulc_raster(village, model_path=None, output_path=None):
    """
    Perform pixel-wise inference across the entire village raster grid using the
    6-feature stack [VV_db, VH_db, Elevation, Slope, NDVI, NDWI] and export
    the predicted classification GeoTIFF map (rf_predicted_lulc.tif).
    """
    v = resolve_village_instance(village)
    base_dir, media_dir = get_base_and_media_dirs()

    if not model_path:
        model_path = os.path.join(base_dir, "ml", "models", "rf_lulc.joblib")

    if not os.path.isfile(model_path):
        raise FileNotFoundError(f"Model file not found at: {model_path}. Train the model first.")

    payload = joblib.load(model_path)
    model = payload["model"]
    model_features = payload.get("feature_names")
    generalized_9feat = [
        "VV_db", "VH_db", "SAR_CR", "RelElev", "TPI", "Slope", "NDVI", "NDWI", "OpticalValid"
    ]
    if model_features not in (FEATURE_NAMES, generalized_9feat):
        raise ValueError(
            "The saved LULC model uses an incompatible feature schema. "
            "Retrain it with the current Sentinel-2 cloud-quality pipeline before inference."
        )

    # Load multi-modal feature assets (allows SAR + DEM fallback if optical rasters are missing)
    assets = find_village_raster_assets(v, require_optical=False)
    has_optical_assets = bool(assets["ndvi"] and assets["ndwi"] and assets["scl"])

    with rasterio.open(assets["vv"]) as f_vv, \
         rasterio.open(assets["vh"]) as f_vh, \
         rasterio.open(assets["elevation"]) as f_el, \
         rasterio.open(assets["slope"]) as f_sl, \
         rasterio.open(assets["worldcover"]) as f_wc:

        ref_shape = f_vv.shape
        ref_crs = f_vv.crs
        ref_transform = f_vv.transform
        meta = f_vv.meta.copy()
        h, w = ref_shape

        vv = f_vv.read(1).flatten()
        vh = f_vh.read(1).flatten()
        elev = f_el.read(1).flatten()
        slope = f_sl.read(1).flatten()
        mask_y = f_wc.read(1).flatten()

    if has_optical_assets:
        with rasterio.open(assets["ndvi"]) as f_ndvi, \
             rasterio.open(assets["ndwi"]) as f_ndwi, \
             rasterio.open(assets["scl"]) as f_scl:
            ndvi = read_and_align_band(f_ndvi, ref_shape, ref_transform, ref_crs, is_categorical=False).flatten().astype(np.float32)
            ndwi = read_and_align_band(f_ndwi, ref_shape, ref_transform, ref_crs, is_categorical=False).flatten().astype(np.float32)
            scl = read_and_align_band(f_scl, ref_shape, ref_transform, ref_crs, is_categorical=True).flatten().astype(np.uint8)
    else:
        ndvi = np.full(h * w, np.nan, dtype=np.float32)
        ndwi = np.full(h * w, np.nan, dtype=np.float32)
        scl = np.zeros(h * w, dtype=np.uint8)

    optical_valid = build_optical_valid_mask(scl, ndvi, ndwi)
    ndvi[~optical_valid] = np.nan
    ndwi[~optical_valid] = np.nan

    if model_features == generalized_9feat:
        from scipy.ndimage import uniform_filter
        elev_2d = elev.reshape((h, w)).astype(np.float32)
        valid_el = np.isfinite(elev_2d) & (elev_2d != -9999.0)
        el_med = float(np.median(elev_2d[valid_el])) if np.any(valid_el) else 0.0
        rel_elev = np.where(valid_el, elev_2d - el_med, np.nan).flatten().astype(np.float32)
        el_filled = np.where(valid_el, elev_2d, el_med).astype(np.float32)
        tpi = np.where(valid_el, elev_2d - uniform_filter(el_filled, size=3, mode="nearest"), np.nan).flatten().astype(np.float32)
        sar_cr = np.where(
            np.isfinite(vv) & (vv != -9999.0) & np.isfinite(vh) & (vh != -9999.0),
            vh - vv,
            np.nan,
        ).astype(np.float32)
        X_full = np.column_stack([
            vv, vh, sar_cr, rel_elev, tpi, slope, ndvi, ndwi, optical_valid.astype(np.float32)
        ]).astype(np.float32)
        valid = (
            (mask_y != 0) &
            np.isfinite(rel_elev) &
            np.isfinite(tpi) &
            np.isfinite(slope) & (slope != -9999.0) &
            np.isfinite(vv) & (vv != -9999.0) &
            np.isfinite(vh) & (vh != -9999.0) &
            np.isfinite(sar_cr)
        )
        ndvi_col, ndwi_col = 6, 7
    else:
        X_full = np.column_stack([
            vv, vh, elev, slope, ndvi, ndwi, optical_valid.astype(np.float32)
        ]).astype(np.float32)
        valid = (
            (mask_y != 0) &
            np.isfinite(elev) & (elev != -9999.0) &
            np.isfinite(slope) & (slope != -9999.0) &
            np.isfinite(vv) & (vv != -9999.0) &
            np.isfinite(vh) & (vh != -9999.0)
        )
        ndvi_col, ndwi_col = 4, 5

    optical_valid_in_aoi = float(np.mean(optical_valid[valid]) * 100.0) if np.any(valid) else 0.0
    prediction_mode = (
        "multi_modal"
        if has_optical_assets and optical_valid_in_aoi > 0.0
        else "sar_only_prediction"
    )

    predicted_flat = np.zeros(h * w, dtype=np.uint8)
    max_prob_flat = np.full(h * w, -9999.0, dtype=np.float32)
    review_flat = np.full(h * w, 255, dtype=np.uint8)  # 255 = nodata, 0 = accepted, 1 = requires review
    mean_max_prob = None
    low_conf_pct = None
    def _validate_thr(val, label):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise TypeError(f"{label} must be numeric, got {type(val).__name__}")
        fval = float(val)
        if not math.isfinite(fval) or not (0.0 <= fval <= 1.0):
            raise ValueError(f"{label} must be finite and within [0, 1], got {fval!r}")
        return fval

    HARD_FALLBACK_THRESHOLD = 0.55

    expected_model_version = payload.get("model_version")
    has_usable_model_version = isinstance(expected_model_version, str) and bool(expected_model_version.strip())

    # Policy: if model_version is missing, non-string, or blank, enforce a hard 0.55 fallback
    # regardless of payload.review_threshold or calibration_report.json.
    if not has_usable_model_version:
        logger.warning(
            "Loaded model payload has missing or empty model_version (%r); ignoring payload.review_threshold "
            "and calibration_report.json, and using hard fallback review threshold %.2f.",
            expected_model_version,
            HARD_FALLBACK_THRESHOLD,
        )
        uncertainty_threshold = HARD_FALLBACK_THRESHOLD
    else:
        default_thr = HARD_FALLBACK_THRESHOLD
        if "review_threshold" in payload and payload["review_threshold"] is not None:
            try:
                default_thr = _validate_thr(payload["review_threshold"], "payload.review_threshold")
            except (TypeError, ValueError) as exc:
                logger.warning("Invalid model payload review_threshold (%s); falling back to %.2f.", exc, HARD_FALLBACK_THRESHOLD)
                default_thr = HARD_FALLBACK_THRESHOLD

        # Review threshold selected on out-of-fold training-village predictions (ml/calibration_analysis.py);
        # falls back to validated model payload threshold (or 0.55) if calibration_report.json is missing, stale, or invalid.
        uncertainty_threshold = default_thr
        _cal_path = os.path.join(base_dir, "ml", "reports", "calibration_report.json")
        if os.path.isfile(_cal_path):
            try:
                with open(_cal_path, "r", encoding="utf-8") as _cf:
                    cal_data = json.load(_cf)
                if not isinstance(cal_data, dict):
                    raise ValueError("calibration_report.json root must be a JSON object")
                cal_version = cal_data.get("model_version")
                if cal_version != expected_model_version:
                    raise ValueError(
                        f"calibration_report.json model_version {cal_version!r} != loaded model {expected_model_version!r}"
                    )
                if "selected_review_threshold" not in cal_data or cal_data["selected_review_threshold"] is None:
                    raise ValueError("calibration_report.json missing 'selected_review_threshold'")
                uncertainty_threshold = _validate_thr(
                    cal_data["selected_review_threshold"], "selected_review_threshold"
                )
            except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
                logger.warning(
                    "Ignoring calibration_report.json (%s); using fallback review threshold %.2f.",
                    exc,
                    default_thr,
                )
                uncertainty_threshold = default_thr
    if np.any(valid):
        medians = payload.get("optical_imputation_medians") or [0.0, 0.0]
        X_valid = X_full[valid].copy()
        med_arr = np.asarray(medians, dtype=np.float32)
        X_valid[~np.isfinite(X_valid[:, ndvi_col]), ndvi_col] = med_arr[0]
        X_valid[~np.isfinite(X_valid[:, ndwi_col]), ndwi_col] = med_arr[1]
        pred_valid = model.predict(X_valid)
        predicted_flat[valid] = pred_valid.astype(np.uint8)
        if hasattr(model, "predict_proba"):
            proba = model.predict_proba(X_valid)
            max_p = np.max(proba, axis=1)
            max_prob_flat[valid] = max_p.astype(np.float32)
            review_flat[valid] = (max_p < uncertainty_threshold).astype(np.uint8)
            mean_max_prob = round(float(np.mean(max_p)), 4)
            low_conf_pct = round(float(np.mean(max_p < uncertainty_threshold) * 100.0), 2)

    predicted_2d = predicted_flat.reshape((h, w))

    if not output_path:
        out_dir = os.path.join(media_dir, "satellite", "worldcover", f"village_{v.id}")
        os.makedirs(out_dir, exist_ok=True)
        output_path = os.path.join(out_dir, "rf_predicted_lulc.tif")
    else:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

    meta.update({
        "driver": "GTiff",
        "dtype": "uint8",
        "nodata": 0,
        "count": 1,
        "compress": "deflate"
    })

    from satellite.services.concurrency import atomic_write_geotiff_group

    out_dir_final = os.path.dirname(output_path)
    prob_path = os.path.join(out_dir_final, "rf_max_probability.tif")
    review_path = os.path.join(out_dir_final, "rf_review_mask.tif")
    prob_meta = {**meta, "dtype": "float32", "nodata": -9999.0}
    review_meta = {**meta, "dtype": "uint8", "nodata": 255}

    # Pre-validates all three temp GeoTIFFs (dimensions, CRS, transform, dtype, NoData, readability)
    # before publishing via sequential os.replace() swaps. Note: sequential replacement is not a
    # multi-file OS transaction; a mid-loop replace failure can leave files partially updated.
    atomic_write_geotiff_group(
        [
            {
                "target_path": output_path,
                "data": predicted_2d,
                "meta": meta,
                "tags": {
                    "MODEL": payload.get("model_version", "RandomForestClassifier"),
                    "VARIABLE": "Predicted LULC Classification Map",
                    "VILLAGE": v.name,
                    "FEATURES": ", ".join(model_features),
                    "PREDICTION_MODE": prediction_mode,
                    "OPTICAL_VALID_PCT": f"{optical_valid_in_aoi:.2f}",
                    "MEAN_MAX_PROB": f"{mean_max_prob:.4f}" if mean_max_prob is not None else "N/A",
                    "LOW_CONF_PCT": f"{low_conf_pct:.2f}" if low_conf_pct is not None else "N/A",
                    "UNCERTAINTY_THRESHOLD": f"{uncertainty_threshold:.2f}",
                    "CLOUD_MASK": "SCL classes 0,1,3,7,8,9,10; missing optical indices imputed from training medians with OpticalValid flag",
                    "TRAINING_DATASET": "Sentinel-1 SAR (VV, VH) + Copernicus DEM (Elevation, Slope) + Sentinel-2 Optical (NDVI, NDWI) + ESA WorldCover Ground Truth",
                },
            },
            {
                "target_path": prob_path,
                "data": max_prob_flat.reshape((h, w)),
                "meta": prob_meta,
                "tags": {
                    "VARIABLE": "Uncalibrated maximum class probability (model score, NOT verified accuracy)",
                    "MODEL": payload.get("model_version", "unknown"),
                },
            },
            {
                "target_path": review_path,
                "data": review_flat.reshape((h, w)),
                "meta": review_meta,
                "tags": {
                    "VARIABLE": "Review flag: 1 = max probability below threshold (requires review), 0 = accepted, 255 = nodata",
                    "UNCERTAINTY_THRESHOLD": f"{uncertainty_threshold:.2f}",
                },
            },
        ],
        require_crs=True,
    )

    return output_path


def main():
    """CLI runner when invoked directly via Python."""
    parser = argparse.ArgumentParser(description="Train pixel-wise 6-feature Random Forest for LULC.")
    parser.add_argument("--village", type=str, default="Gahmar", help="Village name or ID (default: 'Gahmar')")
    parser.add_argument("--n-estimators", type=int, default=100, help="Number of trees (default: 100)")
    parser.add_argument("--max-depth", type=int, default=20, help="Max tree depth (default: 20)")
    parser.add_argument("--test-size", type=float, default=0.2, help="Test split ratio (default: 0.2)")
    parser.add_argument("--export-path", type=str, default=None, help="Target path for .joblib")
    parser.add_argument("--predict", action="store_true", help="Generate predicted LULC GeoTIFF")

    args = parser.parse_args()

    print(f"\n[Phase 8] Loading multi-modal spatial dataset for '{args.village}'...")
    X, y, meta = load_pixel_dataset(args.village)

    print(f"  • Total Pixels in Village Bounds: {meta['valid_labeled_cells']:,}")
    print(f"  • Pixels with missing/clouded S2 optical data: {meta['clouded_cells_flagged']:,}")
    print(f"  • Valid S2 optical coverage:           {meta['optical_valid_fraction']:.1%}")
    print(f"  • Feature Stack:                  {meta['feature_names']}")
    print(f"  • Feature Matrix Dimensions:      {X.shape}")

    print(f"\nTraining Random Forest Classifier (n_estimators={args.n_estimators}, max_depth={args.max_depth})...")
    res = train_random_forest_model(
        X,
        y,
        test_size=args.test_size,
        n_estimators=args.n_estimators,
        max_depth=args.max_depth,
        export_path=args.export_path,
        spatial_blocks=meta.get("spatial_blocks"),
    )

    print(f"\n" + "=" * 65)
    print(f"  Overall Validation Accuracy: {res['accuracy'] * 100:.2f}%")
    print("=" * 65)

    print("\nFeature Importances (7-Feature Fusion):")
    for feat, imp in res["feature_importances"].items():
        bar = "█" * int(imp * 40)
        print(f"  {feat:12s} | {imp:.4f} | {bar}")

    print("\nClassification Report:")
    print(res["report_str"])

    print(f"✓ Model exported to:    {res['export_path']}")
    print(f"✓ Metadata exported to: {res['metadata_path']}")

    if args.predict:
        print(f"\nGenerating full-village LULC prediction GeoTIFF...")
        pred_path = predict_village_lulc_raster(args.village, model_path=res["export_path"])
        print(f"✓ Predicted LULC GeoTIFF saved to: {pred_path}")


if __name__ == "__main__":
    main()
