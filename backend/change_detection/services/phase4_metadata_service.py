"""
Runtime Phase 4 metadata and raster inventory retrieval service.

Independent of HTTP request handling and independent of `docs/` at runtime.
Reads strictly from the validated derived artifact `backend/change_detection/data/phase4_metadata.json`.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from change_detection.services.metadata_builder import (
    MetadataValidationError,
    SCHEMA_VERSION,
    compute_record_counts_from_villages,
    get_default_output_path,
)
from change_detection.services.raster_inventory import (
    EXCLUDED_S1_VILLAGE_IDS,
    build_full_raster_inventory,
    build_village_raster_inventory,
)
from change_detection.visualization_config import (
    COMPARISON_DESIGN,
    get_all_layer_configs_dict,
)


class Phase4MetadataError(RuntimeError):
    """Raised when the derived Phase 4 metadata artifact is missing, malformed, or invalid."""


REQUIRED_VILLAGE_FIELDS = {
    "village_id",
    "village_name",
    "state",
    "technical_s2_status",
    "technical_s1_status",
    "phase4_6_classification",
    "human_decision",
    "visual_inspection_completed",
    "review_status",
    "reviewer_observations",
    "contextual_evidence",
    "limitations",
    "phase4_5_metrics",
}


def load_phase4_metadata_artifact(metadata_path: Optional[Path] = None) -> Dict[str, Any]:
    """
    Load and validate the derived `phase4_metadata.json` runtime artifact.

    Raises Phase4MetadataError explicitly if missing, unreadable, or invalid.
    """
    path = Path(metadata_path) if metadata_path is not None else get_default_output_path()
    if not path.is_file():
        raise Phase4MetadataError(f"Generated Phase 4 metadata artifact not found: {path}")

    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise Phase4MetadataError(f"Failed to parse Phase 4 metadata artifact {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise Phase4MetadataError("Phase 4 metadata artifact root must be a JSON object")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise Phase4MetadataError(
            f"Unsupported Phase 4 metadata schema_version: {data.get('schema_version')!r}"
        )
    if data.get("validation_status") != "VALID":
        raise Phase4MetadataError(
            f"Phase 4 metadata validation_status is not VALID: {data.get('validation_status')!r}"
        )

    stored_counts = data.get("record_counts")
    if not isinstance(stored_counts, dict):
        raise Phase4MetadataError("Phase 4 metadata artifact missing valid 'record_counts' object")

    villages = data.get("villages")
    if not isinstance(villages, dict) or len(villages) == 0:
        raise Phase4MetadataError("Phase 4 metadata artifact contains no village records")

    for vid_key, rec in villages.items():
        if not isinstance(rec, dict) or not REQUIRED_VILLAGE_FIELDS.issubset(rec.keys()):
            missing = REQUIRED_VILLAGE_FIELDS - set(rec.keys()) if isinstance(rec, dict) else REQUIRED_VILLAGE_FIELDS
            raise Phase4MetadataError(f"Village {vid_key} missing required metadata fields: {sorted(missing)}")

    try:
        computed_counts = compute_record_counts_from_villages(villages)
    except MetadataValidationError as exc:
        raise Phase4MetadataError(f"Invalid village record in Phase 4 metadata artifact: {exc}") from exc

    if set(stored_counts.keys()) != set(computed_counts.keys()) or any(
        stored_counts.get(k) != v for k, v in computed_counts.items()
    ):
        raise Phase4MetadataError(
            f"Phase 4 metadata record_counts inconsistency: stored={stored_counts} != computed={computed_counts}"
        )

    return data


def get_village_phase4_bundle(
    village_id: int,
    metadata_path: Optional[Path] = None,
    media_root: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Retrieve combined raster inventory, layer configs, comparison dates,
    automated scientific classification, human review, and exclusions for one village.
    """
    artifact = load_phase4_metadata_artifact(metadata_path=metadata_path)
    vrec = artifact["villages"].get(str(int(village_id)))
    if vrec is None:
        raise Phase4MetadataError(f"Village ID {village_id} not present in Phase 4 metadata artifact")

    metrics = vrec.get("phase4_5_metrics") or {}
    inventory = build_village_raster_inventory(
        village_id=int(village_id),
        village_name=vrec["village_name"],
        media_root=media_root,
        s2_coverage_pct=metrics.get("s2_coverage_pct"),
        s1_coverage_pct=metrics.get("s1_coverage_pct"),
    )

    exclusions: List[str] = []
    if int(village_id) in EXCLUDED_S1_VILLAGE_IDS:
        exclusions.append(EXCLUDED_S1_VILLAGE_IDS[int(village_id)])

    return {
        "village_id": vrec["village_id"],
        "village_name": vrec["village_name"],
        "state": vrec["state"],
        "comparison_design": artifact.get("comparison_design", COMPARISON_DESIGN),
        "layer_configs": get_all_layer_configs_dict(),
        "raster_inventory": inventory,
        "scientific_audit": {
            "phase4_6_classification": vrec["phase4_6_classification"],
            "technical_s2_status": vrec["technical_s2_status"],
            "technical_s1_status": vrec["technical_s1_status"],
            "ndvi_neighbor_corr": vrec.get("ndvi_neighbor_corr"),
            "edge_to_interior_ratio": vrec.get("edge_to_interior_ratio"),
            "explanation": vrec.get("phase4_6_explanation"),
        },
        "human_review": {
            "human_decision": vrec["human_decision"],
            "visual_inspection_completed": vrec["visual_inspection_completed"],
            "review_status": vrec["review_status"],
            "reviewer_observations": vrec["reviewer_observations"],
            "contextual_evidence": vrec["contextual_evidence"],
            "limitations": vrec["limitations"],
        },
        "exclusions": exclusions,
        "review_limitations": artifact.get("review_limitations", []),
        "metadata_provenance": {
            "schema_version": artifact["schema_version"],
            "generated_at": artifact["generated_at"],
            "validation_status": artifact["validation_status"],
        },
    }


def get_all_villages_phase4_inventory(
    metadata_path: Optional[Path] = None,
    media_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieve full 20-village Phase 4.5 raster inventory combined with metadata provenance."""
    artifact = load_phase4_metadata_artifact(metadata_path=metadata_path)
    villages_input = []
    for rec in artifact["villages"].values():
        m = rec.get("phase4_5_metrics") or {}
        villages_input.append(
            {
                "village_id": rec["village_id"],
                "village_name": rec["village_name"],
                "s2_coverage_pct": m.get("s2_coverage_pct"),
                "s1_coverage_pct": m.get("s1_coverage_pct"),
            }
        )
    inv = build_full_raster_inventory(villages_input, media_root=media_root)
    return {
        "schema_version": artifact["schema_version"],
        "generated_at": artifact["generated_at"],
        "record_counts": artifact["record_counts"],
        "layer_counts": inv["layer_counts"],
        "villages": inv["villages"],
    }
