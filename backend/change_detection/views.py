"""
Village-Level Bi-Temporal Change Detection API.

Compares compatible Sentinel-2 optical scenes (NDVI/NDWI) for a village when >= 2
completed Sentinel-2 scenes exist, or compares ESA WorldCover 2021 vs current
RF-predicted LULC transitions in hectares and km^2 with minimum mapping unit
(>= 5 pixels = 0.05 ha) and explicit season/classification-uncertainty warnings.
"""

import os
import numpy as np
import rasterio
from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response

from villages.models import Village
from satellite.models import SatelliteScene, SpectralIndex
from ml.train_random_forest import LULC_CLASS_NAMES


class VillageChangeDetectionView(APIView):
    """GET /api/change-detection/villages/<pk>/"""

    def get(self, request, pk):
        village = get_object_or_404(Village, pk=pk)
        s2_scenes = list(
            SatelliteScene.objects.filter(
                village=village, status="completed", collection="sentinel-2-l2a"
            ).order_by("acquisition_date")
        )

        optical_change = None
        warnings = []
        if len(s2_scenes) >= 2:
            t1_scene, t2_scene = s2_scenes[0], s2_scenes[-1]
            season_gap_days = (t2_scene.acquisition_date.date() - t1_scene.acquisition_date.date()).days
            t1_ndvi = SpectralIndex.objects.filter(scene=t1_scene, index_type="NDVI", status="completed").first()
            t2_ndvi = SpectralIndex.objects.filter(scene=t2_scene, index_type="NDVI", status="completed").first()
            t1_ndwi = SpectralIndex.objects.filter(scene=t1_scene, index_type="NDWI", status="completed").first()
            t2_ndwi = SpectralIndex.objects.filter(scene=t2_scene, index_type="NDWI", status="completed").first()

            if t1_ndvi and t2_ndvi and t1_ndvi.mean is not None and t2_ndvi.mean is not None:
                p1 = os.path.join(settings.MEDIA_ROOT, t1_ndvi.file_path)
                p2 = os.path.join(settings.MEDIA_ROOT, t2_ndvi.file_path)
                if os.path.isfile(p1) and os.path.isfile(p2):
                    with rasterio.open(p1) as ds1, rasterio.open(p2) as ds2:
                        a1 = ds1.read(1)
                        a2 = ds2.read(1)
                        if a1.shape == a2.shape:
                            valid = (
                                np.isfinite(a1) & (a1 != -9999.0)
                                & np.isfinite(a2) & (a2 != -9999.0)
                            )
                            diff = np.where(valid, a2 - a1, np.nan)
                            veg_gain_px = int(np.count_nonzero(diff >= 0.15))
                            veg_loss_px = int(np.count_nonzero(diff <= -0.15))
                            mmu_px = 5
                            optical_change = {
                                "t1_scene_id": t1_scene.scene_id,
                                "t1_date": t1_scene.acquisition_date.strftime("%Y-%m-%d"),
                                "t2_scene_id": t2_scene.scene_id,
                                "t2_date": t2_scene.acquisition_date.strftime("%Y-%m-%d"),
                                "days_between": season_gap_days,
                                "comparable_pixels": int(np.count_nonzero(valid)),
                                "ndvi_mean_delta": round(float(t2_ndvi.mean - t1_ndvi.mean), 4),
                                "ndwi_mean_delta": round(float(t2_ndwi.mean - t1_ndwi.mean), 4) if (t1_ndwi and t2_ndwi and t1_ndwi.mean is not None and t2_ndwi.mean is not None) else None,
                                "vegetation_gain_hectares": round(veg_gain_px * 0.01, 2) if veg_gain_px >= mmu_px else 0.0,
                                "vegetation_loss_hectares": round(veg_loss_px * 0.01, 2) if veg_loss_px >= mmu_px else 0.0,
                                "minimum_mapping_unit_ha": 0.05,
                            }
                            if season_gap_days > 60:
                                warnings.append(
                                    f"T1 ({optical_change['t1_date']}) and T2 ({optical_change['t2_date']}) span {season_gap_days} days; "
                                    "differences may reflect seasonal crop phenology rather than permanent land-use change."
                                )
        else:
            warnings.append("Fewer than 2 Sentinel-2 scenes available for bi-temporal optical differencing.")

        # LULC Transition Matrix (ESA WorldCover 2021 vs Current RF Predicted LULC)
        wc_path = os.path.join(settings.MEDIA_ROOT, "satellite", "worldcover", f"village_{village.id}", "worldcover_aligned.tif")
        pred_path = os.path.join(settings.MEDIA_ROOT, "satellite", "worldcover", f"village_{village.id}", "rf_predicted_lulc.tif")
        lulc_transitions = []
        if os.path.isfile(wc_path) and os.path.isfile(pred_path):
            with rasterio.open(wc_path) as fw, rasterio.open(pred_path) as fp:
                w_arr = fw.read(1)
                p_arr = fp.read(1)
                if w_arr.shape == p_arr.shape:
                    valid = (w_arr != 0) & (p_arr != 0)
                    w_v = w_arr[valid]
                    p_v = p_arr[valid]
                    pairs, counts = np.unique(w_v.astype(np.int32) * 1000 + p_v.astype(np.int32), return_counts=True)
                    for code, cnt in sorted(zip(pairs, counts), key=lambda x: -x[1]):
                        if cnt < 5:
                            continue  # Enforce 5-pixel (0.05 ha) Minimum Mapping Unit
                        src_c = int(code // 1000)
                        dst_c = int(code % 1000)
                        if src_c == dst_c:
                            continue
                        ha = round(float(cnt) * 0.01, 2)
                        lulc_transitions.append({
                            "from_class": src_c,
                            "from_name": LULC_CLASS_NAMES.get(src_c, f"Class {src_c}"),
                            "to_class": dst_c,
                            "to_name": LULC_CLASS_NAMES.get(dst_c, f"Class {dst_c}"),
                            "pixels": int(cnt),
                            "area_hectares": ha,
                            "area_sq_km": round(ha / 100.0, 4),
                        })
            warnings.append(
                "WorldCover-vs-RF transitions reflect both real 2021-2026 land change and RF classification uncertainty; "
                "use with optical NDVI/NDWI confirmation."
            )

        return Response({
            "village_id": village.id,
            "village_name": village.name,
            "district": village.district,
            "state": village.state,
            "s2_scenes_available": len(s2_scenes),
            "optical_change": optical_change,
            "lulc_transitions": lulc_transitions[:20],
            "warnings": warnings,
        })
