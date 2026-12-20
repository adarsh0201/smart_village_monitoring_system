"""
Read-only Spatial Coverage & Raster Reliability Assessment Service.

Validates all nine model input features (CRS, grid alignment, dimensions,
affine transform, dtype, NoData, finiteness, and SAR cross-ratio consistency)
and computes standardized EPSG:6933 equal-area continuous geometric
intersection coverage alongside pixel-centre and model-valid coverage.
Does not assume 100 m^2 pixels or trust DB flags without opening rasters.
"""

import hashlib
import json
import os
import numpy as np
import rasterio
from pyproj import CRS as PyProjCRS, Transformer
from rasterio.features import geometry_mask, shapes as raster_shapes
from scipy.ndimage import uniform_filter
import shapely
import shapely.geometry
from shapely.ops import transform as shapely_transform, unary_union

from villages.services.area import EQUAL_AREA_CRS, calculate_geometry_area_hectares, get_raster_pixel_area_hectares
from ml.train_random_forest import (
    build_optical_valid_mask,
    find_village_raster_assets,
)


NINE_FEATURE_NAMES = (
    "VV_db",
    "VH_db",
    "SAR_CrossRatio_VH_VV",
    "RelElev",
    "TPI",
    "Slope",
    "NDVI",
    "NDWI",
    "OpticalValid",
)


def classify_spatial_coverage(
    predicted_coverage_pct,
    common_feature_pct,
    boundary_valid=True,
    any_corrupt=False,
):
    """
    Transparent, conservative classification of village spatial coverage:
      - unavailable_or_invalid: invalid boundary, corrupt/missing/unaligned core feature raster, or 0% output
      - complete_coverage: >=95% boundary predicted AND >=80% all-9 feature availability (with valid 9-feature schema)
      - partial_coverage: 50%..94.99% boundary predicted (or <80% optical/9-feature with >=50% prediction)
      - insufficient_coverage: >0%..49.99% boundary predicted (severe truncation/missing layer)
    """
    if not boundary_valid or any_corrupt or predicted_coverage_pct is None or predicted_coverage_pct <= 0.0:
        return "unavailable_or_invalid"
    if predicted_coverage_pct >= 95.0 and common_feature_pct >= 80.0:
        return "complete_coverage"
    if predicted_coverage_pct >= 50.0:
        return "partial_coverage"
    return "insufficient_coverage"


def _crs_matches(actual_crs, expected_crs):
    if actual_crs is None or expected_crs is None:
        return False
    try:
        return PyProjCRS.from_user_input(actual_crs) == PyProjCRS.from_user_input(expected_crs)
    except Exception:
        return str(actual_crs) == str(expected_crs)


def _transforms_match(tr_a, tr_b, tol=1e-4):
    if tr_a is None or tr_b is None:
        return False
    try:
        return bool(tr_a.almost_equals(tr_b, precision=tol))
    except Exception:
        return all(abs(float(a) - float(b)) <= tol for a, b in zip(tuple(tr_a)[:6], tuple(tr_b)[:6]))


def _is_declared_nodata(arr, nodata_val):
    if nodata_val is None:
        return np.zeros(arr.shape, dtype=bool)
    try:
        nd_f = float(nodata_val)
        if np.isnan(nd_f):
            return np.isnan(arr)
        return arr == nodata_val
    except (TypeError, ValueError):
        return arr == nodata_val


def _nodata_declaration_valid(nodata_val, expected_kind):
    """Verify declared raster NoData matches expected convention for continuous float or categorical masks."""
    if expected_kind == "float_sentinel":
        if nodata_val is None:
            return False
        try:
            f = float(nodata_val)
            return np.isnan(f) or np.isclose(f, -9999.0, rtol=0.0, atol=1e-4)
        except (TypeError, ValueError):
            return False
    if expected_kind == "uint8_zero":
        if nodata_val is None:
            return False
        try:
            return float(nodata_val) in (0.0, 255.0)
        except (TypeError, ValueError):
            return False
    if expected_kind == "optical_flag":
        if nodata_val is None:
            return False
        try:
            f = float(nodata_val)
            return f in (0.0, 255.0) or np.isnan(f) or np.isclose(f, -9999.0, rtol=0.0, atol=1e-4)
        except (TypeError, ValueError):
            return False
    return True


