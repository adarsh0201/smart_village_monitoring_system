# Phase 4.6.2 — Human Review Documentation and Evidence Preservation

**Review Date:** `2026-12-14`  
**Repository:** `C:\Users\bit\Desktop\smart-village-monitor`  
**Git Branch:** `feature/phase4-scientific-validation`  
**Preserved Stash:** `stash@{0}: On feature/sentinel2-cloud-quality: WIP: preserve frontend development`  
**Reference Audit:** [phase4_6_scientific_interpretation_audit.md](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_scientific_interpretation_audit.md)

---

## 1. Purpose, Scope & Review Accounting

This document records the human review of **8 priority villages** from the Phase 4.6 independent scientific interpretation audit (`Oct–Nov 2024` vs `Oct–Nov 2026`). It is strictly documentation-only: all Phase 4.5 rasters, Phase 4.6 automated classifications, database records, models, APIs, and frontend files remain untouched.

**Review Accounting:**
- **Priority villages with recorded human decisions:** `8`
- **Decisions recorded as `AGREE`:** `8`
- **Villages with map pairs visually inspected:** `7` (`Kothariya, Itaunja, Chainpur, Dumri Khas, Bhatkaon, Sonbarsa, Parasana`)
- **Decisions recorded without map-based visual inspection:** `1` (`Tulsipur`, `AGREE_NOT_VISUALLY_INSPECTED`)
- **Other villages in the 20-village audit not yet human-reviewed:** `12` (`Piplantri, Mandawa, Bhadla, Kuldhara, Gahmar, Saifai, Juggaur, Atirajpur, Baidpura, Phoolpur, Ujhiyani, Haswapara`)

This is **not** a complete human review of all 20 pilot villages.

---

## 2. Methodology & Scientific Safeguards

- `phase4_6_classification` (automated audit), `human_decision`, `visual_inspection_completed`, `reviewer_observations`, and `contextual_evidence` are kept strictly separate.
- **Human agreement does not prove environmental causation**, does **not** upgrade `CONDITIONAL_PATTERN` to `CREDIBLE_PATTERN`, and does **not** validate every individual raster layer or establish long-term trends.
- Index differences (`ΔNDVI`, `ΔNDWI`, `ΔVV`, `ΔVH`, `ΔCR`, `ΔRVI`) must not be converted into claims of verified vegetation gain/loss, irrigation changes, crop conversion, groundwater changes, or physical water volume.

