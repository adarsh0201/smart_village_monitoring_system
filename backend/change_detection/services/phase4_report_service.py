"""
Phase 4.8E — Read-Only Reporting Artifact Loader & Validation Service.

Loads, validates, and serves the canonical Phase 4.8C and Phase 4.8D reporting
artifacts under `docs/phase4_verification/` without accessing GeoTIFFs,
PostGIS, or recomputing statistics at request time.
"""

import csv
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings

EXPECTED_SCHEMA_VERSION = "1.0.0"
EXPECTED_VILLAGE_COUNT = 20
EXPECTED_S1_ELIGIBLE_COUNT = 19
REQUIRED_REGIONS = ("rajasthan", "uttar_pradesh", "all_pilot_villages")

DOWNLOAD_ALLOWLIST = {
    "villages_csv": {
        "subdir": "phase4_8d",
        "filename": "phase4_8d_village_interpretation.csv",
        "content_type": "text/csv; charset=utf-8",
        "download_name": "phase4_8d_village_interpretation.csv",
    },
    "regional_json": {
        "subdir": "phase4_8d",
        "filename": "phase4_8d_regional_interpretation.json",
        "content_type": "application/json",
        "download_name": "phase4_8d_regional_interpretation.json",
    },
    "environmental_report_md": {
        "subdir": "phase4_8d",
        "filename": "phase4_8d_environmental_change_report.md",
        "content_type": "text/markdown; charset=utf-8",
        "download_name": "phase4_8d_environmental_change_report.md",
    },
}


class Phase4ReportError(RuntimeError):
    """Raised when canonical Phase 4.8C/4.8D artifacts are missing, malformed, or inconsistent."""


class Phase4ReportNotFoundError(LookupError):
    """Raised when a requested village ID is not present in the verified 20-village report."""


def get_default_verification_root(docs_dir: Optional[Path] = None) -> Path:
    if docs_dir is not None:
        return Path(docs_dir).resolve()
    return (Path(settings.BASE_DIR).parent / "docs" / "phase4_verification").resolve()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _reject_non_finite(constant: str) -> None:
    raise ValueError(f"Non-finite JSON constant not permitted: {constant!r}")


