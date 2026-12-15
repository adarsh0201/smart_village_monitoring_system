"""
Export separate Rajasthan / Uttar Pradesh holdout evaluation reports
(CSV + PNG confusion matrix, JSON metrics, Markdown summary) from
ml/reports/phase4_model_validation_report.json.

Usage (from backend/):  python ml/regional_reports.py
"""

import csv
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPORT_DIR = os.path.join(BACKEND_DIR, "ml", "reports")
REGIONS = {"rajasthan": "Rajasthan", "uttar_pradesh": "Uttar Pradesh"}


INT64_MIN = -(2**63)
INT64_MAX = int(np.iinfo(np.int64).max)


def _validate_integral_label_element(c):
    import math

    if isinstance(c, (bool, np.bool_)):
        raise ValueError(f"Class label cannot be boolean: {c!r}")
    if isinstance(c, (str, bytes)):
        raise ValueError(f"Class label cannot be string or bytes: {c!r}")
    if isinstance(c, (int, np.integer)):
        iv = int(c)
        if iv < INT64_MIN or iv > INT64_MAX:
            raise ValueError(f"Class label out of signed int64 range: {iv}")
        return iv
    if isinstance(c, (float, np.floating)):
        fv = float(c)
        if not math.isfinite(fv) or fv != math.floor(fv):
            raise ValueError(f"Non-integral class label: {c!r}")
        if fv < float(INT64_MIN) or fv >= float(2**63) or float(int(fv)) != fv:
            raise ValueError(f"Class label out of signed int64 range: {c!r}")
        return int(fv)
    raise ValueError(f"Unsupported non-integral class label type: {type(c).__name__}")


def _validate_integral_labels(labels):
    if isinstance(labels, np.ndarray):
        if labels.ndim != 1 or labels.size == 0:
            raise ValueError("Labels must be a non-empty 1D sequence or array.")
        if np.issubdtype(labels.dtype, np.bool_):
            raise ValueError("Class labels cannot be boolean.")
        if np.issubdtype(labels.dtype, np.str_) or np.issubdtype(labels.dtype, np.bytes_):
            raise ValueError("Class labels cannot contain string or byte values.")

        if np.issubdtype(labels.dtype, np.unsignedinteger):
            if int(labels.max()) > INT64_MAX:
                raise ValueError("Class labels contain unsigned integers exceeding int64 range.")
            int_labels = [int(c) for c in labels.tolist()]
        elif np.issubdtype(labels.dtype, np.integer):
            if int(labels.min()) < INT64_MIN or int(labels.max()) > INT64_MAX:
                raise ValueError("Class labels contain integers outside signed int64 range.")
            int_labels = [int(c) for c in labels.tolist()]
        elif np.issubdtype(labels.dtype, np.floating):
            if not np.all(np.isfinite(labels)) or not np.all(labels == np.floor(labels)):
                raise ValueError("Class labels contain non-finite or non-integral floating-point values.")
            if np.any(labels < float(INT64_MIN)) or np.any(labels >= float(2**63)):
                raise ValueError("Class labels contain values outside signed int64 range.")
            casted = labels.astype(np.int64)
            if not np.array_equal(casted.astype(np.float64), labels):
                raise ValueError("Class labels contain values not exactly representable in int64.")
            int_labels = [int(c) for c in casted.tolist()]
        else:
            int_labels = [_validate_integral_label_element(c) for c in labels.tolist()]
    else:
        if isinstance(labels, (str, bytes, dict)):
            raise ValueError("Labels must be a non-empty 1D sequence or array.")
        try:
            seq = list(labels)
        except TypeError as exc:
            raise ValueError("Labels must be a non-empty 1D sequence or array.") from exc
        if len(seq) == 0:
            raise ValueError("Labels must be a non-empty 1D sequence or array.")
        int_labels = [_validate_integral_label_element(c) for c in seq]

    if len(set(int_labels)) != len(int_labels):
        raise ValueError(f"Duplicate labels detected in confusion matrix labels: {int_labels}")
    return int_labels


def _validate_cm_count_element(item):
    import math

    if isinstance(item, (bool, np.bool_)):
        raise ValueError("Confusion matrix counts cannot be boolean.")
    if isinstance(item, (str, bytes)):
        raise ValueError("Confusion matrix cannot contain string or byte values.")
    if isinstance(item, (int, np.integer)):
        iv = int(item)
        if iv < 0 or iv > INT64_MAX:
            raise ValueError(f"Confusion matrix count out of valid int64 range: {iv}")
        return iv
    if isinstance(item, (float, np.floating)):
        fv = float(item)
        if not math.isfinite(fv) or fv < 0.0 or fv != math.floor(fv):
            raise ValueError(f"Confusion matrix contains invalid floating-point count: {item!r}")
        if fv >= float(2**63):
            raise ValueError(f"Confusion matrix count exceeds int64 range: {item!r}")
        iv = int(fv)
        if float(iv) != fv:
            raise ValueError(f"Confusion matrix count not exactly representable in int64: {item!r}")
        return iv
    raise ValueError(f"Confusion matrix contains unsupported element type: {type(item).__name__}")