**Machine-Readable Deliverables:**
- CSV: [phase4_6_human_review.csv](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_human_review.csv)
- JSON: [phase4_6_human_review.json](file:///C:/Users/bit/Desktop/smart-village-monitor/docs/phase4_verification/phase4_6_human_review.json)

---

## 3. Summary Table of Recorded Human Decisions (8 Priority Villages)

| ID | Village | State | Human Decision | Visual Inspection | Review Status | Automated Phase 4.6 Classification | Key Limitation / Caveat |
|---:|---|---|---|---|---|---|---|
| 2 | Kothariya | Rajasthan | `AGREE` | `true` | `AGREE_VISUALLY_INSPECTED` | `CREDIBLE_PATTERN` | Optical pattern agrees; radar highly variable & unverified |
| 25 | Itaunja | Uttar Pradesh | `AGREE` | `true` | `AGREE_VISUALLY_INSPECTED` | `CREDIBLE_PATTERN` | Heterogeneous field-like patches (not uniform); radar variable |
| 28 | Chainpur | Uttar Pradesh | `AGREE` | `true` | `AGREE_VISUALLY_INSPECTED` | `CONDITIONAL_PATTERN` | 34–36d crop-phenology offset; historical Vill.co.in context only |
| 26 | Dumri Khas | Uttar Pradesh | `AGREE` | `true` | `AGREE_VISUALLY_INSPECTED` | `CONDITIONAL_PATTERN` | Localized NoData areas; block-like radar patterns; 36d offset |
| 27 | Bhatkaon | Uttar Pradesh | `AGREE` | `true` | `AGREE_VISUALLY_INSPECTED` | `CONDITIONAL_PATTERN` | Small valid sample (`959` px); patchy radar; 36d offset |
| 29 | Sonbarsa | Uttar Pradesh | `AGREE` | `true` | `AGREE_VISUALLY_INSPECTED` | `CONDITIONAL_PATTERN` | `92.53%` valid coverage (`< 95%` strict); NE cloud-masked gap |
| 32 | Parasana | Uttar Pradesh | `AGREE` | `true` | `AGREE_VISUALLY_INSPECTED` | `CONDITIONAL_PATTERN` | 34d seasonal crop-phenology difference; fine-grained radar |
| 34 | Tulsipur | Uttar Pradesh | `AGREE` | `false` | `AGREE_NOT_VISUALLY_INSPECTED` | `CONDITIONAL_PATTERN` | **Not visually inspected**; high `ΔNDVI` std (`0.2877`) |

---

## 4. Per-Village Review Records

### Review 1 — Kothariya (ID 2, Rajasthan)
- **Human decision:** `AGREE` | **Visual inspection:** `YES` (`true`) | **Review status:** `AGREE_VISUALLY_INSPECTED`
- **Automated Phase 4.6 classification:** `CREDIBLE_PATTERN` (unchanged)
- **Reviewer observations:**
  - The optical maps show a broad, spatially structured negative NDVI pattern.
  - No obvious boundary-only artifact.
  - Radar maps are highly variable and should be interpreted cautiously.
- **Interpretation & limitation:** Human visual assessment agrees with the observed optical spatial pattern. This does not establish its environmental cause or independently validate every radar-derived layer.

### Review 2 — Itaunja (ID 25, Uttar Pradesh)
- **Human decision:** `AGREE` | **Visual inspection:** `YES` (`true`) | **Review status:** `AGREE_VISUALLY_INSPECTED`
- **Automated Phase 4.6 classification:** `CREDIBLE_PATTERN` (unchanged)
- **Reviewer observations:**
  - The optical maps show spatially structured, field-like patches of positive and negative NDVI differences rather than a uniform village-wide pattern.
  - No obvious boundary-only artifact.
  - Radar maps are highly variable and should be interpreted cautiously.
- **Interpretation & limitation:** Human assessment agrees with the heterogeneous optical spatial pattern. Do not describe the village as having uniform vegetation improvement or decline.

### Review 3 — Chainpur (ID 28, Uttar Pradesh)
- **Human decision:** `AGREE` | **Visual inspection:** `YES` (`true`) | **Review status:** `AGREE_VISUALLY_INSPECTED`
- **Automated Phase 4.6 classification:** `CONDITIONAL_PATTERN` (unchanged)
- **Reviewer observations:**
  - The optical maps show a broad, structured positive NDVI pattern and negative NDWI pattern.
  - No obvious boundary artifact.
  - Radar maps are highly variable.
  - A 34–36 day crop-phenology offset is an important interpretive caveat.
- **Additional contextual evidence (historical only):**
  - Source: Vill.co.in, Chainpur, Baitalpur block, Deoria district, Uttar Pradesh; Census village code `189877`.
  - Reported figures: net sown area `95.72 ha`, irrigated land `94.52 ha`, canal-irrigated area `94.52 ha` (`94.52 / 95.72 ≈ 98.75%`); crops listed include sugarcane, paddy, and wheat.
- **Limitation:** Treat this strictly as historical contextual information, **not** verified irrigation or crop-distribution data for the 2024 and 2026 satellite acquisition dates. Do not use it to establish the cause of the observed differences.

### Review 4 — Dumri Khas (ID 26, Uttar Pradesh)
- **Human decision:** `AGREE` | **Visual inspection:** `YES` (`true`) | **Review status:** `AGREE_VISUALLY_INSPECTED`
- **Automated Phase 4.6 classification:** `CONDITIONAL_PATTERN` (unchanged)
- **Reviewer observations:**
  - The optical maps show a widespread, spatially structured positive NDVI pattern and predominantly negative NDWI differences.
  - Several localized NoData areas are visible.
  - No obvious boundary-only artifact.
  - Radar maps show large block-like and highly variable patterns that should be investigated at native raster resolution and interpreted cautiously.

### Review 5 — Bhatkaon (ID 27, Uttar Pradesh)
- **Human decision:** `AGREE` | **Visual inspection:** `YES` (`true`) | **Review status:** `AGREE_VISUALLY_INSPECTED`
- **Automated Phase 4.6 classification:** `CONDITIONAL_PATTERN` (unchanged)
- **Reviewer observations:**
  - The optical maps show a predominantly positive NDVI pattern and negative NDWI pattern across much of the mapped village.
  - There is spatial variation, particularly toward the southwest.
  - No obvious boundary-only artifact.
  - Radar maps show substantial patchy variation and should be interpreted cautiously.
  - The relatively small valid sample of `959` pixels makes spatial representativeness an important concern.

### Review 6 — Sonbarsa (ID 29, Uttar Pradesh)
- **Human decision:** `AGREE` | **Visual inspection:** `YES` (`true`) | **Review status:** `AGREE_VISUALLY_INSPECTED`
- **Automated Phase 4.6 classification:** `CONDITIONAL_PATTERN` (unchanged)
- **Reviewer observations:**
  - The valid optical pixels show a widespread, field-like positive NDVI pattern and predominantly negative NDWI differences.
  - A substantial northeastern NoData/cloud-masked region is visible, limiting interpretation of the entire village.
  - No obvious boundary-only artifact.
  - Radar maps are highly variable and should be interpreted cautiously.
- **Limitation:** Reported valid coverage is `92.53%`, below the `95%` strict coverage threshold. Do not imply complete village coverage.

### Review 7 — Parasana (ID 32, Uttar Pradesh)
- **Human decision:** `AGREE` | **Visual inspection:** `YES` (`true`) | **Review status:** `AGREE_VISUALLY_INSPECTED`
- **Automated Phase 4.6 classification:** `CONDITIONAL_PATTERN` (unchanged)
- **Reviewer observations:**
  - The optical maps show a widespread, spatially structured negative NDVI pattern and predominantly positive NDWI differences.
  - The patterns appear field-like rather than random.
  - No obvious boundary-only artifact or major internal NoData gap.
  - Radar maps show substantial fine-grained variation and should be interpreted cautiously.
  - The seasonal crop-phenology difference should be considered before assigning an environmental explanation.

### Review 8 — Tulsipur (ID 34, Uttar Pradesh)
- **Human decision:** `AGREE` | **Visual inspection:** `NO` (`false`) | **Review status:** `AGREE_NOT_VISUALLY_INSPECTED`
- **Automated Phase 4.6 classification:** `CONDITIONAL_PATTERN` (unchanged)
- **Reviewer observations & status note:**
  - The reviewer explicitly agreed with the interpretation for Tulsipur, but did **not** upload or inspect the Tulsipur map pair during this review.
  - Available Phase 4.6 context: mean `ΔNDVI = -0.0795`, standard deviation `0.2877`.
- **Limitation:** Do not represent this as a completed map-based visual inspection. High variability warrants cautious interpretation.

---

## 5. Remaining Unreviewed Villages (12 of 20)

The following `12` villages in the Phase 4.6 audit have not yet undergone human review:
`Piplantri (1)`, `Mandawa (3)`, `Bhadla (4)`, `Kuldhara (5)`, `Gahmar (22)`, `Saifai (23)`, `Juggaur (24)`, `Atirajpur (30)`, `Baidpura (31)`, `Phoolpur (33)`, `Ujhiyani (35)`, `Haswapara (36)`.
