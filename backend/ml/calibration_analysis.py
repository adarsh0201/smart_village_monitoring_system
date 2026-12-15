"""
Independent probability calibration & review-threshold analysis.

Protocol (no holdout leakage):
  1. 4-fold GroupKFold over the 16 TRAINING villages -> out-of-fold (OOF) probabilities.
     Each OOF probability comes from a model that never saw that village.
  2. Review threshold is SELECTED on OOF data only (smallest threshold whose accepted-pixel
     accuracy >= target, default 0.65).
  3. Promoted model (rf_lulc.joblib) is then EVALUATED once on the 4 untouched holdout
     villages: reliability diagram, multiclass Brier score, log loss, ECE, threshold trade-off.

Outputs: ml/reports/calibration_report.json, calibration_reliability_diagram.png

Usage (from backend/): python ml/calibration_analysis.py
"""

import json
import os
import sys

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from sklearn.ensemble import HistGradientBoostingClassifier  # noqa: E402
from sklearn.model_selection import GroupKFold  # noqa: E402

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django  # noqa: E402
django.setup()

from villages.models import Village  # noqa: E402
from ml.train_multivillage import sample_village_pixels  # noqa: E402
from ml.evaluate_models import impute_9feat, load_engineered_village_pixels  # noqa: E402

HOLDOUT = {"kothariya", "bhadla", "saifai", "atirajpur"}
REPORT_DIR = os.path.join(BACKEND_DIR, "ml", "reports")
N_BINS = 10
CANDIDATE_THRESHOLDS = [round(t, 2) for t in np.arange(0.30, 0.91, 0.05)]
TARGET_ACCEPTED_ACCURACY = 0.65


def proba_matrix(proba, model_classes, all_classes):
    """Re-index proba columns onto a fixed class list (classes absent from a fold get 0)."""
    out = np.zeros((proba.shape[0], len(all_classes)), dtype=np.float64)
    idx = {int(c): i for i, c in enumerate(all_classes)}
    for j, c in enumerate(model_classes):
        out[:, idx[int(c)]] = proba[:, j]
    return out


PROB_ROW_SUM_ATOL = 1e-4
INT64_MIN = -(2**63)
INT64_MAX = 2**63 - 1


def _validate_integral_element(item, name):
    import math

    if isinstance(item, (bool, np.bool_)):
        raise ValueError(f"{name} cannot contain boolean values.")
    if isinstance(item, (str, bytes)):
        raise ValueError(f"{name} cannot contain string values.")
    if isinstance(item, (int, np.integer)):
        iv = int(item)
        if iv < INT64_MIN or iv > INT64_MAX:
            raise ValueError(f"{name} contains integer outside signed int64 range: {iv}")
        return iv
    if isinstance(item, (float, np.floating)):
        fv = float(item)
        if not math.isfinite(fv) or fv != math.floor(fv):
            raise ValueError(f"{name} contains non-finite or non-integral value: {item!r}")
        if fv < float(INT64_MIN) or fv >= float(2**63):
            raise ValueError(f"{name} contains float outside signed int64 range: {item!r}")
        iv = int(fv)
        if float(iv) != fv:
            raise ValueError(f"{name} contains value not exactly representable in int64: {item!r}")
        return iv
    raise ValueError(f"{name} contains unsupported element type: {type(item).__name__}")


def _coerce_integral_1d(arr, name):
    if isinstance(arr, np.ndarray):
        if arr.ndim != 1 or arr.size == 0:
            raise ValueError(f"{name} must be a non-empty 1D array.")
        if np.issubdtype(arr.dtype, np.bool_):
            raise ValueError(f"{name} cannot contain boolean values.")
        if np.issubdtype(arr.dtype, np.str_) or np.issubdtype(arr.dtype, np.bytes_):
            raise ValueError(f"{name} cannot contain string values.")

        if np.issubdtype(arr.dtype, np.unsignedinteger):
            if int(arr.max()) > INT64_MAX:
                raise ValueError(f"{name} contains unsigned integers exceeding int64 range.")
            return arr.astype(np.int64)

        if np.issubdtype(arr.dtype, np.integer):
            if int(arr.min()) < INT64_MIN or int(arr.max()) > INT64_MAX:
                raise ValueError(f"{name} contains integers outside signed int64 range.")
            return arr.astype(np.int64, copy=False)

        if np.issubdtype(arr.dtype, np.floating):
            if not np.all(np.isfinite(arr)) or not np.all(arr == np.floor(arr)):
                raise ValueError(f"{name} contains non-finite or non-integral values.")
            if np.any(arr < float(INT64_MIN)) or np.any(arr >= float(2**63)):
                raise ValueError(f"{name} contains floating-point values outside signed int64 range.")
            out = arr.astype(np.int64)
            if not np.array_equal(out.astype(np.float64), arr):
                raise ValueError(f"{name} contains values not exactly representable in int64.")
            return out

        return np.array([_validate_integral_element(item, name) for item in arr.tolist()], dtype=np.int64)

    if isinstance(arr, (str, bytes, dict)):
        raise ValueError(f"{name} must be a non-empty 1D sequence or array.")
    try:
        seq = list(arr)
    except TypeError as exc:
        raise ValueError(f"{name} must be a non-empty 1D sequence or array.") from exc
    if len(seq) == 0:
        raise ValueError(f"{name} must be a non-empty 1D array.")
    return np.array([_validate_integral_element(item, name) for item in seq], dtype=np.int64)


