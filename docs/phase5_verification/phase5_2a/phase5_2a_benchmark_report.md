# Phase 5.2A — Controlled Classical ML Benchmark Report

All metrics measure agreement with **ESA WorldCover 2021** reference labels on the 9-feature float32 dataset.

| Model | CV Train Acc | CV Val Acc (±std) | CV Macro F1 (supp) | Holdout Acc | Holdout Macro F1 (supp) | Holdout mIoU (supp) | RJ Acc | UP Acc | Train (s) | Size (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `random_forest` | 0.6860 | 0.4254 ± 0.1157 | 0.2435 | 0.5823 | 0.4232 | 0.2988 | 0.5195 | 0.6572 | 100.09 | 93.02 |
| `hist_gb` | 0.6117 | 0.4163 ± 0.1270 | 0.2456 | 0.5749 | 0.4217 | 0.2967 | 0.5265 | 0.6328 | 34.72 | 0.97 |
| `xgboost` | 0.6373 | 0.4184 ± 0.1280 | 0.2469 | 0.5776 | 0.4246 | 0.2988 | 0.5242 | 0.6412 | 66.53 | 5.01 |
| `lightgbm` | 0.6412 | 0.4167 ± 0.1219 | 0.2459 | 0.5764 | 0.4233 | 0.2977 | 0.5255 | 0.6370 | 24.28 | 3.68 |
