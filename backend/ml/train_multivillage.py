"""
Multi-Village Pooled Random Forest Training & Geographic Holdout Validation.

Evaluates true geographic generalization across Indian agro-climatic regions
(Rajasthan arid/semi-arid/hills + Uttar Pradesh alluvial plains) using strict
village-level holdout (held-out villages contribute zero training pixels).

Compares:
  1. Legacy/Single-village baseline (Gahmar-only model) on held-out villages
  2. Pooled Multi-Village 7-Feature RF (SAR + DEM + Optical + OpticalValid)
  3. SAR-Only Fallback Mode (OpticalValid = 0, imputed optical medians)
"""

import datetime
import json
import os
import sys

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402
django.setup()

from django.conf import settings  # noqa: E402
from villages.models import Village  # noqa: E402
from ml.train_random_forest import (  # noqa: E402
    CLOUD_SCL_CLASSES,
    FEATURE_NAMES,
    LULC_CLASS_NAMES,
    impute_optical_features,
    load_pixel_dataset,
)


def sample_village_pixels(X, y, max_samples=25000, random_state=42):
    """Stratified per-village cap so large villages do not dominate pooled training."""
    if len(y) <= max_samples:
        return X, y
    rng = np.random.default_rng(random_state)
    indices = []
    unique_cls, counts = np.unique(y, return_counts=True)
    for cls, cnt in zip(unique_cls, counts):
        cls_idx = np.flatnonzero(y == cls)
        quota = max(1, int(round(cnt / len(y) * max_samples)))
        quota = min(quota, len(cls_idx))
        chosen = rng.choice(cls_idx, size=quota, replace=False)
        indices.append(chosen)
    sel = np.concatenate(indices)
    rng.shuffle(sel)
    return X[sel], y[sel]


def evaluate_predictions(y_true, y_pred):
    labels = sorted(list(np.unique(np.concatenate([y_true, y_pred]))))
    target_names = [f"{LULC_CLASS_NAMES.get(int(c), f'Class {c}')} ({c})" for c in labels]
    report_dict = classification_report(
        y_true, y_pred, labels=labels, target_names=target_names, output_dict=True, zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=labels).tolist()
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "labels": [int(c) for c in labels],
        "label_names": target_names,
        "confusion_matrix": cm,
        "classification_report": report_dict,
    }