def _metrics_from_cm(cm, labels):
    int_labels = _validate_integral_labels(labels)
    if isinstance(cm, np.ndarray):
        if cm.ndim != 2 or cm.size == 0:
            raise ValueError("Confusion matrix must be a non-empty 2D array.")
        if cm.shape[0] != cm.shape[1]:
            raise ValueError(f"Confusion matrix must be square, got shape {cm.shape}.")
        if cm.shape[0] != len(int_labels):
            raise ValueError(
                f"Label count ({len(int_labels)}) does not match confusion matrix dimension ({cm.shape[0]})."
            )

        if np.issubdtype(cm.dtype, np.bool_):
            raise ValueError("Confusion matrix counts cannot be boolean.")
        if np.issubdtype(cm.dtype, np.str_) or np.issubdtype(cm.dtype, np.bytes_):
            raise ValueError("Confusion matrix cannot contain string or byte values.")
        if np.issubdtype(cm.dtype, np.unsignedinteger):
            if int(cm.max()) > INT64_MAX:
                raise ValueError("Confusion matrix contains unsigned integers exceeding int64 range.")
            cm_int = cm.astype(np.int64)
        elif np.issubdtype(cm.dtype, np.integer):
            if int(cm.min()) < 0:
                raise ValueError("Confusion matrix cannot contain negative counts.")
            if int(cm.max()) > INT64_MAX:
                raise ValueError("Confusion matrix contains integers exceeding int64 range.")
            cm_int = cm.astype(np.int64, copy=False)
        elif np.issubdtype(cm.dtype, np.floating):
            float_cm = cm.astype(np.float64, copy=False)
            if not np.all(np.isfinite(float_cm)):
                raise ValueError("Confusion matrix contains NaN or infinite values.")
            if np.any(float_cm < 0.0):
                raise ValueError("Confusion matrix cannot contain negative counts.")
            if not np.all(float_cm == np.floor(float_cm)):
                raise ValueError("Confusion matrix contains non-integral floating-point counts.")
            if np.any(float_cm >= float(2**63)):
                raise ValueError("Confusion matrix contains values exceeding int64 range.")
            cm_int = float_cm.astype(np.int64)
            if not np.array_equal(cm_int.astype(np.float64), float_cm):
                raise ValueError("Confusion matrix contains values not exactly representable in int64.")
        else:
            cm_int = np.array(
                [[_validate_cm_count_element(item) for item in row] for row in cm.tolist()],
                dtype=np.int64,
            )
    else:
        if isinstance(cm, (str, bytes, dict)):
            raise ValueError("Confusion matrix must be a non-empty 2D sequence or array.")
        try:
            rows_raw = list(cm)
        except TypeError as exc:
            raise ValueError("Confusion matrix must be a non-empty 2D sequence or array.") from exc
        if len(rows_raw) == 0:
            raise ValueError("Confusion matrix must be a non-empty 2D array.")
        n_dim = len(rows_raw)
        rows = []
        for row in rows_raw:
            if isinstance(row, np.ndarray):
                if row.ndim != 1:
                    raise ValueError("Confusion matrix must be a 2D sequence or array.")
                if row.shape[0] != n_dim:
                    raise ValueError(f"Confusion matrix must be square, got row length {row.shape[0]} for {n_dim} rows.")
                if np.issubdtype(row.dtype, np.bool_):
                    raise ValueError("Confusion matrix counts cannot be boolean.")
                if np.issubdtype(row.dtype, np.str_) or np.issubdtype(row.dtype, np.bytes_):
                    raise ValueError("Confusion matrix cannot contain string or byte values.")
                row_items = row.tolist()
            else:
                if isinstance(row, (str, bytes, dict)):
                    raise ValueError("Confusion matrix rows must be 1D sequences.")
                try:
                    row_items = list(row)
                except TypeError as exc:
                    raise ValueError("Confusion matrix rows must be 1D sequences.") from exc
                if len(row_items) != n_dim:
                    raise ValueError(f"Confusion matrix must be square, got row length {len(row_items)} for {n_dim} rows.")
            rows.append([_validate_cm_count_element(item) for item in row_items])
        if n_dim != len(int_labels):
            raise ValueError(
                f"Label count ({len(int_labels)}) does not match confusion matrix dimension ({n_dim})."
            )
        cm_int = np.array(rows, dtype=np.int64)

    total = sum(int(value) for value in cm_int.flat)
    if total <= 0:
        raise ValueError("Confusion matrix total sample count must be greater than zero.")
    if total > INT64_MAX:
        raise ValueError(f"Confusion matrix total sample count ({total}) exceeds int64 range.")

    support = cm_int.sum(axis=1)
    predicted = cm_int.sum(axis=0)
    tp = np.diag(cm_int)
    n = total

    per_class, f1s_present, raw_f1s = {}, [], []
    for i, c in enumerate(int_labels):
        p = tp[i] / predicted[i] if predicted[i] else 0.0
        r = tp[i] / support[i] if support[i] else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) else 0.0
        raw_f1s.append(f1)
        per_class[str(c)] = {
            "support": int(support[i]), "predicted_count": int(predicted[i]),
            "true_positive": int(tp[i]),
            "precision": round(float(p), 4), "recall": round(float(r), 4), "f1": round(float(f1), 4),
        }
        if support[i] > 0:
            f1s_present.append(f1)
    weighted = sum(raw_f1s[i] * int(support[i]) for i in range(len(int_labels))) / n
    return {
        "n_samples": n,
        "accuracy": round(float(tp.sum() / n), 4),
        "macro_f1_present_classes": round(float(np.mean(f1s_present)), 4),
        "classes_present": int(len(f1s_present)),
        "weighted_f1": round(float(weighted), 4),
        "per_class": per_class,
    }


