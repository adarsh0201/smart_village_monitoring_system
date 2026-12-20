"""
Phase 3 Model Reliability & Geographic Generalization Benchmark.

Evaluates terrain normalization (relative elevation, topographic position index),
SAR dual-pol cross-ratio (VH_db - VV_db), and alternative model families
(RandomForest, ExtraTrees, HistGradientBoosting) against the 7-feature baseline
on strict village-level geographic holdouts (Kothariya, Bhadla, Saifai, Atirajpur).
"""

import datetime
import json
import os
import sys

import joblib
import numpy as np
import rasterio
from scipy.ndimage import uniform_filter
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402
django.setup()

from villages.models import Village  # noqa: E402
from ml.train_random_forest import (  # noqa: E402
    CLOUD_SCL_CLASSES,
    LULC_CLASS_NAMES,
    build_optical_valid_mask,
    find_village_raster_assets,
    read_and_align_band,
)
from ml.train_multivillage import evaluate_predictions, sample_village_pixels  # noqa: E402

GENERALIZED_FEATURE_NAMES = [
    "VV_db",
    "VH_db",
    "SAR_CR",
    "RelElev",
    "TPI",
    "Slope",
    "NDVI",
    "NDWI",
    "OpticalValid",
]


def load_engineered_village_pixels(village):
    """
    Load 9 generalizable multi-modal features for a village:
    [VV_db, VH_db, SAR_CR, RelElev, TPI, Slope, NDVI, NDWI, OpticalValid].
    """
    assets = find_village_raster_assets(village, require_optical=False)
    has_opt = bool(assets["ndvi"] and assets["ndwi"] and assets["scl"])

    with rasterio.open(assets["vv"]) as f_vv, \
         rasterio.open(assets["vh"]) as f_vh, \
         rasterio.open(assets["elevation"]) as f_el, \
         rasterio.open(assets["slope"]) as f_sl, \
         rasterio.open(assets["worldcover"]) as f_wc:

        ref_shape = f_vv.shape
        ref_crs = f_vv.crs
        ref_transform = f_vv.transform

        vv = f_vv.read(1).astype(np.float32)
        vh = f_vh.read(1).astype(np.float32)
        elev = f_el.read(1).astype(np.float32)
        slope = f_sl.read(1).astype(np.float32)
        wc = f_wc.read(1).astype(np.uint8)

    if has_opt:
        with rasterio.open(assets["ndvi"]) as f_n, \
             rasterio.open(assets["ndwi"]) as f_w, \
             rasterio.open(assets["scl"]) as f_s:
            ndvi = read_and_align_band(f_n, ref_shape, ref_transform, ref_crs, is_categorical=False).astype(np.float32)
            ndwi = read_and_align_band(f_w, ref_shape, ref_transform, ref_crs, is_categorical=False).astype(np.float32)
            scl = read_and_align_band(f_s, ref_shape, ref_transform, ref_crs, is_categorical=True).astype(np.uint8)
    else:
        ndvi = np.full(ref_shape, np.nan, dtype=np.float32)
        ndwi = np.full(ref_shape, np.nan, dtype=np.float32)
        scl = np.zeros(ref_shape, dtype=np.uint8)

    valid_elev_mask = np.isfinite(elev) & (elev != -9999.0)
    village_elev_median = float(np.median(elev[valid_elev_mask])) if np.any(valid_elev_mask) else 0.0
    rel_elev = np.where(valid_elev_mask, elev - village_elev_median, np.nan).astype(np.float32)

    # Local 3x3 Topographic Position Index (TPI = elevation - local mean)
    elev_filled = np.where(valid_elev_mask, elev, village_elev_median).astype(np.float32)
    local_mean = uniform_filter(elev_filled, size=3, mode="nearest")
    tpi = np.where(valid_elev_mask, elev - local_mean, np.nan).astype(np.float32)

    sar_cr = np.where(
        np.isfinite(vv) & (vv != -9999.0) & np.isfinite(vh) & (vh != -9999.0),
        vh - vv,
        np.nan,
    ).astype(np.float32)

    opt_valid = build_optical_valid_mask(scl.flatten(), ndvi.flatten(), ndwi.flatten())
    ndvi_flat = ndvi.flatten()
    ndwi_flat = ndwi.flatten()
    ndvi_flat[~opt_valid] = np.nan
    ndwi_flat[~opt_valid] = np.nan

    vv_f = vv.flatten()
    vh_f = vh.flatten()
    sl_f = slope.flatten()
    wc_f = wc.flatten()
    re_f = rel_elev.flatten()
    tp_f = tpi.flatten()
    cr_f = sar_cr.flatten()

    valid_mask = (
        (wc_f != 0)
        & np.isfinite(re_f)
        & np.isfinite(tp_f)
        & np.isfinite(sl_f) & (sl_f != -9999.0)
        & np.isfinite(vv_f) & (vv_f != -9999.0)
        & np.isfinite(vh_f) & (vh_f != -9999.0)
        & np.isfinite(cr_f)
    )

    X = np.column_stack([
        vv_f, vh_f, cr_f, re_f, tp_f, sl_f, ndvi_flat, ndwi_flat, opt_valid.astype(np.float32)
    ])[valid_mask].astype(np.float32)
    y = wc_f[valid_mask].astype(np.uint8)
    return X, y


