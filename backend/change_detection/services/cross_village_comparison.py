"""
Phase 4.8C — Stage B: Read-Only Cross-Village Comparison & Regional Aggregation Service.

Aggregates all 20 pilot villages using the verified Phase 4.8B native-GeoTIFF
delta statistics service (`compute_village_delta_report`) and computes two strictly
separated regional summary families for Rajasthan, Uttar Pradesh, and All 20 Pilot
Villages:
  1. Equal-village-weighted summaries (statistics across village-level means).
  2. Pooled-pixel summaries (exact statistics over concatenated regional valid pixels).

Strictly read-only against source GeoTIFFs, Phase 4.5/4.6 artifacts, and PostGIS.
"""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
import numpy as np

from change_detection.services.delta_report_service import (
    DELTA_CONSISTENCY_ATOL,
    NEAR_ZERO_NOTE,
    PERCENTILE_METHOD,
    SCIENTIFIC_GUARDRAILS,
    _assert_same_grid,
    _build_aoi_mask_from_postgis,
    _json_safe_float,
    _parse_scene_date,
    _read_float_raster,
    _read_manifest_row,
    _summarize_values,
    _valid_value_mask,
    compute_village_delta_report,
    resolve_village_source_paths,
)
from change_detection.services.metadata_builder import get_default_docs_dir
from change_detection.services.phase4_metadata_service import load_phase4_metadata_artifact

SCHEMA_VERSION = "1.0.0"

BOUNDARY_CAVEATS_BY_ID = {
    4: "Bhadla (ID 4) uses a synthetic analysis boundary and unverified registry status.",
    5: "Kuldhara (ID 5) uses a project-defined mapped analysis area, not an official administrative boundary.",
}

CROSS_VILLAGE_SCIENTIFIC_CAVEATS = [
    *SCIENTIFIC_GUARDRAILS,
    "These are two-period comparisons (October-November 2024 vs October-November 2026), not a continuous time series.",
    "Positive NDVI delta does not prove increased crop yield or ecological improvement.",
    "Seasonal phenology and intra-window acquisition timing offsets (up to 34-36 days) affect interpretation.",
    "Spatially adjacent pixels are autocorrelated and are not independent statistical samples.",
    "Regional figures summarize selected pilot villages only, not statistically representative state-wide estimates.",
    "Pooled-pixel statistics can be dominated by large-area villages (e.g., Mandawa in Rajasthan; Juggaur/Gahmar/Parasana in Uttar Pradesh).",
]


def get_default_phase4_8c_output_dir(docs_dir: Optional[Path] = None) -> Path:
    docs_path = Path(docs_dir) if docs_dir is not None else get_default_docs_dir()
    return docs_path / "phase4_8c"