def _validate_real_prob_element(item):
    import math

    if isinstance(item, (bool, np.bool_, str, bytes, complex, np.complexfloating)):
        raise ValueError(
            f"Probability matrix P contains unsupported element type: {type(item).__name__}"
        )
    if not isinstance(item, (int, float, np.integer, np.floating)):
        raise ValueError(
            f"Probability matrix P contains unsupported element type: {type(item).__name__}"
        )
    try:
        val = float(item)
    except OverflowError as exc:
        raise ValueError("Probability matrix P contains integer outside float64 range.") from exc
    if not math.isfinite(val):
        raise ValueError("Probability matrix P contains NaN or infinite values.")
    return val


def calibration_metrics(y, P, classes):
    classes_int = _coerce_integral_1d(classes, "classes")
    if len(set(classes_int.tolist())) != len(classes_int):
        raise ValueError(f"Duplicate class labels in classes: {classes_int.tolist()}")

    y_int = _coerce_integral_1d(y, "y")
    expected_shape = (len(y_int), len(classes_int))
    if isinstance(P, np.ndarray):
        if P.ndim != 2 or P.shape != expected_shape:
            raise ValueError(
                f"Incompatible probability matrix shape {P.shape}; expected {expected_shape}."
            )
        if np.issubdtype(P.dtype, np.bool_):
            raise ValueError("Probability matrix P cannot be boolean.")
        if np.issubdtype(P.dtype, np.str_) or np.issubdtype(P.dtype, np.bytes_):
            raise ValueError("Probability matrix P cannot contain string or byte values.")
        if np.issubdtype(P.dtype, np.complexfloating):
            raise ValueError("Probability matrix P cannot contain complex values.")
        if not (np.issubdtype(P.dtype, np.integer) or np.issubdtype(P.dtype, np.floating)):
            for item in P.flat:
                _validate_real_prob_element(item)
        P = P.astype(np.float64, copy=False)
    else:
        if isinstance(P, (str, bytes, dict)):
            raise ValueError(f"Probability matrix P must be a 2D sequence or array; expected {expected_shape}.")
        try:
            rows_raw = list(P)
        except TypeError as exc:
            raise ValueError(f"Probability matrix P must be a 2D sequence or array; expected {expected_shape}.") from exc
        if len(rows_raw) != expected_shape[0]:
            raise ValueError(
                f"Incompatible probability matrix row count {len(rows_raw)}; expected {expected_shape}."
            )
        validated_rows = []
        for row in rows_raw:
            if isinstance(row, np.ndarray):
                if row.ndim != 1 or row.shape[0] != expected_shape[1]:
                    raise ValueError(
                        f"Incompatible probability matrix row shape {row.shape}; expected ({expected_shape[1]},)."
                    )
                if np.issubdtype(row.dtype, np.bool_):
                    raise ValueError("Probability matrix P cannot be boolean.")
                if np.issubdtype(row.dtype, np.str_) or np.issubdtype(row.dtype, np.bytes_):
                    raise ValueError("Probability matrix P cannot contain string or byte values.")
                if np.issubdtype(row.dtype, np.complexfloating):
                    raise ValueError("Probability matrix P cannot contain complex values.")
                if not (np.issubdtype(row.dtype, np.integer) or np.issubdtype(row.dtype, np.floating)):
                    validated_rows.append([_validate_real_prob_element(item) for item in row.tolist()])
                else:
                    validated_rows.append(row.astype(np.float64, copy=False))
            else:
                if isinstance(row, (str, bytes, dict)):
                    raise ValueError(f"Probability matrix P rows must be 1D sequences of length {expected_shape[1]}.")
                try:
                    row_list = list(row)
                except TypeError as exc:
                    raise ValueError(f"Probability matrix P rows must be 1D sequences of length {expected_shape[1]}.") from exc
                if len(row_list) != expected_shape[1]:
                    raise ValueError(
                        f"Incompatible probability matrix row length {len(row_list)}; expected {expected_shape[1]}."
                    )
                validated_rows.append([_validate_real_prob_element(item) for item in row_list])
        P = np.array(validated_rows, dtype=np.float64)
    if not np.all(np.isfinite(P)):
        raise ValueError("Probability matrix P contains NaN or infinite values.")
    if np.any(P < 0.0) or np.any(P > 1.0):
        raise ValueError("Probability matrix P contains values outside [0, 1].")
    row_sums = P.sum(axis=1)
    if not np.allclose(row_sums, 1.0, atol=PROB_ROW_SUM_ATOL, rtol=0.0):
        raise ValueError(
            f"Probability matrix P rows must sum to 1.0 within atol={PROB_ROW_SUM_ATOL}."
        )

    n = len(y_int)
    idx = {int(c): i for i, c in enumerate(classes_int)}
    known = np.array([int(v) in idx for v in y_int], dtype=bool)
    if not np.all(known):
        unknown_vals = sorted({int(v) for v in y_int[~known]})
        raise ValueError(
            f"Unknown reference class labels encountered in calibration_metrics: {unknown_vals}"
        )

    Y = np.zeros_like(P)
    for r, v in enumerate(y_int):
        Y[r, idx[int(v)]] = 1.0
    brier = float(np.mean(np.sum((P - Y) ** 2, axis=1)))
    eps = 1e-15
    p_true = np.clip(np.sum(P * Y, axis=1), eps, 1.0)
    ll = float(-np.mean(np.log(p_true)))
    conf = P.max(axis=1)
    pred = classes_int[P.argmax(axis=1)]
    correct = (pred == y_int).astype(np.float64)
    edges = np.linspace(0, 1, N_BINS + 1)
    bins, ece = [], 0.0
    for b in range(N_BINS):
        lo, hi = edges[b], edges[b + 1]
        m = (conf >= lo) & ((conf <= hi) if b == N_BINS - 1 else (conf < hi))
        c = int(m.sum())
        if c:
            mc, ma = float(conf[m].mean()), float(correct[m].mean())
            ece += c / n * abs(ma - mc)
            bins.append({"bin": f"[{lo:.1f},{hi:.1f}{']' if b == N_BINS - 1 else ')'}", "count": c,
                         "mean_max_probability": round(mc, 4), "empirical_accuracy": round(ma, 4),
                         "gap_acc_minus_conf": round(ma - mc, 4)})
    tradeoff = {}
    for t in CANDIDATE_THRESHOLDS:
        acc_m = conf >= t
        tradeoff[f"{t:.2f}"] = {
            "accepted_fraction": round(float(acc_m.mean()), 4),
            "review_fraction": round(float(1 - acc_m.mean()), 4),
            "accepted_accuracy": round(float(correct[acc_m].mean()), 4) if acc_m.any() else None,
            "review_accuracy": round(float(correct[~acc_m].mean()), 4) if (~acc_m).any() else None,
        }
    return {"n": n, "unknown_label_pixels": int((~known).sum()),
            "accuracy": round(float(correct.mean()), 4),
            "brier_score_multiclass": round(brier, 4), "log_loss": round(ll, 4),
            "ece_10_equal_width_bins": round(float(ece), 4),
            "mean_max_probability": round(float(conf.mean()), 4),
            "reliability_bins": bins, "threshold_tradeoff": tradeoff}, conf, correct


