import io
import json
import os
import logging
import numpy as np
import rasterio
import pyproj
from PIL import Image

from django.conf import settings
from django.http import HttpResponse, Http404
from rest_framework import generics
from rest_framework.views import APIView
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Village
from .serializers import VillageSerializer
from .services.area import (
    compute_in_boundary_lulc_breakdown,
    get_raster_pixel_area_hectares,
    get_village_boundary_authority_meta,
)
from ml.model_registry import list_public_models, resolve_village_model_raster

# Ensure rasterio internal PROJ data directory takes precedence
RASTERIO_PROJ_DATA = os.path.join(os.path.dirname(rasterio.__file__), "proj_data")
if os.path.isdir(RASTERIO_PROJ_DATA):
    os.environ["PROJ_LIB"] = RASTERIO_PROJ_DATA
    os.environ["PROJ_DATA"] = RASTERIO_PROJ_DATA

logger = logging.getLogger(__name__)

# Standard ESA WorldCover & RF LULC Class Color Mapping (RGBA)
LULC_COLOR_PALETTE = {
    0: (0, 0, 0, 0),            # Nodata / background -> 100% Transparent
    10: (27, 94, 32, 230),      # Tree cover -> Dark Green
    20: (255, 187, 34, 230),    # Shrubland -> Orange-Yellow
    30: (255, 235, 59, 230),    # Grassland -> Yellow
    40: (76, 175, 80, 230),     # Cropland -> Green
    50: (244, 67, 54, 230),     # Built-up -> Red
    60: (158, 158, 158, 230),   # Bare / sparse -> Grey
    70: (240, 240, 240, 230),   # Snow/ice -> White
    80: (33, 150, 243, 230),    # Permanent water bodies -> Blue
    90: (0, 150, 160, 230),     # Herbaceous wetland -> Teal
    95: (0, 200, 120, 230),     # Mangroves -> Emerald
    100: (180, 220, 140, 230),  # Moss/lichen -> Light Moss
}

# Metadata descriptions & Hex colors for Analytics UI
LULC_CLASSES_META = {
    10: {"name": "Tree Cover", "color": "#1b5e20", "description": "Continuous and dense tree canopy"},
    20: {"name": "Shrubland", "color": "#ffb300", "description": "Low woody vegetation & shrubs"},
    30: {"name": "Grassland", "color": "#ffeb3b", "description": "Natural grasslands & pastures"},
    40: {"name": "Cropland", "color": "#4caf50", "description": "Agricultural fields & crops"},
    50: {"name": "Built-up", "color": "#f44336", "description": "Buildings, roads & settlements"},
    60: {"name": "Bare / Sparse", "color": "#9e9e9e", "description": "Exposed soil, sand & rocks"},
    70: {"name": "Snow & Ice", "color": "#f5f5f5", "description": "Permanent snow or ice"},
    80: {"name": "Permanent Water", "color": "#2196f3", "description": "Rivers, ponds & lakes"},
    90: {"name": "Wetland", "color": "#009688", "description": "Herbaceous wetland"},
    95: {"name": "Mangroves", "color": "#00c878", "description": "Coastal mangrove vegetation"},
    100: {"name": "Moss & Lichen", "color": "#b4dc8c", "description": "Moss & lichen surfaces"},
}


def get_village_lulc_raster_path(village_id, model_id=None):
    """Locate the predicted LULC GeoTIFF via the centralized model registry."""
    resolved = resolve_village_model_raster(village_id, model_id=model_id)
    if not resolved["available"] or not resolved["raster_path"]:
        return None
    return str(resolved["raster_path"])


class ModelRegistryListView(APIView):
    """
    Read-only model metadata endpoint:
    GET /api/models/
    """

    def get(self, request):
        return Response(list_public_models())


@api_view(["GET"])
def home(request):
    """
    Backend service status and system health probe for React frontend dashboard.
    """
    village_count = 0
    try:
        village_count = Village.objects.count()
    except Exception:
        pass

    return Response({
        "project": "Satellite Data-Based Smart Village Monitoring System",
        "backend": "Django REST Framework",
        "database": "PostgreSQL 18 + PostGIS 3.6",
        "status": "Running",
        "monitored_villages_count": village_count,
        "phase": "Phase 8: Multi-Modal Optical Feature Fusion (SAR + DEM + S2 Optical)",
    })


