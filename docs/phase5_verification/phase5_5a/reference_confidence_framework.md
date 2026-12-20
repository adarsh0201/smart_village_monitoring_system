# Phase 5.5A — Candidate Reference Confidence Framework

**Status:** Design-stage framework (no replacement production labels generated).

| Category | Definition |
|---|---|
| `HIGHER_CONFIDENCE_CANDIDATE` | Compatible sources agree (`ESA == Esri` and, when available, `DW == ESA`) with acceptable temporal alignment. |
| `MODERATE_CONFIDENCE_CANDIDATE` | Partial agreement or conditional taxonomy match (e.g., Esri `Rangeland` vs. WorldCover `Shrubland 20`). |
| `LOW_CONFIDENCE_CANDIDATE` | Substantial cross-source disagreement (e.g., `Built-up 50` vs. `Bare 60`). |
| `UNRESOLVED` | Insufficient evidence or unmappable/incompatible source definitions. |
| `INVALID` | NoData or unusable observations (`wc_code == 0`). |