def main():
    payload = joblib.load(os.path.join(BACKEND_DIR, "ml", "models", "rf_lulc.joblib"))
    model, med = payload["model"], payload["optical_imputation_medians"]
    classes = [int(c) for c in model.classes_]

    Xtr, ytr, gtr, Xho, yho = [], [], [], [], []
    gtr_ids, gho_ids = set(), set()
    for v in Village.objects.all().order_by("id"):
        X, y = load_engineered_village_pixels(v)
        if v.name.lower() in HOLDOUT:
            Xho.append(X); yho.append(y); gho_ids.add(v.id)
        else:
            Xs, ys = sample_village_pixels(X, y, max_samples=20000, random_state=42)
            Xtr.append(Xs); ytr.append(ys); gtr.append(np.full(len(ys), v.id)); gtr_ids.add(v.id)
    if not Xtr or not Xho:
        raise RuntimeError("Both training and holdout village datasets are required for calibration analysis.")
    split_overlap = gtr_ids & gho_ids
    if split_overlap:
        raise RuntimeError(f"Training and holdout village IDs overlap: {sorted(split_overlap)}")
    Xtr, ytr, gtr = np.vstack(Xtr), np.concatenate(ytr), np.concatenate(gtr)
    Xho, yho = np.vstack(Xho), np.concatenate(yho)

    # 1. OOF probabilities on training villages (independent of holdout)
    P_oof = np.zeros((len(ytr), len(classes)))
    for tr, va in GroupKFold(n_splits=4).split(Xtr, ytr, gtr):
        fold_overlap = set(gtr[tr].tolist()) & set(gtr[va].tolist())
        if fold_overlap:
            raise RuntimeError(f"GroupKFold village leakage detected in fold: {sorted(fold_overlap)}")
        Xa, fm = impute_9feat(Xtr[tr]); Xb, _ = impute_9feat(Xtr[va], medians=fm)
        clf = HistGradientBoostingClassifier(max_iter=150, max_depth=8, random_state=42,
                                             class_weight="balanced").fit(Xa, ytr[tr])
        P_oof[va] = proba_matrix(clf.predict_proba(Xb), clf.classes_, classes)
    oof, _, _ = calibration_metrics(ytr, P_oof, classes)

    # 2. Select threshold on OOF only
    chosen = next((float(t) for t, r in oof["threshold_tradeoff"].items()
                   if r["accepted_accuracy"] is not None and r["accepted_accuracy"] >= TARGET_ACCEPTED_ACCURACY),
                  None)

    # 3. Evaluate promoted model once on untouched holdout
    Xh, _ = impute_9feat(Xho, medians=med)
    P_ho = proba_matrix(model.predict_proba(Xh), model.classes_, classes)
    ho, conf_ho, corr_ho = calibration_metrics(yho, P_ho, classes)
    ho_at_chosen = ho["threshold_tradeoff"].get(f"{chosen:.2f}") if chosen is not None else None

    # 4. Reliability diagram
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.5), dpi=150)
    for ax, (name, res) in zip(axes, [("Out-of-fold (16 training villages, GroupKFold)", oof),
                                      ("Untouched holdout (4 villages)", ho)]):
        b = res["reliability_bins"]
        x = [r["mean_max_probability"] for r in b]; yv = [r["empirical_accuracy"] for r in b]
        ax.plot([0, 1], [0, 1], "--", color="grey", label="Perfect calibration")
        ax.plot(x, yv, "o-", color="#047857", label="Model")
        for xi, yi, r in zip(x, yv, b):
            ax.annotate(f"n={r['count']:,}", (xi, yi), fontsize=6, xytext=(3, -9), textcoords="offset points")
        if chosen is not None:
            ax.axvline(chosen, color="#b45309", ls=":", label=f"Review threshold {chosen:.2f} (OOF-selected)")
        ax.set(xlim=(0, 1), ylim=(0, 1), xlabel="Mean max class probability (uncalibrated)",
               ylabel="Observed agreement with ESA WorldCover 2021",
               title=f"{name}\nBrier={res['brier_score_multiclass']}  LogLoss={res['log_loss']}  ECE={res['ece_10_equal_width_bins']}")
        ax.legend(fontsize=7, loc="upper left"); ax.grid(alpha=0.3)
    fig.suptitle("Reliability diagram - hist_gb_9feat_v2 (probabilities are NOT verified accuracy)", fontsize=10)
    fig.tight_layout()
    png = os.path.join(REPORT_DIR, "calibration_reliability_diagram.png")
    fig.savefig(png, bbox_inches="tight"); plt.close(fig)

    report = {
        "model_version": payload.get("model_version"),
        "probability_source": "HistGradientBoostingClassifier.predict_proba (softmax over boosted logits); "
                              "no post-hoc calibrator applied.",
        "calibrated": False,
        "protocol": {
            "threshold_selection_data": "Out-of-fold predictions, 4-fold GroupKFold over 16 training villages",
            "evaluation_data": "4 untouched holdout villages (Kothariya, Bhadla, Saifai, Atirajpur)",
            "selection_rule": f"smallest threshold with OOF accepted-pixel accuracy >= {TARGET_ACCEPTED_ACCURACY}",
            "binning": f"{N_BINS} equal-width bins on max class probability",
            "reference_labels": "ESA WorldCover 2021 (model-derived, not field ground truth)",
        },
        "out_of_fold_training_villages": oof,
        "selected_review_threshold": chosen,
        "holdout": ho,
        "holdout_at_selected_threshold": ho_at_chosen,
        "interpretation": [
            "Max class probability is a model score. It is NOT verified per-pixel accuracy.",
            "Calibration quality is measured against ESA WorldCover 2021, itself a model product.",
            "Pixels are spatially autocorrelated; bin counts overstate effective sample size.",
        ],
        "artifacts": {"reliability_diagram_png": png},
    }
    with open(os.path.join(REPORT_DIR, "calibration_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    summary = {k: {kk: report[k][kk] for kk in ("n", "accuracy", "brier_score_multiclass", "log_loss",
                                                 "ece_10_equal_width_bins", "mean_max_probability")}
               for k in ("out_of_fold_training_villages", "holdout")}
    summary["selected_review_threshold"] = chosen
    summary["oof_at_threshold"] = oof["threshold_tradeoff"].get(f"{chosen:.2f}") if chosen else None
    summary["holdout_at_threshold"] = ho_at_chosen
    summary["holdout_bins"] = ho["reliability_bins"]
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
