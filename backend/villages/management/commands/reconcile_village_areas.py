"""
Safe, guarded reconciliation and rollback command for Village.area_hectares vs EPSG:6933 geometry area.

Safety & Integrity Guarantees:
- Strictly read-only `--dry-run` by default; NEVER modifies DB without `--apply`.
- Default `--classifications` is `utm_projection_drift` only; legacy discrepancies are
  never silently included unless explicitly requested via `--classifications`.
- Protected records (`ID 5` Kuldhara, `ID 4` Bhadla / synthetic 1.5 km buffers, or
  unestablished boundaries) are unconditionally excluded in application logic and
  cannot be included via CLI flags.
- `--apply` requires `--confirm-db <active_db>`, explicit `--classifications`,
  a pre-existing checksum-verified `--backup-file`, and `--expected-count <N>`.
- Inside `transaction.atomic()`, each target row is locked with `select_for_update()`
  and re-validated (classification, protected status, geometry WKB SHA-256, and
  original stored area) before writing ONLY `area_hectares` (and `updated_at`),
  aborting the entire transaction on any mismatch.
- `--rollback <backup_file>` defaults to dry-run and validates backup checksum,
  database identity, village identity, geometry WKB SHA-256, and post-apply
  `area_hectares` invariance before restoring original values.
- Note: JSON backups support field-level rollback only and do NOT replace a native
  PostgreSQL `pg_dump --format=custom` backup prior to production writes.
"""

import hashlib
import json
import os
from datetime import datetime, timezone as dt_timezone

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from villages.models import Village
from villages.services.area import (
    EQUAL_AREA_CRS,
    calculate_geometry_area_hectares,
    get_village_boundary_authority_meta,
    is_boundary_authority_unestablished,
)

BACKUP_SCHEMA_VERSION = "area_reconciliation_backup_v1"
AREA_CALCULATION_METHOD = "EPSG:6933 (calculate_geometry_area_hectares)"

SUPPORTED_UPDATABLE_CLASSIFICATIONS = (
    "utm_projection_drift",
    "legacy_seed_discrepancy",
    "missing_stored_area",
)

NON_UPDATABLE_CLASSIFICATIONS = (
    "aligned_within_tolerance",
    "boundary_authority_not_established",
    "synthetic_buffer_boundary",
    "missing_or_invalid_boundary",
)

PROTECTED_VILLAGE_IDS = {
    4: "synthetic_buffer_boundary",
    5: "boundary_authority_not_established",
}


def compute_geometry_wkb_sha256(geom):
    """Return deterministic SHA-256 hex digest of a GEOS geometry's WKB bytes."""
    if geom is None:
        return None
    return hashlib.sha256(bytes(geom.wkb)).hexdigest()


