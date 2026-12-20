"""
Phase 7.3B-R2 Stage 7 — Regenerate Isolated Corrected U-Net Predictions for All 20 Pilot Villages.

Writes strictly to:
  backend/media/experimental_phase6_unet/corrected_shadow_predictions/
Preserves existing shadow_predictions/ and production HGB rasters untouched.
Does NOT activate corrected predictions in model_registry.py.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import django
import numpy as np
import rasterio

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.evaluate_models import find_village_raster_assets
from ml.experiments.phase5.benchmark_classical import WORLDCOVER_CLASSES
from ml.experiments.phase5.multiseason_pipeline import TEMPORAL_FEATURE_NAMES
from ml.experiments.phase5.run_phase5_2b import write_csv
from ml.experiments.phase5.run_phase5_3 import write_geotiff
from ml.experiments.phase5.spectral_pipeline import ADDITIONAL_INDEX_ORDER, SPECTRAL_BAND_ORDER
from ml.experiments.phase6.unet_inference_service import (
    EXPECTED_FEATURE_NAMES_41,
    load_and_validate_normalization,
    load_frozen_unet,
    predict_full_raster_tiled,
    sha256_file,
)
from villages.models import Village
from villages.services.area import compute_in_boundary_lulc_breakdown
from villages.views import LULC_CLASSES_META

FROZEN_CKPT = BACKEND_DIR / "media" / "experimental_phase6_unet" / "frozen_candidates" / "unet_dice_86.pt"
NORM_PATH = BACKEND_DIR / "media" / "experimental_phase6_unet" / "frozen_candidates" / "unet_dice_86_norm_v1.json"
ORIG_SHADOW_DIR = BACKEND_DIR / "media" / "experimental_phase6_unet" / "shadow_predictions"
CORRECTED_DIR = BACKEND_DIR / "media" / "experimental_phase6_unet" / "corrected_shadow_predictions"
EXP_SPEC_ORIG = BACKEND_DIR / "media" / "experimental_phase5_spectral"
EXP_MS_DIR = BACKEND_DIR / "media" / "experimental_phase5_multiseason"
OUT_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_3"

VALID_CLASS_SET = set([0] + list(WORLDCOVER_CLASSES))


def seam_ratio_64(pred: np.ndarray, valid: np.ndarray) -> float:
    h, w = pred.shape
    both_h = (valid[:, :-1] > 0) & (valid[:, 1:] > 0)
    diff_h = (pred[:, :-1] != pred[:, 1:]) & both_h
    cols = np.arange(w - 1)
    edge_h = ((cols + 1) % 64) == 0

    both_v = (valid[:-1, :] > 0) & (valid[1:, :] > 0)
    diff_v = (pred[:-1, :] != pred[1:, :]) & both_v
    rows = np.arange(h - 1)
    edge_v = ((rows + 1) % 64) == 0

    ep = int(np.sum(both_h[:, edge_h]) + np.sum(both_v[edge_v, :]))
    ed = int(np.sum(diff_h[:, edge_h]) + np.sum(diff_v[edge_v, :]))
    ip = int(np.sum(both_h[:, ~edge_h]) + np.sum(both_v[~edge_v, :]))
    id_ = int(np.sum(diff_h[:, ~edge_h]) + np.sum(diff_v[~edge_v, :]))
    if ep == 0:
        return 0.0
    return round((ed / max(ep, 1)) / max(id_ / max(ip, 1), 1e-6), 2)


def main() -> None:
    t0 = time.time()
    CORRECTED_DIR.mkdir(parents=True, exist_ok=True)
    ckpt_sha = sha256_file(FROZEN_CKPT)
    norm_sha = sha256_file(NORM_PATH)
    model = load_frozen_unet(FROZEN_CKPT)
    mean, std, norm_meta = load_and_validate_normalization(NORM_PATH, EXPECTED_FEATURE_NAMES_41, FROZEN_CKPT)

    manifest_villages = []
    summary_rows = []
    for v in Village.objects.all().order_by("id"):
        vt0 = time.time()
        assets = find_village_raster_assets(v, require_optical=False)
        with rasterio.open(assets["vv"]) as ds:
            prof = ds.profile.copy()
            vv = ds.read(1).astype(np.float32)
        vh = rasterio.open(assets["vh"]).read(1).astype(np.float32)
        cr = vh - vv
        elev = rasterio.open(assets["elevation"]).read(1).astype(np.float32)
        re = elev - float(np.nanmedian(elev))
        tp = np.zeros_like(elev, dtype=np.float32)
        sl = rasterio.open(assets["slope"]).read(1).astype(np.float32)
        ndvi = rasterio.open(assets["ndvi"]).read(1).astype(np.float32)
        ndwi = rasterio.open(assets["ndwi"]).read(1).astype(np.float32)
        opt_v = (np.isfinite(ndvi) & np.isfinite(ndwi)).astype(np.float32)
        vs = EXP_SPEC_ORIG / f"village_{v.id}"
        sb = [rasterio.open(vs / "bands" / f"{b}.tif").read(1).astype(np.float32) for b in SPECTRAL_BAND_ORDER]
        si = [rasterio.open(vs / "indices" / f"{ix}.tif").read(1).astype(np.float32) for ix in ADDITIONAL_INDEX_ORDER]
        td = EXP_MS_DIR / f"site_{v.id}" / "temporal"
        tf = [rasterio.open(td / f"{fn}.tif").read(1).astype(np.float32) for fn in TEMPORAL_FEATURE_NAMES]
        x41 = np.stack([vv, vh, cr, re, tp, sl, ndvi, ndwi, opt_v] + sb + si + tf, axis=0).astype(np.float32)

        pred_wc, max_prob, valid_m = predict_full_raster_tiled(
            model, x41, mean, std, tile_size=64, stride=32, window_mode="gaussian"
        )
        unc = (1.0 - max_prob).astype(np.float32)

        v_out = CORRECTED_DIR / f"village_{v.id}"
        v_out.mkdir(parents=True, exist_ok=True)
        p_pred = v_out / "unet_dice_v1_predicted_lulc.tif"
        p_prob = v_out / "unet_dice_v1_max_probability.tif"
        p_val = v_out / "unet_dice_v1_valid_mask.tif"
        p_unc = v_out / "unet_dice_v1_uncertainty.tif"

        write_geotiff(p_pred, pred_wc, prof, nodata=0)
        write_geotiff(p_prob, max_prob, prof, nodata=np.nan)
        write_geotiff(p_val, valid_m, prof, nodata=0)
        write_geotiff(p_unc, unc, prof, nodata=np.nan)

        # Verify written GeoTIFFs & EPSG:6933 area reconciliation
        with rasterio.open(p_pred) as d_p:
            arr_p = d_p.read(1)
            assert d_p.shape == (prof["height"], prof["width"])
            assert str(d_p.crs) == str(prof["crs"])
            assert set(np.unique(arr_p).tolist()).issubset(VALID_CLASS_SET)

        with rasterio.open(p_prob) as d_pr:
            arr_pr = d_pr.read(1)
            fin_pr = arr_pr[np.isfinite(arr_pr)]
            assert float(np.min(fin_pr)) >= 0.0 and float(np.max(fin_pr)) <= 1.0001

        area_res = compute_in_boundary_lulc_breakdown(str(p_pred), v, LULC_CLASSES_META)
        sum_ha = round(sum(c["hectares"] for c in area_res["breakdown"]), 2)
        assert abs(sum_ha - area_res["classified_in_boundary_ha"]) <= 0.02

        orig_p = rasterio.open(ORIG_SHADOW_DIR / f"village_{v.id}" / "unet_dice_v1_predicted_lulc.tif").read(1)
        orig_v = rasterio.open(ORIG_SHADOW_DIR / f"village_{v.id}" / "unet_dice_v1_valid_mask.tif").read(1)

        orig_ratio = seam_ratio_64(orig_p, orig_v)
        corr_ratio = seam_ratio_64(pred_wc, valid_m)

        summary_rows.append({
            "village_id": v.id,
            "village_name": v.name,
            "state": v.state,
            "shape": f"{prof['height']}x{prof['width']}",
            "crs": str(prof["crs"]),
            "valid_coverage_pct": round(100.0 * float(np.sum(valid_m > 0)) / valid_m.size, 2),
            "mean_max_prob": round(float(np.mean(fin_pr)), 4),
            "classified_in_boundary_ha": area_res["classified_in_boundary_ha"],
            "breakdown_sum_ha": sum_ha,
            "orig_seam64_ratio": orig_ratio,
            "corrected_seam64_ratio": corr_ratio,
            "duration_s": round(time.time() - vt0, 2),
        })
        manifest_villages.append({
            "village_id": v.id,
            "village_name": v.name,
            "outputs": {
                "predicted_lulc_sha256": sha256_file(p_pred),
                "max_probability_sha256": sha256_file(p_prob),
                "valid_mask_sha256": sha256_file(p_val),
                "uncertainty_sha256": sha256_file(p_unc),
            },
        })
        print(f"[Corrected] {v.id} {v.name}: seam64 {orig_ratio} -> {corr_ratio} | ha={sum_ha} | {summary_rows[-1]['duration_s']}s")

    manifest = {
        "phase": "7.3B-R2",
        "model_id": "unet_dice_v1",
        "checkpoint_sha256": ckpt_sha,
        "normalization_artifact": str(NORM_PATH.name),
        "normalization_sha256": norm_sha,
        "preprocessing_version": norm_meta["preprocessing_version"],
        "inference_config": {"tile_size": 64, "stride": 32, "window_mode": "gaussian"},
        "activated_in_registry": False,
        "villages": manifest_villages,
    }
    (CORRECTED_DIR / "corrected_prediction_provenance.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    write_csv(OUT_DIR / "all_village_corrected_prediction_summary.csv", list(summary_rows[0].keys()), summary_rows)
    print(f"Completed 20-village corrected regeneration in {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    main()
