# Phase 5.5C-B — Active Learning Plan (Development-Only)

- **Batch Size:** 40–60 high-information samples per iteration from the **16 development villages only** (never sampling historical holdout villages).
- **Selection Criteria:** Prioritize pixels with (1) `LOW_CONFIDENCE_CANDIDATE` cross-source disagreement, (2) high model prediction entropy, (3) rare classes (`20 Shrubland`, `30 Grassland`, `80 Water`, `90 Wetland`), and (4) balanced Rajasthan / Uttar Pradesh representation.
- **No Iterative Retraining Yet:** Active learning is specified here for future annotation rounds; no ML/U-Net training is executed in Phase 5.5C-B.
