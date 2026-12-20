"""
Phase 7.3B-R2 Stages 4–5 — Controlled Diagnostic Experiments (A, B, C, D) on
Gahmar (22) + Kothariya (2), Mandawa (3), Chainpur (28), Parasana (32), Atirajpur (30), Tulsipur (34).

Outputs:
- docs/phase7_verification/phase7_3/inference_configuration_comparison.csv
- docs/phase7_verification/phase7_3/gahmar_spatial_diagnostics/*.png
Does NOT overwrite existing shadow_predictions or production rasters.
"""
from __future__ import annotations

import os
import sys
import time
import tracemalloc
from pathlib import Path

import django
import numpy as np
import rasterio
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.evaluate_models import find_village_raster_assets
from ml.experiments.phase5.benchmark_classical import CLASS_NAMES, WORLDCOVER_CLASSES
from ml.experiments.phase5.multiseason_pipeline import TEMPORAL_FEATURE_NAMES
from ml.experiments.phase5.run_phase5_2b import write_csv
from ml.experiments.phase5.spectral_pipeline import ADDITIONAL_INDEX_ORDER, SPECTRAL_BAND_ORDER
from ml.experiments.phase6.unet_inference_service import (
    EXPECTED_FEATURE_NAMES_41,
    load_and_validate_normalization,
    load_frozen_unet,
    predict_full_raster_tiled,
)
from villages.models import Village
from villages.views import LULC_COLOR_PALETTE

OUT_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_3"
GAHMAR_DIAG_DIR = OUT_DIR / "gahmar_spatial_diagnostics"
GAHMAR_DIAG_DIR.mkdir(parents=True, exist_ok=True)

FROZEN_CKPT = BACKEND_DIR / "media" / "experimental_phase6_unet" / "frozen_candidates" / "unet_dice_86.pt"
NORM_PATH = BACKEND_DIR / "media" / "experimental_phase6_unet" / "frozen_candidates" / "unet_dice_86_norm_v1.json"
SHADOW_DIR = BACKEND_DIR / "media" / "experimental_phase6_unet" / "shadow_predictions"
EXP_SPEC_ORIG = BACKEND_DIR / "media" / "experimental_phase5_spectral"
EXP_MS_DIR = BACKEND_DIR / "media" / "experimental_phase5_multiseason"

DIAG_VILLAGE_IDS = [22, 2, 3, 28, 32, 30, 34]


def colorize_categorical(arr: np.ndarray) -> np.ndarray:
    h, w = arr.shape
    rgb = np.full((h, w, 3), 245, dtype=np.uint8)
    for cls_val, rgba in LULC_COLOR_PALETTE.items():
        if cls_val == 0:
            continue
        rgb[arr == cls_val] = rgba[:3]
    return rgb


def colorize_continuous(arr: np.ndarray, vmin: float, vmax: float, low_rgb, high_rgb) -> np.ndarray:
    t = np.clip((arr - vmin) / max(vmax - vmin, 1e-6), 0.0, 1.0)
    valid = np.isfinite(arr)
    t_safe = np.where(valid, t, 0.0)
    rgb = np.full((*arr.shape, 3), 230, dtype=np.uint8)
    for c in range(3):
        ch = (low_rgb[c] + t_safe * (high_rgb[c] - low_rgb[c])).astype(np.uint8)
        rgb[..., c] = np.where(valid, ch, 230)
    return rgb


def seam_metrics(pred: np.ndarray, valid: np.ndarray, grid_step: int) -> dict:
    h, w = pred.shape
    both_h = (valid[:, :-1] > 0) & (valid[:, 1:] > 0)
    diff_h = (pred[:, :-1] != pred[:, 1:]) & both_h
    cols = np.arange(w - 1)
    edge_h = ((cols + 1) % grid_step) == 0

    both_v = (valid[:-1, :] > 0) & (valid[1:, :] > 0)
    diff_v = (pred[:-1, :] != pred[1:, :]) & both_v
    rows = np.arange(h - 1)
    edge_v = ((rows + 1) % grid_step) == 0

    edge_pairs = int(np.sum(both_h[:, edge_h]) + np.sum(both_v[edge_v, :]))
    edge_diffs = int(np.sum(diff_h[:, edge_h]) + np.sum(diff_v[edge_v, :]))
    int_pairs = int(np.sum(both_h[:, ~edge_h]) + np.sum(both_v[~edge_v, :]))
    int_diffs = int(np.sum(diff_h[:, ~edge_h]) + np.sum(diff_v[~edge_v, :]))

    e_rate = edge_diffs / max(edge_pairs, 1)
    i_rate = int_diffs / max(int_pairs, 1)
    return {
        "edge_rate": round(e_rate, 4),
        "int_rate": round(i_rate, 4),
        "ratio": round(e_rate / max(i_rate, 1e-6), 2),
    }


def build_x41(v: Village):
    assets = find_village_raster_assets(v, require_optical=False)
    vv = rasterio.open(assets["vv"]).read(1).astype(np.float32)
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
    wc_ref = rasterio.open(assets["worldcover"]).read(1).astype(np.uint8)
    return x41, wc_ref, assets


