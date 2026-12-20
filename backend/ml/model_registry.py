"""
Phase 6.6 — Versioned Land Cover Model Registry & Shadow Artifact Reader.

Keeps hist_gb_9feat_v2 as the active default and exposes unet_dice_v1
as an explicitly selectable experimental model. No DB migrations required.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

from django.conf import settings

WORLDCOVER_CLASSES = [10, 20, 30, 40, 50, 60, 80, 90]
CLASS_NAMES = {
    10: "Tree Cover",
    20: "Shrubland",
    30: "Grassland",
    40: "Cropland",
    50: "Built-up",
    60: "Bare / Sparse",
    80: "Water Bodies",
    90: "Herbaceous Wetland",
}

DEFAULT_MODEL_ID = "hist_gb_9feat_v2"

MODEL_REGISTRY: Dict[str, Dict[str, Any]] = {
    "hist_gb_9feat_v2": {
        "model_id": "hist_gb_9feat_v2",
        "display_name": "HistGradientBoosting (9-Feature Production)",
        "architecture": "HistGradientBoostingClassifier (pixel-based)",
        "version": "2.0",
        "is_default": True,
        "is_experimental": False,
        "technical_readiness": "PASS",
        "scientific_validation": "BASELINE_PRODUCTION",
        "training_reference": "ESA WorldCover 2021",
        "features": 9,
        "limitations": (
            "Pixel-based 9-feature production baseline; regional validation varies by state "
            "and boundary registry_status remains unverified."
        ),
    },
    "unet_dice_v1": {
        "model_id": "unet_dice_v1",
        "display_name": "LightweightUNet (41-Channel, CE + Dice)",
        "architecture": "LightweightUNet(in=41, out=8, base_width=32)",
        "version": "1.0-experimental",
        "is_default": False,
        "is_experimental": True,
        "technical_readiness": "PASS",
        "scientific_validation": "CONDITIONAL",
        "training_reference": "ESA WorldCover 2021 (86 dev sites)",
        "evaluation_scope": "10 independent geographic reference sites (Phase 6.4)",
        "features": 41,
        "inference_config": {
            "tile_size": 64,
            "stride": 32,
            "window_mode": "gaussian",
            "preprocessing_version": "phase7_3b_r2_norm_v1",
            "artifact_source": "corrected_shadow_predictions",
        },
        "independent_eval_metrics": {
            "accuracy": 0.7596,
            "supported_macro_f1": 0.5133,
            "supported_mean_iou": 0.3936,
            "reference_dataset": "ESA WorldCover 2021",
            "evaluation_sites": 10,
            "evaluation_note": (
                "Original Phase 6.4 patch-evaluation agreement metrics; actual full-raster "
                "classification accuracy under corrected stride-32 inference has not yet been established."
            ),
        },
        "limitations": (
            "Metrics measure agreement with ESA WorldCover 2021 on 10 independent sites, "
            "not independently verified human ground truth. Corrected stride-32 shadow inference "
            "completed for 20 pilot villages; training normalization includes finite -9999 sentinel values from 16 dev sites."
        ),
    },
}


def get_model_spec(model_id: Optional[str] = None) -> Dict[str, Any]:
    if model_id is None or str(model_id).strip() == "":
        return MODEL_REGISTRY[DEFAULT_MODEL_ID]
    normalized = str(model_id).strip()
    if normalized not in MODEL_REGISTRY:
        raise ValueError(
            f"Unknown model_id '{normalized}'. Supported models: {', '.join(MODEL_REGISTRY.keys())}."
        )
    return MODEL_REGISTRY[normalized]


def get_unet_shadow_dir(village_id: int) -> Path:
    return Path(settings.MEDIA_ROOT) / "experimental_phase6_unet" / "corrected_shadow_predictions" / f"village_{village_id}"


def _verify_corrected_provenance(village_id: int) -> bool:
    prov_path = Path(settings.MEDIA_ROOT) / "experimental_phase6_unet" / "corrected_shadow_predictions" / "corrected_prediction_provenance.json"
    if not prov_path.is_file():
        return False
    try:
        import json
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        ckpt_path = Path(settings.MEDIA_ROOT) / "experimental_phase6_unet" / "frozen_candidates" / "unet_dice_86.pt"
        if ckpt_path.is_file():
            h = hashlib.sha256()
            with open(ckpt_path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            if prov.get("checkpoint_sha256") != h.hexdigest():
                return False
        return any(int(v.get("village_id", -1)) == int(village_id) for v in prov.get("villages", []))
    except Exception:
        return False


def resolve_village_model_raster(village_id: int, model_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Authoritative centralized model & raster resolver for a village.
    - Omitted/empty model_id resolves to hist_gb_9feat_v2.
    - Unknown model_id raises ValueError (views return HTTP 400).
    - Never silently falls back between models.
    """
    spec = get_model_spec(model_id)
    resolved_id = str(spec["model_id"])
    media_root = Path(settings.MEDIA_ROOT)

    # Check expanded monitoring_100_villages artifact directory (manifest-backed, not ID-thresholded)
    exp_dir = media_root / "monitoring_100_villages" / f"village_{village_id}"
    exp_pred = exp_dir / "predictions" / resolved_id / "predicted_lulc.tif"
    if (exp_dir / "acquisition_meta.json").is_file() and exp_pred.is_file():
        return {
            "model_id": resolved_id,
            "spec": spec,
            "available": True,
            "raster_path": exp_pred,
            "is_default": bool(spec["is_default"]),
            "is_experimental": bool(spec["is_experimental"]),
            "is_ml_prediction": True,
            "scientific_validation": spec["scientific_validation"],
            "source_mode": f"monitoring_100_villages_{resolved_id}",
            "artifacts": {
                "prediction_available": True,
                "max_prob_available": (exp_dir / "predictions" / resolved_id / "max_probability.tif").is_file(),
                "uncertainty_available": (exp_dir / "predictions" / resolved_id / "uncertainty.tif").is_file(),
                "valid_mask_available": (exp_dir / "predictions" / resolved_id / "valid_mask.tif").is_file(),
            },
        }

    if resolved_id == "hist_gb_9feat_v2":
        candidates = [
            media_root / "satellite" / "worldcover" / f"village_{village_id}" / "rf_predicted_lulc.tif",
            media_root / "satellite" / "worldcover" / f"village_{village_id}" / "worldcover_aligned.tif",
            media_root / "satellite" / "dem" / f"village_{village_id}" / "worldcover_aligned.tif",
        ]
        found_path: Optional[Path] = next((p for p in candidates if p.is_file()), None)
        is_ml_pred = bool(found_path and found_path.name == "rf_predicted_lulc.tif")
        return {
            "model_id": resolved_id,
            "spec": spec,
            "available": found_path is not None,
            "raster_path": found_path,
            "is_default": True,
            "is_experimental": False,
            "is_ml_prediction": is_ml_pred,
            "scientific_validation": spec["scientific_validation"],
            "source_mode": "rf_predicted_lulc" if is_ml_pred else ("worldcover_aligned" if found_path else "unavailable"),
            "artifacts": {
                "prediction_available": found_path is not None,
            },
        }

    # Explicit unet_dice_v1 — strictly corrected_shadow_predictions, no silent fallback
    s_dir = get_unet_shadow_dir(village_id)
    pred_path = s_dir / "unet_dice_v1_predicted_lulc.tif"
    max_prob_path = s_dir / "unet_dice_v1_max_probability.tif"
    uncertainty_path = s_dir / "unet_dice_v1_uncertainty.tif"
    valid_mask_path = s_dir / "unet_dice_v1_valid_mask.tif"
    provenance_ok = _verify_corrected_provenance(village_id)
    available = pred_path.is_file() and provenance_ok
    return {
        "model_id": resolved_id,
        "spec": spec,
        "available": available,
        "raster_path": pred_path if available else None,
        "is_default": False,
        "is_experimental": True,
        "is_ml_prediction": available,
        "scientific_validation": spec["scientific_validation"],
        "source_mode": "unet_corrected_shadow_prediction" if available else "unavailable",
        "artifacts": {
            "prediction_available": available,
            "provenance_verified": provenance_ok,
            "max_prob_available": max_prob_path.is_file(),
            "uncertainty_available": uncertainty_path.is_file(),
            "valid_mask_available": valid_mask_path.is_file(),
        },
    }


