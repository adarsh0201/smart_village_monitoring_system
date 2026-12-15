"""
Read-only Django REST API views for Phase 4 metadata and village comparison summaries.

Stage C only: exposes validated Phase 4.5 / 4.6 / 4.6.2 metadata and Stage A/B
inventory & visualization configuration without touching PNG rendering, pixel-probe,
or database writes.
"""

import hashlib
import json
import math
from typing import Any, Dict, List

from django.http import FileResponse, HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from change_detection.services.phase4_metadata_service import (
    Phase4MetadataError,
    get_village_phase4_bundle,
    load_phase4_metadata_artifact,
)
from change_detection.services.phase4_report_service import (
    Phase4ReportError,
    Phase4ReportNotFoundError,
    get_regional_comparison,
    get_report_metadata,
    get_village_report,
    open_download_artifact,
)
from change_detection.services.pixel_probe import probe_difference_pixel, validate_coordinates
from change_detection.services.raster_inventory import EXCLUDED_S1_VILLAGE_IDS
from change_detection.services.raster_renderer import (
    DEFAULT_OPACITY,
    LayerExcludedError,
    RENDERER_VERSION,
    RENDERING_CRS,
    RasterRenderError,
    RasterUnavailableError,
    UnknownVillageOrLayerError,
    render_difference_layer_png,
)
from change_detection.visualization_config import (
    LAYER_VISUALIZATION_CONFIGS,
    NEUTRAL_ZERO_COLOR,
    NODATA_VALUE,
    S1_LAYER_IDS,
    S2_LAYER_IDS,
    get_all_layer_configs_dict,
)
from villages.models import Village
from villages.services.area import get_village_boundary_authority_meta