def summarize_config(v: Village, cfg_name: str, stride: int, pred: np.ndarray, prob: np.ndarray, valid: np.ndarray, wc_ref: np.ndarray, runtime_s: float, peak_mb: float) -> dict:
    vm = valid > 0
    vcnt = int(np.sum(vm))
    cls_pcts = {CLASS_NAMES[c]: round(100.0 * float(np.sum((pred == c) & vm)) / max(vcnt, 1), 2) for c in WORLDCOVER_CLASSES}
    dom_cls = max(cls_pcts.items(), key=lambda kv: kv[1])
    s64 = seam_metrics(pred, valid, 64)
    s_act = seam_metrics(pred, valid, stride)

    wc_mask = vm & np.isin(wc_ref, WORLDCOVER_CLASSES)
    wc_agree = round(100.0 * float(np.mean(pred[wc_mask] == wc_ref[wc_mask])), 2) if np.any(wc_mask) else None
    pv = prob[vm & np.isfinite(prob)]

    return {
        "village_id": v.id,
        "village_name": v.name,
        "config": cfg_name,
        "stride": stride,
        "runtime_s": round(runtime_s, 3),
        "peak_mem_mb": round(peak_mb, 2),
        "valid_coverage_pct": round(100.0 * vcnt / max(valid.size, 1), 2),
        "dominant_class": dom_cls[0],
        "dominant_pct": dom_cls[1],
        "cropland_pct": cls_pcts.get("Cropland", 0.0),
        "built_up_pct": cls_pcts.get("Built-up", 0.0),
        "water_pct": cls_pcts.get("Water Bodies", cls_pcts.get("Permanent Water", 0.0)),
        "mean_max_prob": round(float(np.mean(pv)), 4) if pv.size else None,
        "grid64_edge_rate": s64["edge_rate"],
        "grid64_int_rate": s64["int_rate"],
        "grid64_ratio": s64["ratio"],
        "stride_grid_ratio": s_act["ratio"],
        "wc2021_agree_pct_exploratory": wc_agree,
    }


def main() -> None:
    model = load_frozen_unet(FROZEN_CKPT)
    mean, std, _ = load_and_validate_normalization(NORM_PATH, EXPECTED_FEATURE_NAMES_41, FROZEN_CKPT)

    rows = []
    for vid in DIAG_VILLAGE_IDS:
        v = Village.objects.get(pk=vid)
        x41, wc_ref, assets = build_x41(v)

        # Config A: Existing shadow predictions (identity norm, stride 64)
        sd = SHADOW_DIR / f"village_{vid}"
        p_a = rasterio.open(sd / "unet_dice_v1_predicted_lulc.tif").read(1)
        pr_a = rasterio.open(sd / "unet_dice_v1_max_probability.tif").read(1)
        vm_a = rasterio.open(sd / "unet_dice_v1_valid_mask.tif").read(1)
        rows.append(summarize_config(v, "A_existing_identity_s64", 64, p_a, pr_a, vm_a, wc_ref, 0.0, 0.0))

        # Configs B, C, D
        saved_preds = {}
        for cfg_name, stride, wmode in [
            ("B_norm_s64", 64, "none"),
            ("C_norm_s32_gaussian", 32, "gaussian"),
            ("D_norm_s16_gaussian", 16, "gaussian"),
        ]:
            tracemalloc.start()
            t0 = time.time()
            pred, prob, valid = predict_full_raster_tiled(model, x41, mean, std, tile_size=64, stride=stride, window_mode=wmode)
            dt = time.time() - t0
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            rows.append(summarize_config(v, cfg_name, stride, pred, prob, valid, wc_ref, dt, peak / (1024 * 1024)))
            saved_preds[cfg_name] = (pred, prob, valid)

        if vid == 22:
            # Generate Gahmar side-by-side diagnostics
            Image.fromarray(colorize_categorical(p_a)).save(GAHMAR_DIAG_DIR / "05_gahmar_A_orig_unet.png")
            Image.fromarray(colorize_categorical(saved_preds["B_norm_s64"][0])).save(GAHMAR_DIAG_DIR / "06_gahmar_B_norm_s64.png")
            Image.fromarray(colorize_categorical(saved_preds["C_norm_s32_gaussian"][0])).save(GAHMAR_DIAG_DIR / "07_gahmar_C_norm_s32.png")
            Image.fromarray(colorize_categorical(saved_preds["D_norm_s16_gaussian"][0])).save(GAHMAR_DIAG_DIR / "08_gahmar_D_norm_s16.png")
            Image.fromarray(colorize_categorical(wc_ref)).save(GAHMAR_DIAG_DIR / "09_gahmar_worldcover_2021.png")
            hgb_p = BACKEND_DIR / "media" / "satellite" / "worldcover" / "village_22" / "rf_predicted_lulc.tif"
            if hgb_p.is_file():
                Image.fromarray(colorize_categorical(rasterio.open(hgb_p).read(1))).save(GAHMAR_DIAG_DIR / "04_gahmar_hgb.png")
            # Max prob & uncertainty for C (s32)
            pr_c = saved_preds["C_norm_s32_gaussian"][1]
            Image.fromarray(colorize_continuous(pr_c, 0.0, 1.0, (254, 240, 217), (179, 0, 0))).save(GAHMAR_DIAG_DIR / "10_gahmar_C_max_prob.png")
            Image.fromarray(colorize_continuous(1.0 - pr_c, 0.0, 1.0, (240, 249, 232), (8, 104, 172))).save(GAHMAR_DIAG_DIR / "11_gahmar_C_uncertainty.png")
            Image.fromarray((saved_preds["C_norm_s32_gaussian"][2] * 255).astype(np.uint8)).save(GAHMAR_DIAG_DIR / "12_gahmar_valid_mask.png")

        print(f"[Diag] Village {vid} ({v.name}) done.")

    write_csv(OUT_DIR / "inference_configuration_comparison.csv", list(rows[0].keys()), rows)
    print("Saved", OUT_DIR / "inference_configuration_comparison.csv")


if __name__ == "__main__":
    main()
