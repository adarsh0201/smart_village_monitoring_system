"""
Automated Village Satellite Monitoring & Scheduling Orchestrator (Phase 4).

Records auditable MonitoringRun history, verifies output artifacts actually
exist and contain valid pixels before marking completed, and isolates failures.
"""

import json
import logging
import os
import uuid
import numpy as np
import rasterio
from django.conf import settings
from django.core.management import call_command
from django.utils import timezone

from villages.models import Village
from satellite.models import MonitoringRun, SatelliteScene
from ml.train_random_forest import predict_village_lulc_raster

logger = logging.getLogger("satellite.monitoring")
PIPELINE_VERSION = "phase4_v1"


def monitor_single_village(village, acquire_optical=True, run_prediction=True, force=False, run_id=None):
    """Execute automated monitoring workflow for a single Village and log MonitoringRun."""
    run_id = run_id or uuid.uuid4().hex[:12]
    model_version = ""
    meta_p = os.path.join(settings.BASE_DIR, "ml", "models", "rf_lulc_metadata.json")
    if os.path.isfile(meta_p):
        try:
            with open(meta_p, "r", encoding="utf-8") as mf:
                model_version = json.load(mf).get("model_version", "")
        except Exception:
            pass

    run_rec = MonitoringRun.objects.create(
        run_id=run_id,
        village=village,
        requested_period="latest_180d",
        pipeline_version=PIPELINE_VERSION,
        model_version=model_version,
        acquisition_status="pending" if acquire_optical else "skipped",
        prediction_status="pending" if run_prediction else "skipped",
        status="running",
    )

    village.monitoring_status = "processing"
    village.save(update_fields=["monitoring_status", "updated_at"])

    result = {
        "run_id": run_id,
        "village_id": village.id,
        "village_name": village.name,
        "state": village.state,
        "has_boundary": village.boundary is not None,
        "optical_status": "skipped",
        "prediction_status": "skipped",
        "error": None,
    }

    try:
        if acquire_optical:
            call_command(
                "acquire_sentinel2_optical",
                village=str(village.id),
                max_cloud=25.0,
                max_scenes=3,
                force=force,
            )
            result["optical_status"] = "completed"
            run_rec.acquisition_status = "completed"

        artifacts = {}
        if run_prediction:
            out_path = predict_village_lulc_raster(village)
            if not out_path or not os.path.isfile(out_path):
                raise RuntimeError("Prediction command exited without producing rf_predicted_lulc.tif")
            with rasterio.open(out_path) as ds:
                arr = ds.read(1)
                if np.count_nonzero(arr != 0) == 0:
                    raise RuntimeError("Predicted LULC raster contains zero valid AOI pixels")
            result["prediction_status"] = "completed"
            result["prediction_path"] = out_path
            run_rec.prediction_status = "completed"
            artifacts["predicted_lulc_tif"] = out_path

        scenes = list(
            SatelliteScene.objects.filter(village=village, status="completed")
            .order_by("-acquisition_date")
            .values_list("scene_id", "acquisition_date")[:5]
        )
        run_rec.scenes_used = [s[0] for s in scenes]
        if scenes:
            dates = sorted([s[1].strftime("%Y-%m-%d") for s in scenes])
            run_rec.actual_period = f"{dates[0]} to {dates[-1]}" if len(dates) >= 2 else dates[0]
        run_rec.output_artifacts = artifacts
        run_rec.status = "completed"
        run_rec.completed_at = timezone.now()
        run_rec.save()

        village.monitoring_status = "completed"
        village.last_monitored_at = run_rec.completed_at
        village.save(update_fields=["monitoring_status", "last_monitored_at", "updated_at"])
        result["status"] = "completed"
    except Exception as exc:
        logger.warning(f"Monitoring failed for village {village.id} ({village.name}): {exc}")
        run_rec.status = "failed"
        run_rec.error_details = str(exc)
        run_rec.completed_at = timezone.now()
        if acquire_optical and result["optical_status"] != "completed":
            run_rec.acquisition_status = "failed"
        if run_prediction and result["prediction_status"] != "completed":
            run_rec.prediction_status = "failed"
        run_rec.save()

        village.monitoring_status = "failed"
        village.save(update_fields=["monitoring_status", "updated_at"])
        result["status"] = "failed"
        result["error"] = str(exc)

    return result


def run_scheduled_monitoring(state=None, limit=10, acquire_optical=True, run_prediction=True, force=False):
    """Run batch monitoring with controlled batch limits, run_id, and failure isolation."""
    batch_run_id = uuid.uuid4().hex[:12]
    qs = Village.objects.all().order_by("last_monitored_at", "id")
    if state:
        qs = qs.filter(state__iexact=state.strip())
    if limit and int(limit) > 0:
        qs = qs[: int(limit)]

    villages = list(qs)
    for v in villages:
        if v.monitoring_status != "completed" or force:
            v.monitoring_status = "scheduled"
            v.save(update_fields=["monitoring_status", "updated_at"])

    results = [
        monitor_single_village(
            v,
            acquire_optical=acquire_optical,
            run_prediction=run_prediction,
            force=force,
            run_id=batch_run_id,
        )
        for v in villages
    ]

    return {
        "run_id": batch_run_id,
        "total": len(results),
        "completed": sum(1 for r in results if r["status"] == "completed"),
        "failed": sum(1 for r in results if r["status"] == "failed"),
        "results": results,
    }