def _load_strict_json(path: Path, label: str) -> Dict[str, Any]:
    if not path.is_file():
        raise Phase4ReportError(f"Canonical artifact missing: {label}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_non_finite)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise Phase4ReportError(f"Canonical artifact unreadable or invalid JSON: {label}") from exc
    if not isinstance(data, dict):
        raise Phase4ReportError(f"Canonical artifact root must be a JSON object: {label}")
    return data


def _resolve_canonical_paths(docs_dir: Optional[Path] = None) -> Dict[str, Path]:
    root = get_default_verification_root(docs_dir=docs_dir)
    return {
        "metadata_json": root / "phase4_8d" / "phase4_8d_report_metadata.json",
        "regional_json": root / "phase4_8d" / "phase4_8d_regional_interpretation.json",
        "village_csv": root / "phase4_8d" / "phase4_8d_village_interpretation.csv",
        "markdown_report": root / "phase4_8d" / "phase4_8d_environmental_change_report.md",
        "phase4_8c_village_json": root / "phase4_8c" / "phase4_8c_village_comparison.json",
        "phase4_8c_regional_json": root / "phase4_8c" / "phase4_8c_regional_comparison.json",
    }


def _load_and_verify_metadata(paths: Dict[str, Path]) -> Dict[str, Any]:
    meta = _load_strict_json(paths["metadata_json"], "phase4_8d_report_metadata.json")
    if meta.get("schema_version") != EXPECTED_SCHEMA_VERSION:
        raise Phase4ReportError("Unsupported Phase 4.8D metadata schema_version")
    if meta.get("validation_status") != "VALID":
        raise Phase4ReportError("Phase 4.8D metadata validation_status is not VALID")
    if meta.get("village_count") != EXPECTED_VILLAGE_COUNT:
        raise Phase4ReportError("Unexpected village_count in Phase 4.8D metadata")
    if meta.get("s1_eligible_count") != EXPECTED_S1_ELIGIBLE_COUNT:
        raise Phase4ReportError("Unexpected s1_eligible_count in Phase 4.8D metadata")

    source_files = meta.get("source_files")
    if not isinstance(source_files, dict):
        raise Phase4ReportError("Missing source_files in Phase 4.8D metadata")

    for fname, path_key in (
        ("phase4_8c_village_comparison.json", "phase4_8c_village_json"),
        ("phase4_8c_regional_comparison.json", "phase4_8c_regional_json"),
    ):
        entry = source_files.get(fname)
        if not isinstance(entry, dict) or not isinstance(entry.get("sha256"), str):
            raise Phase4ReportError(f"Missing checksum entry for {fname}")
        target = paths[path_key]
        if not target.is_file():
            raise Phase4ReportError(f"Referenced source artifact missing: {fname}")
        if _sha256_file(target) != entry["sha256"]:
            raise Phase4ReportError(f"Checksum mismatch for {fname}")

    output_files = meta.get("output_files")
    if not isinstance(output_files, dict):
        raise Phase4ReportError("Missing output_files in Phase 4.8D metadata")

    for fname, path_key in (
        ("phase4_8d_village_interpretation.csv", "village_csv"),
        ("phase4_8d_regional_interpretation.json", "regional_json"),
        ("phase4_8d_environmental_change_report.md", "markdown_report"),
    ):
        entry = output_files.get(fname)
        if not isinstance(entry, dict) or not isinstance(entry.get("sha256"), str):
            raise Phase4ReportError(f"Missing output checksum entry for {fname}")
        target = paths[path_key]
        if not target.is_file():
            raise Phase4ReportError(f"Referenced output artifact missing: {fname}")
        if _sha256_file(target) != entry["sha256"]:
            raise Phase4ReportError(f"Output checksum mismatch for {fname}")

    return meta


def get_report_metadata(docs_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Return validated Phase 4.8D report metadata with internal filesystem paths stripped."""
    paths = _resolve_canonical_paths(docs_dir=docs_dir)
    meta = _load_and_verify_metadata(paths)

    sanitized_sources = {
        fname: {
            "filename": fname,
            "sha256": info["sha256"],
        }
        for fname, info in meta["source_files"].items()
    }
    sanitized_outputs = {
        fname: {
            "filename": fname,
            "sha256": info["sha256"],
        }
        for fname, info in meta["output_files"].items()
    }
    return {
        "schema_version": meta["schema_version"],
        "generated_at": meta["generated_at"],
        "validation_status": meta["validation_status"],
        "source_checksums": sanitized_sources,
        "output_checksums": sanitized_outputs,
        "village_count": meta["village_count"],
        "s2_eligible_count": meta.get("s2_eligible_count", EXPECTED_VILLAGE_COUNT),
        "s1_eligible_count": meta["s1_eligible_count"],
        "automated_status_counts": meta.get("automated_status_counts", {}),
        "human_review_counts": meta.get("human_review_counts", {}),
        "statistical_definitions": meta.get("statistical_definitions", {}),
        "known_caveats": meta.get("known_caveats", []),
    }


def get_regional_comparison(docs_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Return validated Phase 4.8D regional interpretation preserving equal_village and pooled_pixel."""
    paths = _resolve_canonical_paths(docs_dir=docs_dir)
    _load_and_verify_metadata(paths)
    reg = _load_strict_json(paths["regional_json"], "phase4_8d_regional_interpretation.json")

    regions = reg.get("regions")
    if not isinstance(regions, dict):
        raise Phase4ReportError("Missing regions object in regional interpretation")
    for key in REQUIRED_REGIONS:
        rblk = regions.get(key)
        if not isinstance(rblk, dict) or "equal_village" not in rblk or "pooled_pixel" not in rblk:
            raise Phase4ReportError(f"Malformed region block for {key}")

    return {
        "schema_version": reg.get("schema_version"),
        "generated_at": reg.get("generated_at"),
        "statistical_definitions": reg.get("statistical_definitions", {}),
        "regions": regions,
        "scientific_limitations": reg.get("scientific_limitations", []),
    }


def _load_validated_villages(paths: Dict[str, Path]) -> Tuple[Dict[int, Dict[str, Any]], Dict[int, Dict[str, str]]]:
    _load_and_verify_metadata(paths)
    vj = _load_strict_json(paths["phase4_8c_village_json"], "phase4_8c_village_comparison.json")
    villages = vj.get("villages")
    if not isinstance(villages, list) or len(villages) != EXPECTED_VILLAGE_COUNT:
        raise Phase4ReportError("Phase 4.8C village JSON must contain exactly 20 villages")

    by_id: Dict[int, Dict[str, Any]] = {}
    for rec in villages:
        if not isinstance(rec, dict) or "village_id" not in rec:
            raise Phase4ReportError("Malformed village record in Phase 4.8C JSON")
        vid = int(rec["village_id"])
        if vid in by_id:
            raise Phase4ReportError(f"Duplicate village_id {vid} in Phase 4.8C JSON")
        by_id[vid] = rec

    s1_count = sum(1 for r in by_id.values() if isinstance(r.get("s1"), dict) and r["s1"].get("available"))
    if s1_count != EXPECTED_S1_ELIGIBLE_COUNT:
        raise Phase4ReportError(f"Expected {EXPECTED_S1_ELIGIBLE_COUNT} SAR-eligible villages, got {s1_count}")

    csv_path = paths["village_csv"]
    if not csv_path.is_file():
        raise Phase4ReportError("Canonical Phase 4.8D village CSV missing")
    try:
        with open(csv_path, newline="", encoding="utf-8") as fh:
            csv_rows = list(csv.DictReader(fh))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise Phase4ReportError("Failed to read Phase 4.8D village CSV") from exc

    if len(csv_rows) != EXPECTED_VILLAGE_COUNT:
        raise Phase4ReportError("Phase 4.8D village CSV must contain exactly 20 rows")

    csv_by_id: Dict[int, Dict[str, str]] = {}
    for row in csv_rows:
        try:
            vid = int(row["village_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise Phase4ReportError("Malformed village_id in Phase 4.8D CSV") from exc
        if vid in csv_by_id:
            raise Phase4ReportError(f"Duplicate village_id {vid} in Phase 4.8D CSV")
        if vid not in by_id:
            raise Phase4ReportError(f"CSV village_id {vid} missing from Phase 4.8C JSON")

        vrec = by_id[vid]
        _verify_village_row_parity(vid, vrec, row)
        csv_by_id[vid] = row

    if set(csv_by_id.keys()) != set(by_id.keys()):
        raise Phase4ReportError("Village ID sets differ between Phase 4.8C JSON and Phase 4.8D CSV")

    return by_id, csv_by_id


def _parse_csv_int(row: Dict[str, str], col: str, vid: int) -> int:
    val = row.get(col)
    if val is None or val == "":
        raise Phase4ReportError(f"Missing required integer CSV field {col} for ID {vid}")
    try:
        return int(val)
    except (TypeError, ValueError) as exc:
        raise Phase4ReportError(f"Malformed integer CSV field {col} for ID {vid}") from exc


def _parse_csv_float(row: Dict[str, str], col: str, vid: int) -> float:
    val = row.get(col)
    if val is None or val == "":
        raise Phase4ReportError(f"Missing required float CSV field {col} for ID {vid}")
    try:
        fval = float(val)
    except (TypeError, ValueError) as exc:
        raise Phase4ReportError(f"Malformed float CSV field {col} for ID {vid}") from exc
    if fval != fval:  # NaN check
        raise Phase4ReportError(f"Non-finite float CSV field {col} for ID {vid}")
    return fval


def _verify_village_row_parity(vid: int, vrec: Dict[str, Any], row: Dict[str, str]) -> None:
    # Identity & provenance parity
    prov = vrec.get("provenance") or {}
    m_prov = vrec.get("manifest_provenance") or {}
    sa = vrec.get("scientific_audit") if isinstance(vrec.get("scientific_audit"), dict) else {}
    hr = vrec.get("human_review") if isinstance(vrec.get("human_review"), dict) else {}

    expected_s2_2026_dates = (
        "|".join(prov.get("s2_2026_observation_dates", []))
        if isinstance(prov.get("s2_2026_observation_dates"), list)
        else prov.get("s2_2026_observation_dates")
    )
    str_checks = (
        ("village_name", vrec.get("village_name")),
        ("state", vrec.get("state")),
        ("automated_status", sa.get("phase4_6_classification", "NOT_AVAILABLE")),
        ("human_review_status", hr.get("review_status", "UNREVIEWED")),
        ("visually_inspected", str(bool(hr.get("visual_inspection_completed", False)))),
        ("s2_2026_source_mode", prov.get("s2_2026_source_mode")),
        ("s2_2024_acquisition_date", prov.get("s2_2024_acquisition_date")),
        ("s2_2026_geotiff_dates", expected_s2_2026_dates),
        ("manifest_s2_2026_acquisition_date", m_prov.get("s2_2026_acquisition_date", "NOT_AVAILABLE")),
        ("boa_add_offset_corrected", prov.get("boa_add_offset_corrected")),
    )
    for col, expected in str_checks:
        if row.get(col) != expected:
            raise Phase4ReportError(f"JSON/CSV mismatch for {col} (village ID {vid})")

    if _parse_csv_int(row, "aoi_denominator_px", vid) != vrec.get("aoi_denominator_px"):
        raise Phase4ReportError(f"JSON/CSV mismatch for aoi_denominator_px (village ID {vid})")

    # S2 NDVI & NDWI parity
    for idx_name in ("ndvi", "ndwi"):
        blk = (vrec.get("s2") or {}).get(idx_name) or {}
        if _parse_csv_int(row, f"{idx_name}_valid_px", vid) != blk.get("valid_pixel_count"):
            raise Phase4ReportError(f"JSON/CSV mismatch for {idx_name}_valid_px (village ID {vid})")
        if abs(_parse_csv_float(row, f"{idx_name}_coverage_pct", vid) - blk.get("valid_coverage_pct")) > 1e-4:
            raise Phase4ReportError(f"JSON/CSV mismatch for {idx_name}_coverage_pct (village ID {vid})")
        for epoch_k in ("epoch_2024", "epoch_2026"):
            yr = "2024" if epoch_k == "epoch_2024" else "2026"
            for stat in ("mean", "median"):
                if abs(_parse_csv_float(row, f"{idx_name}_{yr}_{stat}", vid) - blk[epoch_k][stat]) > 1e-4:
                    raise Phase4ReportError(f"JSON/CSV mismatch for {idx_name}_{yr}_{stat} (village ID {vid})")
        for stat in ("mean", "median", "std", "min", "max", "p10", "p25", "p75", "p90"):
            if abs(_parse_csv_float(row, f"delta_{idx_name}_{stat}", vid) - blk["delta"][stat]) > 1e-4:
                raise Phase4ReportError(f"JSON/CSV mismatch for delta_{idx_name}_{stat} (village ID {vid})")
        for dk in ("negative_count", "near_zero_count", "positive_count"):
            if _parse_csv_int(row, f"delta_{idx_name}_{dk}", vid) != blk["distribution"][dk]:
                raise Phase4ReportError(f"JSON/CSV mismatch for delta_{idx_name}_{dk} (village ID {vid})")
        for dk in ("negative_pct", "near_zero_pct", "positive_pct"):
            if abs(_parse_csv_float(row, f"delta_{idx_name}_{dk}", vid) - blk["distribution"][dk]) > 1e-4:
                raise Phase4ReportError(f"JSON/CSV mismatch for delta_{idx_name}_{dk} (village ID {vid})")

    # S1 SAR parity (and empty-string enforcement for excluded Mandawa)
    s1 = vrec.get("s1") or {}
    s1_avail = bool(s1.get("available"))
    if row.get("s1_available") != str(s1_avail):
        raise Phase4ReportError(f"JSON/CSV mismatch for s1_available (village ID {vid})")
    if row.get("s1_status") != s1.get("status"):
        raise Phase4ReportError(f"JSON/CSV mismatch for s1_status (village ID {vid})")
    if row.get("s1_exclusion_reason") != (s1.get("exclusion_reason") or ""):
        raise Phase4ReportError(f"JSON/CSV mismatch for s1_exclusion_reason (village ID {vid})")

    for layer_id in ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi"):
        if not s1_avail:
            if row.get(f"{layer_id}_valid_px") != "" or row.get(f"{layer_id}_coverage_pct") != "":
                raise Phase4ReportError(f"Excluded SAR village ID {vid} must have empty {layer_id} count/coverage")
            for stat in ("mean", "median", "std", "min", "max", "p10", "p25", "p75", "p90"):
                if row.get(f"{layer_id}_{stat}") != "":
                    raise Phase4ReportError(f"Excluded SAR village ID {vid} must have empty {layer_id}_{stat}")
        else:
            lm = (s1.get("metrics") or {}).get(layer_id) or {}
            if _parse_csv_int(row, f"{layer_id}_valid_px", vid) != lm.get("valid_pixel_count"):
                raise Phase4ReportError(f"JSON/CSV mismatch for {layer_id}_valid_px (village ID {vid})")
            if abs(_parse_csv_float(row, f"{layer_id}_coverage_pct", vid) - lm.get("valid_coverage_pct")) > 1e-4:
                raise Phase4ReportError(f"JSON/CSV mismatch for {layer_id}_coverage_pct (village ID {vid})")
            for stat in ("mean", "median", "std", "min", "max", "p10", "p25", "p75", "p90"):
                if abs(_parse_csv_float(row, f"{layer_id}_{stat}", vid) - lm.get(stat)) > 1e-4:
                    raise Phase4ReportError(f"JSON/CSV mismatch for {layer_id}_{stat} (village ID {vid})")


def get_village_report(village_id: int, docs_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Return combined validated Phase 4.8C + 4.8D report for a single village."""
    paths = _resolve_canonical_paths(docs_dir=docs_dir)
    by_id, csv_by_id = _load_validated_villages(paths)

    if village_id not in by_id:
        raise Phase4ReportNotFoundError(f"Village ID {village_id} not found in Phase 4.8 report.")

    vrec = by_id[village_id]
    crow = csv_by_id[village_id]

    return {
        "village_id": vrec["village_id"],
        "village_name": vrec["village_name"],
        "state": vrec["state"],
        "canonical_crs": vrec["canonical_crs"],
        "canonical_shape": vrec["canonical_shape"],
        "aoi_denominator_px": vrec["aoi_denominator_px"],
        "statistical_definitions": vrec["statistical_definitions"],
        "provenance": vrec["provenance"],
        "manifest_provenance": vrec.get("manifest_provenance"),
        "registry_status": vrec.get("registry_status"),
        "boundary_caveat": vrec.get("boundary_caveat"),
        "s2": vrec["s2"],
        "s1": vrec["s1"],
        "scientific_audit": vrec["scientific_audit"],
        "human_review": vrec["human_review"],
        "phase4_8d_interpretation": {
            "automated_status": crow["automated_status"],
            "human_review_status": crow["human_review_status"],
            "visually_inspected": crow["visually_inspected"] == "True",
            "caveats": crow["caveats"],
        },
        "limitations": vrec.get("limitations", []),
        "scientific_guardrails": vrec.get("scientific_guardrails", []),
    }


def open_download_artifact(artifact_key: str, docs_dir: Optional[Path] = None) -> Tuple[Any, str, str]:
    """
    Validate canonical Phase 4.8D artifacts and open an allowlisted file handle
    for FileResponse streaming.
    """
    if artifact_key not in DOWNLOAD_ALLOWLIST:
        raise Phase4ReportError("Requested download artifact is not in allowlist")

    paths = _resolve_canonical_paths(docs_dir=docs_dir)
    _load_and_verify_metadata(paths)

    if artifact_key == "villages_csv":
        _load_validated_villages(paths)
    elif artifact_key == "regional_json":
        _load_strict_json(paths["regional_json"], "phase4_8d_regional_interpretation.json")

    spec = DOWNLOAD_ALLOWLIST[artifact_key]
    root = get_default_verification_root(docs_dir=docs_dir)
    file_path = (root / spec["subdir"] / spec["filename"]).resolve()
    try:
        file_path.relative_to(root)
    except ValueError as exc:
        raise Phase4ReportError("Resolved download path escapes verification root") from exc

    if not file_path.is_file():
        raise Phase4ReportError(f"Canonical download artifact missing: {spec['filename']}")

    try:
        fh = open(file_path, "rb")
    except OSError as exc:
        raise Phase4ReportError(f"Failed to open canonical download artifact: {spec['filename']}") from exc

    return fh, spec["content_type"], spec["download_name"]