def _extract_manifest_s2_2026_provenance(
    village_id: int,
    docs_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Extract explicit 2026 scene ID and acquisition date from the Phase 4.4 manifest
    when the manifest's `s2_2026_ndvi` filename encodes an unambiguous Sentinel-2 scene ID.
    """
    row = _read_manifest_row(village_id, docs_dir=docs_dir)
    manifest_ndvi = (row.get("s2_2026_ndvi") or "").strip()
    parent_name = Path(manifest_ndvi).parent.name if manifest_ndvi else ""
    if parent_name.startswith("S2"):
        return {
            "source": "change_detection_execution_manifest_4_4.csv",
            "s2_2026_scene_id": parent_name,
            "s2_2026_acquisition_date": _parse_scene_date(parent_name) or "NOT_AVAILABLE",
            "manifest_s2_2026_ndvi": manifest_ndvi,
        }
    return {
        "source": "change_detection_execution_manifest_4_4.csv",
        "s2_2026_scene_id": "NOT_AVAILABLE",
        "s2_2026_acquisition_date": "NOT_AVAILABLE",
        "manifest_s2_2026_ndvi": manifest_ndvi or "NOT_AVAILABLE",
    }


def _extract_validated_village_pixels(
    village_id: int,
    near_zero_threshold: float = 0.05,
    media_root: Optional[str] = None,
    docs_dir: Optional[Path] = None,
    aoi_mask: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """
    Controlled internal pixel extraction using the exact Phase 4.8B path, grid,
    NoData, AOI-mask, and delta-consistency rules so pooled regional statistics
    are computed over actual concatenated valid pixel populations.
    """
    sources = resolve_village_source_paths(village_id, media_root=media_root, docs_dir=docs_dir)
    _, ref_meta = _read_float_raster(sources["delta_ndvi"])
    ref_shape = ref_meta["shape"]

    if aoi_mask is not None:
        mask_arr = np.asarray(aoi_mask, dtype=bool)
    else:
        mask_arr = _build_aoi_mask_from_postgis(
            village_id,
            ref_shape=ref_shape,
            ref_transform=ref_meta["transform"],
            ref_crs=ref_meta["crs"],
        )

    s2_arrays: Dict[str, Dict[str, np.ndarray]] = {}
    for idx_name, k24, k26, kd in (
        ("ndvi", "s2_2024_ndvi", "s2_2026_ndvi", "delta_ndvi"),
        ("ndwi", "s2_2024_ndwi", "s2_2026_ndwi", "delta_ndwi"),
    ):
        a24, m24 = _read_float_raster(sources[k24])
        a26, m26 = _read_float_raster(sources[k26])
        ad, md = _read_float_raster(sources[kd])
        _assert_same_grid(ref_meta, m24, f"{idx_name}_2024")
        _assert_same_grid(ref_meta, m26, f"{idx_name}_2026")
        _assert_same_grid(ref_meta, md, f"delta_{idx_name}")
        valid = (
            mask_arr
            & _valid_value_mask(a24, m24["nodata"])
            & _valid_value_mask(a26, m26["nodata"])
            & _valid_value_mask(ad, md["nodata"])
        )
        v24 = a24[valid].astype(np.float64)
        v26 = a26[valid].astype(np.float64)
        vd = ad[valid].astype(np.float64)
        if float(np.max(np.abs(vd - (v26 - v24)))) > DELTA_CONSISTENCY_ATOL:
            raise ValueError(f"Delta consistency check failed for village {village_id} {idx_name}")
        s2_arrays[idx_name] = {"e24": v24, "e26": v26, "delta": vd}

    sar_arrays: Dict[str, np.ndarray] = {}
    if sources["s1_included"]:
        for layer_id, spath in sources["sar_paths"].items():
            sarr, smeta = _read_float_raster(spath)
            _assert_same_grid(ref_meta, smeta, layer_id)
            svalid = mask_arr & _valid_value_mask(sarr, smeta["nodata"])
            sar_arrays[layer_id] = sarr[svalid].astype(np.float64)

    return {
        "aoi_denominator_px": int(np.sum(mask_arr)),
        "s2": s2_arrays,
        "s1": sar_arrays,
    }


def _equal_village_summary(values: List[float], village_ids: List[int]) -> Dict[str, Any]:
    arr = np.asarray(values, dtype=np.float64)
    return {
        "included_village_count": len(village_ids),
        "included_village_ids": list(village_ids),
        "mean_of_village_means": _json_safe_float(float(np.mean(arr)), 4),
        "median_of_village_means": _json_safe_float(float(np.median(arr)), 4),
        "std_across_village_means_ddof0": _json_safe_float(float(np.std(arr, ddof=0)), 4),
        "min_village_mean": _json_safe_float(float(np.min(arr)), 4),
        "max_village_mean": _json_safe_float(float(np.max(arr)), 4),
        "aggregation_note": "Statistics across village-level means (equal weight 1/N per village), not pooled-pixel statistics.",
    }


def _pooled_delta_summary(
    deltas: np.ndarray,
    total_aoi_px: int,
    near_zero_threshold: float,
    e24: Optional[np.ndarray] = None,
    e26: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    valid_count = int(deltas.size)
    neg_count = int(np.sum(deltas < -near_zero_threshold))
    near_zero_count = int(np.sum(np.abs(deltas) <= near_zero_threshold))
    pos_count = int(np.sum(deltas > near_zero_threshold))

    out: Dict[str, Any] = {
        "valid_pixel_count": valid_count,
        "total_aoi_denominator_px": int(total_aoi_px),
        "valid_coverage_pct": _json_safe_float((valid_count / total_aoi_px) * 100.0, 2),
        "delta": _summarize_values(deltas),
        "distribution": {
            "near_zero_threshold": float(near_zero_threshold),
            "negative_count": neg_count,
            "near_zero_count": near_zero_count,
            "positive_count": pos_count,
            "negative_pct": _json_safe_float((neg_count / valid_count) * 100.0, 2),
            "near_zero_pct": _json_safe_float((near_zero_count / valid_count) * 100.0, 2),
            "positive_pct": _json_safe_float((pos_count / valid_count) * 100.0, 2),
            "note": NEAR_ZERO_NOTE,
        },
    }
    if e24 is not None and e26 is not None:
        out["epoch_2024"] = {
            "mean": _json_safe_float(float(np.mean(e24)), 4),
            "median": _json_safe_float(float(np.median(e24)), 4),
        }
        out["epoch_2026"] = {
            "mean": _json_safe_float(float(np.mean(e26)), 4),
            "median": _json_safe_float(float(np.median(e26)), 4),
        }
    return out


def _build_region_summary(
    region_key: str,
    region_label: str,
    village_reports: List[Dict[str, Any]],
    pixel_store: Dict[int, Dict[str, Any]],
    near_zero_threshold: float,
) -> Dict[str, Any]:
    vids = [r["village_id"] for r in village_reports]
    total_aoi_s2 = sum(r["aoi_denominator_px"] for r in village_reports)

    # Equal-village-weighted summaries
    eq_s2 = {}
    for idx_name in ("ndvi", "ndwi"):
        eq_s2[idx_name] = {
            "epoch_2024": _equal_village_summary([r["s2"][idx_name]["epoch_2024"]["mean"] for r in village_reports], vids),
            "epoch_2026": _equal_village_summary([r["s2"][idx_name]["epoch_2026"]["mean"] for r in village_reports], vids),
            "delta": _equal_village_summary([r["s2"][idx_name]["delta"]["mean"] for r in village_reports], vids),
        }

    s1_reports = [r for r in village_reports if r["s1"]["available"]]
    s1_vids = [r["village_id"] for r in s1_reports]
    s1_excluded = [
        {"village_id": r["village_id"], "village_name": r["village_name"], "reason": r["s1"]["exclusion_reason"]}
        for r in village_reports if not r["s1"]["available"]
    ]
    eq_s1: Dict[str, Any] = {}
    for layer_id in ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi"):
        eq_s1[layer_id] = _equal_village_summary(
            [r["s1"]["metrics"][layer_id]["mean"] for r in s1_reports],
            s1_vids,
        )

    # Pooled-pixel summaries over exact concatenated valid pixels
    pooled_s2 = {}
    for idx_name in ("ndvi", "ndwi"):
        p_e24 = np.concatenate([pixel_store[vid]["s2"][idx_name]["e24"] for vid in vids])
        p_e26 = np.concatenate([pixel_store[vid]["s2"][idx_name]["e26"] for vid in vids])
        p_d = np.concatenate([pixel_store[vid]["s2"][idx_name]["delta"] for vid in vids])
        pooled_s2[idx_name] = _pooled_delta_summary(p_d, total_aoi_s2, near_zero_threshold, e24=p_e24, e26=p_e26)

    total_aoi_s1 = sum(r["aoi_denominator_px"] for r in s1_reports)
    pooled_s1: Dict[str, Any] = {}
    for layer_id in ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi"):
        p_sar = np.concatenate([pixel_store[vid]["s1"][layer_id] for vid in s1_vids])
        sar_valid_cnt = int(p_sar.size)
        pooled_s1[layer_id] = {
            "valid_pixel_count": sar_valid_cnt,
            "total_aoi_denominator_px": int(total_aoi_s1),
            "valid_coverage_pct": _json_safe_float((sar_valid_cnt / total_aoi_s1) * 100.0, 2),
            **_summarize_values(p_sar),
        }

    return {
        "region_key": region_key,
        "region_label": region_label,
        "pilot_sample_warning": (
            f"Summarizes {len(vids)} selected pilot villages only; NOT a statistically representative state-wide estimate."
        ),
        "village_count": len(vids),
        "included_village_ids": vids,
        "s1_included_village_count": len(s1_vids),
        "s1_included_village_ids": s1_vids,
        "s1_excluded_villages": s1_excluded,
        "equal_village_weighted": {
            "s2": eq_s2,
            "s1": eq_s1,
        },
        "pooled_pixel": {
            "s2": pooled_s2,
            "s1": pooled_s1,
        },
    }


def _flatten_village_csv_row(rec: Dict[str, Any]) -> Dict[str, Any]:
    ndvi = rec["s2"]["ndvi"]
    ndwi = rec["s2"]["ndwi"]
    prov = rec["provenance"]
    sa = rec["scientific_audit"] if isinstance(rec["scientific_audit"], dict) else {}
    hr = rec["human_review"] if isinstance(rec["human_review"], dict) else {}
    m_prov = rec.get("manifest_provenance") or {}

    row: Dict[str, Any] = {
        "village_id": rec["village_id"],
        "village_name": rec["village_name"],
        "state": rec["state"],
        "canonical_crs": rec["canonical_crs"],
        "canonical_height": rec["canonical_shape"][0],
        "canonical_width": rec["canonical_shape"][1],
        "aoi_denominator_px": rec["aoi_denominator_px"],
        "s2_2026_source_mode": prov["s2_2026_source_mode"],
        "s2_2024_scene_id": prov["s2_2024_scene_id"],
        "s2_2024_acquisition_date": prov["s2_2024_acquisition_date"],
        "s2_2026_geotiff_dates": "|".join(prov["s2_2026_observation_dates"]) if isinstance(prov["s2_2026_observation_dates"], list) else prov["s2_2026_observation_dates"],
        "manifest_s2_2026_scene_id": m_prov.get("s2_2026_scene_id", "NOT_AVAILABLE"),
        "manifest_s2_2026_acquisition_date": m_prov.get("s2_2026_acquisition_date", "NOT_AVAILABLE"),
        "boa_add_offset_corrected": prov["boa_add_offset_corrected"],
        "registry_status": rec["registry_status"],
        "phase4_6_classification": sa.get("phase4_6_classification", "NOT_AVAILABLE"),
        "human_decision": hr.get("human_decision") if hr.get("human_decision") is not None else "UNREVIEWED",
        "visual_inspection_completed": hr.get("visual_inspection_completed", False),
        "review_status": hr.get("review_status", "UNREVIEWED"),
    }

    for idx_name, block in (("ndvi", ndvi), ("ndwi", ndwi)):
        row[f"{idx_name}_valid_px"] = block["valid_pixel_count"]
        row[f"{idx_name}_coverage_pct"] = block["valid_coverage_pct"]
        row[f"{idx_name}_2024_mean"] = block["epoch_2024"]["mean"]
        row[f"{idx_name}_2024_median"] = block["epoch_2024"]["median"]
        row[f"{idx_name}_2026_mean"] = block["epoch_2026"]["mean"]
        row[f"{idx_name}_2026_median"] = block["epoch_2026"]["median"]
        for stat in ("mean", "median", "std", "min", "max", "p10", "p25", "p75", "p90"):
            row[f"delta_{idx_name}_{stat}"] = block["delta"][stat]
        for dk in ("negative_count", "near_zero_count", "positive_count", "negative_pct", "near_zero_pct", "positive_pct"):
            row[f"delta_{idx_name}_{dk}"] = block["distribution"][dk]

    row["s1_status"] = rec["s1"]["status"]
    row["s1_exclusion_reason"] = rec["s1"]["exclusion_reason"] or ""
    for layer_id in ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi"):
        if rec["s1"]["available"]:
            lm = rec["s1"]["metrics"][layer_id]
            row[f"{layer_id}_valid_px"] = lm["valid_pixel_count"]
            row[f"{layer_id}_coverage_pct"] = lm["valid_coverage_pct"]
            for stat in ("mean", "median", "std", "min", "max", "p10", "p25", "p75", "p90"):
                row[f"{layer_id}_{stat}"] = lm[stat]
        else:
            row[f"{layer_id}_valid_px"] = ""
            row[f"{layer_id}_coverage_pct"] = ""
            for stat in ("mean", "median", "std", "min", "max", "p10", "p25", "p75", "p90"):
                row[f"{layer_id}_{stat}"] = ""

    return row


def _build_methodology_markdown(
    village_records: List[Dict[str, Any]],
    regional_payload: Dict[str, Any],
) -> str:
    reg_all = regional_payload["regions"]["all_pilot_villages"]
    reg_rj = regional_payload["regions"]["rajasthan"]
    reg_up = regional_payload["regions"]["uttar_pradesh"]

    lines = [
        "# Phase 4.8C — Cross-Village Environmental Change Comparison & Regional Methodology",
        "",
        f"- **Generated (UTC):** `{regional_payload['generated_at']}`",
        f"- **Schema Version:** `{SCHEMA_VERSION}`",
        f"- **Villages Included:** `{len(village_records)}` (`5` Rajasthan, `15` Uttar Pradesh)",
        f"- **Sentinel-1 SAR Included:** `19 / 20` villages (**Mandawa ID 3** excluded: `1.27%` orbit-136 boundary gap)",
        "",
        "## 1. Statistical Definitions",
        "- **Native GeoTIFF Source Rule:** All statistics are computed directly from native validated Phase 4 GeoTIFFs using `float64` accumulators (never from rendered PNGs).",
        "- **Population Standard Deviation:** `ddof=0`.",
        f"- **Percentiles (`P10`, `P25`, `P75`, `P90`):** NumPy `method=\"{PERCENTILE_METHOD}\"`.",
        "- **Three-Category Change Distribution (`near_zero_threshold = 0.05`):**",
        "  - Negative: `delta < -0.05`",
        "  - Near-zero: `abs(delta) <= 0.05`",
        "  - Positive: `delta > 0.05`",
        f"  - *Caveat:* {NEAR_ZERO_NOTE}",
        "",
        "## 2. Regional Aggregation Families (Strictly Separated)",
        "1. **Equal-Village-Weighted (`equal_village_weighted`):** Every included village receives equal weight (`1 / N`). Reports mean, median, std (`ddof=0`), min, and max across village-level means. Not pooled-pixel statistics.",
        "2. **Pooled-Pixel (`pooled_pixel`):** Concatenates all validated pixels across included villages in the region and computes exact pooled mean, median, std (`ddof=0`), min, max, percentiles, and 3-way counts/percentages.",
        "",
        "| Region | Villages | S2 Valid Px | Equal-Village Mean `ΔNDVI` | Pooled-Pixel Mean `ΔNDVI` | Pooled-Pixel Median `ΔNDVI` | S1 Villages |",
        "|---|---:|---:|---:|---:|---:|---:|",
        f"| Rajasthan | {reg_rj['village_count']} | {reg_rj['pooled_pixel']['s2']['ndvi']['valid_pixel_count']:,} | {reg_rj['equal_village_weighted']['s2']['ndvi']['delta']['mean_of_village_means']} | {reg_rj['pooled_pixel']['s2']['ndvi']['delta']['mean']} | {reg_rj['pooled_pixel']['s2']['ndvi']['delta']['median']} | {reg_rj['s1_included_village_count']} |",
        f"| Uttar Pradesh | {reg_up['village_count']} | {reg_up['pooled_pixel']['s2']['ndvi']['valid_pixel_count']:,} | {reg_up['equal_village_weighted']['s2']['ndvi']['delta']['mean_of_village_means']} | {reg_up['pooled_pixel']['s2']['ndvi']['delta']['mean']} | {reg_up['pooled_pixel']['s2']['ndvi']['delta']['median']} | {reg_up['s1_included_village_count']} |",
        f"| All Pilot Villages | {reg_all['village_count']} | {reg_all['pooled_pixel']['s2']['ndvi']['valid_pixel_count']:,} | {reg_all['equal_village_weighted']['s2']['ndvi']['delta']['mean_of_village_means']} | {reg_all['pooled_pixel']['s2']['ndvi']['delta']['mean']} | {reg_all['pooled_pixel']['s2']['ndvi']['delta']['median']} | {reg_all['s1_included_village_count']} |",
        "",
        "## 3. Quality, Provenance & Exclusion Conventions",
        "- **Bhadla (ID 4) & Gahmar (ID 22):** Native GeoTIFFs use isolated pure `Oct-Nov 2026` inputs (`inputs_2026/`). GeoTIFF tags omit `SOURCE_SCENE`, so GeoTIFF provenance records `NOT_AVAILABLE` while `manifest_provenance` preserves the Phase 4.4 manifest scene IDs (`S2A_42RYR_20261028_0_L2A`, `S2B_44RQP_20261026_0_L2A`).",
        "- **`boa_add_offset_corrected`:** Explicitly `UNKNOWN` across all 20 villages.",
        "- **Boundary & Coverage Caveats:** All 20 villages have `registry_status = unverified`; Kuldhara (ID 5) uses a project-defined mapped analysis area; Bhadla (ID 4) uses a synthetic analysis boundary; Sonbarsa (ID 29) has `92.53%` optical coverage (`< 95%`); Mandawa (ID 3) is excluded from SAR (`excluded_with_reason`).",
        "- **Human Review Counts:** `2` `CREDIBLE_PATTERN` / `18` `CONDITIONAL_PATTERN`; `7` `AGREE_VISUALLY_INSPECTED`, `1` `AGREE_NOT_VISUALLY_INSPECTED` (Tulsipur ID 34), `12` `UNREVIEWED`.",
        "",
        "## 4. Scientific Guardrails",
        *[f"- {g}" for g in CROSS_VILLAGE_SCIENTIFIC_CAVEATS],
        "",
    ]
    return "\n".join(lines)


def generate_cross_village_comparison(
    near_zero_threshold: float = 0.05,
    media_root: Optional[str] = None,
    docs_dir: Optional[Path] = None,
    metadata_path: Optional[Path] = None,
    output_dir: Optional[Path] = None,
    aoi_masks_by_id: Optional[Dict[int, np.ndarray]] = None,
) -> Dict[str, Any]:
    """
    Generate all four Phase 4.8C cross-village comparison deliverables in `output_dir`
    without modifying any Phase 4.5 / 4.6 artifacts or database records.
    """
    artifact = load_phase4_metadata_artifact(metadata_path=metadata_path)
    village_ids = sorted(int(k) for k in artifact["villages"].keys())

    village_records: List[Dict[str, Any]] = []
    pixel_store: Dict[int, Dict[str, Any]] = {}

    for vid in village_ids:
        custom_mask = aoi_masks_by_id.get(vid) if aoi_masks_by_id is not None else None
        rep = compute_village_delta_report(
            vid,
            near_zero_threshold=near_zero_threshold,
            media_root=media_root,
            docs_dir=docs_dir,
            metadata_path=metadata_path,
            aoi_mask=custom_mask,
        )
        rep["registry_status"] = "unverified"
        rep["boundary_caveat"] = BOUNDARY_CAVEATS_BY_ID.get(
            vid,
            "Unverified administrative registry status; valid EPSG:4326 geometry.",
        )
        rep["manifest_provenance"] = _extract_manifest_s2_2026_provenance(vid, docs_dir=docs_dir)
        village_records.append(rep)

        pixel_store[vid] = _extract_validated_village_pixels(
            vid,
            near_zero_threshold=near_zero_threshold,
            media_root=media_root,
            docs_dir=docs_dir,
            aoi_mask=custom_mask,
        )

    generated_at = datetime.now(timezone.utc).isoformat()
    rj_reports = [r for r in village_records if r["state"] == "Rajasthan"]
    up_reports = [r for r in village_records if r["state"] == "Uttar Pradesh"]

    regional_payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "statistical_definitions": {
            "accumulator_dtype": "float64",
            "std_ddof": 0,
            "percentile_method": PERCENTILE_METHOD,
            "near_zero_threshold": float(near_zero_threshold),
            "near_zero_note": NEAR_ZERO_NOTE,
        },
        "regions": {
            "rajasthan": _build_region_summary("rajasthan", "Rajasthan", rj_reports, pixel_store, near_zero_threshold),
            "uttar_pradesh": _build_region_summary("uttar_pradesh", "Uttar Pradesh", up_reports, pixel_store, near_zero_threshold),
            "all_pilot_villages": _build_region_summary("all_pilot_villages", "All 20 Pilot Villages", village_records, pixel_store, near_zero_threshold),
        },
        "scientific_guardrails": list(CROSS_VILLAGE_SCIENTIFIC_CAVEATS),
    }

    village_payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "village_count": len(village_records),
        "s1_included_count": sum(1 for r in village_records if r["s1"]["available"]),
        "statistical_definitions": regional_payload["statistical_definitions"],
        "scientific_guardrails": list(CROSS_VILLAGE_SCIENTIFIC_CAVEATS),
        "villages": village_records,
    }

    out_path = Path(output_dir) if output_dir is not None else get_default_phase4_8c_output_dir(docs_dir=docs_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    json_village_path = out_path / "phase4_8c_village_comparison.json"
    csv_village_path = out_path / "phase4_8c_village_comparison.csv"
    json_regional_path = out_path / "phase4_8c_regional_comparison.json"
    md_path = out_path / "phase4_8c_methodology.md"

    json_village_path.write_text(json.dumps(village_payload, indent=2, allow_nan=False), encoding="utf-8")
    json_regional_path.write_text(json.dumps(regional_payload, indent=2, allow_nan=False), encoding="utf-8")

    flat_rows = [_flatten_village_csv_row(r) for r in village_records]
    with open(csv_village_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(flat_rows[0].keys()))
        writer.writeheader()
        writer.writerows(flat_rows)

    md_path.write_text(_build_methodology_markdown(village_records, regional_payload), encoding="utf-8")

    return {
        "output_dir": str(out_path),
        "files": {
            "village_comparison_json": str(json_village_path),
            "village_comparison_csv": str(csv_village_path),
            "regional_comparison_json": str(json_regional_path),
            "methodology_md": str(md_path),
        },
        "village_count": len(village_records),
        "s1_included_count": village_payload["s1_included_count"],
        "regional_payload": regional_payload,
        "village_payload": village_payload,
    }
