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
        if raster_path:
            with rasterio.open(raster_path) as src:
                arr = src.read(1)
                tags = src.tags()
            valid = arr != 0
            valid_px = int(np.count_nonzero(valid))
            unique_c, counts = np.unique(arr[valid], return_counts=True)
            for cls_v, cnt in sorted(zip(unique_c, counts), key=lambda x: -x[1]):
                c_int = int(cls_v)
                meta = LULC_CLASSES_META.get(c_int, {"name": f"Class {c_int}", "color": "#607d8b"})
                ha = round(float(cnt) * 0.01, 2)
                lulc_breakdown.append({
                    "class_id": c_int,
                    "name": meta["name"],
                    "hectares": ha,
                    "percentage": round(float(cnt) / valid_px * 100.0, 2) if valid_px else 0.0,
                })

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
        }

        dates = [d for d in (dq.get("latest_s2_date"), dq.get("latest_s1_date")) if d]
        data_cutoff = max(dates) if dates else None

        report = {
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "data_cutoff_date": data_cutoff,
            "village_profile": {
                "id": village.id,
                "name": village.name,
                "district": village.district,
                "subdistrict": village.subdistrict,
                "state": village.state,
                "lgd_code": village.lgd_code,
                "area_hectares": village.area_hectares,
                "population": village.population,
                "boundary_source": village.boundary_source or "Database MultiPolygon (EPSG:4326)",
                "boundary_version": village.boundary_version or "v1",
                "registry_status": village.registry_status,
                "monitoring_status": village.monitoring_status,
                "last_monitored_at": village.last_monitored_at.isoformat() if village.last_monitored_at else None,
            },
            "status_dimensions": {
                "satellite_status": dq.get("satellite_status"),
                "model_status": dq.get("model_status"),
                "prediction_status": dq.get("prediction_status"),
            },
            "uncertainty": uncertainty,
            "data_quality": dq,
            "domains": {
                "lulc": {
                    "kind": "Model-predicted" if dq.get("is_rf_prediction") else "Reference classification",
                    "source": dq.get("model_version") or "ESA WorldCover 2021",
                    "spatial_resolution": "10m",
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
                "Model probabilities are uncalibrated; predictions with max(proba) < 0.55 require human review.",
            ],
            "warnings": dq.get("warnings", []) + change_summary.get("warnings", []),
        }

        if request.query_params.get("export", "").lower() == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["Section", "Metric", "Value"])
            writer.writerow(["Meta", "Generated At", report["generated_at"]])
            writer.writerow(["Meta", "Data Cutoff Date", data_cutoff])
            writer.writerow(["Profile", "Village", f"{village.name} ({village.district}, {village.state})"])
            writer.writerow(["Status", "Satellite Status", dq.get("satellite_status")])
            writer.writerow(["Status", "Model Status", dq.get("model_status")])
            writer.writerow(["Status", "Prediction Status", dq.get("prediction_status")])
            writer.writerow(["Model", "Version", dq.get("model_version")])
            writer.writerow(["Uncertainty", "Mean Max Probability", uncertainty["mean_max_probability"]])
            writer.writerow(["Uncertainty", "Low Confidence %", uncertainty["low_confidence_pct"]])
            writer.writerow(["Optical", "Valid Optical Coverage %", dq.get("valid_optical_coverage_pct")])
            if ndvi_stats:
                writer.writerow(["Vegetation", "NDVI Mean", ndvi_stats["mean"]])
            if ndwi_stats:
                writer.writerow(["Water", "NDWI Mean", ndwi_stats["mean"]])
            if elev_stats:
                writer.writerow(["Terrain", "Elevation Mean (m)", elev_stats["mean"]])
            for row in lulc_breakdown:
                writer.writerow(["LULC", row["name"], f"{row['hectares']} ha ({row['percentage']}%)"])
            resp = HttpResponse(buf.getvalue(), content_type="text/csv")
            resp["Content-Disposition"] = f'attachment; filename="village_{village.id}_{village.name}_report.csv"'
            return resp

        return Response(report)