class VillageListCreateView(generics.ListCreateAPIView):
    """
    API view to list all villages or create a new village record.
    GET  /api/villages/  -> List all villages
    POST /api/villages/  -> Create a new village record
    """
    queryset = Village.objects.all().order_by('name')
    serializer_class = VillageSerializer


class VillageDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    API view to retrieve, update, or delete a village instance.
    GET    /api/villages/<id>/ -> Retrieve village record
    PUT    /api/villages/<id>/ -> Full update
    PATCH  /api/villages/<id>/ -> Partial update
    DELETE /api/villages/<id>/ -> Delete village record
    """
    queryset = Village.objects.all()
    serializer_class = VillageSerializer
    lookup_field = 'pk'


class VillagePredictedMapView(APIView):
    """
    Colorized Map Serving Endpoint:
    GET /api/villages/<id>/predicted-map/

    Reads rf_predicted_lulc.tif (or worldcover_aligned.tif), applies a custom
    discrete colormap (40=Green, 50=Red, 80=Blue, 10=Dark Green, 0=Transparent),
    and streams a transparent PNG suitable for Leaflet ImageOverlay.
    """

    def get(self, request, pk=None, village_id=None):
        target_id = pk or village_id
        model_param = request.query_params.get("model")
        try:
            resolved = resolve_village_model_raster(target_id, model_id=model_param)
        except ValueError as exc:
            return Response({"error": str(exc), "model_id": model_param}, status=400)

        if not resolved["available"] or not resolved["raster_path"]:
            raise Http404(f"No LULC raster found for village ID {target_id} and model '{resolved['model_id']}'.")
        raster_path = str(resolved["raster_path"])

        try:
            with rasterio.open(raster_path) as src:
                data = src.read(1)

            h, w = data.shape
            rgba = np.zeros((h, w, 4), dtype=np.uint8)

            # Apply custom colormap to integer classes
            for class_val, color in LULC_COLOR_PALETTE.items():
                mask = (data == class_val)
                rgba[mask] = color

            # Optional opacity override via query param ?opacity=0.85
            opacity_param = request.query_params.get("opacity")
            if opacity_param is not None:
                try:
                    opacity_val = float(opacity_param)
                    if 0.0 <= opacity_val <= 1.0:
                        non_transparent = (rgba[..., 3] > 0)
                        rgba[..., 3][non_transparent] = int(255 * opacity_val)
                except ValueError:
                    pass

            img = Image.fromarray(rgba, 'RGBA')
            buffer = io.BytesIO()
            img.save(buffer, format='PNG', optimize=True)
            png_bytes = buffer.getvalue()

            response = HttpResponse(png_bytes, content_type='image/png')
            response['Cache-Control'] = 'public, max-age=3600'
            response['Content-Length'] = str(len(png_bytes))
            response['X-Model-Id'] = str(resolved['model_id'])
            response['X-Scientific-Validation'] = str(resolved['scientific_validation'])
            return response

        except Exception as exc:
            logger.exception(f"Failed to generate predicted map PNG for village {target_id}: {exc}")
            return HttpResponse(f"Error rendering map: {exc}", status=500, content_type="text/plain")


def build_village_data_quality_summary(
    village_id,
    tags=None,
    is_rf_model=False,
    lulc_available=False,
    village_state=None,
    village_obj=None,
):
    """Build satellite data provenance & 3-dimensional status summary for a village."""
    from satellite.models import SatelliteScene
    from villages.services.coverage import assess_village_spatial_coverage

    optical_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "optical", f"village_{village_id}")
    provenance_path = os.path.join(optical_dir, "optical_provenance.json")
    provenance = None
    if os.path.isfile(provenance_path):
        try:
            with open(provenance_path, "r", encoding="utf-8") as f:
                provenance = json.load(f)
        except Exception:
            provenance = None

    ndvi_available = os.path.isfile(os.path.join(optical_dir, "NDVI.tif"))
    ndwi_available = os.path.isfile(os.path.join(optical_dir, "NDWI.tif"))
    dem_available = os.path.isfile(
        os.path.join(settings.MEDIA_ROOT, "satellite", "dem", f"village_{village_id}", "elevation_aligned.tif")
    )
    sar_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "sar", f"village_{village_id}")
    sar_available = False
    if os.path.isdir(sar_dir):
        for _, _, files in os.walk(sar_dir):
            if "VV_db.tif" in files and "VH_db.tif" in files:
                sar_available = True
                break

    s2_scenes = SatelliteScene.objects.filter(village_id=village_id, collection="sentinel-2-l2a").order_by("-acquisition_date")
    s1_scenes = SatelliteScene.objects.filter(village_id=village_id, collection__icontains="sentinel-1").order_by("-acquisition_date")

    latest_s2 = s2_scenes.filter(status="completed").first() or s2_scenes.first()
    latest_s1 = s1_scenes.filter(status="completed").first() or s1_scenes.first()

    valid_optical_coverage_pct = None
    aoi_cloud_cover = latest_s2.aoi_cloud_cover if latest_s2 else None
    if provenance and provenance.get("aoi_quality"):
        valid_optical_coverage_pct = provenance["aoi_quality"].get("valid_optical_coverage_pct")
        aoi_cloud_cover = provenance["aoi_quality"].get("aoi_cloud_cover_pct", aoi_cloud_cover)
    elif aoi_cloud_cover is not None:
        valid_optical_coverage_pct = round(max(0.0, 100.0 - float(aoi_cloud_cover)), 2)

    prediction_mode = (tags or {}).get("PREDICTION_MODE")
    if not prediction_mode and lulc_available:
        prediction_mode = "multi_modal" if (ndvi_available and ndwi_available and sar_available) else "sar_only_prediction"

    warnings = []
    if not lulc_available:
        status_code = "prediction_unavailable"
        warnings.append("LULC classification raster has not been generated for this village.")
    elif prediction_mode == "sar_only_prediction" or not (ndvi_available and ndwi_available):
        status_code = "sar_only_prediction"
        warnings.append("Sentinel-2 optical imagery is unavailable; LULC relies on Sentinel-1 SAR + DEM features.")
    elif latest_s2 and latest_s2.status == "failed":
        status_code = "acquisition_failed"
        warnings.append("Latest Sentinel-2 acquisition failed.")
    elif latest_s2 and latest_s2.status in ("discovered", "downloading"):
        status_code = "acquisition_pending"
        warnings.append("Sentinel-2 acquisition is pending completion.")
    elif valid_optical_coverage_pct is not None and valid_optical_coverage_pct < 20.0:
        status_code = "optical_insufficient"
        warnings.append(f"Usable optical coverage is low ({valid_optical_coverage_pct:.1f}%); cloudy pixels fell back to SAR + DEM.")
    elif valid_optical_coverage_pct is not None and valid_optical_coverage_pct < 80.0:
        status_code = "partially_cloudy"
        warnings.append(f"Optical imagery is partially cloudy ({valid_optical_coverage_pct:.1f}% clear AOI coverage).")
    else:
        status_code = "available_validated"

    if provenance and provenance.get("season_warning"):
        warnings.append(provenance["season_warning"])

    model_meta_path = os.path.join(settings.BASE_DIR, "ml", "models", "rf_lulc_metadata.json")
    model_card_path = os.path.join(settings.BASE_DIR, "ml", "models", "model_card.json")
    model_version = None
    model_card = None
    if os.path.isfile(model_meta_path):
        try:
            with open(model_meta_path, "r", encoding="utf-8") as mf:
                model_version = json.load(mf).get("model_version")
        except Exception:
            model_version = None
    if os.path.isfile(model_card_path):
        try:
            with open(model_card_path, "r", encoding="utf-8") as cf:
                model_card = json.load(cf)
                if not model_version:
                    model_version = model_card.get("model_version")
        except Exception:
            model_card = None

    # Independent Dimension 1: Satellite-data status
    if latest_s2 and latest_s2.status == "failed":
        satellite_status = "acquisition_failed"
    elif latest_s2 and latest_s2.status in ("discovered", "downloading"):
        satellite_status = "acquisition_pending"
    elif ndvi_available and ndwi_available:
        if valid_optical_coverage_pct is not None and valid_optical_coverage_pct < 20.0:
            satellite_status = "optical_insufficient"
        elif valid_optical_coverage_pct is not None and valid_optical_coverage_pct < 80.0:
            satellite_status = "partially_cloudy"
        else:
            satellite_status = "available_validated"
    elif sar_available:
        satellite_status = "sar_available"
    else:
        satellite_status = "acquisition_pending"

    # Independent Dimension 2: Model validation status
    if not is_rf_model and not os.path.isfile(os.path.join(settings.BASE_DIR, "ml", "models", "rf_lulc.joblib")):
        model_status = "model_unavailable"
    elif village_state and village_state.lower() == "uttar pradesh":
        model_status = "validated_for_region"
    elif village_state and village_state.lower() == "rajasthan":
        model_status = "limited_validation"
        warnings.append(
            "Regional validation in Rajasthan shows higher class confusion (Grassland vs Bare/Sparse); "
            "treat predictions as indicative."
        )
    elif village_state:
        model_status = "out_of_distribution"
        warnings.append(f"State '{village_state}' has no regional holdout validation in the current model.")
    else:
        model_status = "limited_validation"

    # Spatial coverage assessment (strictly separated from accuracy & monitoring status)
    spatial_coverage = None
    v_inst = village_obj
    if v_inst is None:
        try:
            v_inst = Village.objects.filter(pk=int(village_id)).first()
        except Exception:
            v_inst = None
    if v_inst is not None:
        try:
            cov_raw = assess_village_spatial_coverage(v_inst)
            fv_summary = cov_raw.get("feature_validation") or {}
            spatial_coverage = {
                "area_crs": cov_raw.get("area_crs"),
                "boundary_area_ha": cov_raw.get("boundary_area_ha"),
                "raster_footprint_pct": cov_raw.get("raster_footprint_pct"),
                "s2_footprint_pct": cov_raw.get("s2_footprint_pct"),
                "valid_optical_pct": cov_raw.get("optical_valid_pct"),
                "valid_sar_pct": cov_raw.get("sar_valid_pct"),
                "dem_coverage_pct": cov_raw.get("dem_valid_pct"),
                "slope_coverage_pct": cov_raw.get("slope_valid_pct"),
                "common_all9_pct": cov_raw.get("common_all9_pct"),
                "predicted_coverage_pct": cov_raw.get("predicted_coverage_pct"),
                "predicted_in_poly_ha": cov_raw.get("predicted_in_poly_ha"),
                "pixel_centre_coverage_pct": cov_raw.get("pixel_centre_coverage_pct"),
                "continuous_intersection_coverage_pct": cov_raw.get("continuous_intersection_coverage_pct"),
                "continuous_intersection_coverage_ha": cov_raw.get("continuous_intersection_coverage_ha"),
                "model_valid_coverage_pct": cov_raw.get("model_valid_coverage_pct"),
                "nodata_pct": cov_raw.get("nodata_pct"),
                "nodata_in_poly_ha": cov_raw.get("nodata_in_poly_ha"),
                "feature_validation_passed": fv_summary.get("passed"),
                "feature_validation_errors": fv_summary.get("errors", []),
                "coverage_class": cov_raw.get("coverage_class"),
                "coverage_note": cov_raw.get("coverage_note"),
            }
        except Exception:
            spatial_coverage = None

    if spatial_coverage and spatial_coverage.get("coverage_class") in ("partial_coverage", "insufficient_coverage", "unavailable_or_invalid"):
        cc = spatial_coverage["coverage_class"]
        pp = spatial_coverage.get("predicted_coverage_pct")
        if lulc_available and pp is not None:
            warnings.append(
                f"Spatial coverage classification is '{cc}' ({pp:.2f}% of village boundary covered); "
                f"remaining {spatial_coverage.get('nodata_pct', 0.0):.2f}% is NoData. Monitoring completion does not imply full area coverage."
            )

    # Independent Dimension 3: Prediction status
    if not lulc_available:
        prediction_status = "prediction_pending"
    elif (
        prediction_mode == "sar_only_prediction"
        or satellite_status in ("optical_insufficient", "partially_cloudy")
        or model_status in ("limited_validation", "out_of_distribution")
        or (spatial_coverage and spatial_coverage.get("coverage_class") in ("partial_coverage", "insufficient_coverage"))
    ):
        prediction_status = "prediction_requires_review"
    else:
        prediction_status = "prediction_generated"

    obs_dates = (provenance or {}).get("observation_dates") or []
    composite_period = (
        f"{obs_dates[0]} to {obs_dates[-1]}" if len(obs_dates) >= 2 else (obs_dates[0] if obs_dates else None)
    )

    return {
        "status_code": status_code,
        "satellite_status": satellite_status,
        "model_status": model_status,
        "prediction_status": prediction_status,
        "validation_status": model_status,
        "spatial_coverage": spatial_coverage,
        "latest_s2_date": latest_s2.acquisition_date.isoformat() if latest_s2 else None,
        "latest_s1_date": latest_s1.acquisition_date.isoformat() if latest_s1 else None,
        "composite_period": composite_period,
        "model_version": model_version,
        "aoi_cloud_cover": aoi_cloud_cover,
        "valid_optical_coverage_pct": valid_optical_coverage_pct,
        "ndvi_available": ndvi_available,
        "ndwi_available": ndwi_available,
        "sar_available": sar_available,
        "dem_available": dem_available,
        "lulc_available": lulc_available,
        "is_rf_prediction": is_rf_model,
        "prediction_mode": prediction_mode,
        "provenance": provenance,
        "warnings": warnings,
    }


class StateDashboardSummaryView(APIView):
    """GET /api/villages/state-summary/"""

    def get(self, request):
        states = {}
        for v in Village.objects.all().order_by("state", "id"):
            st = v.state or "Unknown"
            if st not in states:
                states[st] = {
                    "state": st,
                    "total_villages": 0,
                    "with_boundary": 0,
                    "with_verified_official_boundary": 0,
                    "boundary_authority_not_established": 0,
                    "verified_registry": 0,
                    "sentinel1_covered": 0,
                    "sentinel2_covered": 0,
                    "lulc_predicted": 0,
                    "status_breakdown": {},
                    "spatial_coverage_breakdown": {
                        "complete_coverage": 0,
                        "partial_coverage": 0,
                        "insufficient_coverage": 0,
                        "unavailable_or_invalid": 0,
                    },
                }
            entry = states[st]
            entry["total_villages"] += 1
            auth_meta = get_village_boundary_authority_meta(v)
            if v.boundary is not None:
                entry["with_boundary"] += 1
            if auth_meta["is_official_administrative_boundary"]:
                entry["with_verified_official_boundary"] += 1
            if auth_meta["boundary_authority"] == "boundary_authority_not_established":
                entry["boundary_authority_not_established"] += 1
            if v.registry_status == "verified":
                entry["verified_registry"] += 1

            pred_path = get_village_lulc_raster_path(v.id)
            dq = build_village_data_quality_summary(
                v.id,
                is_rf_model=bool(pred_path and "rf_predicted_lulc.tif" in os.path.basename(pred_path)),
                lulc_available=bool(pred_path),
                village_state=v.state,
                village_obj=v,
            )
            if dq["sar_available"]:
                entry["sentinel1_covered"] += 1
            if dq["ndvi_available"] and dq["ndwi_available"]:
                entry["sentinel2_covered"] += 1
            if dq["lulc_available"]:
                entry["lulc_predicted"] += 1
            sc = dq["satellite_status"]
            entry["status_breakdown"][sc] = entry["status_breakdown"].get(sc, 0) + 1
            cov_cls = (dq.get("spatial_coverage") or {}).get("coverage_class") or "unavailable_or_invalid"
            entry["spatial_coverage_breakdown"][cov_cls] = entry["spatial_coverage_breakdown"].get(cov_cls, 0) + 1

        return Response({
            "total_villages": sum(s["total_villages"] for s in states.values()),
            "coverage_note": "Spatial coverage measures valid pixels within village boundaries and does not represent LULC accuracy or monitoring completion.",
            "states": list(states.values()),
        })


class VillageLulcAnalyticsView(APIView):
    """
    LULC Analytics Endpoint:
    GET /api/villages/<id>/analytics/

    Counts pixels in rf_predicted_lulc.tif, multiplies by 100 sq meters (10m x 10m grid),
    computes area in hectares for each class, calculates geographic bounding box in WGS 84
    for Leaflet ImageOverlay positioning, and returns comprehensive JSON statistics.
    """

    def get(self, request, pk=None, village_id=None):
        target_id = pk or village_id
        model_param = request.query_params.get("model")
        try:
            resolved = resolve_village_model_raster(target_id, model_id=model_param)
        except ValueError as exc:
            return Response({"error": str(exc), "model_id": model_param}, status=400)

        spec = resolved["spec"]
        resolved_model_id = resolved["model_id"]

        # Resolve village name
        village_name = f"Village {target_id}"
        village_district = "Unknown"
        village_state = "India"
        v = None
        try:
            v = Village.objects.filter(pk=int(target_id)).first()
            if v:
                village_name = v.name
                village_district = v.district
                village_state = v.state
        except Exception:
            pass

        if not resolved["available"] or not resolved["raster_path"]:
            dq_unavail = build_village_data_quality_summary(
                target_id, lulc_available=False, village_state=village_state, village_obj=v
            )
            auth_meta = get_village_boundary_authority_meta(v)
            return Response({
                "village_id": int(target_id),
                "village_name": village_name,
                "district": village_district,
                "state": village_state,
                "model_id": resolved_model_id,
                "model_display_name": spec["display_name"],
                "is_default": resolved["is_default"],
                "is_experimental": resolved["is_experimental"],
                "scientific_validation": resolved["scientific_validation"],
                "available": False,
                "message": f"LULC prediction for model '{resolved_model_id}' is not available for {village_name}.",
                "breakdown": [],
                "spatial_coverage": dq_unavail.get("spatial_coverage"),
                "data_quality": dq_unavail,
                **auth_meta,
            }, status=200)

        raster_path = str(resolved["raster_path"])

        try:
            lulc_summary = compute_in_boundary_lulc_breakdown(raster_path, v, LULC_CLASSES_META)
            tags = lulc_summary["tags"]
            is_ml_pred = bool(resolved["is_ml_prediction"])
            dq = build_village_data_quality_summary(
                target_id, tags=tags, is_rf_model=is_ml_pred, lulc_available=True, village_state=village_state, village_obj=v
            )

            predicted_map_url = (
                f"/api/villages/{target_id}/predicted-map/"
                if resolved["is_default"] and not model_param
                else f"/api/villages/{target_id}/predicted-map/?model={resolved_model_id}"
            )
            default_model_type = tags.get(
                "MODEL",
                "RandomForestClassifier (Phase 8 Optical Fusion)" if is_ml_pred else "ESA WorldCover 10m Ground Truth",
            )
            model_type_label = spec["display_name"] if resolved_model_id == "unet_dice_v1" else default_model_type
            features_label = (
                "41 multi-season Sentinel-1/2 + DEM channels"
                if resolved_model_id == "unet_dice_v1"
                else tags.get("FEATURES", "VV_db, VH_db, Elevation, Slope, NDVI, NDWI, OpticalValid")
            )

            return Response({
                "village_id": int(target_id),
                "village_name": village_name,
                "district": village_district,
                "state": village_state,
                "model_id": resolved_model_id,
                "model_display_name": spec["display_name"],
                "is_default": resolved["is_default"],
                "is_experimental": resolved["is_experimental"],
                "scientific_validation": resolved["scientific_validation"],
                "area_methodology": "EPSG:6933 equal-area polygon clipping",
                "percentage_denominator": "classified_in_boundary_pixels",
                "available": True,
                "monitoring_status": v.monitoring_status if v else None,
                "area_crs": lulc_summary["area_crs"],
                "total_area_hectares": lulc_summary["total_area_hectares"],
                "classified_in_boundary_ha": lulc_summary["classified_in_boundary_ha"],
                "boundary_area_hectares": lulc_summary["boundary_area_hectares"],
                "nodata_in_boundary_ha": lulc_summary["nodata_in_boundary_ha"],
                "analysis_area_hectares": lulc_summary["analysis_area_hectares"],
                "official_village_area_hectares": lulc_summary["official_village_area_hectares"],
                "boundary_authority": lulc_summary["boundary_authority"],
                "is_official_administrative_boundary": lulc_summary["is_official_administrative_boundary"],
                "area_scope": lulc_summary["area_scope"],
                "area_note": lulc_summary["area_note"],
                "valid_pixels": lulc_summary["valid_pixels"],
                "all_touched_valid_pixels": lulc_summary["all_touched_valid_pixels"],
                "grid_classified_pixels": lulc_summary["grid_classified_pixels"],
                "exterior_pixels_excluded": lulc_summary["exterior_pixels_excluded"],
                "total_grid_pixels": lulc_summary["total_grid_pixels"],
                "pixel_resolution_m": lulc_summary["pixel_resolution_m"],
                "pixel_area_hectares": lulc_summary["pixel_area_hectares"],
                "bounds": lulc_summary["bounds"],
                "predicted_map_url": predicted_map_url,
                "model_type": model_type_label,
                "features": features_label,
                "raster_file": os.path.basename(raster_path),
                "breakdown": lulc_summary["breakdown"],
                "spatial_coverage": dq.get("spatial_coverage"),
                "data_quality": dq,
            })

        except Exception as exc:
            logger.exception(f"Error computing LULC analytics for village {target_id}: {exc}")
            return Response({"error": f"Failed to compute analytics: {exc}"}, status=500)