def _validate_single_feature_raster(
    path,
    *,
    feature_name,
    ref_shape,
    ref_crs,
    ref_transform,
    expected_dtypes,
    nodata_kind,
    value_bounds=None,
):
    """
    Strictly open and inspect one aligned GeoTIFF against the reference grid.
    Returns (is_valid: bool, arr: np.ndarray | None, valid_mask: np.ndarray | None, info: dict).
    """
    info = {
        "feature": feature_name,
        "path": path,
        "status": "valid",
        "source": "file",
        "dtype": None,
        "nodata": None,
        "shape": None,
        "crs": None,
        "issues": [],
    }
    if not path or not os.path.isfile(path) or os.path.getsize(path) <= 0:
        info["status"] = "missing"
        info["issues"].append(f"{feature_name} raster file is missing or empty")
        return False, None, None, info

    try:
        with rasterio.open(path) as ds:
            info["dtype"] = str(ds.dtypes[0])
            info["nodata"] = None if ds.nodata is None else (
                "NaN" if (isinstance(ds.nodata, float) and np.isnan(ds.nodata)) else float(ds.nodata)
            )
            info["shape"] = list(ds.shape)
            info["crs"] = str(ds.crs) if ds.crs else None

            if ds.crs is None:
                info["issues"].append(f"{feature_name} is missing CRS")
            else:
                try:
                    pc = PyProjCRS.from_user_input(ds.crs)
                    if pc.is_geographic or not pc.is_projected:
                        info["issues"].append(f"{feature_name} uses non-projected/geographic CRS ({ds.crs})")
                except Exception as exc:
                    info["issues"].append(f"{feature_name} has unparseable CRS ({ds.crs}): {exc}")

            if ref_crs is not None and not _crs_matches(ds.crs, ref_crs):
                info["issues"].append(f"{feature_name} CRS ({ds.crs}) does not match reference CRS ({ref_crs})")
            if tuple(ds.shape) != tuple(ref_shape):
                info["issues"].append(f"{feature_name} dimensions {tuple(ds.shape)} != reference {tuple(ref_shape)}")
            if not _transforms_match(ds.transform, ref_transform):
                info["issues"].append(f"{feature_name} affine transform does not align with reference grid")
            if str(ds.dtypes[0]) not in tuple(expected_dtypes):
                info["issues"].append(f"{feature_name} dtype {ds.dtypes[0]} not in {tuple(expected_dtypes)}")
            if not _nodata_declaration_valid(ds.nodata, nodata_kind):
                info["issues"].append(f"{feature_name} NoData declaration ({ds.nodata}) invalid for {nodata_kind}")

            arr = ds.read(1)
            nd_val = ds.nodata
    except Exception as exc:
        info["status"] = "invalid"
        info["issues"].append(f"Failed opening/reading {feature_name}: {exc}")
        return False, None, None, info

    is_nd = _is_declared_nodata(arr, nd_val)
    if np.issubdtype(arr.dtype, np.floating):
        unmasked_nonfinite = (~is_nd) & (~np.isfinite(arr))
        if np.any(unmasked_nonfinite):
            info["issues"].append(f"{feature_name} contains {int(np.count_nonzero(unmasked_nonfinite))} non-finite non-NoData pixels")
        if nd_val is None or not (isinstance(nd_val, float) and not np.isnan(nd_val) and np.isclose(nd_val, -9999.0)):
            unmasked_sent = (~is_nd) & np.isfinite(arr) & (arr == -9999.0)
            if np.any(unmasked_sent):
                info["issues"].append(f"{feature_name} contains unmasked -9999.0 sentinel pixels incompatible with declared nodata={nd_val}")
        valid_mask = (~is_nd) & np.isfinite(arr) & (arr != -9999.0)
        if value_bounds is not None and np.any(valid_mask):
            lo, hi = value_bounds
            out_of_rng = valid_mask & ((arr < lo) | (arr > hi))
            if np.any(out_of_rng):
                info["issues"].append(
                    f"{feature_name} has {int(np.count_nonzero(out_of_rng))} valid pixels outside physical bounds [{lo}, {hi}]"
                )
    else:
        valid_mask = ~is_nd

    if info["issues"]:
        info["status"] = "invalid"
        return False, arr, valid_mask, info

    return True, arr, valid_mask, info