def impute_9feat(X, medians=None):
    out = np.asarray(X, dtype=np.float32).copy()
    if medians is None:
        medians = []
        for col in (6, 7):
            fin = out[:, col][np.isfinite(out[:, col])]
            medians.append(float(np.median(fin)) if fin.size else 0.0)
    med = np.asarray(medians, dtype=np.float32)
    for offset, col in enumerate((6, 7)):
        out[~np.isfinite(out[:, col]), col] = med[offset]
    return out, med.tolist()


def run_benchmark(holdout_names=("Kothariya", "Bhadla", "Saifai", "Atirajpur")):
    holdout_set = {n.lower() for n in holdout_names}
    X_tr_list, y_tr_list = [], []
    X_ho_list, y_ho_list = [], []
    ho_by_region = {"Rajasthan": [[], []], "Uttar Pradesh": [[], []]}
    train_names, ho_names = [], []

    for v in Village.objects.all().order_by("id"):
        X_v, y_v = load_engineered_village_pixels(v)
        if v.name.lower() in holdout_set:
            ho_names.append(v.name)
            X_ho_list.append(X_v)
            y_ho_list.append(y_v)
            if v.state in ho_by_region:
                ho_by_region[v.state][0].append(X_v)
                ho_by_region[v.state][1].append(y_v)
        else:
            train_names.append(v.name)
            Xs, ys = sample_village_pixels(X_v, y_v, max_samples=20000, random_state=42)
            X_tr_list.append(Xs)
            y_tr_list.append(ys)

    X_tr, med = impute_9feat(np.vstack(X_tr_list))
    y_tr = np.concatenate(y_tr_list)
    X_ho, _ = impute_9feat(np.vstack(X_ho_list), medians=med)
    y_ho = np.concatenate(y_ho_list)

    candidates = {
        "rf_9feat_generalized": RandomForestClassifier(
            n_estimators=120, max_depth=18, random_state=42, n_jobs=-1, class_weight="balanced"
        ),
        "extratrees_9feat": ExtraTreesClassifier(
            n_estimators=120, max_depth=18, random_state=42, n_jobs=-1, class_weight="balanced"
        ),
        "hist_gb_9feat": HistGradientBoostingClassifier(
            max_iter=150, max_depth=8, random_state=42, class_weight="balanced"
        ),
    }

    results = {}
    for name, clf in candidates.items():
        clf.fit(X_tr, y_tr)
        preds = clf.predict(X_ho)
        overall = evaluate_predictions(y_ho, preds)
        rj_X, _ = impute_9feat(np.vstack(ho_by_region["Rajasthan"][0]), medians=med)
        rj_y = np.concatenate(ho_by_region["Rajasthan"][1])
        up_X, _ = impute_9feat(np.vstack(ho_by_region["Uttar Pradesh"][0]), medians=med)
        up_y = np.concatenate(ho_by_region["Uttar Pradesh"][1])
        rj_eval = evaluate_predictions(rj_y, clf.predict(rj_X))
        up_eval = evaluate_predictions(up_y, clf.predict(up_X))

        results[name] = {
            "overall": overall,
            "rajasthan_holdout": {"accuracy": rj_eval["accuracy"], "macro_f1": rj_eval["macro_f1"], "weighted_f1": rj_eval["weighted_f1"]},
            "up_holdout": {"accuracy": up_eval["accuracy"], "macro_f1": up_eval["macro_f1"], "weighted_f1": up_eval["weighted_f1"]},
        }
        print(
            f"{name:22s} | Overall Acc={overall['accuracy']:.4f} MacroF1={overall['macro_f1']:.4f} WeightedF1={overall['weighted_f1']:.4f} | "
            f"RJ Acc={rj_eval['accuracy']:.4f} | UP Acc={up_eval['accuracy']:.4f}"
        )

    best_name = max(results.keys(), key=lambda k: (results[k]["overall"]["macro_f1"], results[k]["overall"]["accuracy"]))
    best_clf = candidates[best_name]
    best_eval = results[best_name]["overall"]

    # Check against existing 7-feat baseline (Acc 0.4357, MacroF1 0.2891)
    baseline_path = os.path.join(BACKEND_DIR, "ml", "models", "multivillage_validation_report.json")
    baseline_macro = 0.2891
    if os.path.isfile(baseline_path):
        with open(baseline_path, "r", encoding="utf-8") as bf:
            bdata = json.load(bf)
            baseline_macro = bdata["models_comparison"]["multivillage_on_holdout"]["macro_f1"]

    promoted = best_eval["macro_f1"] > baseline_macro
    model_dir = os.path.join(BACKEND_DIR, "ml", "models")
    trained_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    model_card = {
        "model_version": f"{best_name}_v2" if promoted else "multivillage_v1_7feat",
        "candidate_evaluated": best_name,
        "promoted_over_7feat_baseline": promoted,
        "baseline_7feat_macro_f1": baseline_macro,
        "feature_schema": GENERALIZED_FEATURE_NAMES,
        "label_source": "ESA WorldCover 10m (2021)",
        "training_villages": train_names,
        "validation_villages": ho_names,
        "validation_method": "Strict Village-Level Geographic Holdout (Zero Training Pixel Overlap)",
        "train_samples": int(len(y_tr)),
        "validation_samples": int(len(y_ho)),
        "metrics": {
            "accuracy": best_eval["accuracy"],
            "macro_f1": best_eval["macro_f1"],
            "weighted_f1": best_eval["weighted_f1"],
            "rajasthan_holdout": results[best_name]["rajasthan_holdout"],
            "up_holdout": results[best_name]["up_holdout"],
        },
        "all_candidates_comparison": {
            k: {
                "accuracy": v["overall"]["accuracy"],
                "macro_f1": v["overall"]["macro_f1"],
                "weighted_f1": v["overall"]["weighted_f1"],
                "rajasthan_holdout": v["rajasthan_holdout"],
                "up_holdout": v["up_holdout"],
            }
            for k, v in results.items()
        },
        "known_limitations": [
            "ESA WorldCover 2021 labels vs Oct-Dec 2026 Sentinel-2 imagery introduce seasonal/crop-rotation label drift.",
            "Grassland (30) and Bare/Sparse (60) exhibit spectral overlap in arid/semi-arid Rajasthan.",
            "Overall model accuracy is a validation aggregate and not individual pixel confidence.",
        ],
        "trained_at": trained_at,
    }

    card_path = os.path.join(model_dir, "model_card.json")
    with open(card_path, "w", encoding="utf-8") as cf:
        json.dump(model_card, cf, indent=2)

    # Save the generalized model artifact separately so 7-feat compatibility is never silently broken
    gen_path = os.path.join(model_dir, "rf_lulc_generalized_9feat.joblib")
    joblib.dump(
        {
            "model": best_clf,
            "model_version": f"{best_name}_v2",
            "feature_names": GENERALIZED_FEATURE_NAMES,
            "optical_imputation_medians": med,
            "cloud_mask_scl_classes": list(CLOUD_SCL_CLASSES),
            "classes": sorted([int(c) for c in np.unique(y_tr)]),
            "class_names": LULC_CLASS_NAMES,
            "accuracy": best_eval["accuracy"],
            "macro_f1": best_eval["macro_f1"],
            "weighted_f1": best_eval["weighted_f1"],
            "trained_at": trained_at,
        },
        gen_path,
    )
    print(f"Best candidate: {best_name} (MacroF1={best_eval['macro_f1']:.4f} vs baseline {baseline_macro:.4f}, improved={promoted})")
    print(f"Model card saved to: {card_path}")
    return model_card


if __name__ == "__main__":
    run_benchmark()
