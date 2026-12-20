"""
Phase 7.3B-R — Strictly Read-Only U-Net Spatial Prediction Quality Audit.

Generates:
1. Gahmar (ID 22) diagnostic PNGs + patch-grid overlay + discontinuity metrics.
2. 41-channel normalization parity comparison (86 dev sites mean/std vs zeros/ones).
3. All-20-village shadow prediction screening metrics.
Does NOT modify any source rasters, models, DB records, or APIs.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import django
import numpy as np
import rasterio
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.evaluate_models import find_village_raster_assets
from ml.experiments.phase5.benchmark_classical import CLASS_NAMES, WORLDCOVER_CLASSES
from ml.experiments.phase5.multiseason_pipeline import TEMPORAL_FEATURE_NAMES
from ml.experiments.phase5.spectral_pipeline import ADDITIONAL_INDEX_ORDER, SPECTRAL_BAND_ORDER
from ml.experiments.phase6.run_phase6_3c import load_86_dev_sites
from ml.experiments.phase6.unet_dataset import WORLDCOVER_TO_SEG
from villages.models import Village
from villages.views import LULC_COLOR_PALETTE

OUT_DIR = ROOT / "docs" / "phase7_verification" / "phase7_3"
DIAG_DIR = OUT_DIR / "diagnostics_gahmar"
DIAG_DIR.mkdir(parents=True, exist_ok=True)

SHADOW_DIR = ROOT / "backend" / "media" / "experimental_phase6_unet" / "shadow_predictions"
SPEC_DIR = ROOT / "backend" / "media" / "experimental_phase5_spectral"
MS_DIR = ROOT / "backend" / "media" / "experimental_phase5_multiseason"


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
    rgb = np.full((*arr.shape, 3), 230, dtype=np.uint8)
    for c in range(3):
        ch = (low_rgb[c] + t * (high_rgb[c] - low_rgb[c])).astype(np.uint8)
        rgb[..., c] = np.where(valid, ch, 230)
    return rgb


def patch_boundary_discontinuity(pred: np.ndarray, valid: np.ndarray, tile_size: int = 64) -> dict:
    """Compare class transition rate across 64x64 tile boundaries vs interior adjacent pixels."""
    h, w = pred.shape
    # Horizontal transitions (col -> col+1)
    both_h = (valid[:, :-1] > 0) & (valid[:, 1:] > 0)
    diff_h = (pred[:, :-1] != pred[:, 1:]) & both_h
    cols = np.arange(w - 1)
    is_tile_edge_h = ((cols + 1) % tile_size) == 0

    # Vertical transitions (row -> row+1)
    both_v = (valid[:-1, :] > 0) & (valid[1:, :] > 0)
    diff_v = (pred[:-1, :] != pred[1:, :]) & both_v
    rows = np.arange(h - 1)
    is_tile_edge_v = ((rows + 1) % tile_size) == 0

    edge_pairs = int(np.sum(both_h[:, is_tile_edge_h]) + np.sum(both_v[is_tile_edge_v, :]))
    edge_diffs = int(np.sum(diff_h[:, is_tile_edge_h]) + np.sum(diff_v[is_tile_edge_v, :]))
    int_pairs = int(np.sum(both_h[:, ~is_tile_edge_h]) + np.sum(both_v[~is_tile_edge_v, :]))
    int_diffs = int(np.sum(diff_h[:, ~is_tile_edge_h]) + np.sum(diff_v[~is_tile_edge_v, :]))

    edge_rate = edge_diffs / max(edge_pairs, 1)
    int_rate = int_diffs / max(int_pairs, 1)
    return {
        "edge_pairs": edge_pairs,
        "edge_discontinuities": edge_diffs,
        "edge_discontinuity_rate": round(edge_rate, 4),
        "interior_pairs": int_pairs,
        "interior_discontinuities": int_diffs,
        "interior_discontinuity_rate": round(int_rate, 4),
        "edge_to_interior_ratio": round(edge_rate / max(int_rate, 1e-6), 2),
    }


def main():
    # 1. Check Gahmar (ID 22)
    gahmar = Village.objects.get(pk=22)
    assets_g = find_village_raster_assets(gahmar, require_optical=False)
    s_dir_g = SHADOW_DIR / "village_22"

    unet_pred = rasterio.open(s_dir_g / "unet_dice_v1_predicted_lulc.tif").read(1)
    unet_prob = rasterio.open(s_dir_g / "unet_dice_v1_max_probability.tif").read(1)
    unet_unc = rasterio.open(s_dir_g / "unet_dice_v1_uncertainty.tif").read(1)
    unet_valid = rasterio.open(s_dir_g / "unet_dice_v1_valid_mask.tif").read(1)
    hgb_pred = rasterio.open(assets_g["rf_predicted"]).read(1) if "rf_predicted" in assets_g else rasterio.open(
        ROOT / "backend" / "media" / "satellite" / "worldcover" / "village_22" / "rf_predicted_lulc.tif"
    ).read(1)
    wc_ref = rasterio.open(assets_g["worldcover"]).read(1)
    ndvi = rasterio.open(assets_g["ndvi"]).read(1)
    ndwi = rasterio.open(assets_g["ndwi"]).read(1)

    # Save diagnostic PNGs for Gahmar
    Image.fromarray(colorize_categorical(unet_pred)).save(DIAG_DIR / "gahmar_unet_pred.png")
    Image.fromarray(colorize_categorical(hgb_pred)).save(DIAG_DIR / "gahmar_hgb_pred.png")
    Image.fromarray(colorize_categorical(wc_ref)).save(DIAG_DIR / "gahmar_worldcover_ref.png")
    Image.fromarray(colorize_continuous(ndvi, -0.2, 0.9, (140, 81, 10), (26, 150, 65))).save(DIAG_DIR / "gahmar_ndvi.png")
    Image.fromarray(colorize_continuous(ndwi, -0.8, 0.5, (166, 97, 26), (1, 133, 113))).save(DIAG_DIR / "gahmar_ndwi.png")
    Image.fromarray(colorize_continuous(unet_prob, 0.0, 1.0, (254, 240, 217), (179, 0, 0))).save(DIAG_DIR / "gahmar_unet_max_prob.png")
    Image.fromarray(colorize_continuous(unet_unc, 0.0, 1.0, (240, 249, 232), (8, 104, 172))).save(DIAG_DIR / "gahmar_unet_uncertainty.png")
    Image.fromarray((unet_valid * 255).astype(np.uint8)).save(DIAG_DIR / "gahmar_unet_valid_mask.png")

    # Patch-grid overlay on Gahmar U-Net prediction
    grid_img = Image.fromarray(colorize_categorical(unet_pred))
    draw = ImageDraw.Draw(grid_img)
    h, w = unet_pred.shape
    for x in range(0, w, 64):
        draw.line([(x, 0), (x, h - 1)], fill=(0, 0, 0), width=1)
    for y in range(0, h, 64):
        draw.line([(0, y), (w - 1, y)], fill=(0, 0, 0), width=1)
    grid_img.save(DIAG_DIR / "gahmar_unet_patch_grid_64x64.png")

    # Sentinel-2 RGB for Gahmar
    b04 = rasterio.open(SPEC_DIR / "village_22" / "bands" / "B04.tif").read(1).astype(np.float32)
    b03 = rasterio.open(SPEC_DIR / "village_22" / "bands" / "B03.tif").read(1).astype(np.float32)
    b02 = rasterio.open(SPEC_DIR / "village_22" / "bands" / "B02.tif").read(1).astype(np.float32)
    rgb = np.stack([b04, b03, b02], axis=-1)
    finite_rgb = rgb[np.isfinite(rgb)]
    hi = float(np.percentile(finite_rgb, 98)) if finite_rgb.size > 0 else 0.3
    lo = float(np.percentile(finite_rgb, 2)) if finite_rgb.size > 0 else 0.0
    rgb_u8 = np.clip((np.nan_to_num(rgb, nan=lo) - lo) / max(hi - lo, 1e-6) * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(rgb_u8).save(DIAG_DIR / "gahmar_s2_rgb.png")

    # 2. Compute 86 dev-site normalization stats vs zeros/ones
    dev_sites = load_86_dev_sites()
    ch_sum = np.zeros(41, dtype=np.float64)
    ch_sq = np.zeros(41, dtype=np.float64)
    ch_cnt = np.zeros(41, dtype=np.float64)
    for s in dev_sites:
        x = s["x41"]
        fin = np.isfinite(x)
        ch_sum += np.where(fin, x, 0.0).sum(axis=(1, 2))
        ch_sq += np.where(fin, x * x, 0.0).sum(axis=(1, 2))
        ch_cnt += fin.sum(axis=(1, 2))
    train_mean = (ch_sum / np.maximum(ch_cnt, 1.0)).astype(np.float32)
    train_std = np.sqrt(np.maximum((ch_sq / np.maximum(ch_cnt, 1.0)) - train_mean * train_mean, 1e-6)).astype(np.float32)

    feature_names_41 = (
        ["VV_db", "VH_db", "SAR_CR", "rel_elev", "tpi", "slope", "NDVI", "NDWI", "optical_valid"]
        + list(SPECTRAL_BAND_ORDER)
        + list(ADDITIONAL_INDEX_ORDER)
        + list(TEMPORAL_FEATURE_NAMES)
    )
    norm_comparison = [
        {
            "idx": i,
            "feature": feature_names_41[i],
            "train_mean": round(float(train_mean[i]), 4),
            "train_std": round(float(train_std[i]), 4),
            "shadow_inference_mean": 0.0,
            "shadow_inference_std": 1.0,
        }
        for i in range(41)
    ]

    # 3. Screen all 20 villages
    screening = []
    for v in Village.objects.all().order_by("id"):
        sd = SHADOW_DIR / f"village_{v.id}"
        u_pred = rasterio.open(sd / "unet_dice_v1_predicted_lulc.tif").read(1)
        u_prob = rasterio.open(sd / "unet_dice_v1_max_probability.tif").read(1)
        u_valid = rasterio.open(sd / "unet_dice_v1_valid_mask.tif").read(1)
        h_path = ROOT / "backend" / "media" / "satellite" / "worldcover" / f"village_{v.id}" / "rf_predicted_lulc.tif"
        h_pred = rasterio.open(h_path).read(1) if h_path.is_file() else None

        v_mask = u_valid > 0
        v_cnt = int(np.sum(v_mask))
        tot_cnt = int(u_valid.size)
        cls_pcts = {}
        for c in WORLDCOVER_CLASSES:
            cls_pcts[CLASS_NAMES[c]] = round(100.0 * float(np.sum((u_pred == c) & v_mask)) / max(v_cnt, 1), 2)
        dom_cls = max(cls_pcts.items(), key=lambda kv: kv[1])

        disc = patch_boundary_discontinuity(u_pred, u_valid, tile_size=64)
        hgb_agree = None
        if h_pred is not None:
            both_v = v_mask & (h_pred > 0)
            if np.any(both_v):
                hgb_agree = round(100.0 * float(np.mean(u_pred[both_v] == h_pred[both_v])), 2)

        probs_v = u_prob[v_mask & np.isfinite(u_prob)]
        screening.append({
            "village_id": v.id,
            "village_name": v.name,
            "state": v.state,
            "shape": list(u_pred.shape),
            "valid_coverage_pct": round(100.0 * v_cnt / max(tot_cnt, 1), 2),
            "dominant_class": dom_cls[0],
            "dominant_class_pct": dom_cls[1],
            "cropland_pct": cls_pcts.get("Cropland", 0.0),
            "built_up_pct": cls_pcts.get("Built-up", 0.0),
            "water_pct": cls_pcts.get("Permanent Water", cls_pcts.get("Water Bodies", 0.0)),
            "mean_max_prob": round(float(np.mean(probs_v)), 4) if probs_v.size else None,
            "hgb_agreement_pct": hgb_agree,
            "patch_discontinuity": disc,
        })

    report_data = {
        "gahmar_shape": list(unet_pred.shape),
        "gahmar_discontinuity": patch_boundary_discontinuity(unet_pred, unet_valid, tile_size=64),
        "class_mapping_verified": {
            "WORLDCOVER_CLASSES": WORLDCOVER_CLASSES,
            "WORLDCOVER_TO_SEG": WORLDCOVER_TO_SEG,
        },
        "normalization_mismatch_summary": norm_comparison[:15],
        "normalization_all_41_max_mean_abs": round(float(np.max(np.abs(train_mean))), 4),
        "all_20_screening": screening,
    }
    (OUT_DIR / "phase7_3b_r_audit_data.json").write_text(json.dumps(report_data, indent=2), encoding="utf-8")
    print("Audit complete. Saved diagnostics to", OUT_DIR)


if __name__ == "__main__":
    main()