def export_region(key, region_name, report):
    import math

    if not isinstance(report, dict) or not isinstance(report.get("holdout_evaluation"), dict):
        raise ValueError(f"Malformed report structure for region {region_name}.")
    geo_scope = report.get("geographic_scope")
    if not isinstance(geo_scope, dict):
        raise ValueError(f"Malformed geographic_scope for region {region_name}: expected dict.")
    holdout_villages = geo_scope.get("holdout_villages")
    if not isinstance(holdout_villages, list) or any(not isinstance(v, dict) for v in holdout_villages):
        raise ValueError(f"Malformed holdout_villages for region {region_name}: expected list of dicts.")

    holdout = report["holdout_evaluation"]
    reg = holdout.get(key)
    if not isinstance(reg, dict):
        raise ValueError(f"Missing or malformed holdout evaluation entry '{key}' for region {region_name}.")
    if "labels" not in reg or "label_names" not in reg or "confusion_matrix" not in reg:
        raise ValueError(f"Missing required keys (labels, label_names, confusion_matrix) for region {region_name}.")
    labels, names = reg["labels"], reg["label_names"]
    if not isinstance(labels, (list, tuple, np.ndarray)) or (isinstance(labels, np.ndarray) and labels.ndim != 1):
        raise ValueError(f"Malformed labels for region {region_name}: expected non-empty 1D sequence or array.")
    validated_labels = _validate_integral_labels(labels)
    if not isinstance(names, (list, tuple, np.ndarray)) or (isinstance(names, np.ndarray) and names.ndim != 1):
        raise ValueError(f"Malformed label_names for region {region_name}: expected non-empty 1D sequence or array.")
    names = list(names)
    if not names or any(not isinstance(n, str) or not n.strip() for n in names):
        raise ValueError(f"Malformed label_names for region {region_name}: all entries must be non-empty strings.")
    if len(names) != len(validated_labels):
        raise ValueError(
            f"Label-name count ({len(names)}) does not match label count ({len(validated_labels)}) for region {region_name}."
        )

    overall_acc = reg.get("overall_accuracy")
    if isinstance(overall_acc, (bool, np.bool_, str, bytes, complex, np.complexfloating)) or not isinstance(
        overall_acc, (int, float, np.integer, np.floating)
    ):
        raise ValueError(f"Malformed overall_accuracy for region {region_name}: {overall_acc!r}")
    overall_acc_f = float(overall_acc)
    if not math.isfinite(overall_acc_f):
        raise ValueError(f"Non-finite overall_accuracy for region {region_name}: {overall_acc!r}")

    cm_raw = reg["confusion_matrix"]
    recomputed = _metrics_from_cm(cm_raw, validated_labels)
    cm = np.asarray(cm_raw, dtype=np.int64)
    villages = []
    for v in holdout_villages:
        v_state = v.get("state")
        if not isinstance(v_state, str) or not v_state.strip():
            raise ValueError(f"Malformed village state in holdout_villages for region {region_name}: {v_state!r}")
        if v_state == region_name:
            px = v.get("pixels")
            if isinstance(px, (bool, np.bool_)) or not isinstance(px, (int, np.integer)) or int(px) < 0:
                raise ValueError(
                    f"Malformed pixel count for village in {region_name}: expected non-negative integer, got {px!r}"
                )
            villages.append(v)
    expected_pixels = sum(int(v["pixels"]) for v in villages)
    if recomputed["n_samples"] != expected_pixels:
        raise ValueError(
            f"Pixel count mismatch for {region_name}: confusion matrix sum {recomputed['n_samples']} "
            f"!= holdout village pixel sum {expected_pixels}."
        )
    if abs(recomputed["accuracy"] - overall_acc_f) >= 1e-3:
        raise ValueError(
            f"Accuracy mismatch for {region_name}: recomputed {recomputed['accuracy']} "
            f"!= reported {overall_acc_f}."
        )

    slug = key
    csv_p = os.path.join(REPORT_DIR, f"holdout_{slug}_confusion_matrix.csv")
    with open(csv_p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["True \\ Predicted"] + names)
        for i, row in enumerate(cm.tolist()):
            w.writerow([names[i]] + row)

    png_p = os.path.join(REPORT_DIR, f"holdout_{slug}_confusion_matrix.png")
    fig, ax = plt.subplots(figsize=(10, 8), dpi=160)
    im = ax.imshow(cm, cmap="Blues")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="Pixel Count")
    ax.set(xticks=range(len(names)), yticks=range(len(names)), xticklabels=names, yticklabels=names,
           xlabel="Predicted (hist_gb_9feat_v2)", ylabel="Reference (ESA WorldCover 2021)",
           title=f"{region_name} Holdout ({', '.join(v['name'] for v in villages)}; n={recomputed['n_samples']:,})")
    plt.setp(ax.get_xticklabels(), rotation=35, ha="right", rotation_mode="anchor")
    th = cm.max() / 2.0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(j, i, f"{int(cm[i, j]):,}", ha="center", va="center", fontsize=8,
                    color="white" if cm[i, j] > th else "black")
    fig.tight_layout()
    fig.savefig(png_p, bbox_inches="tight")
    plt.close(fig)

    off = sorted(
        ({"true": names[i], "predicted": names[j], "pixel_count": int(cm[i, j])}
         for i in range(len(names)) for j in range(len(names)) if i != j and cm[i, j] > 0),
        key=lambda x: -x["pixel_count"],
    )[:8]

    payload = {
        "region": region_name,
        "model_version": report.get("model_version"),
        "holdout_villages": villages,
        "n_samples": recomputed["n_samples"],
        "accuracy": reg["overall_accuracy"],
        "balanced_accuracy": reg["balanced_accuracy"],
        "macro_f1_all_8_labels": reg["macro_f1"],
        "macro_f1_present_classes": recomputed["macro_f1_present_classes"],
        "weighted_f1": reg["weighted_f1"],
        "labels": labels, "label_names": names,
        "confusion_matrix": cm.tolist(),
        "per_class": {c: {**reg["per_class"][c], **recomputed["per_class"][c]} for c in reg["per_class"]},
        "top_confusions": off,
        "note": "macro_f1_all_8_labels averages over all 8 model labels including zero-support classes "
                "(scores 0); macro_f1_present_classes averages only classes with reference support > 0.",
    }
    json_p = os.path.join(REPORT_DIR, f"holdout_{slug}_metrics.json")
    with open(json_p, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    md = [f"# {region_name} — Independent Geographic Holdout Evaluation", "",
          f"- Model: `{payload['model_version']}`",
          f"- Villages: " + ", ".join(f"{v['name']} (ID {v['id']}, {v['pixels']:,} px)" for v in villages),
          f"- Samples: {payload['n_samples']:,} pixels",
          f"- Accuracy: {payload['accuracy']:.4f} | Balanced Acc: {payload['balanced_accuracy']:.4f}",
          f"- Macro F1 (8 labels): {payload['macro_f1_all_8_labels']:.4f} | Macro F1 (present classes): "
          f"{payload['macro_f1_present_classes']:.4f} | Weighted F1: {payload['weighted_f1']:.4f}", "",
          "| Class | Support | Predicted | TP | Precision | Recall | F1 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for i, c in enumerate(labels):
        m = payload["per_class"][str(c)]
        md.append(f"| {names[i]} | {m['support']:,} | {m['predicted_count']:,} | {m['true_positive']:,} | "
                  f"{m['precision']:.4f} | {m['recall']:.4f} | {m['f1']:.4f} |")
    md_p = os.path.join(REPORT_DIR, f"holdout_{slug}_report.md")
    with open(md_p, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    return {"csv": csv_p, "png": png_p, "json": json_p, "md": md_p, "summary": {
        k: payload[k] for k in ("n_samples", "accuracy", "balanced_accuracy", "macro_f1_all_8_labels",
                                 "macro_f1_present_classes", "weighted_f1")}, "top_confusions": off[:5]}


def main():
    with open(os.path.join(REPORT_DIR, "phase4_model_validation_report.json"), encoding="utf-8") as f:
        report = json.load(f)
    out = {k: export_region(k, name, report) for k, name in REGIONS.items()}
    print(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    main()
