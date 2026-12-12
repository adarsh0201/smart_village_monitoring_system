"""
State-Wise Village Registry Ingestion & Duplicate Resolution Service.

Supports configurable, auditable village imports from GeoJSON or CSV/LGD records
with:
  - Name normalization & district/block consistency checks
  - Official LGD / Census code matching (never fabricates missing codes)
  - Geometry IoU similarity duplicate detection
  - Manual-review flagging ('duplicate_flagged', 'pending_review') for ambiguous matches
"""

import json
import re
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, Point, Polygon
from django.db import transaction
from villages.models import Village, RegistryImportLog


def normalize_admin_name(value):
    """Normalize village/district/state names for reliable matching."""
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", str(value).lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def coerce_multipolygon(geom):
    """Normalize a Polygon or MultiPolygon GEOSGeometry to SRID 4326 MultiPolygon."""
    if geom is None:
        return None
    if isinstance(geom, str):
        geom = GEOSGeometry(geom)
    elif isinstance(geom, dict):
        geom = GEOSGeometry(json.dumps(geom))
    if geom.srid is None or geom.srid == 0:
        geom.srid = 4326
    if isinstance(geom, Polygon):
        mp = MultiPolygon(geom, srid=4326)
        return mp
    if isinstance(geom, MultiPolygon):
        return geom
    raise ValueError(f"Expected Polygon or MultiPolygon boundary, got {type(geom).__name__}")


def compute_geometry_iou(geom_a, geom_b):
    """Compute intersection-over-union between two EPSG:4326 geometries."""
    if not geom_a or not geom_b:
        return 0.0
    try:
        if not geom_a.intersects(geom_b):
            return 0.0
        inter_area = geom_a.intersection(geom_b).area
        union_area = geom_a.union(geom_b).area
        return round(float(inter_area / union_area), 4) if union_area > 0 else 0.0
    except Exception:
        return 0.0


def detect_duplicate_candidate(name, district, state, lgd_code=None, boundary=None):
    """
    Detect exact or ambiguous duplicate village records before insertion.
    Returns (existing_match, status, reason).
    """
    if lgd_code:
        by_code = Village.objects.filter(lgd_code=str(lgd_code).strip()).first()
        if by_code:
            return by_code, "exact_lgd_match", f"Matched existing village ID {by_code.id} by LGD code {lgd_code}"

    norm_name = normalize_admin_name(name)
    norm_dist = normalize_admin_name(district)
    norm_state = normalize_admin_name(state)

    for cand in Village.objects.filter(state__iexact=state.strip()):
        if normalize_admin_name(cand.name) == norm_name and normalize_admin_name(cand.district) == norm_dist:
            return cand, "exact_name_match", f"Matched existing village ID {cand.id} ({cand.name}, {cand.district})"

        if boundary is not None and cand.boundary is not None:
            iou = compute_geometry_iou(boundary, cand.boundary)
            if iou >= 0.70:
                return cand, "duplicate_flagged", (
                    f"High spatial overlap (IoU={iou:.2f}) with existing village ID {cand.id} ({cand.name})"
                )

    return None, "new_record", None


