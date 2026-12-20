"""
Raster-quality audit.

For each audited village (Gahmar + the N villages with the lowest valid optical coverage):
  * raster metadata: dimensions, CRS, resolution, dtype, NoData for every input/output raster
  * SCL breakdown inside the AOI (no-data, saturated, cloud shadow, clouds, cirrus, valid)
  * valid optical coverage %, NDVI/NDWI ranges over valid pixels only
  * proofs (hard assertions) that invalid pixels are excluded from:
      1. index statistics (report API _raster_stats vs naive stats)
      2. model inference (prediction == 0 on every model-invalid pixel; review mask == 255 there)
      3. area calculations (change-detection areas == valid pixel count x equal-area pixel size)

Outputs: ml/reports/raster_quality_audit.json, ml/reports/raster_quality_audit.md
Usage (from backend/):  python ml/raster_quality_audit.py [--lowest 3]
"""

import argparse
import json
import os
import sys

import numpy as np
import rasterio

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django  # noqa: E402
django.setup()

from django.conf import settings  # noqa: E402
from villages.models import Village  # noqa: E402
from ml.train_random_forest import (  # noqa: E402
    CLOUD_SCL_CLASSES, build_optical_valid_mask, find_village_raster_assets, read_and_align_band,
)
from reports.views import _raster_stats  # noqa: E402
from change_detection.views import analyze_village_change_and_disagreement  # noqa: E402
from villages.services.area import get_raster_pixel_area_hectares  # noqa: E402

SCL_GROUPS = {
    "nodata_0": [0], "saturated_defective_1": [1], "cloud_shadow_3": [3],
    "cloud_low_prob_7": [7], "cloud_medium_8": [8], "cloud_high_9": [9], "thin_cirrus_10": [10],
    "dark_area_2": [2], "vegetation_4": [4], "bare_soil_5": [5], "water_6": [6], "snow_11": [11],
}


def meta(path):
    if not path or not os.path.isfile(path):
        return None
    with rasterio.open(path) as s:
        return {
            "file": os.path.relpath(path, settings.MEDIA_ROOT),
            "width": s.width, "height": s.height, "dtype": s.dtypes[0],
            "crs": str(s.crs), "resolution": [round(abs(s.res[0]), 6), round(abs(s.res[1]), 6)],
            "nodata": None if s.nodata is None else (str(s.nodata) if np.isnan(s.nodata) else float(s.nodata)),
        }


def rng(a):
    a = a[np.isfinite(a)]
    if not a.size:
        return None
    return {"min": round(float(a.min()), 4), "max": round(float(a.max()), 4),
            "mean": round(float(a.mean()), 4), "n": int(a.size)}


