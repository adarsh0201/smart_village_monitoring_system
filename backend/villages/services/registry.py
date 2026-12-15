"""
State-Wise Village Registry Ingestion & Duplicate Resolution Service.

Supports configurable, auditable village imports from GeoJSON or structured
records with:
  - Name normalization & district/state/subdistrict consistency checks
  - Official LGD / Census code matching with conflict detection (never fabricates codes)
  - Explicit CRS validation and transformation to EPSG:4326 (refuses unknown CRS)
  - Geometry IoU similarity duplicate detection
  - Strict verification status gating ('verified', 'pending_review', 'duplicate_flagged', 'unverified')
"""

import hashlib
import json
import math
import re
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, Point, Polygon
from django.db import transaction
from pyproj import CRS, Transformer
from shapely import wkt as shapely_wkt
from shapely.ops import transform as shapely_transform
from villages.models import Village, RegistryImportLog


TARGET_CRS = CRS.from_epsg(4326)
_EWKT_SRID_RE = re.compile(r"^\s*SRID=(\d+)\s*;", re.IGNORECASE)


def normalize_admin_name(value):
    """Normalize village/district/state names for reliable matching."""
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", str(value).lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _resolve_crs_object(crs_input):
    """Resolve a user-supplied CRS/SRID into a pyproj.CRS object or raise ValueError."""
    if crs_input is None or crs_input == "" or crs_input == 0:
        raise ValueError("Missing explicit CRS/SRID; refusing to assume EPSG:4326.")
    try:
        if isinstance(crs_input, int):
            return CRS.from_epsg(crs_input)
        return CRS.from_user_input(crs_input)
    except Exception as exc:
        raise ValueError(f"Invalid CRS '{crs_input}': {exc}") from exc


def _extract_geojson_crs(geojson_dict):
    """Extract CRS identifier from a GeoJSON dict's optional 'crs' member if present."""
    crs_member = geojson_dict.get("crs")
    if not crs_member:
        return None
    if isinstance(crs_member, dict):
        props = crs_member.get("properties") or {}
        if isinstance(props, dict) and props.get("name"):
            return props["name"]
    if isinstance(crs_member, str):
        return crs_member
    raise ValueError(f"Unsupported GeoJSON 'crs' member format: {crs_member}")


def _iter_coords(coords_obj):
    """Yield every (x, y, ...) coordinate tuple recursively from GEOS coords."""
    if not coords_obj:
        return
    if isinstance(coords_obj[0], (int, float)):
        yield coords_obj
    else:
        for item in coords_obj:
            yield from _iter_coords(item)


