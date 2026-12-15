# Phase 4.7B.2 — ΔNDVI Global Color-Scale Sensitivity Audit

**Status:** COMPLETE (Strictly Read-Only Sensitivity Audit — Zero Code, DB, Migration, or Raster Changes)  
**Branch:** `feature/phase4-scientific-validation`  
**Stash Preserved:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Prior Validation:** [phase4_7b1_technical_decision_validation.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_7b1_technical_decision_validation.md)

---

## 1. Preservation & Methodology

- **Preservation:** Branch `feature/phase4-scientific-validation` and `stash@{0}` remain intact; all Phase 4.5, 4.6, 4.6.2, 4.7A, 4.7B, and 4.7B.1 artifacts are untouched.
- **Methodology:** All `20` Phase 4.5 `delta_ndvi.tif` GeoTIFFs (`backend/media/satellite/change_detection/village_<id>/s2_2024_2026/delta_ndvi.tif`) were read in-memory via `rasterio`. Only **valid pixels** (`np.isfinite(arr) & (arr != -9999.0)` and `!= src.nodata`) were included, yielding `883,825` valid pixels across `20` villages (ranging from `959` valid pixels in `Bhatkaon ID 27` to `188,772` in `Mandawa ID 3`).
- Both **pixel-pooled** metrics (proportional to village valid-pixel count) and **village-equal-weighted** metrics (each of the 20 villages weighted `1/20`) were computed so large villages do not silently mask per-village saturation.

---

## 2. Pooled Valid-Pixel ΔNDVI Distribution (`n = 883,825`)

| Statistic | Value |
|---|---:|
| Minimum | `-0.7666` |
| `p0.5` | `-0.5727` |
| `p1` | `-0.5380` |
| `p2` | `-0.4914` |
| `p5` | `-0.3877` |
| `p50` (Median) | `-0.0362` |
| `p95` | `+0.2546` |
| `p98` | `+0.4356` |
| `p99` | `+0.5413` |
| `p99.5` | `+0.6040` |
| Maximum | `+0.8815` |

---

## 3. Candidate Scale Comparison Table

Central 50% of color range = `|ΔNDVI| <= 0.5 × L`.

| Candidate Scale (`±L`) | Pooled Clip % (`-Tail / +Tail`) | Village Eq-Weighted Mean Clip % | Village Eq-Weighted Median Clip % | Worst Village Clip % (ID, Name) | Chainpur (ID 28) Clip % (`-Tail / +Tail`) | Central 50% Range Pooled % | Central 50% Range Eq-Mean % |
|---|---:|---:|---:|---|---:|---:|---:|
| **`±0.50`** | `3.15%` (`-1.79 / +1.36`) | `8.10%` | `2.81%` | `48.61%` (`28`, Chainpur) | `48.61%` (`-0.00 / +48.61`) | `82.51%` | `66.67%` |
| **`±0.60`** | `0.78%` (`-0.25 / +0.53`) | `2.35%` | `0.32%` | `21.89%` (`28`, Chainpur) | `21.89%` (`-0.00 / +21.89`) | `87.21%` | `73.25%` |
| **`±0.65`** | `0.30%` (`-0.08 / +0.22`) | `0.84%` | `0.05%` | `10.21%` (`28`, Chainpur) | `10.21%` (`-0.00 / +10.21`) | `88.98%` | `76.05%` |
| **`±0.70`** | **`0.09%`** (`-0.03 / +0.06`) | **`0.22%`** | **`0.01%`** | **`2.92%`** (`28`, Chainpur) | **`2.92%`** (`-0.00 / +2.92`) | `90.49%` | `78.55%` |
| **`±0.75`** | `0.01%` (`-0.00 / +0.01`) | `0.01%` | `0.00%` | `0.20%` (`28`, Chainpur) | `0.20%` (`-0.00 / +0.20`) | `91.79%` | `80.98%` |
| **`±0.80`** | `0.00%` (`-0.00 / +0.00`) | `0.00%` | `0.00%` | `0.04%` (`28`, Chainpur) | `0.04%` (`-0.00 / +0.04`) | `92.97%` | `83.48%` |
| **`±1.00`** | `0.00%` (`-0.00 / +0.00`) | `0.00%` | `0.00%` | `0.00%` (`1`, Piplantri) | `0.00%` (`-0.00 / +0.00`) | `96.85%` | `91.90%` |

---

## 4. Per-Village Clipping Table (All 20 Villages)