def compute_backup_checksum(payload_without_checksum):
    """Compute canonical SHA-256 hex digest over backup contents excluding checksum_sha256."""
    body = {k: v for k, v in payload_without_checksum.items() if k != "checksum_sha256"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _is_synthetic_16gon_buffer(village, epsg6933_ha):
    """Detect synthetic 1.5 km 16-gon monitoring buffer polygons (~688 ha, 17 ring vertices) without provenance."""
    if village is None or getattr(village, "boundary", None) is None or epsg6933_ha is None:
        return False
    src_text = f"{getattr(village, 'boundary_source', '') or ''} {getattr(village, 'boundary_version', '') or ''}".lower()
    if any(tok in src_text for tok in ("synthetic", "16-gon", "monitoring buffer")):
        return True
    has_provenance = bool((getattr(village, "boundary_source", "") or "").strip()) and bool(getattr(village, "lgd_code", None))
    if has_provenance:
        return False
    # Check 1.5 km 16-gon signature (~688.0 ha ± 4 ha, single shell with 17 coords)
    try:
        if len(village.boundary) == 1:
            poly = village.boundary[0]
            if len(poly) == 1 and len(poly[0]) == 17 and 684.0 <= float(epsg6933_ha) <= 692.0:
                return True
    except Exception:
        return False
    return False


def get_protected_record_exclusion(village, epsg6933_ha=None):
    """
    Return `(reason_code, detail)` if record is permanently excluded from automatic
    reconciliation based on explicit IDs, names, authority, or synthetic-buffer metadata;
    otherwise return `(None, None)`.
    """
    if village is None:
        return None, None
    v_id = getattr(village, "id", None)
    v_name_norm = (getattr(village, "name", "") or "").strip().lower()

    if v_id == 5 or is_boundary_authority_unestablished(village):
        return (
            "boundary_authority_not_established",
            "Kuldhara (ID 5) is an abandoned settlement without an established official boundary.",
        )

    if v_id == 4 or v_name_norm == "bhadla":
        return (
            "synthetic_buffer_boundary",
            "Bhadla (ID 4) boundary is a synthetic 1.5 km 16-gon monitoring buffer, not an official village boundary.",
        )

    if _is_synthetic_16gon_buffer(village, epsg6933_ha):
        return (
            "synthetic_buffer_boundary",
            "Boundary metadata/geometry matches an unverified synthetic 1.5 km monitoring buffer.",
        )

    return None, None


def classify_area_discrepancy(village, epsg6933_ha):
    """Classify stored area vs EPSG:6933 polygon area, enforcing protected-record rules first."""
    prot_code, _ = get_protected_record_exclusion(village, epsg6933_ha=epsg6933_ha)
    if prot_code is not None:
        return prot_code
    if village.area_hectares is None:
        return "missing_stored_area"
    diff = abs(float(village.area_hectares) - float(epsg6933_ha))
    if diff <= 0.05:
        return "aligned_within_tolerance"
    if diff <= 1.0:
        return "utm_projection_drift"
    return "legacy_seed_discrepancy"


def parse_classifications_arg(raw_values, explicit_required=False):
    """Parse and validate `--classifications` against approved updatable classifications."""
    if not raw_values:
        if explicit_required:
            raise CommandError(
                "--classifications is required for --apply (e.g. --classifications utm_projection_drift)."
            )
        return ["utm_projection_drift"]

    tokens = []
    for item in raw_values:
        for part in str(item).split(","):
            cleaned = part.strip()
            if cleaned:
                tokens.append(cleaned)

    if not tokens:
        raise CommandError("--classifications cannot be empty.")

    selected = []
    for tok in tokens:
        if tok in NON_UPDATABLE_CLASSIFICATIONS:
            raise CommandError(
                f"Classification '{tok}' is protected/non-updatable and cannot be selected for reconciliation."
            )
        if tok not in SUPPORTED_UPDATABLE_CLASSIFICATIONS:
            raise CommandError(
                f"Unsupported classification '{tok}'. Supported updatable values: {', '.join(SUPPORTED_UPDATABLE_CLASSIFICATIONS)}."
            )
        if tok not in selected:
            selected.append(tok)
    return selected


def parse_village_ids_arg(raw_ids):
    """Parse optional `--village-ids` filter and reject protected record IDs immediately."""
    if not raw_ids:
        return None
    parsed = []
    for item in raw_ids:
        for part in str(item).split(","):
            part = part.strip()
            if not part:
                continue
            try:
                vid = int(part)
            except ValueError as exc:
                raise CommandError(f"Invalid village ID '{part}' in --village-ids.") from exc
            if vid in PROTECTED_VILLAGE_IDS:
                raise CommandError(
                    f"Refusing explicit request for protected village ID {vid} ({PROTECTED_VILLAGE_IDS[vid]})."
                )
            if vid not in parsed:
                parsed.append(vid)
    return parsed


def load_and_verify_backup(backup_path, active_db):
    """Load backup JSON file and verify existence, schema version, DB identity, and SHA-256 checksum."""
    if not backup_path or not os.path.isfile(backup_path):
        raise CommandError(f"Valid pre-existing --backup-file is required; not found: '{backup_path}'.")
    try:
        with open(backup_path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
    except Exception as exc:
        raise CommandError(f"Failed to parse backup file '{backup_path}': {exc}") from exc

    if not isinstance(payload, dict) or payload.get("schema_version") != BACKUP_SCHEMA_VERSION:
        raise CommandError(
            f"Unsupported or invalid backup schema_version in '{backup_path}' "
            f"(expected '{BACKUP_SCHEMA_VERSION}')."
        )
    if str(payload.get("database") or "") != str(active_db):
        raise CommandError(
            f"Backup database '{payload.get('database')}' does not match active database '{active_db}'."
        )
    stored_checksum = payload.get("checksum_sha256")
    recomputed = compute_backup_checksum(payload)
    if not stored_checksum or stored_checksum != recomputed:
        raise CommandError(
            f"Backup checksum verification failed for '{backup_path}': "
            f"stored={stored_checksum}, recomputed={recomputed}."
        )
    if not isinstance(payload.get("records"), list):
        raise CommandError(f"Backup file '{backup_path}' is missing valid 'records' list.")
    return payload


class Command(BaseCommand):
    help = "Safely preview, backup, apply (guarded), or roll back Village.area_hectares in EPSG:6933."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=False,
            help="Read-only preview (default behavior unless --apply is passed).",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            default=False,
            help="Persist approved area_hectares updates or execute rollback writes inside a transaction.",
        )
        parser.add_argument(
            "--confirm-db",
            type=str,
            default="",
            help="Required safety check matching active database name when using --apply.",
        )
        parser.add_argument(
            "--classifications",
            nargs="+",
            default=None,
            help=(
                "Classifications eligible for reconciliation (default in dry-run: utm_projection_drift; "
                "must be explicitly provided with --apply)."
            ),
        )
        parser.add_argument(
            "--expected-count",
            type=int,
            default=None,
            help="Explicit confirmation of expected selected record count (required with --apply).",
        )
        parser.add_argument(
            "--backup-file",
            type=str,
            default=None,
            help=(
                "In dry-run: path to write verified pre-reconciliation backup JSON. "
                "In --apply: path to pre-existing verified backup JSON."
            ),
        )
        parser.add_argument(
            "--rollback",
            type=str,
            default=None,
            help="Path to verified backup JSON file to restore previous area_hectares values (dry-run unless --apply).",
        )
        parser.add_argument(
            "--village-ids",
            nargs="+",
            default=None,
            help="Optional explicit subset of non-protected village IDs (protected IDs 4 and 5 are rejected).",
        )
        parser.add_argument(
            "--json-output",
            type=str,
            default=None,
            help="Optional path to write full JSON execution report.",
        )

    def _build_backup_payload(self, active_db, selected_classifications, backup_records, counts_summary):
        payload = {
            "schema_version": BACKUP_SCHEMA_VERSION,
            "database": active_db,
            "created_at_utc": datetime.now(dt_timezone.utc).isoformat(),
            "area_calculation_method": AREA_CALCULATION_METHOD,
            "area_crs": EQUAL_AREA_CRS,
            "classifications_filter": list(selected_classifications),
            "counts": counts_summary,
            "backup_note": (
                "Field-level JSON rollback snapshot only. Does NOT replace a full PostgreSQL "
                "`pg_dump --format=custom` database backup prior to production --apply."
            ),
            "records": backup_records,
        }
        payload["checksum_sha256"] = compute_backup_checksum(payload)
        return payload

    def _handle_rollback(self, options, apply_changes, active_db):
        backup_path = options["rollback"]
        payload = load_and_verify_backup(backup_path, active_db)

        if apply_changes:
            if options.get("confirm_db") != active_db:
                raise CommandError(
                    f"Refusing rollback --apply: --confirm-db '{options.get('confirm_db')}' "
                    f"does not match active database '{active_db}'."
                )

        records = payload["records"]
        expected_count = options.get("expected_count")
        if expected_count is not None and expected_count != len(records):
            raise CommandError(
                f"--expected-count ({expected_count}) does not match backup record count ({len(records)})."
            )

        # Validate every record before writing
        validated_ops = []
        for rec in records:
            vid = rec.get("village_id")
            vname = rec.get("village_name")
            expected_wkb_hash = rec.get("geometry_wkb_sha256")
            expected_applied_area = rec.get("proposed_area_hectares")
            orig_area = rec.get("original_area_hectares")

            v = Village.objects.filter(pk=vid).first()
            if v is None:
                raise CommandError(f"Rollback aborted: village ID {vid} ('{vname}') does not exist.")
            if v.name != vname:
                raise CommandError(
                    f"Rollback aborted: village ID {vid} name mismatch (DB='{v.name}', backup='{vname}')."
                )
            if v.boundary is None or not v.boundary.valid:
                raise CommandError(f"Rollback aborted: village ID {vid} has missing or invalid geometry.")
            live_hash = compute_geometry_wkb_sha256(v.boundary)
            if live_hash != expected_wkb_hash:
                raise CommandError(
                    f"Rollback aborted: geometry changed for village ID {vid} ('{v.name}')."
                )
            if v.area_hectares is None or abs(float(v.area_hectares) - float(expected_applied_area)) > 1e-6:
                raise CommandError(
                    f"Rollback aborted: stored area_hectares changed since reconciliation for "
                    f"village ID {vid} ('{v.name}'): live={v.area_hectares}, expected={expected_applied_area}."
                )
            validated_ops.append((vid, vname, orig_area, v.area_hectares, live_hash))

        restored_count = 0
        if apply_changes and validated_ops:
            now_ts = timezone.now()
            with transaction.atomic():
                for vid, vname, orig_area, expected_live, expected_wkb_hash in validated_ops:
                    locked = Village.objects.select_for_update().filter(pk=vid).first()
                    if locked is None or locked.name != vname:
                        raise CommandError(f"Rollback lock check failed for village ID {vid}.")
                    if compute_geometry_wkb_sha256(locked.boundary) != expected_wkb_hash:
                        raise CommandError(f"Rollback geometry changed mid-transaction for village ID {vid}.")
                    if locked.area_hectares is None or abs(float(locked.area_hectares) - float(expected_live)) > 1e-6:
                        raise CommandError(f"Rollback area_hectares changed mid-transaction for village ID {vid}.")
                    Village.objects.filter(pk=vid).update(area_hectares=orig_area, updated_at=now_ts)
                    restored_count += 1

        report = {
            "mode": "rollback_apply" if apply_changes else "rollback_dry_run",
            "database": active_db,
            "backup_file": os.path.abspath(backup_path),
            "checksum_sha256": payload["checksum_sha256"],
            "verified_records": len(validated_ops),
            "restored_count": restored_count,
            "records": [
                {
                    "village_id": vid,
                    "village_name": vname,
                    "from_area_hectares": cur_area,
                    "restored_area_hectares": orig_area,
                }
                for vid, vname, orig_area, cur_area, _ in validated_ops
            ],
        }
        if options.get("json_output"):
            out_dir = os.path.dirname(os.path.abspath(options["json_output"]))
            if out_dir:
                os.makedirs(out_dir, exist_ok=True)
            with open(options["json_output"], "w", encoding="utf-8") as fh:
                json.dump(report, fh, indent=2)

        self.stdout.write(
            f"[{'ROLLBACK APPLY' if apply_changes else 'ROLLBACK DRY-RUN'}] "
            f"Verified {len(validated_ops)} records on '{active_db}'; restored={restored_count}."
        )
        return report

    def handle(self, *args, **options):
        apply_changes = bool(options.get("apply")) and not bool(options.get("dry_run"))
        active_db = str(connection.settings_dict.get("NAME") or "")

        if options.get("rollback"):
            self._handle_rollback(options, apply_changes, active_db)
            return

        selected_classifications = parse_classifications_arg(
            options.get("classifications"),
            explicit_required=apply_changes,
        )
        requested_village_ids = parse_village_ids_arg(options.get("village_ids"))

        if apply_changes:
            if options.get("confirm_db") != active_db:
                raise CommandError(
                    f"Refusing --apply: --confirm-db '{options.get('confirm_db')}' does not match active database '{active_db}'."
                )
            if options.get("expected_count") is None:
                raise CommandError("--expected-count is required when running with --apply.")
            backup_payload = load_and_verify_backup(options.get("backup_file"), active_db)
            if list(backup_payload.get("classifications_filter") or []) != list(selected_classifications):
                raise CommandError(
                    f"Backup classifications {backup_payload.get('classifications_filter')} do not match "
                    f"requested --classifications {selected_classifications}."
                )
        else:
            backup_payload = None

        rows = []
        counts = {}
        selected_records = []
        backup_records = []
        protected_excluded_count = 0
        skipped_count = 0

        queryset = Village.objects.all().order_by("id")
        if requested_village_ids is not None:
            for vid in requested_village_ids:
                if vid in PROTECTED_VILLAGE_IDS:
                    raise CommandError(f"Refusing protected village ID {vid}.")
            queryset = queryset.filter(pk__in=requested_village_ids)

        for v in queryset:
            auth_meta = get_village_boundary_authority_meta(v)
            if v.boundary is None or not v.boundary.valid:
                prot_code, prot_msg = get_protected_record_exclusion(v)
                cls_label = prot_code or "missing_or_invalid_boundary"
                action = "skip_protected_record" if prot_code else "skip_missing_or_invalid_boundary"
                if prot_code:
                    protected_excluded_count += 1
                else:
                    skipped_count += 1
                row = {
                    "village_id": v.id,
                    "name": v.name,
                    "state": v.state,
                    "stored_area_hectares": v.area_hectares,
                    "epsg6933_area_hectares": None,
                    "analysis_area_hectares": None,
                    "diff_ha": None,
                    "classification": cls_label,
                    "boundary_authority": auth_meta["boundary_authority"],
                    "proposed_action": action,
                    "proposed_value": v.area_hectares,
                    "exclusion_reason": prot_msg,
                    "geometry_wkb_sha256": None,
                }
            else:
                area_6933 = calculate_geometry_area_hectares(v.boundary, source_crs="EPSG:4326")["area_hectares"]
                wkb_hash = compute_geometry_wkb_sha256(v.boundary)
                prot_code, prot_msg = get_protected_record_exclusion(v, epsg6933_ha=area_6933)
                cls_label = classify_area_discrepancy(v, area_6933)
                diff = round(float(v.area_hectares) - area_6933, 4) if v.area_hectares is not None else None

                if requested_village_ids is not None and prot_code is not None:
                    raise CommandError(
                        f"Refusing to include protected record ID {v.id} ('{v.name}'): {prot_msg}"
                    )

                if prot_code is not None:
                    protected_excluded_count += 1
                    action = (
                        "skip_preserve_abandoned_heritage_record"
                        if prot_code == "boundary_authority_not_established"
                        else "skip_protected_synthetic_buffer"
                    )
                    proposed = v.area_hectares
                elif cls_label in selected_classifications:
                    action = "propose_update_to_epsg6933"
                    proposed = round(area_6933, 2)
                    selected_records.append(
                        {
                            "village_id": v.id,
                            "village_name": v.name,
                            "classification": cls_label,
                            "original_area_hectares": v.area_hectares,
                            "proposed_area_hectares": proposed,
                            "geometry_wkb_sha256": wkb_hash,
                        }
                    )
                    backup_records.append(
                        {
                            "village_id": v.id,
                            "village_name": v.name,
                            "district": v.district,
                            "state": v.state,
                            "original_area_hectares": v.area_hectares,
                            "proposed_area_hectares": proposed,
                            "epsg6933_area_hectares": area_6933,
                            "classification": cls_label,
                            "boundary_area_method": AREA_CALCULATION_METHOD,
                            "boundary_crs": EQUAL_AREA_CRS,
                            "source_geometry_crs": "EPSG:4326",
                            "geometry_wkb_sha256": wkb_hash,
                        }
                    )
                else:
                    skipped_count += 1
                    action = (
                        "no_change_within_tolerance"
                        if cls_label == "aligned_within_tolerance"
                        else "skip_unselected_classification"
                    )
                    proposed = v.area_hectares

                row = {
                    "village_id": v.id,
                    "name": v.name,
                    "state": v.state,
                    "stored_area_hectares": v.area_hectares,
                    "epsg6933_area_hectares": area_6933,
                    "analysis_area_hectares": area_6933 if prot_code == "boundary_authority_not_established" else None,
                    "diff_ha": diff,
                    "classification": cls_label,
                    "boundary_authority": auth_meta["boundary_authority"],
                    "proposed_action": action,
                    "proposed_value": proposed,
                    "exclusion_reason": prot_msg,
                    "geometry_wkb_sha256": wkb_hash,
                }
            counts[row["classification"]] = counts.get(row["classification"], 0) + 1
            rows.append(row)

        summary_counts = {
            "total_inspected": len(rows),
            "selected": len(selected_records),
            "skipped": skipped_count,
            "protected_excluded": protected_excluded_count,
        }

        if not apply_changes and options.get("backup_file"):
            pre_backup = self._build_backup_payload(
                active_db=active_db,
                selected_classifications=selected_classifications,
                backup_records=backup_records,
                counts_summary=summary_counts,
            )
            b_dir = os.path.dirname(os.path.abspath(options["backup_file"]))
            if b_dir:
                os.makedirs(b_dir, exist_ok=True)
            with open(options["backup_file"], "w", encoding="utf-8") as fh:
                json.dump(pre_backup, fh, indent=2)

        updated_count = 0
        if apply_changes:
            expected_count = options["expected_count"]
            if expected_count != len(selected_records):
                raise CommandError(
                    f"--expected-count ({expected_count}) does not match selected record count ({len(selected_records)})."
                )
            backup_by_id = {rec["village_id"]: rec for rec in backup_payload["records"]}
            if set(backup_by_id.keys()) != {rec["village_id"] for rec in selected_records}:
                raise CommandError(
                    "Backup record IDs do not match currently selected records for reconciliation."
                )

            now_ts = timezone.now()
            with transaction.atomic():
                for rec in selected_records:
                    vid = rec["village_id"]
                    b_rec = backup_by_id[vid]
                    locked = Village.objects.select_for_update().filter(pk=vid).first()
                    if locked is None:
                        raise CommandError(f"Selected village ID {vid} disappeared before update.")
                    if locked.boundary is None or not locked.boundary.valid:
                        raise CommandError(f"Selected village ID {vid} has missing/invalid geometry during apply.")

                    live_area_6933 = calculate_geometry_area_hectares(locked.boundary, source_crs="EPSG:4326")["area_hectares"]
                    prot_code, prot_msg = get_protected_record_exclusion(locked, epsg6933_ha=live_area_6933)
                    if prot_code is not None:
                        raise CommandError(f"Protected record ID {vid} cannot be updated: {prot_msg}")

                    live_hash = compute_geometry_wkb_sha256(locked.boundary)
                    if live_hash != b_rec.get("geometry_wkb_sha256") or live_hash != rec["geometry_wkb_sha256"]:
                        raise CommandError(
                            f"Geometry fingerprint mismatch for village ID {vid} ('{locked.name}'); aborting transaction."
                        )

                    live_cls = classify_area_discrepancy(locked, live_area_6933)
                    if live_cls not in selected_classifications:
                        raise CommandError(
                            f"Re-checked classification '{live_cls}' for village ID {vid} is outside selected "
                            f"classifications {selected_classifications}; aborting transaction."
                        )

                    if locked.area_hectares != b_rec.get("original_area_hectares"):
                        raise CommandError(
                            f"Stored area_hectares changed since backup for village ID {vid} "
                            f"(live={locked.area_hectares}, backup={b_rec.get('original_area_hectares')})."
                        )

                    new_val = round(live_area_6933, 2)
                    if new_val != b_rec.get("proposed_area_hectares"):
                        raise CommandError(
                            f"Proposed area_hectares mismatch for village ID {vid} "
                            f"(live={new_val}, backup={b_rec.get('proposed_area_hectares')})."
                        )

                    Village.objects.filter(pk=vid).update(area_hectares=new_val, updated_at=now_ts)
                    updated_count += 1

        payload = {
            "mode": "apply" if apply_changes else "dry_run",
            "database": active_db,
            "area_crs": EQUAL_AREA_CRS,
            "classifications_filter": selected_classifications,
            "total_villages": len(rows),
            "selected_count": len(selected_records),
            "skipped_count": skipped_count,
            "protected_excluded_count": protected_excluded_count,
            "updated_count": updated_count,
            "classification_counts": counts,
            "villages": rows,
        }

        if options.get("json_output"):
            out_dir = os.path.dirname(os.path.abspath(options["json_output"]))
            if out_dir:
                os.makedirs(out_dir, exist_ok=True)
            with open(options["json_output"], "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)

        self.stdout.write(
            f"[{'APPLY' if apply_changes else 'DRY-RUN'}] Inspected {len(rows)} villages on '{active_db}' "
            f"(classifications={','.join(selected_classifications)} | "
            f"selected={len(selected_records)}, skipped={skipped_count}, "
            f"protected_excluded={protected_excluded_count}, updated={updated_count}): {counts}"
        )