def _validate_coordinates_and_transform(geom_obj, src_crs):
    """
    Validate coordinate plausibility against src_crs and transform to EPSG:4326.
    Catches out-of-range geographic coords, degrees mislabelled as projected meters,
    and projected coordinates far outside the CRS's declared area of use.
    """
    coords = list(_iter_coords(geom_obj.coords))
    if not coords:
        raise ValueError("Boundary geometry contains no coordinates.")

    for pt in coords:
        if len(pt) < 2 or not (math.isfinite(pt[0]) and math.isfinite(pt[1])):
            raise ValueError("Boundary geometry contains non-finite coordinates.")

    xs = [pt[0] for pt in coords]
    ys = [pt[1] for pt in coords]

    if src_crs.is_geographic:
        if min(xs) < -180.0 or max(xs) > 180.0 or min(ys) < -90.0 or max(ys) > 90.0:
            raise ValueError(
                f"Coordinates (lon [{min(xs):.3f}, {max(xs):.3f}], lat [{min(ys):.3f}, {max(ys):.3f}]) "
                f"exceed valid geographic bounds [-180..180, -90..90] for {src_crs.name}; "
                "CRS is likely incorrectly labelled."
            )
        if src_crs == TARGET_CRS:
            out_geom = geom_obj.clone()
            out_geom.srid = 4326
            return out_geom
        transformer = Transformer.from_crs(src_crs, TARGET_CRS, always_xy=True)
        shp = shapely_wkt.loads(geom_obj.wkt)
        transformed = shapely_transform(transformer.transform, shp)
        out_geom = GEOSGeometry(transformed.wkt, srid=4326)
        return out_geom

    if src_crs.is_projected:
        max_abs_x = max(abs(min(xs)), abs(max(xs)))
        max_abs_y = max(abs(min(ys)), abs(max(ys)))
        if max_abs_x <= 180.0 and max_abs_y <= 90.0:
            raise ValueError(
                f"Coordinate values (max |x|={max_abs_x:.4f}, max |y|={max_abs_y:.4f}) "
                f"resemble geographic degrees rather than projected coordinates for {src_crs.name}; "
                "CRS is likely incorrectly labelled."
            )
        transformer = Transformer.from_crs(src_crs, TARGET_CRS, always_xy=True)
        shp = shapely_wkt.loads(geom_obj.wkt)
        transformed = shapely_transform(transformer.transform, shp)
        out_geom = GEOSGeometry(transformed.wkt, srid=4326)

        t_coords = list(_iter_coords(out_geom.coords))
        t_xs = [pt[0] for pt in t_coords]
        t_ys = [pt[1] for pt in t_coords]
        if any(not (math.isfinite(x) and math.isfinite(y)) for x, y in zip(t_xs, t_ys)):
            raise ValueError(f"Transforming from {src_crs.name} to EPSG:4326 produced non-finite coordinates.")
        if min(t_xs) < -180.0 or max(t_xs) > 180.0 or min(t_ys) < -90.0 or max(t_ys) > 90.0:
            raise ValueError(
                f"Transformed coordinates from {src_crs.name} lie outside WGS84 bounds; "
                "CRS is likely incorrectly labelled."
            )

        area_of_use = src_crs.area_of_use
        if area_of_use is not None:
            centroid = out_geom.centroid
            margin_deg = 12.0
            lon_ok = (area_of_use.west - margin_deg) <= centroid.x <= (area_of_use.east + margin_deg)
            lat_ok = (area_of_use.south - margin_deg) <= centroid.y <= (area_of_use.north + margin_deg)
            if not (lon_ok and lat_ok):
                raise ValueError(
                    f"Transformed centroid ({centroid.x:.3f}, {centroid.y:.3f}) falls outside "
                    f"{src_crs.name} declared domain [{area_of_use.west:.1f}..{area_of_use.east:.1f}, "
                    f"{area_of_use.south:.1f}..{area_of_use.north:.1f}]; CRS is likely incorrectly labelled."
                )
        return out_geom

    raise ValueError(f"Unsupported CRS kind for village boundary: {src_crs.name}")


def coerce_multipolygon(geom, crs=None):
    """
    Validate explicit CRS/SRID, transform if projected, check plausibility and topology,
    and normalize a Polygon or MultiPolygon to SRID 4326 MultiPolygon.

    Refuses geometries with unknown/missing CRS rather than silently assuming EPSG:4326.
    """
    if geom is None:
        return None

    inferred_crs = None
    parsed = None

    if isinstance(geom, GEOSGeometry):
        parsed = geom
        if geom.srid is not None and geom.srid != 0:
            inferred_crs = geom.srid
    elif isinstance(geom, dict):
        inferred_crs = _extract_geojson_crs(geom)
        clean_geojson = {k: v for k, v in geom.items() if k != "crs"}
        parsed = GEOSGeometry(json.dumps(clean_geojson))
        if parsed.srid == 0:
            parsed.srid = None
    elif isinstance(geom, str):
        raw_str = geom.strip()
        if raw_str.startswith("{"):
            parsed_dict = json.loads(raw_str)
            if not isinstance(parsed_dict, dict):
                raise ValueError("GeoJSON string must decode to a JSON object.")
            return coerce_multipolygon(parsed_dict, crs=crs)
        ewkt_match = _EWKT_SRID_RE.match(raw_str)
        if ewkt_match:
            srid_val = int(ewkt_match.group(1))
            inferred_crs = srid_val if srid_val != 0 else None
        parsed = GEOSGeometry(raw_str)
        if parsed.srid == 0:
            parsed.srid = None
    else:
        raise ValueError(f"Unsupported boundary payload type: {type(geom).__name__}")

    if inferred_crs is not None and crs is not None:
        crs_from_geom = _resolve_crs_object(inferred_crs)
        crs_from_arg = _resolve_crs_object(crs)
        if crs_from_geom != crs_from_arg:
            raise ValueError(
                f"Conflicting CRS: geometry carries '{inferred_crs}' but explicit crs='{crs}' was supplied."
            )
        src_crs = crs_from_arg
    else:
        src_crs = _resolve_crs_object(crs if crs is not None else inferred_crs)

    if not isinstance(parsed, (Polygon, MultiPolygon)):
        raise ValueError(f"Expected Polygon or MultiPolygon boundary, got {type(parsed).__name__}")
    if parsed.empty:
        raise ValueError("Boundary geometry is empty.")
    if not parsed.valid:
        raise ValueError(f"Invalid boundary geometry: {parsed.valid_reason}")

    transformed = _validate_coordinates_and_transform(parsed, src_crs)

    if isinstance(transformed, Polygon):
        mp = MultiPolygon(transformed, srid=4326)
    elif isinstance(transformed, MultiPolygon):
        mp = transformed
        mp.srid = 4326
    else:
        raise ValueError(f"Expected Polygon or MultiPolygon after transform, got {type(transformed).__name__}")

    if mp.empty or not mp.valid:
        raise ValueError(f"Invalid boundary geometry after projection: {mp.valid_reason}")
    return mp


