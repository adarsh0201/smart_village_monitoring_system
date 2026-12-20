# Phase 5.6A — Resource Feasibility Report

| Scale | Est. Spectral + Ref Storage | Est. Acquisition Time | GEE Community Quota | Classical ML & U-Net Feasibility |
|---:|---:|---:|---|---|
| 40 villages | ~1.2 GB | ~25 min | Low | Feasible in 3.5 GB available RAM (`float32`) |
| 50 villages (Recommended) | ~1.5 GB | ~35 min | Low–Moderate | **Optimal balance** for 12-core CPU & 3.5 GB RAM |
| 70 villages | ~2.1 GB | ~50 min | Moderate | Feasible with sequential village loading |
| 100 villages | ~3.0 GB | ~75 min | Moderate–High | Requires chunked/streaming HDF5 or memmap |