def audit_village(v):
    A = find_village_raster_assets(v, require_optical=False)
    wc_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "worldcover", f"village_{v.id}")
    pred_p = os.path.join(wc_dir, "rf_predicted_lulc.tif")
    review_p = os.path.join(wc_dir, "rf_review_mask.tif")
    prob_p = os.path.join(wc_dir, "rf_max_probability.tif")

    rasters = {k: meta(A.get(k)) for k in ("vv", "vh", "elevation", "slope", "worldcover", "ndvi", "ndwi", "scl")}
    rasters.update(prediction=meta(pred_p), review_mask=meta(review_p), max_probability=meta(prob_p))

    with rasterio.open(A["vv"]) as f:
        shp, crs, tr = f.shape, f.crs, f.transform
        vv = f.read(1).astype(np.float32)
    rd = lambda p: rasterio.open(p).read(1)  # noqa: E731
    vh = rd(A["vh"]).astype(np.float32)
    el = rd(A["elevation"]).astype(np.float32)
    sl = rd(A["slope"]).astype(np.float32)
    wc = rd(A["worldcover"])
    with rasterio.open(A["ndvi"]) as a, rasterio.open(A["ndwi"]) as b, rasterio.open(A["scl"]) as c:
        ndvi = read_and_align_band(a, shp, tr, crs).astype(np.float32)
        ndwi = read_and_align_band(b, shp, tr, crs).astype(np.float32)
        scl = read_and_align_band(c, shp, tr, crs, is_categorical=True).astype(np.uint8)

    aoi = wc != 0
    n_aoi = int(aoi.sum())
    scl_aoi = scl[aoi]
    scl_breakdown = {k: int(np.isin(scl_aoi, cls).sum()) for k, cls in SCL_GROUPS.items()}
    opt_valid = build_optical_valid_mask(scl, ndvi, ndwi)
    ov_aoi = opt_valid & aoi
    cloudy_aoi = aoi & np.isin(scl, CLOUD_SCL_CLASSES)
    finite_idx_aoi = aoi & np.isfinite(ndvi) & np.isfinite(ndwi)

    # Leakage: finite index values sitting on cloud/invalid SCL pixels in the composite
    leak_on_cloud = int((cloudy_aoi & np.isfinite(ndvi)).sum())

    # --- Proof 1: index statistics exclude invalid pixels ---
    api_ndvi = _raster_stats(A["ndvi"]); api_ndwi = _raster_stats(A["ndwi"])
    with rasterio.open(A["ndvi"]) as s:
        raw = s.read(1).astype(np.float64)
        nd = s.nodata
    naive_fill = np.where(np.isfinite(raw), raw, -9999.0 if nd is None or np.isnan(nd) else nd)
    manual_valid = raw[np.isfinite(raw) & (raw != -9999.0)]
    proof_stats = {
        "native_ndvi_pixels": int(raw.size),
        "native_ndvi_valid_pixels": int(manual_valid.size),
        "native_ndvi_invalid_pixels": int(raw.size - manual_valid.size),
        "api_mean": api_ndvi.get("mean") if api_ndvi else None,
        "manual_valid_only_mean": round(float(manual_valid.mean()), 4) if manual_valid.size else None,
        "naive_mean_if_nodata_counted_as_-9999": round(float(naive_fill.mean()), 4),
        "naive_mean_if_nodata_counted_as_0": round(float(np.where(np.isfinite(raw), raw, 0).mean()), 4),
    }
    if api_ndvi and manual_valid.size:
        assert abs(api_ndvi["mean"] - float(manual_valid.mean())) < 1e-3, "API NDVI stats include invalid pixels"
        assert -1.0 <= api_ndvi["min"] and api_ndvi["max"] <= 1.0, "NDVI out of range"
    if api_ndwi:
        assert -1.0 <= api_ndwi["min"] and api_ndwi["max"] <= 1.0, "NDWI out of range"

    # --- Proof 2: model inference excludes invalid pixels ---
    pred = rd(pred_p); review = rd(review_p); prob = rd(prob_p).astype(np.float32)
    sar_ok = np.isfinite(vv) & (vv != -9999) & np.isfinite(vh) & (vh != -9999)
    terr_ok = np.isfinite(el) & (el != -9999) & np.isfinite(sl) & (sl != -9999)
    model_valid = aoi & sar_ok & terr_ok
    proof_inf = {
        "aoi_pixels": n_aoi,
        "model_valid_pixels": int(model_valid.sum()),
        "model_invalid_pixels_total": int((~model_valid).sum()),
        "invalid_pixels_with_prediction": int(((~model_valid) & (pred != 0)).sum()),
        "valid_pixels_without_prediction": int((model_valid & (pred == 0)).sum()),
        "invalid_pixels_with_review_flag": int(((~model_valid) & (review != 255)).sum()),
        "invalid_pixels_with_probability": int(((~model_valid) & (prob != -9999.0)).sum()),
        "optical_invalid_but_predicted_via_sar_terrain": int((model_valid & ~opt_valid).sum()),
        "review_flag_pixels": int((review == 1).sum()),
    }
    assert proof_inf["invalid_pixels_with_prediction"] == 0, "prediction on invalid pixel"
    assert proof_inf["valid_pixels_without_prediction"] == 0, "valid pixel left unpredicted"
    assert proof_inf["invalid_pixels_with_review_flag"] == 0
    assert proof_inf["invalid_pixels_with_probability"] == 0

    # --- Proof 3: area calculations exclude invalid pixels ---
    with rasterio.open(pred_p) as s:
        px_ha = get_raster_pixel_area_hectares(s.crs, s.transform)
    cd = analyze_village_change_and_disagreement(v)["reference_classification_disagreement"]
    expected_valid = int(((wc != 0) & (pred != 0)).sum())
    proof_area = {
        "pixel_area_ha": round(px_ha, 6),
        "grid_pixels": int(pred.size),
        "valid_pixels_for_area": expected_valid,
        "api_valid_pixels": cd.get("valid_pixels"),
        "api_excluded_pixels": cd.get("excluded_nodata_pixels"),
        "api_excluded_area_ha": cd.get("excluded_nodata_area_hectares"),
        "api_agreement_plus_disagreement_ha": round(cd["agreement_area_hectares"] + cd["disagreement_area_hectares"], 2),
        "expected_valid_area_ha": round(expected_valid * px_ha, 2),
        "full_grid_area_ha_if_invalid_counted": round(pred.size * px_ha, 2),
    }
    assert cd["valid_pixels"] == expected_valid, "area API valid-pixel count mismatch"
    assert cd["valid_pixels"] + cd["excluded_nodata_pixels"] == pred.size
    assert abs(proof_area["api_agreement_plus_disagreement_ha"] - proof_area["expected_valid_area_ha"]) <= 0.02

    return {
        "village_id": v.id, "name": v.name, "state": v.state,
        "rasters": rasters,
        "analysis_grid": {"width": shp[1], "height": shp[0], "crs": str(crs),
                          "resolution_m": [abs(tr.a), abs(tr.e)]},
        "aoi_pixels": n_aoi,
        "scl_breakdown_in_aoi": scl_breakdown,
        "cloud_shadow_invalid_excluded_pixels": int(cloudy_aoi.sum()),
        "finite_index_pixels_in_aoi": int(finite_idx_aoi.sum()),
        "optical_valid_pixels": int(ov_aoi.sum()),
        "optical_valid_pct": round(100.0 * ov_aoi.sum() / n_aoi, 2) if n_aoi else 0.0,
        "finite_index_on_cloud_scl_pixels": leak_on_cloud,
        "ndvi_valid_range": rng(ndvi[ov_aoi]), "ndwi_valid_range": rng(ndwi[ov_aoi]),
        "proof_index_statistics": proof_stats,
        "proof_model_inference": proof_inf,
        "proof_area_calculation": proof_area,
        "all_assertions_passed": True,
    }