| ID | Village | Valid Px | Min | Max | `±0.50` | `±0.60` | `±0.65` | `±0.70` | `±0.75` | `±0.80` | `±1.00` |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Piplantri | 27,180 | `-0.5666` | `+0.1741` | `0.03%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` |
| 2 | Kothariya | 29,639 | `-0.7666` | `+0.4309` | `3.72%` | `2.06%` | `1.26%` | `0.50%` | `0.04%` | `0.00%` | `0.00%` |
| 3 | Mandawa | 188,772 | `-0.7258` | `+0.4708` | `0.01%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` |
| 4 | Bhadla | 68,744 | `-0.6078` | `+0.7227` | `0.29%` | `0.05%` | `0.03%` | `0.01%` | `0.00%` | `0.00%` | `0.00%` |
| 5 | Kuldhara | 68,721 | `-0.6123` | `+0.3244` | `0.32%` | `0.01%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` |
| 22 | Gahmar | 81,484 | `-0.7158` | `+0.8474` | `2.49%` | `0.25%` | `0.12%` | `0.08%` | `0.05%` | `0.01%` | `0.00%` |
| 23 | Saifai | 50,877 | `-0.5852` | `+0.5674` | `0.09%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` |
| 24 | Juggaur | 85,609 | `-0.5667` | `+0.6278` | `0.20%` | `0.01%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` |
| 25 | Itaunja | 24,188 | `-0.5609` | `+0.6744` | `0.45%` | `0.05%` | `0.02%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` |
| 26 | Dumri Khas | 1,986 | `-0.4835` | `+0.7155` | `35.35%` | `6.75%` | `1.11%` | `0.05%` | `0.00%` | `0.00%` | `0.00%` |
| 27 | Bhatkaon | 959 | `-0.3411` | `+0.7054` | `18.56%` | `4.17%` | `0.83%` | `0.10%` | `0.00%` | `0.00%` | `0.00%` |
| 28 | Chainpur | 15,826 | `-0.2504` | `+0.8815` | `48.61%` | `21.89%` | `10.21%` | `2.92%` | `0.20%` | `0.04%` | `0.00%` |
| 29 | Sonbarsa | 7,225 | `-0.2222` | `+0.7395` | `15.17%` | `5.62%` | `1.67%` | `0.24%` | `0.00%` | `0.00%` | `0.00%` |
| 30 | Atirajpur | 31,185 | `-0.6154` | `+0.4884` | `0.03%` | `0.01%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` |
| 31 | Baidpura | 26,957 | `-0.6454` | `+0.6920` | `3.13%` | `0.39%` | `0.07%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` |
| 32 | Parasana | 61,172 | `-0.7139` | `+0.6490` | `14.64%` | `1.63%` | `0.20%` | `0.01%` | `0.00%` | `0.00%` | `0.00%` |
| 33 | Phoolpur | 23,283 | `-0.7281` | `+0.6704` | `4.03%` | `0.85%` | `0.21%` | `0.02%` | `0.00%` | `0.00%` | `0.00%` |
| 34 | Tulsipur | 16,877 | `-0.7512` | `+0.7322` | `8.12%` | `2.47%` | `1.10%` | `0.49%` | `0.01%` | `0.00%` | `0.00%` |
| 35 | Ujhiyani | 30,663 | `-0.6669` | `+0.5165` | `6.62%` | `0.69%` | `0.03%` | `0.00%` | `0.00%` | `0.00%` | `0.00%` |
| 36 | Haswapara | 42,478 | `-0.5832` | `+0.7403` | `0.22%` | `0.04%` | `0.02%` | `0.01%` | `0.00%` | `0.00%` | `0.00%` |

---

## 5. Chainpur-Specific Analysis & Contrast Trade-offs

1. **Why `±0.50` Fails Per-Village Representation:**
   - Although pooled clipping at `±0.50` is only `3.15%` (driven by large low-variance villages like `Mandawa ID 3` with `188,772` px at `0.01%`), **5 Uttar Pradesh villages** suffer severe saturation: `Chainpur` (`48.61%`), `Dumri Khas` (`35.35%`), `Bhatkaon` (`18.56%`), `Sonbarsa` (`15.17%`), and `Parasana` (`14.64%`).
   - In `Chainpur`, nearly half of the village saturates at the exact same `+0.50` pole green, erasing internal field-to-field gradient structure between `+0.50` and `+0.8815` (`100%` of Chainpur's clipping is in the positive tail).
2. **Contrast Consequences of Widening to `±0.70` vs `±0.75` / `±1.00`:**
   - Widening from `±0.50` to `±0.70` reduces visual saturation by `~28.6%` per unit (`ΔNDVI = 0.20` maps to `28.6%` of full pole color instead of `40.0%`), while **zero (`0.0`) remains strictly neutral `#f5f5f4`**.
   - At `±0.70`, `90.49%` pooled (`78.55%` village-equal-weighted) of pixels fall within the central 50% (`|ΔNDVI| <= 0.35`), leaving `21.45%` (eq-mean) in the outer saturated half of the ramp.
   - At `±1.00`, `96.85%` pooled (`91.90%` eq-mean) collapses into the central 50%, washing out subtle `±0.10–0.25` shifts in Rajasthan villages (`Piplantri`, `Mandawa`, `Bhadla`, `Kuldhara`).
   - Thus, **a single fixed global scale remains scientifically appropriate** at `±0.70` without resorting to per-village auto-stretching.

---

## 6. Recommendation & Remaining Limitations

- **Recommended Fixed Global Symmetric Scale for `delta_ndvi`:** **`[-0.70, +0.70]`**
  - Reduces pooled clipping from `3.15%` -> **`0.09%`**.
  - Reduces village-equal-weighted mean clipping from `8.10%` -> **`0.22%`** (median **`0.01%`**).
  - Reduces worst-village (`Chainpur ID 28`) clipping from `48.61%` -> **`2.92%`**, and keeps all other `19` villages **`<= 0.50%`**.
  - Preserves meaningful contrast across Rajasthan and UP villages without collapsing into the central neutral band like `±1.00`.
- **Mandatory Legend Requirement:** Display pole labels `<= -0.70` and `>= +0.70`, `0 = No Change (#f5f5f4)`, `NoData = Transparent`, and disclosure: *"Fixed global scale [-0.70, +0.70]; extreme values are visually clamped at pole colors — hover for exact unclipped ΔNDVI."*
- **Remaining Limitations:** Arid Rajasthan villages (`Piplantri`, `Mandawa`, `Kuldhara`) with small `ΔNDVI` magnitudes (`~0.05–0.15`) appear pale under any global scale that accommodates `±0.70` UP agricultural shifts; pixel-probe hover telemetry mitigates this by exposing exact `float32` values.