def run_multivillage_training_and_validation(
    holdout_names=("Kothariya", "Bhadla", "Saifai", "Atirajpur"),
    max_samples_per_village=20000,
    n_estimators=120,
    max_depth=18,
    random_state=42,
):
    holdout_set = {n.lower() for n in holdout_names}
    train_villages = []
    holdout_villages = []
    skipped_villages = []

    X_train_parts, y_train_parts = [], []
    X_hold_parts, y_hold_parts = [], []
    village_profiles = []

    for v in Village.objects.all().order_by("id"):
        try:
            X_v, y_v, meta_v = load_pixel_dataset(v)
        except Exception as exc:
            skipped_villages.append({"id": v.id, "name": v.name, "reason": str(exc)})
            continue

        # Exclude villages with 0% valid optical coverage from optical+SAR training
        opt_cov = meta_v.get("optical_valid_fraction", 0.0)
        uniq, cnts = np.unique(y_v, return_counts=True)
        class_dist = {int(c): int(n) for c, n in zip(uniq, cnts)}
        profile = {
            "id": v.id,
            "name": v.name,
            "state": v.state,
            "district": v.district,
            "valid_labeled_cells": int(len(y_v)),
            "optical_valid_pct": round(opt_cov * 100.0, 2),
            "elev_mean_m": round(float(np.mean(X_v[:, 2])), 2),
            "ndvi_valid_mean": round(float(np.nanmean(X_v[:, 4])), 4) if np.any(np.isfinite(X_v[:, 4])) else None,
            "class_distribution": class_dist,
        }

        if v.name.lower() in holdout_set:
            profile["split"] = "holdout"
            holdout_villages.append(v.name)
            X_hold_parts.append(X_v)
            y_hold_parts.append(y_v)
        else:
            if opt_cov < 0.05:
                profile["split"] = "skipped_low_optical"
                skipped_villages.append({"id": v.id, "name": v.name, "reason": f"Low optical coverage ({opt_cov:.1%})"})
                continue
            profile["split"] = "train"
            train_villages.append(v.name)
            Xs, ys = sample_village_pixels(X_v, y_v, max_samples=max_samples_per_village, random_state=random_state)
            X_train_parts.append(Xs)
            y_train_parts.append(ys)

        village_profiles.append(profile)

    if not X_train_parts or not X_hold_parts:
        raise RuntimeError(
            f"Insufficient villages for multi-village holdout validation: "
            f"train={len(X_train_parts)}, holdout={len(X_hold_parts)}"
        )

    X_train_raw = np.vstack(X_train_parts)
    y_train = np.concatenate(y_train_parts)
    X_hold_raw = np.vstack(X_hold_parts)
    y_hold = np.concatenate(y_hold_parts)

    # Fit imputer strictly on training villages
    X_train, train_medians = impute_optical_features(X_train_raw)
    X_hold_opt, _ = impute_optical_features(X_hold_raw, medians=train_medians)

    # SAR-only simulation on holdout villages (mask optical features -> OpticalValid=0)
    X_hold_sar_raw = X_hold_raw.copy()
    X_hold_sar_raw[:, 4] = np.nan
    X_hold_sar_raw[:, 5] = np.nan
    X_hold_sar_raw[:, 6] = 0.0
    X_hold_sar, _ = impute_optical_features(X_hold_sar_raw, medians=train_medians)

    # Train pooled multi-village Random Forest
    rf_multi = RandomForestClassifier(
        n_estimators=n_estimators,
        max_depth=max_depth,
        random_state=random_state,
        n_jobs=-1,
        class_weight="balanced",
    )
    rf_multi.fit(X_train, y_train)

    eval_multi_holdout = evaluate_predictions(y_hold, rf_multi.predict(X_hold_opt))
    eval_sar_only_holdout = evaluate_predictions(y_hold, rf_multi.predict(X_hold_sar))

    # Compare against existing Gahmar-only model if present
    model_dir = os.path.join(BACKEND_DIR, "ml", "models")
    existing_model_path = os.path.join(model_dir, "rf_lulc.joblib")
    eval_gahmar_only = None
    if os.path.isfile(existing_model_path):
        old_payload = joblib.load(existing_model_path)
        if old_payload.get("feature_names") == FEATURE_NAMES:
            old_medians = old_payload.get("optical_imputation_medians")
            X_hold_old, _ = impute_optical_features(X_hold_raw, medians=old_medians)
            eval_gahmar_only = evaluate_predictions(y_hold, old_payload["model"].predict(X_hold_old))

    importances = {
        name: round(float(imp), 4)
        for name, imp in zip(FEATURE_NAMES, rf_multi.feature_importances_)
    }
    sorted_importances = dict(sorted(importances.items(), key=lambda kv: kv[1], reverse=True))
    trained_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    unique_labels = sorted([int(c) for c in np.unique(y_train)])

    # Save multi-village model as primary rf_lulc.joblib if it outperforms Gahmar-only on geographic holdout
    promote_model = True
    if eval_gahmar_only and eval_multi_holdout["macro_f1"] < eval_gahmar_only["macro_f1"]:
        promote_model = False

    multi_path = os.path.join(model_dir, "rf_lulc_multivillage.joblib")
    payload = {
        "model": rf_multi,
        "model_version": "multivillage_v1_7feat",
        "feature_names": FEATURE_NAMES,
        "optical_imputation_medians": train_medians,
        "cloud_mask_scl_classes": list(CLOUD_SCL_CLASSES),
        "classes": unique_labels,
        "class_names": LULC_CLASS_NAMES,
        "accuracy": eval_multi_holdout["accuracy"],
        "macro_f1": eval_multi_holdout["macro_f1"],
        "weighted_f1": eval_multi_holdout["weighted_f1"],
        "sar_only_holdout_accuracy": eval_sar_only_holdout["accuracy"],
        "sar_only_holdout_macro_f1": eval_sar_only_holdout["macro_f1"],
        "feature_importances": sorted_importances,
        "train_villages": train_villages,
        "holdout_villages": holdout_villages,
        "n_samples": int(len(y_train) + len(y_hold)),
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_hold)),
        "trained_at": trained_at,
    }
    joblib.dump(payload, multi_path)

    if promote_model:
        joblib.dump(payload, existing_model_path)
        meta_json_path = os.path.join(model_dir, "rf_lulc_metadata.json")
        with open(meta_json_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "model_version": "multivillage_v1_7feat",
                    "accuracy": eval_multi_holdout["accuracy"],
                    "macro_f1": eval_multi_holdout["macro_f1"],
                    "weighted_f1": eval_multi_holdout["weighted_f1"],
                    "sar_only_holdout_accuracy": eval_sar_only_holdout["accuracy"],
                    "sar_only_holdout_macro_f1": eval_sar_only_holdout["macro_f1"],
                    "feature_importances": sorted_importances,
                    "feature_names": FEATURE_NAMES,
                    "optical_imputation_medians": train_medians,
                    "cloud_mask_scl_classes": list(CLOUD_SCL_CLASSES),
                    "train_villages": train_villages,
                    "holdout_villages": holdout_villages,
                    "train_samples": int(len(y_train)),
                    "test_samples": int(len(y_hold)),
                    "classes_present": {int(c): LULC_CLASS_NAMES.get(int(c), f"Class {c}") for c in unique_labels},
                    "classification_report": eval_multi_holdout["classification_report"],
                    "trained_at": trained_at,
                },
                f,
                indent=2,
            )

    report = {
        "promoted_to_production": promote_model,
        "train_villages": train_villages,
        "holdout_villages": holdout_villages,
        "skipped_villages": skipped_villages,
        "train_samples": int(len(y_train)),
        "holdout_samples": int(len(y_hold)),
        "feature_importances": sorted_importances,
        "optical_imputation_medians": train_medians,
        "village_profiles": village_profiles,
        "models_comparison": {
            "gahmar_only_on_holdout": eval_gahmar_only,
            "multivillage_on_holdout": eval_multi_holdout,
            "multivillage_sar_only_on_holdout": eval_sar_only_holdout,
        },
        "trained_at": trained_at,
    }
    report_path = os.path.join(model_dir, "multivillage_validation_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print("=" * 75)
    print("MULTI-VILLAGE GEOGRAPHIC HOLDOUT VALIDATION SUMMARY")
    print("=" * 75)
    print(f"Train villages ({len(train_villages)}): {', '.join(train_villages)}")
    print(f"Holdout villages ({len(holdout_villages)}): {', '.join(holdout_villages)}")
    print(f"Train samples: {len(y_train):,} | Holdout samples: {len(y_hold):,}")
    if eval_gahmar_only:
        print(f"Gahmar-Only on Holdout     -> Acc: {eval_gahmar_only['accuracy']:.4f} | Macro F1: {eval_gahmar_only['macro_f1']:.4f} | Weighted F1: {eval_gahmar_only['weighted_f1']:.4f}")
    print(f"Multi-Village on Holdout   -> Acc: {eval_multi_holdout['accuracy']:.4f} | Macro F1: {eval_multi_holdout['macro_f1']:.4f} | Weighted F1: {eval_multi_holdout['weighted_f1']:.4f}")
    print(f"SAR-Only Mode on Holdout   -> Acc: {eval_sar_only_holdout['accuracy']:.4f} | Macro F1: {eval_sar_only_holdout['macro_f1']:.4f} | Weighted F1: {eval_sar_only_holdout['weighted_f1']:.4f}")
    print(f"Promoted to rf_lulc.joblib: {promote_model}")
    print(f"Report saved to: {report_path}")
    return report


if __name__ == "__main__":
    run_multivillage_training_and_validation()
