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


def get_supported_year_pairs_registry_path() -> Path:
    """Return derived runtime artifact path for multi-year supported pairs."""
    return get_default_output_path().parent / "supported_year_pairs_registry.json"


def load_supported_year_pairs_registry(
    registry_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    path = Path(registry_path) if registry_path is not None else get_supported_year_pairs_registry_path()
    if not path.is_file():
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise Phase4MetadataError(f"Failed to parse year-pairs registry {path}: {exc}") from exc


def get_village_year_pair_record(
    village_id: int,
    pair_id: str,
    registry_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    reg = load_supported_year_pairs_registry(registry_path=registry_path)
    if reg is None:
        return None
    vrec = reg.get("villages", {}).get(str(int(village_id)))
    if vrec is None or pair_id not in (vrec.get("pairs") or {}):
        return None
    return {"village_entry": vrec, "pair_data": vrec["pairs"][pair_id], "registry": reg}


def get_expanded_metadata_path() -> Path:
    """Return derived runtime artifact path for Phase 7.8 expanded villages."""
    return get_default_output_path().parent / "expanded_change_detection_metadata.json"


def load_expanded_change_detection_artifact(
    expanded_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """
    Load the Phase 7.8 expanded change-detection runtime artifact if present.
    Returns None if not yet generated; raises Phase4MetadataError if malformed.
    """
    path = Path(expanded_path) if expanded_path is not None else get_expanded_metadata_path()
    if not path.is_file():
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise Phase4MetadataError(f"Failed to parse expanded change detection artifact {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("villages"), list):
        raise Phase4MetadataError("Expanded change detection artifact malformed")
    return data


def get_village_change_detection_record(
    village_id: int,
    metadata_path: Optional[Path] = None,
    expanded_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """
    Explicitly resolve a village's change-detection record from either the original
    20-village Phase 4 manifest or the expanded 82-village manifest.
    Returns None if not present in either manifest (never uses numeric ID thresholds).
    """
    artifact = load_phase4_metadata_artifact(metadata_path=metadata_path)
    rec = artifact["villages"].get(str(int(village_id)))
    if rec is not None:
        return {"cohort": "original_pilot_20", "record": rec, "artifact": artifact}

    expanded = load_expanded_change_detection_artifact(expanded_path=expanded_path)
    if expanded is not None:
        for item in expanded.get("villages", []):
            if int(item.get("village_id", -1)) == int(village_id):
                return {"cohort": "expanded_monitoring_100", "record": item, "artifact": expanded}
    return None


def get_village_phase4_bundle(
    village_id: int,
    metadata_path: Optional[Path] = None,
    media_root: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Retrieve combined raster inventory, layer configs, comparison dates,
    automated scientific classification, human review, and exclusions for one village.
    """
    resolved = get_village_change_detection_record(village_id, metadata_path=metadata_path)
    if resolved is None:
        raise Phase4MetadataError(f"Village ID {village_id} not present in Change Detection metadata artifacts")

    cohort = resolved["cohort"]
    vrec = resolved["record"]
    artifact = resolved["artifact"]

    if cohort == "expanded_monitoring_100":
        s2_excl = vrec.get("s2_exclusion_reason")
        s1_excl = vrec.get("s1_exclusion_reason")
        inventory = build_village_raster_inventory(
            village_id=int(village_id),
            village_name=vrec["village_name"],
            media_root=media_root,
            s2_coverage_pct=vrec.get("s2_coverage_pct"),
            s1_coverage_pct=vrec.get("s1_coverage_pct"),
            cohort=cohort,
            s2_exclusion_reason=s2_excl,
            s1_exclusion_reason=s1_excl,
        )
        exclusions = [e for e in (s2_excl, s1_excl) if e]
        layers = vrec.get("layers") or {}
        ndvi_l = layers.get("delta_ndvi") or {}
        ndwi_l = layers.get("delta_ndwi") or {}
        vv_l = layers.get("delta_vv_db") or {}
        vh_l = layers.get("delta_vh_db") or {}
        cr_l = layers.get("delta_cr_db") or {}
        rvi_l = layers.get("delta_rvi") or {}
        return {
            "cohort": cohort,
            "village_id": vrec["village_id"],
            "village_name": vrec["village_name"],
            "state": vrec["state"],
            "comparison_design": COMPARISON_DESIGN,
            "layer_configs": get_all_layer_configs_dict(),
            "raster_inventory": inventory,
            "phase4_5_metrics": {
                "aoi_denominator_px": vrec.get("aoi_pixels"),
                "aoi_area_ha_6933": vrec.get("aoi_area_ha_6933"),
                "s2_valid_px": ndvi_l.get("valid_px"),
                "s2_coverage_pct": vrec.get("s2_coverage_pct"),
                "s1_included": bool(vrec.get("s1_available")),
                "s1_valid_px": vv_l.get("valid_px"),
                "s1_coverage_pct": vrec.get("s1_coverage_pct"),
                "delta_ndvi_mean": ndvi_l.get("mean"),
                "delta_ndvi_std": ndvi_l.get("std"),
                "delta_ndwi_mean": ndwi_l.get("mean"),
                "delta_vv_mean_db": vv_l.get("mean"),
                "delta_vh_mean_db": vh_l.get("mean"),
                "delta_cr_mean_db": cr_l.get("mean"),
                "delta_rvi_mean": rvi_l.get("mean"),
                "layers": layers,
            },
            "observation_dates": {
                "s2_2024_dates": vrec.get("s2_2024_dates", []),
                "s2_2026_dates": vrec.get("s2_2026_dates", []),
                "s1_2024_date": vrec.get("s1_2024_date"),
                "s1_2026_date": vrec.get("s1_2026_date"),
                "s1_2024_orbit": vrec.get("s1_2024_orbit"),
                "s1_2026_orbit": vrec.get("s1_2026_orbit"),
                "s1_orbit_match": vrec.get("s1_orbit_match"),
            },
            "scientific_audit": {
                "phase4_6_classification": vrec["scientific_interpretation_status"],
                "technical_s2_status": vrec["technical_s2_status"],
                "technical_s1_status": vrec["technical_s1_status"],
                "ndvi_neighbor_corr": ndvi_l.get("spatial_coherence"),
                "edge_to_interior_ratio": None,
                "explanation": " | ".join(vrec.get("caveats") or []) or "Validated 2024 vs 2026 bi-temporal satellite comparison.",
            },
            "human_review": {
                "human_decision": "UNREVIEWED",
                "visual_inspection_completed": False,
                "review_status": "UNREVIEWED",
                "reviewer_observations": "",
                "contextual_evidence": "",
                "limitations": "Visual human review has not been conducted for this expanded monitoring village.",
            },
            "exclusions": exclusions,
            "review_limitations": [
                "Expanded monitoring village has not undergone visual human review (UNREVIEWED).",
                "Two-period comparison only (Oct–Nov 2024 vs Oct–Nov 2026); does not establish environmental causation or LULC transitions.",
            ],
            "metadata_provenance": {
                "schema_version": artifact.get("schema_version", "2.0.0"),
                "generated_at": artifact.get("generated_at"),
                "validation_status": "VALID",
            },
        }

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