def compute_geometry_iou(geom_a, geom_b):
    """
    Compute equal-area Intersection-over-Union ratio between two WGS84 geometries
    projected into EPSG:6933 (meters^2). Rejects geographic-degree area computation.
    """
    if geom_a is None or geom_b is None:
        return 0.0
    if getattr(geom_a, "empty", False) or getattr(geom_b, "empty", False):
        return 0.0
    if not geom_a.valid or not geom_b.valid:
        return 0.0
    from villages.services.area import _to_shapely, _transform_geometry, EQUAL_AREA_CRS

    shp_a = _transform_geometry(_to_shapely(geom_a), "EPSG:4326", EQUAL_AREA_CRS)
    shp_b = _transform_geometry(_to_shapely(geom_b), "EPSG:4326", EQUAL_AREA_CRS)
    inter_area = float(shp_a.intersection(shp_b).area)
    if inter_area <= 0.0:
        return 0.0
    union_area = float(shp_a.union(shp_b).area)
    return float(inter_area / union_area) if union_area > 0.0 else 0.0


def has_complete_registry_provenance(
    *,
    name="",
    district="",
    subdistrict="",
    state="",
    lgd_code=None,
    boundary=None,
    boundary_source="",
    boundary_version="",
):
    """
    Return True only when a village has an official LGD identifier, complete
    administrative hierarchy (state, district, subdistrict), a valid boundary,
    and recorded boundary source + dataset version.
    """
    return bool(
        (name or "").strip()
        and (district or "").strip()
        and (subdistrict or "").strip()
        and (state or "").strip()
        and (str(lgd_code).strip() if lgd_code is not None else "")
        and boundary is not None
        and (boundary_source or "").strip()
        and (boundary_version or "").strip()
    )


def evaluate_registry_status(
    *,
    name="",
    district="",
    subdistrict="",
    state="",
    lgd_code=None,
    boundary=None,
    boundary_source="",
    boundary_version="",
    duplicate_conflict=False,
):
    """
    Assign registry_status strictly from provenance and conflict state.
    Geometry validity alone never grants 'verified'.
    """
    if duplicate_conflict:
        return "duplicate_flagged"
    if has_complete_registry_provenance(
        name=name,
        district=district,
        subdistrict=subdistrict,
        state=state,
        lgd_code=lgd_code,
        boundary=boundary,
        boundary_source=boundary_source,
        boundary_version=boundary_version,
    ):
        return "verified"
    return "pending_review"


