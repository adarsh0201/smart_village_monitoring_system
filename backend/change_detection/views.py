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
MINIMUM_VALID_OVERLAP_PCT = 50.0
MIN_LONG_TERM_DAYS = 180


def _seasonal_window(dt):
    m = dt.month
    if m in (3, 4, 5):
        return "Zaid / Pre-Monsoon (Mar-May)"
    if m in (6, 7, 8, 9):
        return "Kharif / Monsoon (Jun-Sep)"
    return "Rabi / Post-Monsoon (Oct-Feb)"


def _circular_doy_diff(dt1, dt2):
    d1, d2 = dt1.timetuple().tm_yday, dt2.timetuple().tm_yday
    raw = abs(d1 - d2)
    return min(raw, 365 - raw)


def _epoch_methodology(scene, tags):
    has_scl_band = scene.bands.filter(band_name="SCL").exists()
    cloud_mask = tags.get("CLOUD_MASK") or ("SCL [0,1,3,7,8,9,10]" if has_scl_band else "direct_valid_filter")
    comp_method = tags.get("COMPOSITE_METHOD") or tags.get("SELECTION_METHOD") or "single_scene_direct"
    return {
        "cloud_mask_method": cloud_mask,
        "compositing_method": comp_method,
    }


def compare_categorical_lulc_rasters(
    path_a, path_b, minimum_mapping_unit_pixels=MINIMUM_MAPPING_UNIT_PIXELS, mode="transition"
):
    """Compare two aligned uint8 LULC rasters, excluding nodata (0) from counts and area."""
    if not (os.path.isfile(path_a) and os.path.isfile(path_b)):
        return None
    with rasterio.open(path_a) as fa, rasterio.open(path_b) as fb:
        arr_a = fa.read(1)
        arr_b = fb.read(1)
        if arr_a.shape != arr_b.shape:
            return {
                "available": False,
                "reliability_status": "misaligned_rasters",
                "error": f"Raster shapes {arr_a.shape} and {arr_b.shape} do not match.",
                "pixel_area_hectares": None,
                "changed_area_hectares": None,
                "unchanged_area_hectares": None,
            }
        tags_a = fa.tags()
        tags_b = fb.tags()
        try:
            px_ha = get_raster_pixel_area_hectares(fb.crs, fb.transform)
        except ValueError as exc:
            return {
                "available": False,
                "reliability_status": "invalid_or_geographic_crs",
                "error": str(exc),
                "pixel_area_hectares": None,
                "changed_area_hectares": None,
                "unchanged_area_hectares": None,
            }

    valid = (arr_a != 0) & (arr_b != 0)
    excluded_px = int(arr_a.size - np.count_nonzero(valid))
    a_v = arr_a[valid]
    b_v = arr_b[valid]
    unchanged_px = int(np.count_nonzero(a_v == b_v))
    changed_px = int(np.count_nonzero(a_v != b_v))
    total_v = int(a_v.size)

    src_key, src_name_key = ("reference_class", "reference_name") if mode == "disagreement" else ("from_class", "from_name")
    dst_key, dst_name_key = ("predicted_class", "predicted_name") if mode == "disagreement" else ("to_class", "to_name")

    rows_mmu = []
    raw_transition_rows = []
    pairs, counts = np.unique(a_v.astype(np.int32) * 1000 + b_v.astype(np.int32), return_counts=True)
    for code, cnt in sorted(zip(pairs, counts), key=lambda x: -x[1]):
        src_c, dst_c = int(code // 1000), int(code % 1000)
        if src_c == dst_c:
            continue
        ha = round(float(cnt) * px_ha, 2)
        item = {
            src_key: src_c,
            src_name_key: LULC_CLASS_NAMES.get(src_c, f"Class {src_c}"),
            dst_key: dst_c,
            dst_name_key: LULC_CLASS_NAMES.get(dst_c, f"Class {dst_c}"),
            "pixels": int(cnt),
            "area_hectares": ha,
            "area_sq_km": round(ha / 100.0, 4),
        }
        raw_transition_rows.append(item)
        if cnt >= minimum_mapping_unit_pixels:
            rows_mmu.append(item)

    return {
        "available": True,
        "tags_a": tags_a,
        "tags_b": tags_b,
        "pixel_area_hectares": px_ha,
        "valid_pixels": total_v,
        "excluded_nodata_pixels": excluded_px,
        "excluded_nodata_area_hectares": round(excluded_px * px_ha, 2),
        "unchanged_pixels": unchanged_px,
        "changed_pixels": changed_px,
        "unchanged_area_hectares": round(unchanged_px * px_ha, 2),
        "changed_area_hectares": round(changed_px * px_ha, 2),
        "agreement_pct": round(unchanged_px / total_v * 100.0, 2) if total_v else 0.0,
        "minimum_mapping_unit_ha": round(minimum_mapping_unit_pixels * px_ha, 4),
        "transitions_mmu": rows_mmu[:20],
        "raw_transitions": raw_transition_rows[:20],
    }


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
        d1_dt, d2_dt = t1_scene.acquisition_date, t2_scene.acquisition_date
        days_between = (d2_dt.date() - d1_dt.date()).days
        doy_offset = _circular_doy_diff(d1_dt, d2_dt)
        season_1, season_2 = _seasonal_window(d1_dt), _seasonal_window(d2_dt)
        season_comparable = (doy_offset <= 60) and (season_1 == season_2)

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
                    tags1, tags2 = ds1.tags(), ds2.tags()
                    ep1, ep2 = _epoch_methodology(t1_scene, tags1), _epoch_methodology(t2_scene, tags2)
                    masking_and_compositing_equivalent = (
                        ep1["cloud_mask_method"] == ep2["cloud_mask_method"]
                        and ep1["compositing_method"] == ep2["compositing_method"]
                    )
                    crs_match = (ds1.crs == ds2.crs)
                    shape_match = (a1.shape == a2.shape)
                    transform_match = bool(ds1.transform.almost_equals(ds2.transform, precision=1e-4))
                    alignment_verified = bool(crs_match and shape_match and transform_match)

                    if not season_comparable:
                        warnings.append(
                            f"Season mismatch warning: T1 ({d1_dt.strftime('%Y-%m-%d')}, {season_1}) and "
                            f"T2 ({d2_dt.strftime('%Y-%m-%d')}, {season_2}) have a {doy_offset}-day seasonal offset "
                            f"({days_between} days apart); differences may reflect seasonal phenology rather than reliable long-term change."
                        )
                    if not masking_and_compositing_equivalent:
                        warnings.append(
                            f"Methodology mismatch warning: T1 ({ep1['compositing_method']} / {ep1['cloud_mask_method']}) "
                            f"differs from T2 ({ep2['compositing_method']} / {ep2['cloud_mask_method']})."
                        )

                    if not alignment_verified:
                        warnings.append(
                            f"Raster alignment warning: T1 ({a1.shape}, {ds1.crs}) and T2 ({a2.shape}, {ds2.crs}) "
                            "do not share an identical CRS, grid shape, and geotransform."
                        )
                        observed_temporal_change = {
                            "available": False,
                            "output_type": "observed_temporal_change",
                            "reliability_status": "misaligned_rasters",
                            "reliable_long_term_change": False,
                            "alignment_verified": False,
                            "season_comparable": season_comparable,
                            "seasonal_day_offset": doy_offset,
                            "days_between": days_between,
                            "masking_and_compositing_equivalent": masking_and_compositing_equivalent,
                            "t1": {
                                "scene_id": t1_scene.scene_id,
                                "date": d1_dt.strftime("%Y-%m-%d"),
                                "seasonal_window": season_1,
                                "shape": list(a1.shape),
                                "crs": str(ds1.crs),
                                **ep1,
                            },
                            "t2": {
                                "scene_id": t2_scene.scene_id,
                                "date": d2_dt.strftime("%Y-%m-%d"),
                                "seasonal_window": season_2,
                                "shape": list(a2.shape),
                                "crs": str(ds2.crs),
                                **ep2,
                            },
                            "reason": "Period A and Period B rasters are not spatially aligned (grid/CRS/transform mismatch); reprojection onto a shared analysis grid is required before pixel differencing.",
                        }
                    else:
                        try:
                            px_ha = get_raster_pixel_area_hectares(ds1.crs, ds1.transform)
                        except ValueError as exc:
                            warnings.append(
                                f"Invalid or non-projected CRS/transform for period A/B NDVI rasters: {exc}"
                            )
                            observed_temporal_change = {
                                "available": False,
                                "output_type": "observed_temporal_change",
                                "reliability_status": "invalid_or_geographic_crs",
                                "reliable_long_term_change": False,
                                "alignment_verified": alignment_verified,
                                "season_comparable": season_comparable,
                                "seasonal_day_offset": doy_offset,
                                "days_between": days_between,
                                "masking_and_compositing_equivalent": masking_and_compositing_equivalent,
                                "reason": str(exc),
                            }
                            px_ha = None

                        if px_ha is not None:
                            v1 = np.isfinite(a1) & (a1 != -9999.0)
                            v2 = np.isfinite(a2) & (a2 != -9999.0)
                            valid = v1 & v2
                            valid_overlap_px = int(np.count_nonzero(valid))
                            valid_overlap_pct = round(valid_overlap_px / a1.size * 100.0, 2) if a1.size else 0.0
                            insufficient_observations = (
                                valid_overlap_px < MINIMUM_MAPPING_UNIT_PIXELS
                                or valid_overlap_pct < MINIMUM_VALID_OVERLAP_PCT
                            )
                            if insufficient_observations:
                                warnings.append(
                                    f"Insufficient observations warning: valid bi-temporal overlap is only "
                                    f"{valid_overlap_px} pixels ({valid_overlap_pct}% < {MINIMUM_VALID_OVERLAP_PCT}% threshold); "
                                    "result cannot be used as reliable long-term change."
                                )

                            excluded_px = int(a1.size - valid_overlap_px)
                            diff_ndvi = np.where(valid, a2 - a1, np.nan)
                            gain_px = int(np.count_nonzero(diff_ndvi >= 0.15))
                            loss_px = int(np.count_nonzero(diff_ndvi <= -0.15))

                            ndwi_delta = None
                            ndwi_max_abs_delta = None
                            ndwi_valid_overlap_px = None
                            ndwi_excluded_px = None
                            ndwi_alignment_verified = False
                            water_gain_ha = None
                            water_loss_ha = None
                            if t1_ndwi and t2_ndwi:
                                w1p = os.path.join(settings.MEDIA_ROOT, t1_ndwi.file_path)
                                w2p = os.path.join(settings.MEDIA_ROOT, t2_ndwi.file_path)
                                if os.path.isfile(w1p) and os.path.isfile(w2p):
                                    with rasterio.open(w1p) as wd1, rasterio.open(w2p) as wd2:
                                        wa1, wa2 = wd1.read(1), wd2.read(1)
                                        ndwi_alignment_verified = bool(
                                            wd1.crs == wd2.crs
                                            and wa1.shape == wa2.shape
                                            and wd1.transform.almost_equals(wd2.transform, precision=1e-4)
                                        )
                                        if ndwi_alignment_verified:
                                            w_valid = np.isfinite(wa1) & (wa1 != -9999.0) & np.isfinite(wa2) & (wa2 != -9999.0)
                                            ndwi_valid_overlap_px = int(np.count_nonzero(w_valid))
                                            ndwi_excluded_px = int(wa1.size - ndwi_valid_overlap_px)
                                            if np.any(w_valid):
                                                w_diff = np.where(w_valid, wa2 - wa1, np.nan)
                                                ndwi_delta = round(float(np.nanmean(w_diff)), 4)
                                                ndwi_max_abs_delta = round(float(np.nanmax(np.abs(w_diff))), 4)
                                                wg_px = int(np.count_nonzero(w_diff >= 0.15))
                                                wl_px = int(np.count_nonzero(w_diff <= -0.15))
                                                water_gain_ha = round(wg_px * px_ha, 2) if wg_px >= MINIMUM_MAPPING_UNIT_PIXELS else 0.0
                                                water_loss_ha = round(wl_px * px_ha, 2) if wl_px >= MINIMUM_MAPPING_UNIT_PIXELS else 0.0

                            reliable_long_term = bool(
                                season_comparable
                                and alignment_verified
                                and masking_and_compositing_equivalent
                                and not insufficient_observations
                                and days_between >= MIN_LONG_TERM_DAYS
                            )
                            if insufficient_observations:
                                reliability_status = "insufficient_observations"
                            elif not season_comparable:
                                reliability_status = "season_mismatch"
                            elif not masking_and_compositing_equivalent:
                                reliability_status = "masking_mismatch"
                            elif days_between < MIN_LONG_TERM_DAYS:
                                reliability_status = "short_baseline_intra_season"
                                warnings.append(
                                    f"Short temporal baseline ({days_between} days < {MIN_LONG_TERM_DAYS} days): "
                                    "reflects short-term variation rather than multi-year long-term change."
                                )
                            else:
                                reliability_status = "reliable_long_term_change"

                            observed_temporal_change = {
                                "available": True,
                                "output_type": "observed_temporal_change",
                                "reliability_status": reliability_status,
                                "reliable_long_term_change": reliable_long_term,
                                "season_comparable": season_comparable,
                                "seasonal_day_offset": doy_offset,
                                "alignment_verified": alignment_verified,
                                "ndwi_alignment_verified": ndwi_alignment_verified,
                                "masking_and_compositing_equivalent": masking_and_compositing_equivalent,
                                "insufficient_observations": insufficient_observations,
                                "days_between": days_between,
                                "t1": {
                                    "scene_id": t1_scene.scene_id,
                                    "date": d1_dt.strftime("%Y-%m-%d"),
                                    "seasonal_window": season_1,
                                    "ndvi_mean": t1_ndvi.mean,
                                    "ndwi_mean": t1_ndwi.mean if t1_ndwi else None,
                                    "valid_pixels": int(np.count_nonzero(v1)),
                                    "crs": str(ds1.crs),
                                    "shape": list(a1.shape),
                                    **ep1,
                                },
                                "t2": {
                                    "scene_id": t2_scene.scene_id,
                                    "date": d2_dt.strftime("%Y-%m-%d"),
                                    "seasonal_window": season_2,
                                    "ndvi_mean": t2_ndvi.mean,
                                    "ndwi_mean": t2_ndwi.mean if t2_ndwi else None,
                                    "valid_pixels": int(np.count_nonzero(v2)),
                                    "crs": str(ds2.crs),
                                    "shape": list(a2.shape),
                                    **ep2,
                                },
                                "pixel_area_hectares": px_ha,
                                "valid_overlap_pixels": valid_overlap_px,
                                "valid_overlap_pct": valid_overlap_pct,
                                "excluded_pixels": excluded_px,
                                "excluded_area_hectares": round(excluded_px * px_ha, 2),
                                "ndvi_abs_delta": round(float(np.nanmean(diff_ndvi)), 4) if np.any(valid) else None,
                                "ndvi_max_abs_delta": round(float(np.nanmax(np.abs(diff_ndvi))), 4) if np.any(valid) else None,
                                "ndwi_abs_delta": ndwi_delta,
                                "ndwi_max_abs_delta": ndwi_max_abs_delta,
                                "ndwi_valid_overlap_pixels": ndwi_valid_overlap_px,
                                "ndwi_excluded_pixels": ndwi_excluded_px,
                                "vegetation_gain_hectares": round(gain_px * px_ha, 2) if gain_px >= MINIMUM_MAPPING_UNIT_PIXELS else 0.0,
                                "vegetation_loss_hectares": round(loss_px * px_ha, 2) if loss_px >= MINIMUM_MAPPING_UNIT_PIXELS else 0.0,
                                "water_gain_hectares": water_gain_ha,
                                "water_loss_hectares": water_loss_ha,
                                "water_loss_ha": water_loss_ha,
                                "minimum_mapping_unit_ha": round(MINIMUM_MAPPING_UNIT_PIXELS * px_ha, 4),
                            }

    # 2. LULC Transition Analysis (requires two independent project LULC predictions)
    wc_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "worldcover", f"village_{village.id}")
    pred_t1_path = os.path.join(wc_dir, "rf_predicted_lulc_t1.tif")
    pred_path = os.path.join(wc_dir, "rf_predicted_lulc.tif")
    lulc_transition_analysis = {
        "available": False,
        "status": "single_period_only",
        "reason": "Two independently classified project LULC rasters from separate observation periods are not yet stored.",
        "transitions": [],
    }
    lulc_cmp = compare_categorical_lulc_rasters(pred_t1_path, pred_path)
    if lulc_cmp is not None and lulc_cmp.get("available", True):
        lulc_transition_analysis = {
            "available": True,
            "output_type": "lulc_transition_analysis",
            "status": "bi_temporal_computed",
            "model_t1": lulc_cmp["tags_a"].get("MODEL", "Unknown"),
            "model_t2": lulc_cmp["tags_b"].get("MODEL", "Unknown"),
            "valid_pixels": lulc_cmp["valid_pixels"],
            "excluded_nodata_pixels": lulc_cmp["excluded_nodata_pixels"],
            "excluded_nodata_area_hectares": lulc_cmp["excluded_nodata_area_hectares"],
            "unchanged_pixels": lulc_cmp["unchanged_pixels"],
            "transition_pixels": lulc_cmp["changed_pixels"],
            "unchanged_area_hectares": lulc_cmp["unchanged_area_hectares"],
            "changed_area_hectares": lulc_cmp["changed_area_hectares"],
            "agreement_pct": lulc_cmp["agreement_pct"],
            "minimum_mapping_unit_ha": lulc_cmp["minimum_mapping_unit_ha"],
            "transitions": lulc_cmp["transitions_mmu"],
            "raw_transitions": lulc_cmp["raw_transitions"],
        }
    elif lulc_cmp is not None:
        lulc_transition_analysis = {
            "available": False,
            "output_type": "lulc_transition_analysis",
            "status": lulc_cmp.get("reliability_status", "unavailable"),
            "reason": lulc_cmp.get("error", "LULC transition area calculation failed."),
            "transitions": [],
        }

    # 3. Reference Classification Disagreement (ESA WorldCover 2021 vs Project ML Prediction)
    wc_path = os.path.join(wc_dir, "worldcover_aligned.tif")
    reference_disagreement = {
        "available": False,
        "output_type": "reference_classification_disagreement",
        "is_confirmed_temporal_change": False,
    }
    ref_cmp = compare_categorical_lulc_rasters(wc_path, pred_path, mode="disagreement")
    if ref_cmp is not None and ref_cmp.get("available", True):
        reference_disagreement = {
            "available": True,
            "output_type": "reference_classification_disagreement",
            "is_confirmed_temporal_change": False,
            "reference_source": "ESA WorldCover 10m (2021)",
            "model_version": ref_cmp["tags_b"].get("MODEL", "Unknown"),
            "prediction_mode": ref_cmp["tags_b"].get("PREDICTION_MODE", "Unknown"),
            "valid_pixels": ref_cmp["valid_pixels"],
            "excluded_nodata_pixels": ref_cmp["excluded_nodata_pixels"],
            "excluded_nodata_area_hectares": ref_cmp["excluded_nodata_area_hectares"],
            "agreement_area_hectares": ref_cmp["unchanged_area_hectares"],
            "disagreement_area_hectares": ref_cmp["changed_area_hectares"],
            "agreement_pct": ref_cmp["agreement_pct"],
            "minimum_mapping_unit_ha": ref_cmp["minimum_mapping_unit_ha"],
            "class_disagreements": ref_cmp["transitions_mmu"],
            "limitation": "Represents disagreement between 2021 ESA WorldCover reference and current ML prediction, NOT confirmed temporal land-cover change.",
        }
    elif ref_cmp is not None:
        reference_disagreement = {
            "available": False,
            "output_type": "reference_classification_disagreement",
            "is_confirmed_temporal_change": False,
            "reliability_status": ref_cmp.get("reliability_status", "unavailable"),
            "reason": ref_cmp.get("error", "Reference comparison area calculation failed."),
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
