# Rajasthan — Independent Geographic Holdout Evaluation

- Model: `hist_gb_9feat_v2`
- Villages: Kothariya (ID 2, 30,152 px), Bhadla (ID 4, 69,480 px)
- Samples: 99,632 pixels
- Accuracy: 0.5119 | Balanced Acc: 0.3255
- Macro F1 (8 labels): 0.2455 | Macro F1 (present classes): 0.3274 | Weighted F1: 0.4791

| Class | Support | Predicted | TP | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Tree cover (10) | 4,687 | 3,328 | 1,585 | 0.4763 | 0.3382 | 0.3955 |
| Shrubland (20) | 24,753 | 29,162 | 12,425 | 0.4261 | 0.5020 | 0.4609 |
| Grassland (30) | 12,020 | 2,594 | 1,064 | 0.4102 | 0.0885 | 0.1456 |
| Cropland (40) | 6,227 | 8,407 | 876 | 0.1042 | 0.1407 | 0.1197 |
| Built-up (50) | 9,295 | 3,189 | 739 | 0.2317 | 0.0795 | 0.1184 |
| Bare / sparse veg (60) | 42,650 | 52,128 | 34,308 | 0.6581 | 0.8044 | 0.7240 |
| Permanent water (80) | 0 | 784 | 0 | 0.0000 | 0.0000 | 0.0000 |
| Herbaceous wetland (90) | 0 | 40 | 0 | 0.0000 | 0.0000 | 0.0000 |