def detect_duplicate_candidate(name, district, state, lgd_code=None, boundary=None):
    """
    Detect exact or ambiguous duplicate village records before insertion.
    Returns (existing_match, status, reason).

    When LGD code is supplied, checks state, district, and normalized name
    consistency rather than matching blindly across jurisdictions.
    """
    clean_lgd = str(lgd_code).strip() if lgd_code is not None and str(lgd_code).strip() else None
    norm_name = normalize_admin_name(name)
    norm_dist = normalize_admin_name(district)
    norm_state = normalize_admin_name(state)

    if clean_lgd:
        by_code = Village.objects.filter(lgd_code=clean_lgd).order_by("id").first()
        if by_code:
            if normalize_admin_name(by_code.state) != norm_state:
                return (
                    by_code,
                    "duplicate_flagged",
                    f"LGD code {clean_lgd} belongs to existing village ID {by_code.id} "
                    f"in state '{by_code.state}', conflicting with incoming state '{state}'",
                )
            if normalize_admin_name(by_code.district) != norm_dist:
                return (
                    by_code,
                    "duplicate_flagged",
                    f"LGD code {clean_lgd} belongs to existing village ID {by_code.id} "
                    f"in district '{by_code.district}', conflicting with incoming district '{district}'",
                )
            if normalize_admin_name(by_code.name) != norm_name:
                return (
                    by_code,
                    "duplicate_flagged",
                    f"LGD code {clean_lgd} in {by_code.district}, {by_code.state} maps to existing village "
                    f"'{by_code.name}' (ID {by_code.id}), conflicting with incoming name '{name}'",
                )
            return (
                by_code,
                "exact_lgd_match",
                f"Matched existing village ID {by_code.id} ({by_code.name}, {by_code.district}, {by_code.state}) by LGD code {clean_lgd}",
            )

    clean_state = re.sub(r"\s+", " ", (state or "").strip())
    for cand in Village.objects.filter(state__iexact=clean_state).order_by("id"):
        if normalize_admin_name(cand.name) == norm_name and normalize_admin_name(cand.district) == norm_dist:
            existing_lgd = str(cand.lgd_code).strip() if cand.lgd_code else None
            if clean_lgd and existing_lgd and clean_lgd != existing_lgd:
                return (
                    cand,
                    "duplicate_flagged",
                    f"Matched existing village ID {cand.id} ({cand.name}, {cand.district}, {cand.state}) "
                    f"by name/district/state, but LGD codes conflict (existing '{existing_lgd}' vs incoming '{clean_lgd}')",
                )
            return (
                cand,
                "exact_name_match",
                f"Matched existing village ID {cand.id} ({cand.name}, {cand.district}, {cand.state})",
            )

        if boundary is not None and cand.boundary is not None:
            iou = compute_geometry_iou(boundary, cand.boundary)
            if iou >= 0.70:
                return cand, "duplicate_flagged", (
                    f"High spatial overlap (IoU={iou:.2f}) with existing village ID {cand.id} ({cand.name}, {cand.district})"
                )

    return None, "new_record", None


