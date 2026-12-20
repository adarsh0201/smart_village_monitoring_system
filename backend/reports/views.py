"""
Phase 4 Reproducible Multi-Domain Village Monitoring Report API.

Includes:
  - Generation date & data cutoff date
  - Village identity, administrative hierarchy & boundary provenance
  - Independent status dimensions (satellite_status, model_status, prediction_status)
  - Prediction uncertainty summary (uncalibrated max probability & low-confidence %)
  - Multi-domain analytics (LULC, Vegetation, Water, Terrain, Environmental)
    with explicit observation/prediction/proxy classification
  - Observed temporal change & reference classification disagreement (strictly separated)
  - Limitations & interpretation guidance
  - JSON & CSV (?export=csv) exports
"""

import csv
import datetime
import io
import os
import numpy as np
import rasterio
from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response

from villages.models import Village
from villages.services.area import compute_in_boundary_lulc_breakdown, get_village_boundary_authority_meta
from villages.views import build_village_data_quality_summary, LULC_CLASSES_META
from change_detection.views import analyze_village_change_and_disagreement


def _raster_stats(path, nodata_val=-9999.0):
    if not path or not os.path.isfile(path):
        return None
    with rasterio.open(path) as src:
        arr = src.read(1)
        valid = np.isfinite(arr) & (arr != nodata_val)
        if src.nodata is not None and not np.isnan(src.nodata):
            valid &= arr != src.nodata
        vals = arr[valid]
        if vals.size == 0:
            return None
        return {
            "mean": round(float(np.mean(vals)), 4),
            "min": round(float(np.min(vals)), 4),
            "max": round(float(np.max(vals)), 4),
            "valid_pixels": int(vals.size),
        }


