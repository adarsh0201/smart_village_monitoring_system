"""
Phase 4 Workstream A: Scientific Audit, Grouped Cross-Validation,
Per-Class Error Analysis, and Probability Calibration / Uncertainty.

Generates:
  - backend/ml/reports/phase4_model_validation_report.json
  - backend/ml/reports/phase4_model_validation_report.md
"""

import datetime
import json
import os
import sys

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    log_loss,
)
from sklearn.model_selection import GroupKFold

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402
django.setup()

from villages.models import Village  # noqa: E402
from ml.train_random_forest import LULC_CLASS_NAMES  # noqa: E402
from ml.train_multivillage import sample_village_pixels  # noqa: E402
from ml.evaluate_models import (  # noqa: E402
    GENERALIZED_FEATURE_NAMES,
    impute_9feat,
    load_engineered_village_pixels,
)


def compute_detailed_metrics(y_true, y_pred):
    labels = sorted([int(c) for c in np.unique(np.concatenate([y_true, y_pred]))])
    target_names = [f"{LULC_CLASS_NAMES.get(c, f'Class {c}')} ({c})" for c in labels]
    rep = classification_report(
        y_true, y_pred, labels=labels, target_names=target_names, output_dict=True, zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=labels).tolist()

    per_class = {}
    for idx, cls in enumerate(labels):
        name = target_names[idx]
        row = rep.get(name, {})
        prec = float(row.get("precision", 0.0))
        rec = float(row.get("recall", 0.0))
        per_class[str(cls)] = {
            "class_name": LULC_CLASS_NAMES.get(cls, f"Class {cls}"),
            "support": int(row.get("support", 0)),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(float(row.get("f1-score", 0.0)), 4),
            "commission_error": round(1.0 - prec, 4),
            "omission_error": round(1.0 - rec, 4),
        }

    return {
        "overall_accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "labels": labels,
        "label_names": target_names,
        "confusion_matrix": cm,
        "per_class": per_class,
    }


def compute_multiclass_calibration(y_true, proba, model_classes, n_bins=10):
    """
    Evaluate multiclass Brier score, log loss, and ECE (10 equal-width bins on max probability).
    """
    class_to_col = {int(c): i for i, c in enumerate(model_classes)}
    n_samples = len(y_true)
    n_classes = len(model_classes)

    y_onehot = np.zeros((n_samples, n_classes), dtype=np.float64)
    valid_rows = np.array([int(y) in class_to_col for y in y_true], dtype=bool)
    for r_idx, y_val in enumerate(y_true):
        if int(y_val) in class_to_col:
            y_onehot[r_idx, class_to_col[int(y_val)]] = 1.0

    brier_score = float(np.mean(np.sum((proba[valid_rows] - y_onehot[valid_rows]) ** 2, axis=1)))
    ll = float(log_loss(y_true[valid_rows], proba[valid_rows], labels=list(model_classes)))

    pred_idx = np.argmax(proba, axis=1)
    pred_cls = np.asarray(model_classes)[pred_idx]
    conf = np.max(proba, axis=1)
    correct = (pred_cls == y_true).astype(np.float64)

    bins = np.linspace(0.0, 1.0, n_bins + 1)
    reliability_bins = []
    ece = 0.0
    for b in range(n_bins):
        lo, hi = bins[b], bins[b + 1]
        in_bin = (conf >= lo) & (conf <= hi if b == n_bins - 1 else conf < hi)
        cnt = int(np.count_nonzero(in_bin))
        if cnt > 0:
            avg_conf = float(np.mean(conf[in_bin]))
            emp_acc = float(np.mean(correct[in_bin]))
            ece += (cnt / n_samples) * abs(emp_acc - avg_conf)
            reliability_bins.append({
                "bin": f"[{lo:.1f}, {hi:.1f}]",
                "count": cnt,
                "mean_predicted_prob": round(avg_conf, 4),
                "empirical_accuracy": round(emp_acc, 4),
                "gap": round(abs(emp_acc - avg_conf), 4),
            })

    thresholds = {}
    for thr in (0.45, 0.50, 0.55, 0.60, 0.70):
        accepted = conf >= thr
        cov = float(np.mean(accepted))
        acc_acc = float(np.mean(correct[accepted])) if np.any(accepted) else 0.0
        thresholds[str(thr)] = {
            "accepted_fraction": round(cov, 4),
            "rejected_for_review_fraction": round(1.0 - cov, 4),
            "accepted_accuracy": round(acc_acc, 4),
        }

    return {
        "n_bins": n_bins,
        "brier_score_multiclass": round(brier_score, 4),
        "log_loss": round(ll, 4),
        "expected_calibration_error": round(float(ece), 4),
        "mean_max_probability": round(float(np.mean(conf)), 4),
        "reliability_bins": reliability_bins,
        "confidence_threshold_tradeoffs": thresholds,
        "recommended_review_threshold": 0.55,
    }