def _can_insert_flagged_candidate(name, district, state, clean_lgd, existing_match):
    """
    Return True when storing a spatial-overlap candidate as a separate 'duplicate_flagged'
    row does not violate database uniqueness on LGD code or (name, district, state).
    """
    if existing_match is None:
        return True
    if clean_lgd and existing_match.lgd_code and clean_lgd == str(existing_match.lgd_code).strip():
        return False
    same_identity = (
        normalize_admin_name(existing_match.name) == normalize_admin_name(name)
        and normalize_admin_name(existing_match.district) == normalize_admin_name(district)
        and normalize_admin_name(existing_match.state) == normalize_admin_name(state)
    )
    return not same_identity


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

        clean_lgd = str(rec["lgd_code"]).strip() if rec.get("lgd_code") is not None and str(rec["lgd_code"]).strip() else None
        if not clean_lgd:
            summary["missing_lgd_codes"] += 1
        if not rec.get("boundary"):
            summary["missing_geometry"] += 1

        rec_crs = rec.get("crs") or rec.get("srid")
        try:
            boundary = coerce_multipolygon(rec.get("boundary"), crs=rec_crs) if rec.get("boundary") else None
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

        try:
            lng_f = float(lng)
            lat_f = float(lat)
        except (TypeError, ValueError):
            summary["skipped"] += 1
            summary["items"].append({"name": name, "action": "rejected", "reason": "Non-numeric point coordinates"})
            continue

        if not (math.isfinite(lng_f) and math.isfinite(lat_f) and -180.0 <= lng_f <= 180.0 and -90.0 <= lat_f <= 90.0):
            summary["skipped"] += 1
            summary["items"].append({
                "name": name,
                "action": "rejected",
                "reason": f"Point coordinates ({lng_f}, {lat_f}) fall outside WGS84 bounds [-180..180, -90..90]",
            })
            continue

        location = Point(lng_f, lat_f, srid=4326)
        match, match_type, reason = detect_duplicate_candidate(
            name=name, district=district, state=state, lgd_code=clean_lgd, boundary=boundary
        )

        if dry_run:
            summary["items"].append({"name": name, "district": district, "state": state, "action": match_type, "reason": reason})
            continue

        with transaction.atomic():
            if match_type in ("exact_lgd_match", "exact_name_match"):
                if clean_lgd and not match.lgd_code:
                    match.lgd_code = clean_lgd
                if rec.get("subdistrict") and not match.subdistrict:
                    match.subdistrict = str(rec["subdistrict"]).strip()
                if boundary is not None and match.boundary is None:
                    match.boundary = boundary
                    match.boundary_source = (rec.get("boundary_source") or "").strip()
                    match.boundary_version = (rec.get("boundary_version") or "").strip()
                elif match.boundary is not None:
                    if rec.get("boundary_source") and not match.boundary_source:
                        match.boundary_source = str(rec["boundary_source"]).strip()
                    if rec.get("boundary_version") and not match.boundary_version:
                        match.boundary_version = str(rec["boundary_version"]).strip()

                match.registry_status = evaluate_registry_status(
                    name=match.name,
                    district=match.district,
                    subdistrict=match.subdistrict,
                    state=match.state,
                    lgd_code=match.lgd_code,
                    boundary=match.boundary,
                    boundary_source=match.boundary_source,
                    boundary_version=match.boundary_version,
                    duplicate_conflict=(match.registry_status == "duplicate_flagged"),
                )
                match.save()
                summary["updated"] += 1
                summary["items"].append({
                    "id": match.id,
                    "name": match.name,
                    "action": "updated",
                    "registry_status": match.registry_status,
                    "reason": reason,
                })
            elif match_type == "duplicate_flagged" and not _can_insert_flagged_candidate(
                name, district, state, clean_lgd, match
            ):
                # Do not overwrite or merge conflicting LGD / (name, district, state) identities.
                summary["flagged_for_review"] += 1
                summary["skipped"] += 1
                summary["items"].append({
                    "conflicting_village_id": match.id if match else None,
                    "name": name,
                    "action": "flagged_conflict",
                    "registry_status": "duplicate_flagged",
                    "reason": reason,
                })
            else:
                b_source = (rec.get("boundary_source") or "").strip()
                b_version = (rec.get("boundary_version") or "").strip()
                subdist = (rec.get("subdistrict") or "").strip()
                reg_status = evaluate_registry_status(
                    name=name,
                    district=district,
                    subdistrict=subdist,
                    state=state,
                    lgd_code=clean_lgd,
                    boundary=boundary,
                    boundary_source=b_source,
                    boundary_version=b_version,
                    duplicate_conflict=(match_type == "duplicate_flagged"),
                )
                v = Village.objects.create(
                    name=name,
                    district=district,
                    subdistrict=subdist,
                    state=state,
                    lgd_code=clean_lgd,
                    location=location,
                    boundary=boundary,
                    boundary_source=b_source,
                    boundary_version=b_version,
                    area_hectares=rec.get("area_hectares"),
                    population=rec.get("population"),
                    registry_status=reg_status,
                )
                if reg_status == "duplicate_flagged":
                    summary["flagged_for_review"] += 1
                elif reg_status == "pending_review":
                    summary["pending_review"] += 1
                summary["created"] += 1
                summary["items"].append({
                    "id": v.id,
                    "name": v.name,
                    "action": "created",
                    "registry_status": reg_status,
                    "reason": reason,
                })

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


