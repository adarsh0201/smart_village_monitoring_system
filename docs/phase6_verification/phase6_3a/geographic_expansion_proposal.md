# Phase 6.3A — Geographic Expansion Proposal (50 → 100 Total Sites)

- **Justification:** The Fold-0 dataset-size learning curve shows strong monotonic gains from 16 → 24 → 27 training sites (`F1_sup: 0.3116 → 0.4353 → 0.4586`, `mIoU: 0.2328 → 0.3519 → 0.3737`), confirming that geographic diversity is the primary driver of U-Net generalization.
- **Proposed Split (100 Total Sites):** `86` development sites (+50 new `experimental_analysis_area` sites across diverse agro-climatic zones, wetlands, forests, and shrublands), `4` unchanged historical holdout sites, and `10` unchanged sealed independent evaluation sites.
- **Resource Estimate (+50 Sites, 4 Seasons):** ~2.5 GB additional storage, ~8–10 hours multi-season acquisition with 3 workers.