def _sanitize_layer_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Strip internal filesystem paths while preserving scientific & spatial metadata."""
    return {
        "layer_id": entry.get("layer_id"),
        "status": entry.get("status"),
        "available": bool(entry.get("available")),
        "exclusion_reason": entry.get("exclusion_reason"),
        "crs": entry.get("crs"),
        "dimensions": entry.get("dimensions"),
        "resolution": entry.get("resolution"),
        "dtype": entry.get("dtype"),
        "nodata": entry.get("nodata"),
        "bounds": entry.get("bounds"),
        "valid_coverage_pct": entry.get("valid_coverage_pct"),
        "sha256": entry.get("sha256"),
    }


def _build_village_identity(village_id: int, village_name: str, state: str) -> Dict[str, Any]:
    """
    Build authoritative village identity without calling an unverified polygon official.
    Falls back cleanly if PostGIS/DB is unavailable in isolated environments.
    """
    village_obj = None
    try:
        village_obj = Village.objects.filter(pk=village_id).first()
    except Exception:
        village_obj = None

    if village_obj is None:
        return {
            "village_id": village_id,
            "village_name": village_name,
            "district": None,
            "state": state,
            "registry_status": None,
            "stored_area_hectares": None,
            "boundary_authority": "unavailable_without_db",
            "is_official_administrative_boundary": False,
            "area_scope": None,
            "analysis_area_hectares": None,
            "official_village_area_hectares": None,
            "area_note": "Database record not queried; boundary authority not asserted.",
        }

    auth_meta = get_village_boundary_authority_meta(village_obj)
    return {
        "village_id": village_obj.id,
        "village_name": village_obj.name,
        "district": village_obj.district,
        "state": village_obj.state,
        "registry_status": village_obj.registry_status,
        "stored_area_hectares": village_obj.area_hectares,
        **auth_meta,
    }


class Phase4MetadataOverviewView(APIView):
    """GET /api/change-detection/phase4/metadata/"""

    def get(self, request):
        try:
            artifact = load_phase4_metadata_artifact()
        except Phase4MetadataError:
            return Response(
                {
                    "error": "Phase 4 metadata artifact is unavailable or failed validation.",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        villages_compact: List[Dict[str, Any]] = []
        for rec in artifact["villages"].values():
            villages_compact.append(
                {
                    "village_id": rec["village_id"],
                    "village_name": rec["village_name"],
                    "state": rec["state"],
                    "technical_s2_status": rec["technical_s2_status"],
                    "technical_s1_status": rec["technical_s1_status"],
                    "phase4_6_classification": rec["phase4_6_classification"],
                    "review_status": rec["review_status"],
                    "visual_inspection_completed": rec["visual_inspection_completed"],
                }
            )
        villages_compact.sort(key=lambda item: item["village_id"])

        exclusions = [
            {
                "village_id": vid,
                "village_name": artifact["villages"].get(str(vid), {}).get("village_name"),
                "sensor": "Sentinel-1",
                "status": "EXCLUDED_WITH_REASON",
                "reason": reason,
            }
            for vid, reason in sorted(EXCLUDED_S1_VILLAGE_IDS.items())
        ]

        comp = artifact["comparison_design"]
        return Response(
            {
                "schema_version": artifact["schema_version"],
                "generated_at": artifact["generated_at"],
                "validation_status": artifact["validation_status"],
                "renderer_version": RENDERER_VERSION,
                "rendering_crs": RENDERING_CRS,
                "temporal_comparison": {
                    "baseline_period": comp["epoch_t1"],
                    "comparison_period": comp["epoch_t2"],
                    "difference_convention": "2026 minus 2024",
                    "two_period_only": True,
                    "warning": comp["limitation"],
                },
                "record_counts": artifact["record_counts"],
                "exclusions": exclusions,
                "layer_configs": get_all_layer_configs_dict(),
                "review_limitations": artifact.get("review_limitations", []),
                "villages": villages_compact,
            },
            status=status.HTTP_200_OK,
        )


class VillagePhase4SummaryView(APIView):
    """GET /api/change-detection/villages/<int:village_id>/phase4-summary/"""

    def get(self, request, village_id: int):
        try:
            artifact = load_phase4_metadata_artifact()
        except Phase4MetadataError:
            return Response(
                {
                    "error": "Phase 4 metadata artifact is unavailable or failed validation.",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if str(village_id) not in artifact["villages"]:
            return Response(
                {"error": f"Village ID {village_id} not found in Phase 4 metadata."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            bundle = get_village_phase4_bundle(village_id)
        except Phase4MetadataError:
            return Response(
                {"error": "Failed to assemble Phase 4 village summary."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        vrec = artifact["villages"][str(village_id)]
        metrics = vrec.get("phase4_5_metrics") or {}
        inv = bundle["raster_inventory"]

        optical_layers = {lid: _sanitize_layer_entry(inv[lid]) for lid in S2_LAYER_IDS}
        sar_layers = {lid: _sanitize_layer_entry(inv[lid]) for lid in S1_LAYER_IDS}
        sar_excluded = village_id in EXCLUDED_S1_VILLAGE_IDS

        caveats: List[str] = []
        if sar_excluded:
            caveats.append(EXCLUDED_S1_VILLAGE_IDS[village_id])
        s2_cov = metrics.get("s2_coverage_pct")
        if s2_cov is not None and s2_cov < 95.0:
            caveats.append(
                f"Sentinel-2 valid overlap is {s2_cov}% (below strict 95% threshold)."
            )
        if vrec.get("phase4_6_explanation"):
            caveats.append(vrec["phase4_6_explanation"])
        if bundle["human_review"].get("limitations"):
            caveats.append(bundle["human_review"]["limitations"])

        comp = bundle["comparison_design"]
        counts = artifact["record_counts"]

        return Response(
            {
                "village_identity": _build_village_identity(
                    village_id=bundle["village_id"],
                    village_name=bundle["village_name"],
                    state=bundle["state"],
                ),
                "temporal_comparison": {
                    "baseline_period": comp["epoch_t1"],
                    "comparison_period": comp["epoch_t2"],
                    "difference_convention": "2026 minus 2024",
                    "two_period_only": True,
                    "warning": comp["limitation"],
                },
                "optical_layers": {
                    "available": all(optical_layers[lid]["available"] for lid in S2_LAYER_IDS),
                    "layers": optical_layers,
                },
                "sar_layers": {
                    "available": (not sar_excluded) and all(sar_layers[lid]["available"] for lid in S1_LAYER_IDS),
                    "status": "EXCLUDED_WITH_REASON" if sar_excluded else "AVAILABLE",
                    "exclusion_reason": EXCLUDED_S1_VILLAGE_IDS.get(village_id),
                    "layers": sar_layers,
                },
                "automated_scientific_interpretation": {
                    **bundle["scientific_audit"],
                    "causal_limitation": (
                        "Automated Phase 4.6 interpretation evaluates spatial coherence and "
                        "technical comparability; it does not establish environmental causation."
                    ),
                },
                "human_review": {
                    **bundle["human_review"],
                    "cohort_accounting": {
                        "total_villages": counts["total_villages"],
                        "reviewed_villages": counts["human_reviewed"],
                        "agree_visually_inspected": counts["agree_visually_inspected"],
                        "agree_not_visually_inspected": counts["agree_not_visually_inspected"],
                        "unreviewed_villages": counts["unreviewed"],
                    },
                },
                "coverage_and_quality_caveats": {
                    "s2_coverage_pct": s2_cov,
                    "s1_coverage_pct": metrics.get("s1_coverage_pct"),
                    "s1_included": metrics.get("s1_included"),
                    "aoi_denominator_px": metrics.get("aoi_denominator_px"),
                    "s2_valid_px": metrics.get("s2_valid_px"),
                    "s1_valid_px": metrics.get("s1_valid_px"),
                    "metrics": metrics,
                    "caveats": caveats,
                    "review_limitations": bundle["review_limitations"],
                },
                "display_configuration": {
                    "renderer_version": RENDERER_VERSION,
                    "rendering_crs": RENDERING_CRS,
                    "neutral_zero_color": NEUTRAL_ZERO_COLOR,
                    "nodata_value": NODATA_VALUE,
                    "layers": bundle["layer_configs"],
                },
                "metadata_provenance": bundle["metadata_provenance"],
            },
            status=status.HTTP_200_OK,
        )


class VillageDeltaMapView(APIView):
    """GET /api/change-detection/villages/<int:village_id>/delta-map/?layer=<layer_id>&opacity=<float>"""

    def get(self, request, village_id: int):
        layer_id = request.query_params.get("layer")
        if not layer_id or layer_id not in LAYER_VISUALIZATION_CONFIGS:
            return Response(
                {
                    "error": "Missing or unsupported 'layer' query parameter.",
                    "supported_layers": list(LAYER_VISUALIZATION_CONFIGS.keys()),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        opacity_raw = request.query_params.get("opacity")
        if opacity_raw is None:
            opacity = DEFAULT_OPACITY
        else:
            try:
                opacity = float(opacity_raw)
            except (TypeError, ValueError):
                return Response(
                    {"error": "Invalid 'opacity' query parameter; must be a float in [0.0, 1.0]."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not math.isfinite(opacity) or not (0.0 <= opacity <= 1.0):
                return Response(
                    {"error": "Invalid 'opacity' query parameter; must be in [0.0, 1.0]."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            rendered = render_difference_layer_png(
                village_id=village_id,
                layer_id=layer_id,
                opacity=opacity,
            )
        except UnknownVillageOrLayerError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except LayerExcludedError as exc:
            return Response(
                {
                    "error": str(exc),
                    "status": "EXCLUDED_WITH_REASON",
                    "exclusion_reason": exc.exclusion_reason,
                },
                status=status.HTTP_409_CONFLICT,
            )
        except (RasterUnavailableError, RasterRenderError):
            return Response(
                {"error": "Difference raster is unavailable or failed to render."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        etag_raw = (
            f"{rendered.layer_metadata['source_sha256']}:"
            f"{rendered.display_scale['min_val']}:{rendered.display_scale['max_val']}:"
            f"{RENDERER_VERSION}:{round(opacity, 4)}"
        )
        etag = f'"{hashlib.sha256(etag_raw.encode("utf-8")).hexdigest()[:32]}"'

        if request.META.get("HTTP_IF_NONE_MATCH") == etag:
            not_mod = HttpResponse(status=status.HTTP_304_NOT_MODIFIED)
            not_mod["ETag"] = etag
            not_mod["Cache-Control"] = "public, max-age=3600"
            return not_mod

        response = HttpResponse(rendered.png_bytes, content_type="image/png")
        response["Cache-Control"] = "public, max-age=3600"
        response["ETag"] = etag
        response["Content-Length"] = str(len(rendered.png_bytes))
        response["X-Rendering-CRS"] = rendered.rendering_crs
        response["X-Bounds-EPSG3857"] = json.dumps(rendered.bounds_epsg3857)
        response["X-Bounds-WGS84-Leaflet"] = json.dumps(rendered.bounds_wgs84_leaflet)
        response["X-Image-Width"] = str(rendered.width)
        response["X-Image-Height"] = str(rendered.height)
        response["X-Display-Scale"] = json.dumps(
            {
                "min": rendered.display_scale["min_val"],
                "max": rendered.display_scale["max_val"],
                "neutral": rendered.display_scale["neutral_val"],
                "unit": rendered.display_scale["unit"],
            }
        )
        response["X-Renderer-Version"] = RENDERER_VERSION
        response["Access-Control-Expose-Headers"] = (
            "ETag, X-Rendering-CRS, X-Bounds-EPSG3857, X-Bounds-WGS84-Leaflet, "
            "X-Image-Width, X-Image-Height, X-Display-Scale, X-Renderer-Version"
        )
        return response


class VillageDeltaProbeView(APIView):
    """GET /api/change-detection/villages/<int:village_id>/delta-probe/?layer=<layer_id>&lat=<lat>&lon=<lon>"""

    def get(self, request, village_id: int):
        layer_id = request.query_params.get("layer")
        if not layer_id or layer_id not in LAYER_VISUALIZATION_CONFIGS:
            return Response(
                {
                    "error": "Missing or unsupported 'layer' query parameter.",
                    "supported_layers": list(LAYER_VISUALIZATION_CONFIGS.keys()),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        lat_raw = request.query_params.get("lat")
        lon_raw = request.query_params.get("lon")
        if lat_raw is None or lon_raw is None:
            return Response(
                {"error": "Both 'lat' and 'lon' query parameters are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            lat = float(lat_raw)
            lon = float(lon_raw)
            validate_coordinates(lat, lon)
        except (TypeError, ValueError) as exc:
            return Response(
                {"error": f"Invalid coordinates: {exc}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            probe_result = probe_difference_pixel(
                village_id=village_id,
                layer_id=layer_id,
                latitude=lat,
                longitude=lon,
            )
        except UnknownVillageOrLayerError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except LayerExcludedError as exc:
            return Response(
                {
                    "error": str(exc),
                    "status": "EXCLUDED_WITH_REASON",
                    "exclusion_reason": exc.exclusion_reason,
                },
                status=status.HTTP_409_CONFLICT,
            )
        except RasterUnavailableError:
            return Response(
                {"error": "Source difference raster is unavailable or unreadable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(probe_result, status=status.HTTP_200_OK)


class Phase4ReportMetadataView(APIView):
    """GET /api/change-detection/phase4/reports/metadata/"""

    def get(self, request):
        try:
            payload = get_report_metadata()
        except Phase4ReportError:
            return Response(
                {"error": "Phase 4.8D report metadata artifact is unavailable or failed validation."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(payload, status=status.HTTP_200_OK)


class Phase4ReportRegionsView(APIView):
    """GET /api/change-detection/phase4/reports/regions/"""

    def get(self, request):
        try:
            payload = get_regional_comparison()
        except Phase4ReportError:
            return Response(
                {"error": "Phase 4.8D regional interpretation artifact is unavailable or failed validation."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(payload, status=status.HTTP_200_OK)


class VillagePhase4ReportView(APIView):
    """GET /api/change-detection/villages/<int:village_id>/phase4-report/"""

    def get(self, request, village_id: int):
        try:
            payload = get_village_report(village_id)
        except Phase4ReportNotFoundError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except Phase4ReportError:
            return Response(
                {"error": "Phase 4.8C/4.8D village report artifacts are unavailable or failed validation."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(payload, status=status.HTTP_200_OK)


class _BasePhase4ReportDownloadView(APIView):
    artifact_key = ""

    def get(self, request):
        try:
            fh, content_type, download_name = open_download_artifact(self.artifact_key)
        except Phase4ReportError:
            return Response(
                {"error": "Requested Phase 4.8D report artifact is unavailable or failed validation."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        resp = FileResponse(fh, content_type=content_type, as_attachment=True, filename=download_name)
        resp["X-Content-Type-Options"] = "nosniff"
        return resp


class Phase4ReportVillagesCsvDownloadView(_BasePhase4ReportDownloadView):
    """GET /api/change-detection/phase4/reports/villages.csv"""

    artifact_key = "villages_csv"


class Phase4ReportRegionalJsonDownloadView(_BasePhase4ReportDownloadView):
    """GET /api/change-detection/phase4/reports/regional.json"""

    artifact_key = "regional_json"


class Phase4ReportMarkdownDownloadView(_BasePhase4ReportDownloadView):
    """GET /api/change-detection/phase4/reports/environmental-report.md"""

    artifact_key = "environmental_report_md"