def determine_missing_provenance_fields(village):
    """Return ordered list of missing registry identity/provenance fields for a Village instance."""
    missing = []
    if not (village.name or "").strip():
        missing.append("name")
    if not (village.district or "").strip():
        missing.append("district")
    if not (village.subdistrict or "").strip():
        missing.append("subdistrict")
    if not (village.state or "").strip():
        missing.append("state")
    if not (str(village.lgd_code).strip() if village.lgd_code is not None else ""):
        missing.append("lgd_code")
    if village.boundary is None:
        missing.append("boundary")
    if not (village.boundary_source or "").strip():
        missing.append("boundary_source")
    if not (village.boundary_version or "").strip():
        missing.append("boundary_version")
    return missing


def classify_verified_reconciliation_target(village, missing_provenance_mode="auto"):
    """
    Determine the appropriate registry_status for an existing record currently
    marked 'verified' without fabricating any missing provenance attributes.

    Rules ('auto' mode):
      - Complete provenance (all required identity + boundary provenance fields present) -> retain 'verified'
      - Partial provenance present (has at least one of lgd_code, subdistrict, boundary_source, boundary_version) -> 'pending_review'
      - Zero official provenance present (legacy seed / geometry-only rows) -> 'unverified'
    """
    if has_complete_registry_provenance(
        name=village.name,
        district=village.district,
        subdistrict=village.subdistrict,
        state=village.state,
        lgd_code=village.lgd_code,
        boundary=village.boundary,
        boundary_source=village.boundary_source,
        boundary_version=village.boundary_version,
    ):
        return "verified"

    if missing_provenance_mode in ("unverified", "pending_review"):
        return missing_provenance_mode
    if missing_provenance_mode != "auto":
        raise ValueError(
            f"Unsupported missing_provenance_mode '{missing_provenance_mode}'. "
            "Expected 'auto', 'unverified', or 'pending_review'."
        )

    has_partial_provenance = bool(
        (str(village.lgd_code).strip() if village.lgd_code is not None else "")
        or (village.subdistrict or "").strip()
        or (village.boundary_source or "").strip()
        or (village.boundary_version or "").strip()
    )
    return "pending_review" if has_partial_provenance else "unverified"


def _get_non_sensitive_db_identity():
    """Return non-sensitive database identity metadata (never exposes credentials)."""
    from django.db import connection

    cfg = connection.settings_dict
    return {
        "vendor": connection.vendor,
        "engine": cfg.get("ENGINE", ""),
        "name": cfg.get("NAME", ""),
        "host": cfg.get("HOST", ""),
        "port": str(cfg.get("PORT", "")),
    }


