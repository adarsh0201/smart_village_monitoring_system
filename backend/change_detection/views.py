"""
Phase 4 Scientifically Separated Change Detection API.

Strictly distinguishes three analytical outputs:
  1. observed_temporal_change: Bi-temporal Sentinel-2 NDVI/NDWI comparison
  2. lulc_transition_analysis: Two independent project LULC classifications (when available)
  3. reference_classification_disagreement: ESA WorldCover 2021 vs current project ML prediction
     (never labelled as observed temporal change)
"""

import os
import numpy as np
import rasterio
from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response

from villages.models import Village
from villages.services.area import get_raster_pixel_area_hectares
from satellite.models import SatelliteScene, SpectralIndex
from ml.train_random_forest import LULC_CLASS_NAMES


MINIMUM_MAPPING_UNIT_PIXELS = 5


def analyze_village_change_and_disagreement(village):
    """Compute separated observed_temporal_change, lulc_transition_analysis, and reference_classification_disagreement."""
    s2_scenes = list(
        SatelliteScene.objects.filter(
            village=village, status="completed", collection="sentinel-2-l2a"
        ).order_by("acquisition_date")
    )

    warnings = []
    observed_temporal_change = {
        "available": False,
        "reason": "Fewer than 2 completed Sentinel-2 scenes available for bi-temporal comparison.",
    }

    if len(s2_scenes) >= 2:
        t1_scene, t2_scene = s2_scenes[0], s2_scenes[-1]
        days_between = (t2_scene.acquisition_date.date() - t1_scene.acquisition_date.date()).days
        t1_ndvi = SpectralIndex.objects.filter(scene=t1_scene, index_type="NDVI", status="completed").first()
        t2_ndvi = SpectralIndex.objects.filter(scene=t2_scene, index_type="NDVI", status="completed").first()
        t1_ndwi = SpectralIndex.objects.filter(scene=t1_scene, index_type="NDWI", status="completed").first()
        t2_ndwi = SpectralIndex.objects.filter(scene=t2_scene, index_type="NDWI", status="completed").first()

        if t1_ndvi and t2_ndvi:
            p1 = os.path.join(settings.MEDIA_ROOT, t1_ndvi.file_path)
            p2 = os.path.join(settings.MEDIA_ROOT, t2_ndvi.file_path)
            if os.path.isfile(p1) and os.path.isfile(p2):
                with rasterio.open(p1) as ds1, rasterio.open(p2) as ds2:
                    a1 = ds1.read(1)
                    a2 = ds2.read(1)
                    if a1.shape == a2.shape:
                        try:
                            px_ha = get_raster_pixel_area_hectares(ds1.crs, ds1.transform)
                        except ValueError:
                            px_ha = 0.01

                        v1 = np.isfinite(a1) & (a1 != -9999.0)
                        v2 = np.isfinite(a2) & (a2 != -9999.0)
                        valid = v1 & v2
                        excluded_px = int(a1.size - np.count_nonzero(valid))
                        diff_ndvi = np.where(valid, a2 - a1, np.nan)
                        gain_px = int(np.count_nonzero(diff_ndvi >= 0.15))
                        loss_px = int(np.count_nonzero(diff_ndvi <= -0.15))

                        ndwi_delta = None
                        water_gain_ha = None
                        water_loss_ha = None
                        if t1_ndwi and t2_ndwi:
                            w1p = os.path.join(settings.MEDIA_ROOT, t1_ndwi.file_path)
                            w2p = os.path.join(settings.MEDIA_ROOT, t2_ndwi.file_path)
                            if os.path.isfile(w1p) and os.path.isfile(w2p):
                                with rasterio.open(w1p) as wd1, rasterio.open(w2p) as wd2:
                                    wa1, wa2 = wd1.read(1), wd2.read(1)
                                    if wa1.shape == wa2.shape:
                                        w_valid = np.isfinite(wa1) & (wa1 != -9999.0) & np.isfinite(wa2) & (wa2 != -9999.0)
                                        if np.any(w_valid):
                                            w_diff = np.where(w_valid, wa2 - wa1, np.nan)
                                            ndwi_delta = round(float(np.nanmean(w_diff)), 4)
                                            wg_px = int(np.count_nonzero(w_diff >= 0.15))
                                            wl_px = int(np.count_nonzero(w_diff <= -0.15))
                                            water_gain_ha = round(wg_px * px_ha, 2) if wg_px >= MINIMUM_MAPPING_UNIT_PIXELS else 0.0
                                            water_loss_ha = round(wl_px * px_ha, 2) if wl_px >= MINIMUM_MAPPING_UNIT_PIXELS else 0.0

                        season_comparable = days_between <= 60
                        if not season_comparable:
                            warnings.append(
                                f"Season mismatch warning: T1 ({t1_scene.acquisition_date.strftime('%Y-%m-%d')}) and "
                                f"T2 ({t2_scene.acquisition_date.strftime('%Y-%m-%d')}) span {days_between} days; "
                                "differences may reflect seasonal phenology rather than permanent land-cover change."
                            )

                        observed_temporal_change = {
                            "available": True,
                            "output_type": "observed_temporal_change",
                            "season_comparable": season_comparable,
                            "days_between": days_between,
                            "t1": {
                                "scene_id": t1_scene.scene_id,
                                "date": t1_scene.acquisition_date.strftime("%Y-%m-%d"),
                                "ndvi_mean": t1_ndvi.mean,
                                "ndwi_mean": t1_ndwi.mean if t1_ndwi else None,
                                "valid_pixels": int(np.count_nonzero(v1)),
                            },
                            "t2": {
                                "scene_id": t2_scene.scene_id,
                                "date": t2_scene.acquisition_date.strftime("%Y-%m-%d"),
                                "ndvi_mean": t2_ndvi.mean,
                                "ndwi_mean": t2_ndwi.mean if t2_ndwi else None,
                                "valid_pixels": int(np.count_nonzero(v2)),
                            },
                            "valid_overlap_pixels": int(np.count_nonzero(valid)),
                            "excluded_pixels": excluded_px,
                            "excluded_area_hectares": round(excluded_px * px_ha, 2),
                            "ndvi_abs_delta": round(float(np.nanmean(diff_ndvi)), 4) if np.any(valid) else None,
                            "ndwi_abs_delta": ndwi_delta,
                            "vegetation_gain_hectares": round(gain_px * px_ha, 2) if gain_px >= MINIMUM_MAPPING_UNIT_PIXELS else 0.0,
                            "vegetation_loss_hectares": round(loss_px * px_ha, 2) if loss_px >= MINIMUM_MAPPING_UNIT_PIXELS else 0.0,
                            "water_gain_hectares": water_gain_ha,
                            "water_loss_ha": water_loss_ha,
                            "minimum_mapping_unit_ha": round(MINIMUM_MAPPING_UNIT_PIXELS * px_ha, 4),
                        }

    # 2. LULC Transition Analysis (requires two independent project LULC predictions)
    lulc_transition_analysis = {
        "available": False,
        "status": "single_period_only",
        "reason": "Two independently classified project LULC rasters from separate observation periods are not yet stored.",
        "transitions": [],
    }

    # 3. Reference Classification Disagreement (ESA WorldCover 2021 vs Project ML Prediction)
    wc_path = os.path.join(settings.MEDIA_ROOT, "satellite", "worldcover", f"village_{village.id}", "worldcover_aligned.tif")
    pred_path = os.path.join(settings.MEDIA_ROOT, "satellite", "worldcover", f"village_{village.id}", "rf_predicted_lulc.tif")
    reference_disagreement = {
        "available": False,
        "output_type": "reference_classification_disagreement",
    }

    if os.path.isfile(wc_path) and os.path.isfile(pred_path):
        with rasterio.open(wc_path) as fw, rasterio.open(pred_path) as fp:
            w_arr = fw.read(1)
            p_arr = fp.read(1)
            tags = fp.tags()
            try:
                px_ha = get_raster_pixel_area_hectares(fp.crs, fp.transform)
            except ValueError:
                px_ha = 0.01

            if w_arr.shape == p_arr.shape:
                valid = (w_arr != 0) & (p_arr != 0)
                excluded_px = int(w_arr.size - np.count_nonzero(valid))
                w_v = w_arr[valid]
                p_v = p_arr[valid]
                agree_px = int(np.count_nonzero(w_v == p_v))
                disagree_px = int(np.count_nonzero(w_v != p_v))
                total_v = int(w_v.size)

                disagreement_rows = []
                pairs, counts = np.unique(w_v.astype(np.int32) * 1000 + p_v.astype(np.int32), return_counts=True)
                for code, cnt in sorted(zip(pairs, counts), key=lambda x: -x[1]):
                    if cnt < MINIMUM_MAPPING_UNIT_PIXELS:
                        continue
                    src_c, dst_c = int(code // 1000), int(code % 1000)
                    if src_c == dst_c:
                        continue
                    ha = round(float(cnt) * px_ha, 2)
                    disagreement_rows.append({
                        "reference_class": src_c,
                        "reference_name": LULC_CLASS_NAMES.get(src_c, f"Class {src_c}"),
                        "predicted_class": dst_c,
                        "predicted_name": LULC_CLASS_NAMES.get(dst_c, f"Class {dst_c}"),
                        "pixels": int(cnt),
                        "area_hectares": ha,
                        "area_sq_km": round(ha / 100.0, 4),
                    })

                reference_disagreement = {
                    "available": True,
                    "output_type": "reference_classification_disagreement",
                    "reference_source": "ESA WorldCover 10m (2021)",
                    "model_version": tags.get("MODEL", "Unknown"),
                    "prediction_mode": tags.get("PREDICTION_MODE", "Unknown"),
                    "valid_pixels": total_v,
                    "excluded_nodata_pixels": excluded_px,
                    "excluded_nodata_area_hectares": round(excluded_px * px_ha, 2),
                    "agreement_area_hectares": round(agree_px * px_ha, 2),
                    "disagreement_area_hectares": round(disagree_px * px_ha, 2),
                    "agreement_pct": round(agree_px / total_v * 100.0, 2) if total_v else 0.0,
                    "minimum_mapping_unit_ha": round(MINIMUM_MAPPING_UNIT_PIXELS * px_ha, 4),
                    "class_disagreements": disagreement_rows[:20],
                    "limitation": "Represents disagreement between 2021 ESA WorldCover reference and current ML prediction, NOT confirmed temporal land-cover change.",
                }

    return {
        "village_id": village.id,
        "village_name": village.name,
        "district": village.district,
        "state": village.state,
        "s2_scenes_available": len(s2_scenes),
        "observed_temporal_change": observed_temporal_change,
        "lulc_transition_analysis": lulc_transition_analysis,
        "reference_classification_disagreement": reference_disagreement,
        "warnings": warnings,
    }


class VillageChangeDetectionView(APIView):
    """GET /api/change-detection/villages/<pk>/"""

    def get(self, request, pk):
        village = get_object_or_404(Village, pk=pk)
        return Response(analyze_village_change_and_disagreement(village))