def _find_assets_in_media(village, mroot):
    """Locate SAR, DEM, optical, optional explicit feature rasters, and WorldCover inside `mroot`."""
    vid = village.id
    sar_dir = os.path.join(mroot, "satellite", "sar", f"village_{vid}")
    vv_p, vh_p, cr_p = None, None, None
    if os.path.isdir(sar_dir):
        for root, _, files in os.walk(sar_dir):
            if "VV_db.tif" in files and "VH_db.tif" in files:
                vv_p = os.path.join(root, "VV_db.tif")
                vh_p = os.path.join(root, "VH_db.tif")
                cand_cr = os.path.join(root, "SAR_CrossRatio_VH_VV.tif")
                cr_p = cand_cr if os.path.isfile(cand_cr) else None
                break

    dem_dir = os.path.join(mroot, "satellite", "dem", f"village_{vid}")
    opt_dir = os.path.join(mroot, "satellite", "optical", f"village_{vid}")
    feat_dir = os.path.join(mroot, "satellite", "features", f"village_{vid}")
    wc_dir = os.path.join(mroot, "satellite", "worldcover", f"village_{vid}")

    def _first_existing(*candidates):
        for p in candidates:
            if os.path.isfile(p):
                return p
        return None

    return {
        "vv": vv_p,
        "vh": vh_p,
        "sar_cr": cr_p,
        "elevation": _first_existing(os.path.join(dem_dir, "elevation_aligned.tif")),
        "rel_elev": _first_existing(os.path.join(feat_dir, "RelElev.tif"), os.path.join(dem_dir, "RelElev.tif")),
        "tpi": _first_existing(os.path.join(feat_dir, "TPI.tif"), os.path.join(dem_dir, "TPI.tif")),
        "slope": _first_existing(os.path.join(feat_dir, "Slope.tif"), os.path.join(dem_dir, "Slope.tif"), os.path.join(dem_dir, "slope_aligned.tif")),
        "ndvi": _first_existing(os.path.join(opt_dir, "NDVI.tif"), os.path.join(feat_dir, "NDVI.tif")),
        "ndwi": _first_existing(os.path.join(opt_dir, "NDWI.tif"), os.path.join(feat_dir, "NDWI.tif")),
        "scl": _first_existing(os.path.join(opt_dir, "SCL.tif")),
        "optical_valid": _first_existing(os.path.join(opt_dir, "OpticalValid.tif"), os.path.join(feat_dir, "OpticalValid.tif")),
        "worldcover": _first_existing(os.path.join(wc_dir, "worldcover_aligned.tif")),
        "pred": _first_existing(os.path.join(wc_dir, "rf_predicted_lulc.tif")),
    }