def import_village_records(
    records,
    target_state=None,
    dry_run=False,
    source_organization="",
    dataset_name="manual_batch",
    source_url="",
    dataset_version="",
):
    """
    Import a batch of village dictionary records into the state-wise registry
    and persist an auditable RegistryImportLog record (unless dry_run=True).
    """
    summary = {
        "total_input": len(records),
        "created": 0,
        "updated": 0,
        "pending_review": 0,
        "flagged_for_review": 0,
        "skipped": 0,
        "missing_geometry": 0,
        "missing_lgd_codes": 0,
        "items": [],
    }

    for rec in records:
        name = (rec.get("name") or "").strip()
        district = (rec.get("district") or "").strip()
        state = (rec.get("state") or target_state or "").strip()
        if not name or not district or not state:
            summary["skipped"] += 1
            summary["items"].append({"name": name, "action": "skipped", "reason": "Missing name, district, or state"})
            continue

        if target_state and normalize_admin_name(state) != normalize_admin_name(target_state):
            summary["skipped"] += 1
            summary["items"].append({"name": name, "action": "skipped", "reason": f"State filter mismatch ({state})"})
            continue

        if not rec.get("lgd_code"):
            summary["missing_lgd_codes"] += 1
        if not rec.get("boundary"):
            summary["missing_geometry"] += 1

        try:
            boundary = coerce_multipolygon(rec.get("boundary")) if rec.get("boundary") else None
        except Exception as geom_exc:
            summary["skipped"] += 1
            summary["items"].append({"name": name, "action": "rejected", "reason": f"Invalid geometry: {geom_exc}"})
            continue

        lat = rec.get("latitude")
        lng = rec.get("longitude")
        if (lat is None or lng is None) and boundary is not None:
            centroid = boundary.centroid
            lng, lat = centroid.x, centroid.y
        if lat is None or lng is None:
            summary["skipped"] += 1
            summary["items"].append({"name": name, "action": "skipped", "reason": "Missing coordinates and boundary"})
            continue

        location = Point(float(lng), float(lat), srid=4326)
        lgd_code = str(rec["lgd_code"]).strip() if rec.get("lgd_code") else None
        match, match_type, reason = detect_duplicate_candidate(
            name=name, district=district, state=state, lgd_code=lgd_code, boundary=boundary
        )

        if dry_run:
            summary["items"].append({"name": name, "district": district, "state": state, "action": match_type, "reason": reason})
            continue

        with transaction.atomic():
            if match_type in ("exact_lgd_match", "exact_name_match"):
                if lgd_code and not match.lgd_code:
                    match.lgd_code = lgd_code
                if rec.get("subdistrict") and not match.subdistrict:
                    match.subdistrict = str(rec["subdistrict"]).strip()
                if boundary is not None and match.boundary is None:
                    match.boundary = boundary
                    match.boundary_source = rec.get("boundary_source", "")
                    match.boundary_version = rec.get("boundary_version", "")
                match.save()
                summary["updated"] += 1
                summary["items"].append({"id": match.id, "name": match.name, "action": "updated", "reason": reason})
            else:
                reg_status = "duplicate_flagged" if match_type == "duplicate_flagged" else (
                    "verified" if (lgd_code and boundary is not None) else "pending_review"
                )
                v = Village.objects.create(
                    name=name,
                    district=district,
                    subdistrict=(rec.get("subdistrict") or "").strip(),
                    state=state,
                    lgd_code=lgd_code,
                    location=location,
                    boundary=boundary,
                    boundary_source=rec.get("boundary_source", ""),
                    boundary_version=rec.get("boundary_version", ""),
                    area_hectares=rec.get("area_hectares"),
                    population=rec.get("population"),
                    registry_status=reg_status,
                )
                if reg_status == "duplicate_flagged":
                    summary["flagged_for_review"] += 1
                elif reg_status == "pending_review":
                    summary["pending_review"] += 1
                summary["created"] += 1
                summary["items"].append({"id": v.id, "name": v.name, "action": "created", "registry_status": reg_status, "reason": reason})

    if not dry_run:
        log = RegistryImportLog.objects.create(
            source_organization=source_organization,
            dataset_name=dataset_name,
            source_url=source_url,
            dataset_version=dataset_version,
            target_state=target_state or "",
            total_source_records=summary["total_input"],
            imported_records=summary["created"],
            updated_records=summary["updated"],
            pending_review=summary["pending_review"],
            duplicates=summary["flagged_for_review"],
            rejected_records=summary["skipped"],
            missing_geometry=summary["missing_geometry"],
            missing_lgd_codes=summary["missing_lgd_codes"],
        )
        summary["import_log_id"] = log.id

    return summary
