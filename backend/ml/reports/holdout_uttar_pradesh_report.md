# Uttar Pradesh — Independent Geographic Holdout Evaluation

- Model: `hist_gb_9feat_v2`
- Villages: Saifai (ID 23, 51,766 px), Atirajpur (ID 30, 31,746 px)
- Samples: 83,512 pixels
- Accuracy: 0.6493 | Balanced Acc: 0.3178
- Macro F1 (8 labels): 0.2569 | Macro F1 (present classes): 0.2936 | Weighted F1: 0.6810

| Class | Support | Predicted | TP | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Tree cover (10) | 6,364 | 10,169 | 3,585 | 0.3525 | 0.5633 | 0.4337 |
| Shrubland (20) | 20 | 160 | 0 | 0.0000 | 0.0000 | 0.0000 |
| Grassland (30) | 6,092 | 11,597 | 1,664 | 0.1435 | 0.2731 | 0.1881 |
| Cropland (40) | 56,610 | 44,920 | 40,592 | 0.9037 | 0.7170 | 0.7996 |
| Built-up (50) | 13,611 | 16,060 | 8,332 | 0.5188 | 0.6122 | 0.5616 |
| Bare / sparse veg (60) | 812 | 523 | 48 | 0.0918 | 0.0591 | 0.0719 |
| Permanent water (80) | 3 | 80 | 0 | 0.0000 | 0.0000 | 0.0000 |
| Herbaceous wetland (90) | 0 | 3 | 0 | 0.0000 | 0.0000 | 0.0000 |