def validate_nine_model_features(assets, ref_shape, ref_crs, ref_transform):
    """
    Validate all 9 model input features (VV_db, VH_db, SAR_CrossRatio_VH_VV,
    RelElev, TPI, Slope, NDVI, NDWI, OpticalValid) for existence, readability,
    CRS, identical dimensions & affine transform, expected dtypes, NoData,
    finiteness, and SAR Cross-Ratio formula consistency (VH_dB - VV_dB).
    """
    features_report = {}
    errors = []

    ok_vv, vv_arr, vv_valid, vv_info = _validate_single_feature_raster(
        assets.get("vv"),
        feature_name="VV_db",
        ref_shape=ref_shape,
        ref_crs=ref_crs,
        ref_transform=ref_transform,
        expected_dtypes=("float32",),
        nodata_kind="float_sentinel",
    )
    features_report["VV_db"] = vv_info
    errors.extend(vv_info["issues"])

    ok_vh, vh_arr, vh_valid, vh_info = _validate_single_feature_raster(
        assets.get("vh"),
        feature_name="VH_db",
        ref_shape=ref_shape,
        ref_crs=ref_crs,
        ref_transform=ref_transform,
        expected_dtypes=("float32",),
        nodata_kind="float_sentinel",
    )
    features_report["VH_db"] = vh_info
    errors.extend(vh_info["issues"])

    ok_cr, cr_arr, cr_valid, cr_info = _validate_single_feature_raster(
        assets.get("sar_cr"),
        feature_name="SAR_CrossRatio_VH_VV",
        ref_shape=ref_shape,
        ref_crs=ref_crs,
        ref_transform=ref_transform,
        expected_dtypes=("float32",),
        nodata_kind="float_sentinel",
    )
    # Cross-ratio formula & NoData consistency check: SAR_CR == VH_dB - VV_dB
    if ok_vv and ok_vh and ok_cr:
        both_sar = vv_valid & vh_valid
        unexpected_cr = cr_valid & (~both_sar)
        missing_cr = both_sar & (~cr_valid)
        if np.any(unexpected_cr):
            cr_info["issues"].append(
                f"SAR_CrossRatio_VH_VV has {int(np.count_nonzero(unexpected_cr))} valid pixels where VV_db or VH_db is NoData"
            )
        if np.any(missing_cr):
            cr_info["issues"].append(
                f"SAR_CrossRatio_VH_VV is NoData on {int(np.count_nonzero(missing_cr))} pixels where both VV_db and VH_db are valid"
            )
        both_all = both_sar & cr_valid
        if np.any(both_all):
            max_diff = float(np.max(np.abs(cr_arr[both_all].astype(np.float32) - (vh_arr[both_all].astype(np.float32) - vv_arr[both_all].astype(np.float32)))))
            cr_info["max_formula_abs_diff"] = round(max_diff, 6)
            if max_diff > 1e-2:
                cr_info["issues"].append(
                    f"SAR_CrossRatio_VH_VV diverges from VH_dB - VV_dB (max abs diff={max_diff:.4f} > 0.01)"
                )
        if cr_info["issues"]:
            cr_info["status"] = "invalid"
            ok_cr = False
    features_report["SAR_CrossRatio_VH_VV"] = cr_info
    errors.extend(cr_info["issues"])

    # Terrain features: explicit RelElev.tif / TPI.tif or derived from validated elevation_aligned.tif
    ok_el_src = False
    el_arr = None
    el_valid = np.zeros(ref_shape, dtype=bool)
    el_info = {"status": "missing", "dtype": None, "nodata": None, "shape": None, "crs": None, "issues": []}
    if not (assets.get("rel_elev") and assets.get("tpi")):
        ok_el_src, el_arr, el_valid, el_info = _validate_single_feature_raster(
            assets.get("elevation"),
            feature_name="elevation_aligned",
            ref_shape=ref_shape,
            ref_crs=ref_crs,
            ref_transform=ref_transform,
            expected_dtypes=("float32",),
            nodata_kind="float_sentinel",
        )

    if assets.get("rel_elev"):
        ok_re, re_arr, re_valid, re_info = _validate_single_feature_raster(
            assets.get("rel_elev"),
            feature_name="RelElev",
            ref_shape=ref_shape,
            ref_crs=ref_crs,
            ref_transform=ref_transform,
            expected_dtypes=("float32",),
            nodata_kind="float_sentinel",
        )
    else:
        re_info = {
            "feature": "RelElev",
            "path": assets.get("elevation"),
            "status": "valid" if ok_el_src else el_info["status"],
            "source": "derived:elevation_aligned.tif" if assets.get("elevation") else "missing",
            "dtype": el_info["dtype"],
            "nodata": el_info["nodata"],
            "shape": el_info["shape"],
            "crs": el_info["crs"],
            "issues": [i.replace("elevation_aligned", "RelElev(elevation_aligned)") for i in el_info["issues"]],
        }
        if ok_el_src:
            el_f = el_arr.astype(np.float32)
            el_med = float(np.median(el_f[el_valid])) if np.any(el_valid) else 0.0
            rel_arr = np.where(el_valid, el_f - el_med, np.nan).astype(np.float32)
            re_valid = el_valid & np.isfinite(rel_arr)
            ok_re = True
        else:
            re_valid = np.zeros(ref_shape, dtype=bool)
            ok_re = False
    features_report["RelElev"] = re_info
    errors.extend(re_info["issues"])

    if assets.get("tpi"):
        ok_tpi, tpi_arr, tpi_valid, tpi_info = _validate_single_feature_raster(
            assets.get("tpi"),
            feature_name="TPI",
            ref_shape=ref_shape,
            ref_crs=ref_crs,
            ref_transform=ref_transform,
            expected_dtypes=("float32",),
            nodata_kind="float_sentinel",
        )
    else:
        tpi_info = {
            "feature": "TPI",
            "path": assets.get("elevation"),
            "status": "valid" if ok_el_src else el_info["status"],
            "source": "derived:elevation_aligned.tif" if assets.get("elevation") else "missing",
            "dtype": el_info["dtype"],
            "nodata": el_info["nodata"],
            "shape": el_info["shape"],
            "crs": el_info["crs"],
            "issues": [i.replace("elevation_aligned", "TPI(elevation_aligned)") for i in el_info["issues"]],
        }
        if ok_el_src:
            el_f = el_arr.astype(np.float32)
            el_med = float(np.median(el_f[el_valid])) if np.any(el_valid) else 0.0
            el_filled = np.where(el_valid, el_f, el_med).astype(np.float32)
            tpi_arr = np.where(el_valid, el_f - uniform_filter(el_filled, size=3, mode="nearest"), np.nan)
            tpi_valid = el_valid & np.isfinite(tpi_arr)
            ok_tpi = True
        else:
            tpi_valid = np.zeros(ref_shape, dtype=bool)
            ok_tpi = False
    features_report["TPI"] = tpi_info
    errors.extend(tpi_info["issues"])

    ok_sl, sl_arr, sl_valid, sl_info = _validate_single_feature_raster(
        assets.get("slope"),
        feature_name="Slope",
        ref_shape=ref_shape,
        ref_crs=ref_crs,
        ref_transform=ref_transform,
        expected_dtypes=("float32",),
        nodata_kind="float_sentinel",
    )
    features_report["Slope"] = sl_info
    errors.extend(sl_info["issues"])

    ok_ndvi, ndvi_arr, ndvi_valid, ndvi_info = _validate_single_feature_raster(
        assets.get("ndvi"),
        feature_name="NDVI",
        ref_shape=ref_shape,
        ref_crs=ref_crs,
        ref_transform=ref_transform,
        expected_dtypes=("float32",),
        nodata_kind="float_sentinel",
        value_bounds=(-1.0001, 1.0001),
    )
    features_report["NDVI"] = ndvi_info
    errors.extend(ndvi_info["issues"])

    ok_ndwi, ndwi_arr, ndwi_valid, ndwi_info = _validate_single_feature_raster(
        assets.get("ndwi"),
        feature_name="NDWI",
        ref_shape=ref_shape,
        ref_crs=ref_crs,
        ref_transform=ref_transform,
        expected_dtypes=("float32",),
        nodata_kind="float_sentinel",
        value_bounds=(-1.0001, 1.0001),
    )
    features_report["NDWI"] = ndwi_info
    errors.extend(ndwi_info["issues"])

    # OpticalValid: explicit OpticalValid.tif or derived from SCL.tif + NDVI.tif + NDWI.tif
    scl_arr = None
    if assets.get("optical_valid"):
        ok_ov, ov_arr, ov_non_nd, ov_info = _validate_single_feature_raster(
            assets.get("optical_valid"),
            feature_name="OpticalValid",
            ref_shape=ref_shape,
            ref_crs=ref_crs,
            ref_transform=ref_transform,
            expected_dtypes=("uint8", "float32"),
            nodata_kind="optical_flag",
        )
        if ok_ov:
            ov_mask = (ov_arr == 1) & ov_non_nd if np.issubdtype(ov_arr.dtype, np.floating) else (ov_arr == 1)
            invalid_vals = np.any(~np.isin(ov_arr[ov_non_nd], [0, 1])) if np.any(ov_non_nd) else False
            if invalid_vals:
                ov_info["status"] = "invalid"
                ov_info["issues"].append("OpticalValid contains values outside {0, 1}")
                ok_ov = False
                ov_mask = np.zeros(ref_shape, dtype=bool)
        else:
            ov_mask = np.zeros(ref_shape, dtype=bool)
    else:
        ok_scl, scl_arr, _, scl_info = _validate_single_feature_raster(
            assets.get("scl"),
            feature_name="OpticalValid",
            ref_shape=ref_shape,
            ref_crs=ref_crs,
            ref_transform=ref_transform,
            expected_dtypes=("uint8",),
            nodata_kind="uint8_zero",
        )
        scl_info["source"] = "derived:SCL.tif+NDVI.tif+NDWI.tif" if assets.get("scl") else "missing"
        ov_info = scl_info
        if ok_scl and ok_ndvi and ok_ndwi:
            ov_mask = build_optical_valid_mask(scl_arr, ndvi_arr, ndwi_arr)
            ok_ov = True
        else:
            ov_mask = np.zeros(ref_shape, dtype=bool)
            ok_ov = False
            if ok_scl and not (ok_ndvi and ok_ndwi):
                ov_info["status"] = "invalid"
                ov_info["issues"].append("OpticalValid cannot be verified because NDVI or NDWI failed validation")
    features_report["OpticalValid"] = ov_info
    errors.extend(ov_info["issues"])

    passed = all([ok_vv, ok_vh, ok_cr, ok_re, ok_tpi, ok_sl, ok_ndvi, ok_ndwi, ok_ov])
    # Deduplicate error messages preserving order
    unique_errors = list(dict.fromkeys(errors))

    masks = {
        "sar_ok": (vv_valid & vh_valid & cr_valid) if (ok_vv and ok_vh and ok_cr) else np.zeros(ref_shape, dtype=bool),
        "dem_ok": el_valid if ok_el_src else (re_valid if ok_re else np.zeros(ref_shape, dtype=bool)),
        "tpi_ok": tpi_valid if ok_tpi else np.zeros(ref_shape, dtype=bool),
        "slope_ok": sl_valid if ok_sl else np.zeros(ref_shape, dtype=bool),
        "opt_ok": ov_mask if ok_ov else np.zeros(ref_shape, dtype=bool),
        "s2_footprint_ok": (
            ((scl_arr != 0) if scl_arr is not None else np.zeros(ref_shape, dtype=bool))
            | (ndvi_valid if ndvi_valid is not None else np.zeros(ref_shape, dtype=bool))
        ),
    }

    return {
        "passed": passed,
        "features": features_report,
        "errors": unique_errors,
    }, masks