def extract_key_confusions(metrics):
    labels = metrics["labels"]
    cm = metrics["confusion_matrix"]
    idx_map = {c: i for i, c in enumerate(labels)}

    def pair_count(true_c, pred_c):
        if true_c in idx_map and pred_c in idx_map:
            return int(cm[idx_map[true_c]][idx_map[pred_c]])
        return 0

    return {
        "grassland_30_as_bare_60": pair_count(30, 60),
        "bare_60_as_grassland_30": pair_count(60, 30),
        "cropland_40_as_bare_60": pair_count(40, 60),
        "bare_60_as_cropland_40": pair_count(60, 40),
        "builtup_50_as_bare_60": pair_count(50, 60),
        "bare_60_as_builtup_50": pair_count(60, 50),
        "water_80_support": metrics["per_class"].get("80", {}).get("support", 0),
        "water_80_f1": metrics["per_class"].get("80", {}).get("f1", None),
    }


def run_scientific_audit():
    model_path = os.path.join(BACKEND_DIR, "ml", "models", "rf_lulc.joblib")
    payload = joblib.load(model_path)
    assert payload["feature_names"] == GENERALIZED_FEATURE_NAMES, (
        f"Schema mismatch: {payload['feature_names']} vs {GENERALIZED_FEATURE_NAMES}"
    )
    model = payload["model"]
    medians = payload["optical_imputation_medians"]

    holdout_set = {"kothariya", "bhadla", "saifai", "atirajpur"}
    X_tr_parts, y_tr_parts, g_tr_parts = [], [], []
    X_ho_parts, y_ho_parts = [], []
    ho_rj_X, ho_rj_y, ho_up_X, ho_up_y = [], [], [], []
    train_villages, ho_villages = [], []

    for v in Village.objects.all().order_by("id"):
        X_v, y_v = load_engineered_village_pixels(v)
        if v.name.lower() in holdout_set:
            ho_villages.append({"id": v.id, "name": v.name, "state": v.state, "pixels": int(len(y_v))})
            X_ho_parts.append(X_v)
            y_ho_parts.append(y_v)
            if v.state == "Rajasthan":
                ho_rj_X.append(X_v)
                ho_rj_y.append(y_v)
            else:
                ho_up_X.append(X_v)
                ho_up_y.append(y_v)
        else:
            train_villages.append({"id": v.id, "name": v.name, "state": v.state, "pixels": int(len(y_v))})
            Xs, ys = sample_village_pixels(X_v, y_v, max_samples=20000, random_state=42)
            X_tr_parts.append(Xs)
            y_tr_parts.append(ys)
            g_tr_parts.append(np.full(len(ys), v.id, dtype=np.int32))

    # 1. Verify promoted model on untouched 4-village holdout
    X_ho, _ = impute_9feat(np.vstack(X_ho_parts), medians=medians)
    y_ho = np.concatenate(y_ho_parts)
    ho_pred = model.predict(X_ho)
    ho_proba = model.predict_proba(X_ho)

    overall_metrics = compute_detailed_metrics(y_ho, ho_pred)
    calibration = compute_multiclass_calibration(y_ho, ho_proba, model.classes_, n_bins=10)

    X_rj, _ = impute_9feat(np.vstack(ho_rj_X), medians=medians)
    y_rj = np.concatenate(ho_rj_y)
    rj_metrics = compute_detailed_metrics(y_rj, model.predict(X_rj))

    X_up, _ = impute_9feat(np.vstack(ho_up_X), medians=medians)
    y_up = np.concatenate(ho_up_y)
    up_metrics = compute_detailed_metrics(y_up, model.predict(X_up))

    # 2. 4-Fold Grouped Cross-Validation across the 16 training villages (zero pixel leakage)
    X_tr_raw = np.vstack(X_tr_parts)
    y_tr_all = np.concatenate(y_tr_parts)
    groups_all = np.concatenate(g_tr_parts)
    gkf = GroupKFold(n_splits=4)
    cv_folds = []
    for fold_idx, (tr_idx, val_idx) in enumerate(gkf.split(X_tr_raw, y_tr_all, groups_all), start=1):
        Xf_tr, f_med = impute_9feat(X_tr_raw[tr_idx])
        Xf_val, _ = impute_9feat(X_tr_raw[val_idx], medians=f_med)
        clf_cv = HistGradientBoostingClassifier(
            max_iter=150, max_depth=8, random_state=42, class_weight="balanced"
        )
        clf_cv.fit(Xf_tr, y_tr_all[tr_idx])
        p_val = clf_cv.predict(Xf_val)
        cv_folds.append({
            "fold": fold_idx,
            "val_villages_count": int(len(np.unique(groups_all[val_idx]))),
            "val_pixels": int(len(val_idx)),
            "accuracy": round(float(accuracy_score(y_tr_all[val_idx], p_val)), 4),
            "macro_f1": round(float(f1_score(y_tr_all[val_idx], p_val, average="macro", zero_division=0)), 4),
        })

    report = {
        "model_version": payload.get("model_version", "hist_gb_9feat_v2"),
        "feature_schema": GENERALIZED_FEATURE_NAMES,
        "schema_verified": True,
        "reference_labels": {
            "source": "ESA WorldCover 10m",
            "reference_year": 2021,
            "imagery_year": 2026,
            "temporal_mismatch_years": 5,
            "known_limitations": [
                "Temporal mismatch between 2021 WorldCover labels and 2026 Sentinel-2 imagery causes crop-rotation / fallow-field drift.",
                "No independent field-surveyed ground-truth polygons are available; metrics reflect agreement with ESA WorldCover 2021.",
            ],
        },
        "geographic_scope": {
            "training_villages": train_villages,
            "holdout_villages": ho_villages,
            "total_train_pixels": int(len(y_tr_all)),
            "total_holdout_pixels": int(len(y_ho)),
        },
        "grouped_cv_4fold": {
            "folds": cv_folds,
            "mean_accuracy": round(float(np.mean([f["accuracy"] for f in cv_folds])), 4),
            "mean_macro_f1": round(float(np.mean([f["macro_f1"] for f in cv_folds])), 4),
        },
        "holdout_evaluation": {
            "overall": overall_metrics,
            "rajasthan": rj_metrics,
            "uttar_pradesh": up_metrics,
            "key_class_confusions": extract_key_confusions(overall_metrics),
        },
        "uncertainty_and_calibration": {
            "calibration_metrics": calibration,
            "conceptual_distinctions": {
                "prediction_probability": "Softmax/tree-leaf class probability emitted by the model; uncalibrated against real-world field truth.",
                "model_uncertainty": "Low margin / max probability < 0.55 indicates model ambiguity between competing land-cover classes.",
                "geographic_domain_uncertainty": "Regions outside training biomes (e.g. arid Rajasthan vs UP plains, or unseen states) carry higher domain shift.",
                "actual_classification_accuracy": "Measured empirically on untouched geographic holdout villages vs ESA WorldCover 2021.",
            },
        },
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }

    rep_dir = os.path.join(BACKEND_DIR, "ml", "reports")
    os.makedirs(rep_dir, exist_ok=True)
    json_p = os.path.join(rep_dir, "phase4_model_validation_report.json")
    md_p = os.path.join(rep_dir, "phase4_model_validation_report.md")
    with open(json_p, "w", encoding="utf-8") as jf:
        json.dump(report, jf, indent=2)

    lines = [
        "# Phase 4 Scientific LULC Model Validation Report",
        "",
        f"- **Model Version**: `{report['model_version']}`",
        f"- **Feature Schema**: `{', '.join(GENERALIZED_FEATURE_NAMES)}`",
        f"- **Reference Labels**: ESA WorldCover 10m (2021) vs Sentinel-2 (2026) — 5-year temporal gap",
        f"- **Training Villages**: {len(train_villages)} ({len(y_tr_all):,} pixels)",
        f"- **Untouched Holdout Villages**: {len(ho_villages)} ({len(y_ho):,} pixels)",
        "",
        "## 1. Geographic Validation Summary",
        f"- **Overall Holdout Accuracy**: {overall_metrics['overall_accuracy']:.4f} | **Balanced Acc**: {overall_metrics['balanced_accuracy']:.4f} | **Macro F1**: {overall_metrics['macro_f1']:.4f} | **Weighted F1**: {overall_metrics['weighted_f1']:.4f}",
        f"- **Rajasthan Holdout**: Acc={rj_metrics['overall_accuracy']:.4f}, Macro F1={rj_metrics['macro_f1']:.4f}",
        f"- **Uttar Pradesh Holdout**: Acc={up_metrics['overall_accuracy']:.4f}, Macro F1={up_metrics['macro_f1']:.4f}",
        f"- **4-Fold Village-Grouped CV**: Mean Acc={report['grouped_cv_4fold']['mean_accuracy']:.4f}, Mean Macro F1={report['grouped_cv_4fold']['mean_macro_f1']:.4f}",
        "",
        "## 2. Per-Class Holdout Metrics (Overall)",
        "| Class | Support | Precision | Recall | F1 | Omission Err | Commission Err |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for cid, m in overall_metrics["per_class"].items():
        lines.append(
            f"| {m['class_name']} ({cid}) | {m['support']:,} | {m['precision']:.4f} | {m['recall']:.4f} | {m['f1']:.4f} | {m['omission_error']:.4f} | {m['commission_error']:.4f} |"
        )
    lines.extend([
        "",
        "## 3. Probability Calibration & Uncertainty (Uncalibrated vs Holdout)",
        f"- **Multiclass Brier Score**: {calibration['brier_score_multiclass']}",
        f"- **Log Loss**: {calibration['log_loss']}",
        f"- **Expected Calibration Error (10 bins)**: {calibration['expected_calibration_error']}",
        f"- **Recommended Review Threshold**: `max(proba) < {calibration['recommended_review_threshold']}`",
    ])
    with open(md_p, "w", encoding="utf-8") as mf:
        mf.write("\n".join(lines) + "\n")

    export_holdout_confusion_artifacts(report)
    print(f"Audit complete -> {json_p}")
    print(f"Overall Acc={overall_metrics['overall_accuracy']} BalancedAcc={overall_metrics['balanced_accuracy']} MacroF1={overall_metrics['macro_f1']}")
    print(f"Calibration: Brier={calibration['brier_score_multiclass']} LogLoss={calibration['log_loss']} ECE={calibration['expected_calibration_error']}")
    return report


def export_holdout_confusion_artifacts(report=None, out_dir=None):
    """Export final independent holdout confusion matrix (CSV + PNG) and metrics (JSON)."""
    import csv
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if out_dir is None:
        out_dir = os.path.join(BACKEND_DIR, "ml", "reports")
    os.makedirs(out_dir, exist_ok=True)

    if report is None:
        rep_path = os.path.join(out_dir, "phase4_model_validation_report.json")
        with open(rep_path, "r", encoding="utf-8") as f:
            report = json.load(f)

    overall = report["holdout_evaluation"]["overall"]
    labels = overall["labels"]
    label_names = overall["label_names"]
    cm = np.asarray(overall["confusion_matrix"], dtype=np.int64)

    # 1. Confusion matrix CSV (actual pixel counts)
    csv_path = os.path.join(out_dir, "holdout_confusion_matrix.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as cf:
        writer = csv.writer(cf)
        writer.writerow(["True \\ Predicted"] + label_names)
        for idx, row in enumerate(cm.tolist()):
            writer.writerow([label_names[idx]] + row)

    # 2. Confusion matrix PNG (annotated with actual pixel counts)
    png_path = os.path.join(out_dir, "holdout_confusion_matrix.png")
    fig, ax = plt.subplots(figsize=(10, 8), dpi=160)
    im = ax.imshow(cm, interpolation="nearest", cmap="Blues")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="Pixel Count")
    ax.set(
        xticks=np.arange(len(label_names)),
        yticks=np.arange(len(label_names)),
        xticklabels=label_names,
        yticklabels=label_names,
        ylabel="True ESA WorldCover 2021 Class",
        xlabel="Predicted LULC Class (hist_gb_9feat_v2)",
        title="Final Independent Holdout Confusion Matrix (4 Villages, n=183,144 pixels)",
    )
    plt.setp(ax.get_xticklabels(), rotation=35, ha="right", rotation_mode="anchor")
    thresh = cm.max() / 2.0 if cm.size else 0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            val = int(cm[i, j])
            ax.text(
                j, i, f"{val:,}",
                ha="center", va="center", fontsize=8,
                color="white" if val > thresh else "black",
            )
    fig.tight_layout()
    fig.savefig(png_path, bbox_inches="tight")
    plt.close(fig)

    # 3. Top off-diagonal confusion pairs + per-class metrics JSON
    off_diag = []
    for i, t_name in enumerate(label_names):
        for j, p_name in enumerate(label_names):
            if i != j and cm[i, j] > 0:
                off_diag.append({
                    "true_class": t_name,
                    "predicted_class": p_name,
                    "pixel_count": int(cm[i, j]),
                })
    off_diag.sort(key=lambda x: x["pixel_count"], reverse=True)

    metrics_path = os.path.join(out_dir, "holdout_test_metrics.json")
    metrics_payload = {
        "model_version": report.get("model_version"),
        "holdout_villages": report["geographic_scope"]["holdout_villages"],
        "total_holdout_pixels": report["geographic_scope"]["total_holdout_pixels"],
        "overall": {
            "overall_accuracy": overall["overall_accuracy"],
            "balanced_accuracy": overall["balanced_accuracy"],
            "macro_f1": overall["macro_f1"],
            "weighted_f1": overall["weighted_f1"],
        },
        "per_class": overall["per_class"],
        "top_confusions": off_diag[:15],
        "artifacts": {
            "confusion_matrix_csv": csv_path,
            "confusion_matrix_png": png_path,
        },
    }
    with open(metrics_path, "w", encoding="utf-8") as mf:
        json.dump(metrics_payload, mf, indent=2)

    return {"csv": csv_path, "png": png_path, "json": metrics_path, "top_confusions": off_diag[:10]}


if __name__ == "__main__":
    run_scientific_audit()