def list_public_models() -> Dict[str, Any]:
    """Return safe public metadata for all registered land cover models."""
    models_out: List[Dict[str, Any]] = []
    for model_id, spec in MODEL_REGISTRY.items():
        entry: Dict[str, Any] = {
            "model_id": model_id,
            "display_name": spec["display_name"],
            "architecture": spec["architecture"],
            "version": spec["version"],
            "is_default": bool(spec["is_default"]),
            "is_experimental": bool(spec["is_experimental"]),
            "technical_readiness": spec["technical_readiness"],
            "scientific_validation": spec["scientific_validation"],
            "training_reference": spec["training_reference"],
            "features": spec["features"],
            "limitations": spec["limitations"],
        }
        if "evaluation_scope" in spec:
            entry["evaluation_scope"] = spec["evaluation_scope"]
        if "inference_config" in spec:
            entry["inference_config"] = dict(spec["inference_config"])
        if "independent_eval_metrics" in spec:
            entry["independent_eval_metrics"] = dict(spec["independent_eval_metrics"])
        models_out.append(entry)

    return {
        "default_model_id": DEFAULT_MODEL_ID,
        "supported_classes": [
            {"code": code, "name": CLASS_NAMES[code]} for code in WORLDCOVER_CLASSES
        ],
        "models": models_out,
    }


def compute_unet_equal_area_stats(village_id: int) -> Dict[str, Any]:
    """
    Compute EPSG:6933 equal-area, boundary-clipped statistics for unet_dice_v1
    by delegating to the authoritative compute_in_boundary_lulc_breakdown helper.
    """
    from villages.models import Village
    from villages.services.area import compute_in_boundary_lulc_breakdown
    from villages.views import LULC_CLASSES_META

    resolved = resolve_village_model_raster(village_id, "unet_dice_v1")
    if not resolved["available"] or not resolved["raster_path"]:
        raise FileNotFoundError(f"unet_dice_v1 prediction not found for village {village_id}")

    village = Village.objects.filter(pk=int(village_id)).first()
    summary = compute_in_boundary_lulc_breakdown(
        str(resolved["raster_path"]),
        village,
        LULC_CLASSES_META,
    )
    return {
        "model_id": "unet_dice_v1",
        "village_id": village_id,
        "area_crs": summary["area_crs"],
        "valid_pixels": summary["valid_pixels"],
        "boundary_area_hectares": summary["boundary_area_hectares"],
        "classified_in_boundary_ha": summary["classified_in_boundary_ha"],
        "nodata_in_boundary_ha": summary["nodata_in_boundary_ha"],
        "breakdown": summary["breakdown"],
    }