def _reproject_geom_to_6933(geom, src_crs, max_segment_len=50.0):
    if geom.is_empty:
        return geom
    g = geom
    if max_segment_len and hasattr(shapely, "segmentize"):
        g = shapely.segmentize(g, max_segment_length=float(max_segment_len))
    tx = Transformer.from_crs(src_crs, EQUAL_AREA_CRS, always_xy=True)
    if hasattr(shapely, "transform"):
        proj = shapely.transform(g, lambda coords: np.column_stack(tx.transform(coords[:, 0], coords[:, 1])))
    else:
        proj = shapely_transform(tx.transform, g)
    if hasattr(shapely, "make_valid") and not proj.is_valid:
        proj = shapely.make_valid(proj)
    return proj


def _continuous_mask_area_6933(mask_2d, touch_mask, tr, crs, shp_6933, boundary_area_m2, res_m, cache):
    """
    Compute exact continuous geometric intersection area (in hectares and %)
    between valid pixels of `mask_2d` and the village polygon in EPSG:6933.
    Mathematically bounded within [0, boundary_area_ha] and [0, 100%].
    """
    if boundary_area_m2 <= 0:
        return 0.0, 0.0
    eff = np.asarray(mask_2d & touch_mask, dtype=np.uint8)
    if not np.any(eff):
        return 0.0, 0.0

    key = hashlib.sha1(eff.tobytes()).hexdigest()
    if key in cache:
        return cache[key]

    poly_parts = [
        shapely.geometry.shape(g)
        for g, val in raster_shapes(eff, mask=(eff == 1), transform=tr)
        if val == 1
    ]
    if not poly_parts:
        cache[key] = (0.0, 0.0)
        return 0.0, 0.0

    merged = unary_union(poly_parts)
    if hasattr(shapely, "make_valid") and not merged.is_valid:
        merged = shapely.make_valid(merged)

    seg_len = max(float(res_m), 25.0)
    merged_6933 = _reproject_geom_to_6933(merged, crs, max_segment_len=seg_len)
    inter = shp_6933.intersection(merged_6933)
    inter_m2 = max(0.0, min(float(boundary_area_m2), float(inter.area)))
    area_ha = round(inter_m2 / 10000.0, 4)
    pct = min(100.0, round((inter_m2 / boundary_area_m2) * 100.0, 2))
    cache[key] = (area_ha, pct)
    return area_ha, pct


