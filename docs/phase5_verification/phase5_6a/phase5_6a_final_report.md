# Phase 5.6A — Geographic Dataset Expansion Planning & Feasibility Final Report

- **Existing Dataset:** 20 villages (5 Rajasthan, 15 Uttar Pradesh), 4 historical holdout villages.
- **Proposed Expansion:** +50 candidate villages (70 total: Rajasthan 15, Uttar Pradesh 25, Madhya Pradesh 10, Punjab 10, Maharashtra 10), with 10 reserved as `independent_eval`.
- **Recommended Practical Next Batch:** **50 total villages** (+30 new villages) as the optimal balance for 3.5 GB available RAM, 12-core CPU, and GEE Community tier quota, expandable to 70 sequentially.
- **Proposed Acquisition Sequence:** (1) Verify LGD/DataMeet village boundaries, (2) Acquire Sentinel-1/2 + DEM + WorldCover + Esri + Dynamic World in resumable batches of 10 villages, (3) Reserve `independent_eval` villages before any model training.