def quick_coverage(v):
    try:
        A = find_village_raster_assets(v, require_optical=False)
        with rasterio.open(A["vv"]) as f:
            shp, crs, tr = f.shape, f.crs, f.transform
        wc = rasterio.open(A["worldcover"]).read(1)
        with rasterio.open(A["ndvi"]) as a, rasterio.open(A["ndwi"]) as b, rasterio.open(A["scl"]) as c:
            ov = build_optical_valid_mask(read_and_align_band(c, shp, tr, crs, True),
                                          read_and_align_band(a, shp, tr, crs), read_and_align_band(b, shp, tr, crs))
        aoi = wc != 0
        return round(100.0 * (ov & aoi).sum() / max(aoi.sum(), 1), 2)
    except Exception as e:  # noqa: BLE001
        return f"error: {e}"


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--lowest", type=int, default=3)
    args = ap.parse_args()
    cov = {v.id: (v, quick_coverage(v)) for v in Village.objects.all().order_by("id")}
    numeric = sorted([(c, vid) for vid, (v, c) in cov.items() if isinstance(c, float)])
    gahmar = next(v for v, _ in cov.values() if v.name.lower() == "gahmar")
    chosen = [gahmar] + [cov[vid][0] for c, vid in numeric if vid != gahmar.id][: args.lowest]

    results = [audit_village(v) for v in chosen]
    out = {"coverage_all_villages_pct": {f"{v.id}:{v.name}": c for v, c in cov.values()},
           "audited": results}
    rep = os.path.join(BACKEND_DIR, "ml", "reports")
    with open(os.path.join(rep, "raster_quality_audit.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, default=str)

    md = ["# Raster Quality Audit", "", "| Village | Grid (WxH) | CRS | Res (m) | AOI px | Cloud/shadow/invalid excl. | Optical valid px | Valid % | NDVI range | NDWI range |",
          "|---|---|---|---|---:|---:|---:|---:|---|---|"]
    for r in results:
        g = r["analysis_grid"]; n = r["ndvi_valid_range"] or {}; w = r["ndwi_valid_range"] or {}
        md.append(f"| {r['name']} ({r['village_id']}) | {g['width']}x{g['height']} | {g['crs']} | {g['resolution_m'][0]:g} | "
                  f"{r['aoi_pixels']:,} | {r['cloud_shadow_invalid_excluded_pixels']:,} | {r['optical_valid_pixels']:,} | "
                  f"{r['optical_valid_pct']} | {n.get('min')}..{n.get('max')} | {w.get('min')}..{w.get('max')} |")
    with open(os.path.join(rep, "raster_quality_audit.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
