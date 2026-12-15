"""
Phase 4 metadata artifact builder and validator (Option 3 architecture).

Builds `backend/change_detection/data/phase4_metadata.json` from canonical
scientific deliverables under `docs/phase4_verification/`, validating schema,
counts, source checksums, and strict separation of automated vs human review.
"""

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from django.conf import settings

from change_detection.visualization_config import (
    COMPARISON_DESIGN,
    get_all_layer_configs_dict,
)

SCHEMA_VERSION = "1.0.0"


class MetadataValidationError(ValueError):
    """Raised when canonical Phase 4 audit sources are missing, malformed, or inconsistent."""


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def get_default_docs_dir() -> Path:
    """Return canonical docs/phase4_verification directory."""
    return Path(settings.BASE_DIR).parent / "docs" / "phase4_verification"


def get_default_output_path() -> Path:
    """Return derived runtime artifact path under backend/change_detection/data/."""
    return Path(settings.BASE_DIR) / "change_detection" / "data" / "phase4_metadata.json"


def _parse_float(val: Optional[str]) -> Optional[float]:
    if val is None or val == "":
        return None
    return float(val)


def _parse_int(val: Optional[str]) -> Optional[int]:
    if val is None or val == "":
        return None
    return int(val)


def build_phase4_metadata(docs_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Read, cross-validate, and package canonical Phase 4.5 / 4.6 / 4.6.2 metadata."""
    docs_path = Path(docs_dir) if docs_dir is not None else get_default_docs_dir()

    interp_csv = docs_path / "phase4_6_village_interpretation.csv"
    review_json = docs_path / "phase4_6_human_review.json"
    metrics_csv = docs_path / "change_detection_village_metrics_4_5.csv"

    required_files = [interp_csv, review_json, metrics_csv]
    for req in required_files:
        if not req.is_file():
            raise MetadataValidationError(f"Required canonical source file missing: {req}")

    source_provenance = {
        req.name: {
            "filename": req.name,
            "sha256": _sha256_file(req),
        }
        for req in required_files
    }

    # 1. Load Phase 4.5 village metrics
    metrics_by_id: Dict[int, Dict[str, Any]] = {}
    with open(metrics_csv, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            try:
                vid = int(row["village_id"])
            except (KeyError, TypeError, ValueError) as exc:
                raise MetadataValidationError(f"Malformed village_id in {metrics_csv.name}: {row}") from exc
            metrics_by_id[vid] = {
                "aoi_denominator_px": _parse_int(row.get("aoi_denominator_px")),
                "s2_valid_px": _parse_int(row.get("s2_valid_px")),
                "s2_coverage_pct": _parse_float(row.get("s2_coverage_pct")),
                "s1_included": str(row.get("s1_included", "")).strip().lower() == "true",
                "s1_valid_px": _parse_int(row.get("s1_valid_px")),
                "s1_coverage_pct": _parse_float(row.get("s1_coverage_pct")),
                "delta_ndvi_mean": _parse_float(row.get("delta_ndvi_mean")),
                "delta_ndvi_std": _parse_float(row.get("delta_ndvi_std")),
                "delta_ndwi_mean": _parse_float(row.get("delta_ndwi_mean")),
                "delta_vv_mean_db": _parse_float(row.get("delta_vv_mean_db")),
                "delta_vh_mean_db": _parse_float(row.get("delta_vh_mean_db")),
                "delta_cr_mean_db": _parse_float(row.get("delta_cr_mean_db")),
                "delta_rvi_mean": _parse_float(row.get("delta_rvi_mean")),
            }

    # 2. Load Phase 4.6 automated interpretations
    interp_rows: List[Dict[str, Any]] = []
    with open(interp_csv, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            try:
                vid = int(row["village_id"])
                cls = row["scientific_interpretation_status"].strip()
                s2_st = row["technical_s2_status"].strip()
                s1_st = row["technical_s1_status"].strip()
            except (KeyError, TypeError, ValueError) as exc:
                raise MetadataValidationError(f"Malformed row in {interp_csv.name}: {row}") from exc
            if cls not in {"CREDIBLE_PATTERN", "CONDITIONAL_PATTERN"}:
                raise MetadataValidationError(
                    f"Unexpected scientific_interpretation_status {cls!r} for village {vid}"
                )
            interp_rows.append(
                {
                    "village_id": vid,
                    "village_name": row["village_name"].strip(),
                    "state": row["state"].strip(),
                    "technical_s2_status": s2_st,
                    "technical_s1_status": s1_st,
                    "phase4_6_classification": cls,
                    "ndvi_neighbor_corr": _parse_float(row.get("ndvi_neighbor_corr")),
                    "edge_to_interior_ratio": _parse_float(row.get("edge_to_interior_ratio")),
                    "phase4_6_explanation": row.get("explanation", "").strip(),
                }
            )

    if len(interp_rows) != 20:
        raise MetadataValidationError(f"Expected 20 automated interpretations, got {len(interp_rows)}")

    # 3. Load Phase 4.6.2 human review JSON
    try:
        with open(review_json, encoding="utf-8") as fh:
            review_doc = json.load(fh)
        review_records = review_doc["records"]
        review_limitations = list(review_doc.get("review_limitations", []))
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise MetadataValidationError(f"Malformed human-review JSON {review_json.name}: {exc}") from exc

    reviews_by_id: Dict[int, Dict[str, Any]] = {}
    for rec in review_records:
        try:
            vid = int(rec["village_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise MetadataValidationError(f"Malformed human-review record: {rec}") from exc
        if vid in reviews_by_id:
            raise MetadataValidationError(f"Duplicate human-review record for village {vid}")
        reviews_by_id[vid] = rec

    # 4. Merge and validate each village without fabricating missing reviews
    villages_payload: Dict[str, Dict[str, Any]] = {}
    credible_count = 0
    conditional_count = 0
    visually_inspected_count = 0
    agreed_not_inspected_count = 0
    unreviewed_count = 0

    for item in interp_rows:
        vid = item["village_id"]
        if vid not in metrics_by_id:
            raise MetadataValidationError(f"Village {vid} missing from {metrics_csv.name}")
        m = metrics_by_id[vid]

        if item["phase4_6_classification"] == "CREDIBLE_PATTERN":
            credible_count += 1
        else:
            conditional_count += 1

        rev = reviews_by_id.get(vid)
        if rev is not None:
            if rev.get("phase4_6_classification") != item["phase4_6_classification"]:
                raise MetadataValidationError(
                    f"Classification mismatch for village {vid}: "
                    f"{rev.get('phase4_6_classification')} != {item['phase4_6_classification']}"
                )
            human_decision = rev["human_decision"]
            visual_inspected = bool(rev["visual_inspection_completed"])
            review_status = rev["review_status"]
            reviewer_observations = list(rev.get("reviewer_observations", []))
            contextual_evidence = rev.get("contextual_evidence")
            limitations = rev.get("limitations")

            if review_status == "AGREE_VISUALLY_INSPECTED" and visual_inspected:
                visually_inspected_count += 1
            elif review_status == "AGREE_NOT_VISUALLY_INSPECTED" and not visual_inspected:
                agreed_not_inspected_count += 1
            else:
                raise MetadataValidationError(
                    f"Invalid review_status/visual_inspection_completed combination for village {vid}: "
                    f"{review_status} / {visual_inspected}"
                )
        else:
            unreviewed_count += 1
            human_decision = None
            visual_inspected = False
            review_status = "UNREVIEWED"
            reviewer_observations = []
            contextual_evidence = None
            limitations = (
                "Not yet human-reviewed in Phase 4.6.2; automated Phase 4.6 "
                "scientific interpretation only."
            )

        villages_payload[str(vid)] = {
            "village_id": vid,
            "village_name": item["village_name"],
            "state": item["state"],
            "technical_s2_status": item["technical_s2_status"],
            "technical_s1_status": item["technical_s1_status"],
            "phase4_6_classification": item["phase4_6_classification"],
            "ndvi_neighbor_corr": item["ndvi_neighbor_corr"],
            "edge_to_interior_ratio": item["edge_to_interior_ratio"],
            "phase4_6_explanation": item["phase4_6_explanation"],
            "human_decision": human_decision,
            "visual_inspection_completed": visual_inspected,
            "review_status": review_status,
            "reviewer_observations": reviewer_observations,
            "contextual_evidence": contextual_evidence,
            "limitations": limitations,
            "phase4_5_metrics": m,
        }

    # Enforce exact expected Phase 4.6 & 4.6.2 accounting using canonical counter
    record_counts = compute_record_counts_from_villages(villages_payload)
    if record_counts["credible_pattern"] != 2 or record_counts["conditional_pattern"] != 18:
        raise MetadataValidationError(
            f"Unexpected classification counts: credible={record_counts['credible_pattern']}, "
            f"conditional={record_counts['conditional_pattern']}"
        )
    if (
        record_counts["agree_visually_inspected"] != 7
        or record_counts["agree_not_visually_inspected"] != 1
        or record_counts["unreviewed"] != 12
    ):
        raise MetadataValidationError(
            f"Unexpected human-review counts: inspected={record_counts['agree_visually_inspected']}, "
            f"not_inspected={record_counts['agree_not_visually_inspected']}, "
            f"unreviewed={record_counts['unreviewed']}"
        )
    if villages_payload.get("34", {}).get("review_status") != "AGREE_NOT_VISUALLY_INSPECTED":
        raise MetadataValidationError("Tulsipur (ID 34) must have review_status='AGREE_NOT_VISUALLY_INSPECTED'")
    if villages_payload.get("3", {}).get("technical_s1_status") != "EXCLUDED_WITH_REASON":
        raise MetadataValidationError("Mandawa (ID 3) must have technical_s1_status='EXCLUDED_WITH_REASON'")

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "validation_status": "VALID",
        "comparison_design": COMPARISON_DESIGN,
        "review_limitations": review_limitations,
        "source_files": source_provenance,
        "record_counts": record_counts,
        "layer_configs": get_all_layer_configs_dict(),
        "villages": villages_payload,
    }


def compute_record_counts_from_villages(villages_payload: Dict[str, Dict[str, Any]]) -> Dict[str, int]:
    """
    Canonical counting logic shared between metadata generation and runtime validation.

    Calculates total, automated-classification, and human-review counts directly from
    the village records dictionary.
    """
    credible_count = 0
    conditional_count = 0
    visually_inspected_count = 0
    agreed_not_inspected_count = 0
    unreviewed_count = 0

    for vid_key, rec in villages_payload.items():
        cls = rec.get("phase4_6_classification")
        if cls == "CREDIBLE_PATTERN":
            credible_count += 1
        elif cls == "CONDITIONAL_PATTERN":
            conditional_count += 1
        else:
            raise MetadataValidationError(
                f"Invalid phase4_6_classification {cls!r} for village {vid_key}"
            )

        review_status = rec.get("review_status")
        visual_inspected = rec.get("visual_inspection_completed")
        if not isinstance(visual_inspected, bool):
            raise MetadataValidationError(
                f"Invalid visual_inspection_completed {visual_inspected!r} for village {vid_key}"
            )

        if review_status == "AGREE_VISUALLY_INSPECTED" and visual_inspected:
            visually_inspected_count += 1
        elif review_status == "AGREE_NOT_VISUALLY_INSPECTED" and not visual_inspected:
            agreed_not_inspected_count += 1
        elif review_status == "UNREVIEWED" and not visual_inspected:
            unreviewed_count += 1
        else:
            raise MetadataValidationError(
                f"Invalid review_status/visual_inspection_completed combination for village {vid_key}: "
                f"{review_status!r} / {visual_inspected!r}"
            )

    return {
        "total_villages": len(villages_payload),
        "credible_pattern": credible_count,
        "conditional_pattern": conditional_count,
        "human_reviewed": visually_inspected_count + agreed_not_inspected_count,
        "agree_visually_inspected": visually_inspected_count,
        "agree_not_visually_inspected": agreed_not_inspected_count,
        "unreviewed": unreviewed_count,
    }


def write_phase4_metadata_artifact(
    docs_dir: Optional[Path] = None,
    output_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Build, validate, and atomically write `phase4_metadata.json`."""
    payload = build_phase4_metadata(docs_dir=docs_dir)
    dest = Path(output_path) if output_path is not None else get_default_output_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    tmp_path.replace(dest)
    return payload
