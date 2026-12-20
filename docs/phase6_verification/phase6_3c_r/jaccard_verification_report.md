# Phase 6.3C-R — Jaccard Index (IoU) Verification Report

- **Verified Formula:** `compute_metrics_bundle()` in `benchmark_classical.py` computes `IoU = TP / (TP + FP + FN)` with `denom = tp + fp + fn`, and `F1 = 2TP / (2TP + FP + FN)`.
- **F1–IoU Identity:** Verified `|IoU - F1 / (2 - F1)| <= 0.000068` (within 4-decimal rounding).
- **Reported `0.4690` Definition:** `ob["mean_iou_supported"]` — pooled out-of-fold (OOF) unweighted mean of per-class IoU across all classes with `support > 0` in `y_true` (`IGNORE_INDEX = 255` excluded, non-overlapping `stride=64` validation tiles).
