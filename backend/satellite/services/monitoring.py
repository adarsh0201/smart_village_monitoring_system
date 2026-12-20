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
from django.db import transaction
from django.utils import timezone

from villages.models import Village
from satellite.models import MonitoringRun, SatelliteScene
from satellite.services.concurrency import advisory_lock, run_with_integrity_retry
from satellite.services.quality import (
    is_valid_json_file,
    is_valid_raster_file,
    validate_optical_composite_artifacts,
    validate_prediction_artifacts,
)
from ml.train_random_forest import predict_village_lulc_raster

logger = logging.getLogger("satellite.monitoring")
PIPELINE_VERSION = "phase4_v1"


def has_valid_optical_artifacts(village_id, require_provenance=True, require_obs_count=True):
    """
    Verify all aligned optical composite rasters (NDVI.tif, NDWI.tif, SCL.tif,
    optical_obs_count.tif) and optical_provenance.json are present, readable,
    and aligned with valid CRS and expected dtypes.
    """
    optical_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "optical", f"village_{village_id}")
    return validate_optical_composite_artifacts(
        optical_dir,
        require_provenance=require_provenance,
        require_obs_count=require_obs_count,
    )


def _claim_or_reuse_monitoring_run(
    village,
    run_id,
    explicit_run_id,
    model_version,
    acquire_optical,
    run_prediction,
    force,
):
    """
    Transactionally inspect, reuse, or claim a MonitoringRun row for `(run_id, village)`
    with `select_for_update()` and `IntegrityError` conflict retry protection.
    """
    def _claim():
        with transaction.atomic():
            existing_run = None
            if explicit_run_id:
                existing_run = (
                    MonitoringRun.objects.select_for_update()
                    .filter(run_id=run_id, village=village)
                    .order_by("-started_at")
                    .first()
                )

            if existing_run and existing_run.status == "completed" and not force:
                optical_ok = (
                    (not acquire_optical)
                    or existing_run.acquisition_status != "completed"
                    or has_valid_optical_artifacts(village.id, require_provenance=True, require_obs_count=True)
                )
                pred_ok, verified_pred = (
                    validate_prediction_artifacts(existing_run.output_artifacts)
                    if run_prediction
                    else (True, {})
                )
                if optical_ok and pred_ok:
                    return None, True, None, False, verified_pred

            recovered_from_status = None
            skip_completed_optical_checkpoint = False
            if existing_run:
                recovered_from_status = existing_run.status
                skip_completed_optical_checkpoint = (
                    existing_run.acquisition_status == "completed"
                    and not force
                    and has_valid_optical_artifacts(village.id, require_provenance=True, require_obs_count=True)
                )
                run_rec = existing_run
                run_rec.status = "running"
                run_rec.error_details = ""
                run_rec.completed_at = None
                if not skip_completed_optical_checkpoint:
                    run_rec.acquisition_status = "pending" if acquire_optical else "skipped"
                run_rec.prediction_status = "pending" if run_prediction else "skipped"
                run_rec.save()
            else:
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
            return run_rec, False, recovered_from_status, skip_completed_optical_checkpoint, {}

    return run_with_integrity_retry(_claim, max_retries=3)


def _compute_safe_spatial_coverage(village):
    """Best-effort read-only spatial coverage audit for monitoring outputs."""
    try:
        from villages.services.coverage import assess_village_spatial_coverage
        return assess_village_spatial_coverage(village)
    except Exception:
        return None


def monitor_single_village(village, acquire_optical=True, run_prediction=True, force=False, run_id=None):
    """Execute automated monitoring workflow for a single Village with concurrency, idempotency, and artifact validation."""
    explicit_run_id = run_id is not None
    run_id = run_id or uuid.uuid4().hex[:12]
    model_version = ""
    meta_p = os.path.join(settings.BASE_DIR, "ml", "models", "rf_lulc_metadata.json")
    if os.path.isfile(meta_p):
        try:
            with open(meta_p, "r", encoding="utf-8") as mf:
                model_version = json.load(mf).get("model_version", "")
        except Exception:
            pass

    with advisory_lock("monitor_village", str(village.id)):
        run_rec, reused, recovered_from_status, skip_completed_optical_checkpoint, verified_pred = (
            _claim_or_reuse_monitoring_run(
                village=village,
                run_id=run_id,
                explicit_run_id=explicit_run_id,
                model_version=model_version,
                acquire_optical=acquire_optical,
                run_prediction=run_prediction,
                force=force,
            )
        )
        if reused:
            cached_run = MonitoringRun.objects.get(run_id=run_id, village=village)
            return {
                "run_id": run_id,
                "village_id": village.id,
                "village_name": village.name,
                "state": village.state,
                "has_boundary": village.boundary is not None,
                "optical_status": cached_run.acquisition_status,
                "prediction_status": cached_run.prediction_status,
                "prediction_path": verified_pred.get("predicted_lulc_tif"),
                "output_artifacts": verified_pred,
                "spatial_coverage": _compute_safe_spatial_coverage(village),
                "status": "completed",
                "idempotent_reused": True,
                "recovered_from_status": None,
                "error": None,
            }

        village.monitoring_status = "processing"
        village.save(update_fields=["monitoring_status", "updated_at"])

        result = {
            "run_id": run_id,
            "village_id": village.id,
            "village_name": village.name,
            "state": village.state,
            "has_boundary": village.boundary is not None,
            "optical_status": run_rec.acquisition_status if skip_completed_optical_checkpoint else "skipped",
            "prediction_status": "skipped",
            "recovered_from_status": recovered_from_status,
            "idempotent_reused": False,
            "error": None,
        }

        try:
            if acquire_optical and not skip_completed_optical_checkpoint:
                call_command(
                    "acquire_sentinel2_optical",
                    village=str(village.id),
                    max_cloud=25.0,
                    max_scenes=3,
                    force=force,
                )
                result["optical_status"] = "completed"
                run_rec.acquisition_status = "completed"
                run_rec.save(update_fields=["acquisition_status"])

            artifacts = {}
            if run_prediction:
                out_path = predict_village_lulc_raster(village)
                if not out_path or not os.path.isfile(out_path):
                    raise RuntimeError("Prediction command exited without producing rf_predicted_lulc.tif")
                out_dir = os.path.dirname(out_path)
                pred_ok, verified_artifacts = validate_prediction_artifacts(out_dir)
                if not pred_ok:
                    raise RuntimeError(
                        "Predicted LULC or required companion artifacts (rf_predicted_lulc.tif, "
                        "rf_max_probability.tif, rf_review_mask.tif) failed validation."
                    )
                if acquire_optical and not has_valid_optical_artifacts(
                    village.id, require_provenance=True, require_obs_count=True
                ):
                    raise RuntimeError(
                        "Aligned optical artifacts (NDVI.tif, NDWI.tif, SCL.tif, optical_obs_count.tif, "
                        "optical_provenance.json) are incomplete or invalid."
                    )
                artifacts = verified_artifacts
                result["prediction_status"] = "completed"
                result["prediction_path"] = artifacts["predicted_lulc_tif"]
                run_rec.prediction_status = "completed"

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
            cov = _compute_safe_spatial_coverage(village)
            result["spatial_coverage"] = cov
            if cov and cov.get("coverage_class") in ("partial_coverage", "insufficient_coverage", "unavailable_or_invalid"):
                result["coverage_warning"] = (
                    f"Monitoring execution completed, but spatial coverage is '{cov['coverage_class']}' "
                    f"({cov.get('predicted_coverage_pct', 0.0):.2f}% predicted / {cov.get('nodata_pct', 100.0):.2f}% NoData)."
                )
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