def assess_village_spatial_coverage(village, media_root=None):
    """
    Evaluate geographical coverage & 9-feature raster validity of a Village's
    stack against its PostGIS MultiPolygon boundary in EPSG:6933.
    Explicitly separates pixel-centre coverage, continuous geometric intersection
    coverage, and model-valid coverage. Read-only.
    """
    disclaimer = (
        "Spatial coverage measures valid pixels inside the village boundary in EPSG:6933 "
        "and does not represent LULC classification accuracy or monitoring completion."
    )
    empty_fv = {"passed": False, "features": {}, "errors": ["Village boundary missing or invalid"]}
    if village.boundary is None or not village.boundary.valid:
        return {
            "village_id": village.id,
            "name": village.name,
            "area_crs": EQUAL_AREA_CRS,
            "boundary_area_ha": 0.0,
            "raster_footprint_pct": 0.0,
            "s2_footprint_pct": 0.0,
            "sar_valid_pct": 0.0,
            "dem_valid_pct": 0.0,
            "slope_valid_pct": 0.0,
            "optical_valid_pct": 0.0,
            "common_all9_pct": 0.0,
            "predicted_in_poly_ha": 0.0,
            "predicted_coverage_pct": 0.0,
            "pixel_centre_coverage_pct": 0.0,
            "pixel_centre_valid_pixels": 0,
            "pixel_centre_total_pixels": 0,
            "continuous_intersection_coverage_ha": 0.0,
            "continuous_intersection_coverage_pct": 0.0,
            "model_valid_coverage_ha": 0.0,
            "model_valid_coverage_pct": 0.0,
            "nodata_in_poly_ha": 0.0,
            "nodata_pct": 100.0,
            "nodata_in_poly_pct": 100.0,
            "feature_validation": empty_fv,
            "coverage_class": "unavailable_or_invalid",
            "coverage_note": disclaimer,
            "reason": "Missing or topologically invalid village boundary",
        }

    geom_area_info = calculate_geometry_area_hectares(village.boundary)
    boundary_area_ha = geom_area_info["area_hectares"]

    from django.conf import settings
    mroot = media_root or settings.MEDIA_ROOT
    assets = _find_assets_in_media(village, mroot)
    if not assets.get("vv") and not assets.get("pred"):
        fallback = find_village_raster_assets(village, require_optical=False)
        for k, v in fallback.items():
            if v and not assets.get(k):
                assets[k] = v

    pred_p = assets.get("pred") or os.path.join(mroot, "satellite", "worldcover", f"village_{village.id}", "rf_predicted_lulc.tif")
    ref_path = assets.get("vv") or (pred_p if os.path.isfile(pred_p) else None)
    if not ref_path or not os.path.isfile(ref_path):
        return {
            "village_id": village.id,
            "name": village.name,
            "area_crs": EQUAL_AREA_CRS,
            "boundary_area_ha": boundary_area_ha,
            "raster_footprint_pct": 0.0,
            "s2_footprint_pct": 0.0,
            "sar_valid_pct": 0.0,
            "dem_valid_pct": 0.0,
            "slope_valid_pct": 0.0,
            "optical_valid_pct": 0.0,
            "common_all9_pct": 0.0,
            "predicted_in_poly_ha": 0.0,
            "predicted_coverage_pct": 0.0,
            "pixel_centre_coverage_pct": 0.0,
            "pixel_centre_valid_pixels": 0,
            "pixel_centre_total_pixels": 0,
            "continuous_intersection_coverage_ha": 0.0,
            "continuous_intersection_coverage_pct": 0.0,
            "model_valid_coverage_ha": 0.0,
            "model_valid_coverage_pct": 0.0,
            "nodata_in_poly_ha": boundary_area_ha,
            "nodata_pct": 100.0,
            "nodata_in_poly_pct": 100.0,
            "feature_validation": {"passed": False, "features": {}, "errors": ["No projected SAR or LULC raster present on disk"]},
            "coverage_class": "unavailable_or_invalid",
            "coverage_note": disclaimer,
            "reason": "No projected SAR or LULC raster present on disk",
        }

    try:
        with rasterio.open(ref_path) as ref_ds:
            shp = ref_ds.shape
            crs = ref_ds.crs
            tr = ref_ds.transform
            px_ha = get_raster_pixel_area_hectares(crs, tr)
            res_m = max(abs(float(tr.a)), abs(float(tr.e)))

            shp_wgs = shapely.geometry.shape(json.loads(village.boundary.geojson))
            shp_6933 = _reproject_geom_to_6933(shp_wgs, "EPSG:4326", max_segment_len=0.0)
            boundary_area_m2 = float(shp_6933.area)
            boundary_area_ha = round(boundary_area_m2 / 10000.0, 4)

            tx_wgs_proj = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
            if hasattr(shapely, "transform"):
                shp_proj = shapely.transform(shp_wgs, lambda c: np.column_stack(tx_wgs_proj.transform(c[:, 0], c[:, 1])))
            else:
                shp_proj = shapely_transform(tx_wgs_proj.transform, shp_wgs)

            aoi_poly_mask = ~geometry_mask([shp_proj], out_shape=shp, transform=tr, invert=False, all_touched=False)
            aoi_touch_mask = ~geometry_mask([shp_proj], out_shape=shp, transform=tr, invert=False, all_touched=True)
    except Exception as exc:
        return {
            "village_id": village.id,
            "name": village.name,
            "area_crs": EQUAL_AREA_CRS,
            "boundary_area_ha": boundary_area_ha,
            "raster_footprint_pct": 0.0,
            "s2_footprint_pct": 0.0,
            "sar_valid_pct": 0.0,
            "dem_valid_pct": 0.0,
            "slope_valid_pct": 0.0,
            "optical_valid_pct": 0.0,
            "common_all9_pct": 0.0,
            "predicted_in_poly_ha": 0.0,
            "predicted_coverage_pct": 0.0,
            "pixel_centre_coverage_pct": 0.0,
            "pixel_centre_valid_pixels": 0,
            "pixel_centre_total_pixels": 0,
            "continuous_intersection_coverage_ha": 0.0,
            "continuous_intersection_coverage_pct": 0.0,
            "model_valid_coverage_ha": 0.0,
            "model_valid_coverage_pct": 0.0,
            "nodata_in_poly_ha": boundary_area_ha,
            "nodata_pct": 100.0,
            "nodata_in_poly_pct": 100.0,
            "feature_validation": {"passed": False, "features": {}, "errors": [f"Core reference raster unreadable or non-projected: {exc}"]},
            "coverage_class": "unavailable_or_invalid",
            "coverage_note": disclaimer,
            "reason": f"Core reference raster unreadable or non-projected: {exc}",
        }

    n_poly = int(aoi_poly_mask.sum())
    n_touch = int(aoi_touch_mask.sum())
    if n_poly == 0 and n_touch == 0:
        return {
            "village_id": village.id,
            "name": village.name,
            "area_crs": EQUAL_AREA_CRS,
            "boundary_area_ha": boundary_area_ha,
            "raster_footprint_pct": 0.0,
            "s2_footprint_pct": 0.0,
            "sar_valid_pct": 0.0,
            "dem_valid_pct": 0.0,
            "slope_valid_pct": 0.0,
            "optical_valid_pct": 0.0,
            "common_all9_pct": 0.0,
            "predicted_in_poly_ha": 0.0,
            "predicted_coverage_pct": 0.0,
            "pixel_centre_coverage_pct": 0.0,
            "pixel_centre_valid_pixels": 0,
            "pixel_centre_total_pixels": 0,
            "continuous_intersection_coverage_ha": 0.0,
            "continuous_intersection_coverage_pct": 0.0,
            "model_valid_coverage_ha": 0.0,
            "model_valid_coverage_pct": 0.0,
            "nodata_in_poly_ha": boundary_area_ha,
            "nodata_pct": 100.0,
            "nodata_in_poly_pct": 100.0,
            "feature_validation": {"passed": False, "features": {}, "errors": ["Village boundary falls outside raster footprint"]},
            "coverage_class": "unavailable_or_invalid",
            "coverage_note": disclaimer,
            "reason": "Village boundary falls outside raster footprint",
        }

    feature_validation, masks, = validate_nine_model_features(assets, shp, crs, tr)
    sar_ok = masks["sar_ok"]
    dem_ok = masks["dem_ok"]
    tpi_ok = masks["tpi_ok"]
    slope_ok = masks["slope_ok"]
    opt_ok = masks["opt_ok"]
    s2_footprint_ok = masks["s2_footprint_ok"]

    pred_ok = np.zeros(shp, dtype=bool)
    pred_valid_raster = False
    if os.path.isfile(pred_p):
        ok_pred, pred_arr, pred_non_nd, pred_info = _validate_single_feature_raster(
            pred_p,
            feature_name="rf_predicted_lulc",
            ref_shape=shp,
            ref_crs=crs,
            ref_transform=tr,
            expected_dtypes=("uint8",),
            nodata_kind="uint8_zero",
        )
        if ok_pred:
            pred_ok = pred_arr != 0
            pred_valid_raster = True
        else:
            feature_validation["passed"] = False
            feature_validation["errors"].extend(pred_info["issues"])
    else:
        feature_validation["passed"] = False
        feature_validation["errors"].append("rf_predicted_lulc.tif raster file is missing")

    common_all9 = sar_ok & dem_ok & tpi_ok & slope_ok & opt_ok
    raster_footprint_ok = aoi_touch_mask & (sar_ok | dem_ok | s2_footprint_ok | pred_ok)

    geom_cache = {}

    def _stats(mask_arr):
        return _continuous_mask_area_6933(
            mask_arr, aoi_touch_mask, tr, crs, shp_6933, boundary_area_m2, res_m, geom_cache
        )

    _, footprint_pct = _stats(raster_footprint_ok)
    _, s2_fp_pct = _stats(s2_footprint_ok)
    sar_ha, sar_pct = _stats(sar_ok)
    dem_ha, dem_pct = _stats(dem_ok)
    slope_ha, slope_pct = _stats(slope_ok)
    opt_ha, opt_pct = _stats(opt_ok)
    feat9_ha, feat9_pct = _stats(common_all9) if feature_validation["passed"] else (0.0, 0.0)
    pred_ha, pred_pct = _stats(pred_ok) if pred_valid_raster else (0.0, 0.0)

    pred_cnt = int((pred_ok & aoi_poly_mask).sum())
    pixel_centre_pct = min(100.0, round((pred_cnt / n_poly) * 100.0, 2)) if n_poly > 0 else 0.0

    nodata_ha = round(max(0.0, boundary_area_ha - pred_ha), 4)
    nodata_pct = round(max(0.0, 100.0 - pred_pct), 2)
    any_corrupt = not feature_validation["passed"]

    cov_class = classify_spatial_coverage(pred_pct, feat9_pct, boundary_valid=True, any_corrupt=any_corrupt)

    result = {
        "village_id": village.id,
        "name": village.name,
        "area_crs": EQUAL_AREA_CRS,
        "boundary_area_ha": boundary_area_ha,
        "pixel_area_ha": round(px_ha, 6),
        "raster_footprint_pct": footprint_pct,
        "s2_footprint_pct": s2_fp_pct,
        "sar_valid_ha": sar_ha,
        "sar_valid_pct": sar_pct,
        "dem_valid_ha": dem_ha,
        "dem_valid_pct": dem_pct,
        "slope_valid_ha": slope_ha,
        "slope_valid_pct": slope_pct,
        "optical_valid_ha": opt_ha,
        "optical_valid_pct": opt_pct,
        "common_all9_ha": feat9_ha,
        "common_all9_pct": feat9_pct,
        "predicted_in_poly_pixels": pred_cnt,
        "predicted_in_poly_ha": pred_ha,
        "predicted_coverage_pct": pred_pct,
        "pixel_centre_coverage_pct": pixel_centre_pct,
        "pixel_centre_valid_pixels": pred_cnt,
        "pixel_centre_total_pixels": n_poly,
        "continuous_intersection_coverage_ha": pred_ha,
        "continuous_intersection_coverage_pct": pred_pct,
        "model_valid_coverage_ha": feat9_ha,
        "model_valid_coverage_pct": feat9_pct,
        "nodata_in_poly_ha": nodata_ha,
        "nodata_pct": nodata_pct,
        "nodata_in_poly_pct": nodata_pct,
        "feature_validation": feature_validation,
        "coverage_class": cov_class,
        "coverage_note": disclaimer,
    }
    if any_corrupt and feature_validation["errors"]:
        result["reason"] = "; ".join(feature_validation["errors"][:5])
    elif n_poly == 0 and pred_pct > 0.0:
        result["reason"] = "Sub-pixel polygon intersects raster footprint cleanly with 0 interior pixel centres"
    return result