def _compute_backup_records_checksum(records):
    """Compute deterministic SHA-256 checksum over canonical backup_records list."""
    canonical = json.dumps(records, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def reconcile_registry_statuses(dry_run=True, missing_provenance_mode="auto", queryset=None):
    """
    Audit and optionally transition existing Village rows falsely marked 'verified'
    without complete provenance. Never fabricates LGD codes or boundary sources,
    never modifies geometries or administrative fields, and never promotes incomplete rows.
    """
    from datetime import datetime, timezone

    qs = (queryset if queryset is not None else Village.objects.all()).order_by("id")
    summary = {
        "dry_run": bool(dry_run),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "database_identity": _get_non_sensitive_db_identity(),
        "missing_provenance_mode": missing_provenance_mode,
        "total_inspected": 0,
        "verified_retained": 0,
        "transition_candidates": 0,
        "updated_count": 0,
        "to_unverified": 0,
        "to_pending_review": 0,
        "already_non_verified_retained": 0,
        "checksum_sha256": "",
        "backup_records": [],
        "changes": [],
        "retained_verified": [],
    }

    updates = []
    for v in qs:
        summary["total_inspected"] += 1
        missing = determine_missing_provenance_fields(v)
        prev_status = v.registry_status

        if prev_status == "verified":
            target_status = classify_verified_reconciliation_target(
                v, missing_provenance_mode=missing_provenance_mode
            )
            if target_status == "verified":
                summary["verified_retained"] += 1
                summary["retained_verified"].append({
                    "id": v.id,
                    "name": v.name,
                    "district": v.district,
                    "state": v.state,
                    "lgd_code": v.lgd_code,
                    "registry_status": prev_status,
                })
                continue

            summary["transition_candidates"] += 1
            if target_status == "unverified":
                summary["to_unverified"] += 1
            elif target_status == "pending_review":
                summary["to_pending_review"] += 1

            record = {
                "id": v.id,
                "name": v.name,
                "district": v.district,
                "state": v.state,
                "subdistrict": v.subdistrict,
                "lgd_code": v.lgd_code,
                "boundary_source": v.boundary_source,
                "boundary_version": v.boundary_version,
                "previous_status": prev_status,
                "new_status": target_status,
                "missing_provenance": missing,
                "has_boundary": v.boundary is not None,
                "boundary_srid": v.boundary.srid if v.boundary is not None else None,
                "boundary_wkb_sha256": (
                    hashlib.sha256(bytes(v.boundary.wkb)).hexdigest() if v.boundary is not None else None
                ),
                "monitoring_status_preserved": v.monitoring_status,
            }
            summary["backup_records"].append(record)
            summary["changes"].append(record)
            if not dry_run:
                v.registry_status = target_status
                updates.append(v)
        else:
            # Never auto-promote unverified, pending_review, or duplicate_flagged records.
            summary["already_non_verified_retained"] += 1

    summary["checksum_sha256"] = _compute_backup_records_checksum(summary["backup_records"])

    if not dry_run and updates:
        with transaction.atomic():
            for v in updates:
                v.save(update_fields=["registry_status", "updated_at"])
            summary["updated_count"] = len(updates)

    return summary


def rollback_registry_statuses(backup_payload, dry_run=False):
    """
    Restore prior Village.registry_status values from a backup_records list
    or JSON manifest produced by reconcile_registry_statuses().
    Verifies backup SHA-256 checksum (when present) and village identity fields
    before restoring strictly registry_status inside transaction.atomic().
    """
    if isinstance(backup_payload, dict):
        records = backup_payload.get("backup_records", [])
        expected_checksum = backup_payload.get("checksum_sha256")
        if expected_checksum:
            actual_checksum = _compute_backup_records_checksum(records)
            if actual_checksum != expected_checksum:
                raise ValueError(
                    f"Backup checksum mismatch: expected {expected_checksum}, got {actual_checksum}"
                )
    else:
        records = list(backup_payload)

    valid_statuses = {choice[0] for choice in Village._meta.get_field("registry_status").choices}
    report = {
        "dry_run": bool(dry_run),
        "database_identity": _get_non_sensitive_db_identity(),
        "total_backup_records": len(records),
        "checksum_verified": bool(isinstance(backup_payload, dict) and backup_payload.get("checksum_sha256")),
        "restored_count": 0,
        "already_matching_count": 0,
        "missing_ids": [],
        "items": [],
    }

    pending_saves = []
    for item in records:
        vid = item.get("id")
        prev_status = item.get("previous_status")
        if prev_status not in valid_statuses:
            raise ValueError(f"Invalid rollback registry_status '{prev_status}' for village ID {vid}")

        village = Village.objects.filter(pk=vid).first()
        if village is None:
            report["missing_ids"].append(vid)
            continue

        for field_name in ("name", "district", "state"):
            if field_name in item and getattr(village, field_name) != item[field_name]:
                raise ValueError(
                    f"Identity mismatch for village ID {vid} on '{field_name}': "
                    f"DB has '{getattr(village, field_name)}', backup has '{item[field_name]}'"
                )

        current_status = village.registry_status
        if current_status == prev_status:
            report["already_matching_count"] += 1
            report["items"].append({
                "id": vid,
                "name": village.name,
                "before_rollback": current_status,
                "after_rollback": prev_status,
                "action": "unchanged",
            })
            continue

        report["items"].append({
            "id": vid,
            "name": village.name,
            "before_rollback": current_status,
            "after_rollback": prev_status,
            "action": "would_restore" if dry_run else "restored",
        })
        if not dry_run:
            village.registry_status = prev_status
            pending_saves.append(village)

    if not dry_run and pending_saves:
        with transaction.atomic():
            for village in pending_saves:
                village.save(update_fields=["registry_status", "updated_at"])
            report["restored_count"] = len(pending_saves)
    elif dry_run:
        report["restored_count"] = sum(1 for item in report["items"] if item["action"] == "would_restore")

    return report