class VillageMonitoringReportView(APIView):
    """GET /api/reports/villages/<pk>/  (supports ?export=csv)"""

    def get(self, request, pk):
        village = get_object_or_404(Village, pk=pk)
        pred_path = os.path.join(settings.MEDIA_ROOT, "satellite", "worldcover", f"village_{village.id}", "rf_predicted_lulc.tif")
        wc_path = os.path.join(settings.MEDIA_ROOT, "satellite", "worldcover", f"village_{village.id}", "worldcover_aligned.tif")
        raster_path = pred_path if os.path.isfile(pred_path) else (wc_path if os.path.isfile(wc_path) else None)

        tags = {}
        lulc_breakdown = []
        lulc_area_meta = None
        if raster_path:
            lulc_summary = compute_in_boundary_lulc_breakdown(raster_path, village, LULC_CLASSES_META)
            tags = lulc_summary["tags"]
            lulc_breakdown = [
                {
                    "class_id": row["class_id"],
                    "name": row["name"],
                    "pixels": row["pixels"],
                    "hectares": row["hectares"],
                    "percentage": row["percentage"],
                    "boundary_percentage": row["boundary_percentage"],
                }
                for row in lulc_summary["breakdown"]
            ]
            lulc_area_meta = {
                "area_crs": lulc_summary["area_crs"],
                "total_area_hectares": lulc_summary["total_area_hectares"],
                "classified_in_boundary_ha": lulc_summary["classified_in_boundary_ha"],
                "boundary_area_hectares": lulc_summary["boundary_area_hectares"],
                "nodata_in_boundary_ha": lulc_summary["nodata_in_boundary_ha"],
                "area_scope": lulc_summary["area_scope"],
                "exterior_pixels_excluded": lulc_summary["exterior_pixels_excluded"],
            }
        auth_meta = get_village_boundary_authority_meta(village)

        dq = build_village_data_quality_summary(
            village.id,
            tags=tags,
            is_rf_model=bool(raster_path and os.path.basename(raster_path) == "rf_predicted_lulc.tif"),
            lulc_available=bool(raster_path),
            village_state=village.state,
        )

        opt_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "optical", f"village_{village.id}")
        dem_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "dem", f"village_{village.id}")
        ndvi_stats = _raster_stats(os.path.join(opt_dir, "NDVI.tif"))
        ndwi_stats = _raster_stats(os.path.join(opt_dir, "NDWI.tif"))
        elev_stats = _raster_stats(os.path.join(dem_dir, "elevation_aligned.tif"))
        slope_stats = _raster_stats(os.path.join(dem_dir, "slope_aligned.tif"))

        change_summary = analyze_village_change_and_disagreement(village)

        uncertainty = {
            "mean_max_probability": float(tags["MEAN_MAX_PROB"]) if tags.get("MEAN_MAX_PROB") not in (None, "N/A") else None,
            "low_confidence_pct": float(tags["LOW_CONF_PCT"]) if tags.get("LOW_CONF_PCT") not in (None, "N/A") else None,
            "uncertainty_threshold": float(tags.get("UNCERTAINTY_THRESHOLD", 0.55)),
            "calibration_note": "Uncalibrated model probabilities; not a field-validated per-pixel accuracy.",
            "probability_is_verified_accuracy": False,
            "review_rule": "Pixels with max class probability below uncertainty_threshold are flagged for review "
                           "(rf_review_mask.tif). Threshold selected on out-of-fold training-village predictions.",
        }

        dates = [d for d in (dq.get("latest_s2_date"), dq.get("latest_s1_date")) if d]
        data_cutoff = max(dates) if dates else None
        raw_features = tags.get("FEATURES")
        feature_schema = (
            [f.strip() for f in raw_features.split(",") if f.strip()]
            if raw_features
            else None
        )
        provenance = dq.get("provenance") or {}
        observation_dates = provenance.get("observation_dates") or []
        source_scenes = provenance.get("source_scenes") or []
        threshold_val = uncertainty["uncertainty_threshold"]

        report = {
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "data_cutoff_date": data_cutoff,
            "village_profile": {
                "id": village.id,
                "name": village.name,
                "district": village.district,
                "subdistrict": village.subdistrict or None,
                "state": village.state,
                "lgd_code": village.lgd_code,
                "area_hectares": village.area_hectares,
                "analysis_area_hectares": auth_meta["analysis_area_hectares"],
                "official_village_area_hectares": auth_meta["official_village_area_hectares"],
                "boundary_authority": auth_meta["boundary_authority"],
                "is_official_administrative_boundary": auth_meta["is_official_administrative_boundary"],
                "area_scope": auth_meta["area_scope"],
                "area_note": auth_meta["area_note"],
                "population": village.population,
                "boundary_source": village.boundary_source or None,
                "boundary_version": village.boundary_version or None,
                "registry_status": village.registry_status,
                "monitoring_status": village.monitoring_status,
                "last_monitored_at": village.last_monitored_at.isoformat() if village.last_monitored_at else None,
            },
            "status_dimensions": {
                "satellite_status": dq.get("satellite_status"),
                "model_status": dq.get("model_status"),
                "validation_status": dq.get("validation_status"),
                "prediction_status": dq.get("prediction_status"),
            },
            "model_metadata": {
                "model_version": dq.get("model_version"),
                "feature_schema": feature_schema,
                "prediction_mode": dq.get("prediction_mode"),
                "validation_status": dq.get("validation_status"),
            },
            "uncertainty": uncertainty,
            "data_quality": dq,
            "spatial_coverage": dq.get("spatial_coverage"),
            "domains": {
                "lulc": {
                    "kind": "Model-predicted" if dq.get("is_rf_prediction") else "Reference classification",
                    "source": dq.get("model_version") or ("ESA WorldCover 2021" if lulc_breakdown else None),
                    "spatial_resolution": "10m",
                    **(lulc_area_meta or {}),
                    "breakdown": lulc_breakdown,
                },
                "vegetation_agriculture": {
                    "kind": "Derived spectral index",
                    "source": "Sentinel-2 L2A NDVI",
                    "spatial_resolution": "10m",
                    "metrics": ndvi_stats,
                },
                "water_resources": {
                    "kind": "Derived spectral index",
                    "source": "Sentinel-2 L2A NDWI (McFeeters)",
                    "spatial_resolution": "10m",
                    "metrics": ndwi_stats,
                },
                "terrain": {
                    "kind": "Direct satellite observation",
                    "source": "Copernicus DEM GLO-30",
                    "spatial_resolution": "30m resampled to 10m",
                    "elevation_m": elev_stats,
                    "slope_deg": slope_stats,
                },
            },
            "observed_temporal_change": change_summary["observed_temporal_change"],
            "reference_classification_disagreement": change_summary["reference_classification_disagreement"],
            "limitations": [
                "Satellite spectral indices are remote-sensing proxies and do not directly measure soil fertility, groundwater, or crop yield.",
                "ESA WorldCover 2021 labels vs 2026 Sentinel-2 imagery introduce seasonal/crop-rotation differences.",
                f"Model probabilities are uncalibrated; predictions with max(proba) < {threshold_val:.2f} require human review.",
                "Spatial coverage classification does not guarantee LULC classification accuracy or represent full monitoring completion when partial.",
            ],
            "warnings": dq.get("warnings", []) + change_summary.get("warnings", []),
        }

        if request.query_params.get("export", "").lower() == "csv":
            cov = dq.get("spatial_coverage") or {}
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["Section", "Metric", "Value"])
            writer.writerow(["Meta", "Generated At", report["generated_at"]])
            writer.writerow(["Meta", "Data Cutoff Date", data_cutoff if data_cutoff is not None else "Unavailable"])
            writer.writerow(["Profile", "Village ID", village.id])
            writer.writerow(["Profile", "Village", f"{village.name} ({village.district}, {village.state})"])
            writer.writerow(["Profile", "LGD Code", village.lgd_code if village.lgd_code else "Unavailable"])
            writer.writerow(["Profile", "Boundary Source", village.boundary_source or "Unavailable"])
            writer.writerow(["Profile", "Boundary Authority", auth_meta["boundary_authority"]])
            writer.writerow(["Profile", "Area Scope", auth_meta["area_scope"]])
            writer.writerow(["Profile", "Analysis Area EPSG:6933 (ha)", auth_meta["analysis_area_hectares"] if auth_meta["analysis_area_hectares"] is not None else "Unavailable"])
            writer.writerow(["Profile", "Official Boundary Area (ha)", auth_meta["official_village_area_hectares"] if auth_meta["official_village_area_hectares"] is not None else "Unavailable"])
            writer.writerow(["Status", "Satellite Status", dq.get("satellite_status")])
            writer.writerow(["Status", "Model Status", dq.get("model_status")])
            writer.writerow(["Status", "Validation Status", dq.get("validation_status")])
            writer.writerow(["Status", "Prediction Status", dq.get("prediction_status")])
            writer.writerow(["Provenance", "Latest S2 Date", dq.get("latest_s2_date") or "Unavailable"])
            writer.writerow(["Provenance", "Latest S1 Date", dq.get("latest_s1_date") or "Unavailable"])
            writer.writerow(["Provenance", "Observation Dates", "; ".join(observation_dates) if observation_dates else "Unavailable"])
            writer.writerow(["Provenance", "Composite Period", dq.get("composite_period") or "Unavailable"])
            writer.writerow(["Provenance", "Source Scenes", "; ".join(source_scenes) if source_scenes else "Unavailable"])
            writer.writerow(["Provenance", "Selection Method", provenance.get("selection_method") or "Unavailable"])
            writer.writerow(["Model", "Version", dq.get("model_version") or "Unavailable"])
            writer.writerow(["Model", "Feature Schema", "; ".join(feature_schema) if feature_schema else "Unavailable"])
            writer.writerow(["Model", "Prediction Mode", dq.get("prediction_mode") or "Unavailable"])
            writer.writerow(["Uncertainty", "Mean Max Probability", uncertainty["mean_max_probability"] if uncertainty["mean_max_probability"] is not None else "Unavailable"])
            writer.writerow(["Uncertainty", "Low Confidence %", uncertainty["low_confidence_pct"] if uncertainty["low_confidence_pct"] is not None else "Unavailable"])
            writer.writerow(["Uncertainty", "Review Threshold", threshold_val])
            writer.writerow(["Uncertainty", "Calibration Note", uncertainty["calibration_note"]])
            writer.writerow(["Optical", "Valid Optical Coverage %", dq.get("valid_optical_coverage_pct") if dq.get("valid_optical_coverage_pct") is not None else "Unavailable"])
            writer.writerow(["Coverage", "Coverage Class", cov.get("coverage_class") or "Unavailable"])
            writer.writerow(["Coverage", "Predicted Coverage %", cov.get("predicted_coverage_pct") if cov.get("predicted_coverage_pct") is not None else "Unavailable"])
            writer.writerow(["Coverage", "NoData %", cov.get("nodata_pct") if cov.get("nodata_pct") is not None else "Unavailable"])
            writer.writerow(["Coverage", "Common All-9 Feature %", cov.get("common_all9_pct") if cov.get("common_all9_pct") is not None else "Unavailable"])
            writer.writerow(["Vegetation", "NDVI Mean", ndvi_stats["mean"] if ndvi_stats else "Unavailable"])
            writer.writerow(["Water", "NDWI Mean", ndwi_stats["mean"] if ndwi_stats else "Unavailable"])
            writer.writerow(["Terrain", "Elevation Mean (m)", elev_stats["mean"] if elev_stats else "Unavailable"])
            for row in lulc_breakdown:
                writer.writerow(["LULC", row["name"], f"{row['hectares']} ha ({row['percentage']}%)"])
            for idx, lim in enumerate(report["limitations"], start=1):
                writer.writerow(["Limitations", f"Limitation {idx}", lim])
            for idx, warn in enumerate(report["warnings"], start=1):
                writer.writerow(["Warnings", f"Warning {idx}", warn])
            resp = HttpResponse(buf.getvalue(), content_type="text/csv")
            resp["Content-Disposition"] = f'attachment; filename="village_{village.id}_{village.name}_report.csv"'
            return resp

        return Response(report)
