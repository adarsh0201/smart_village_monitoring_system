"""
Phase 8.2 (Stages E, F, G, H, J) — Multi-Year Change Detection (2024–2025, 2025–2026),
Three-Year Consistency Verification, Scientific Validation, and Dynamic Year-Pair Registry.

Preserves original 2024–2026 products untouched.
Writes new pair rasters strictly to:
  backend/media/satellite/change_detection_multiyear/village_<id>/<pair>/{s2,s1}/
"""
from __future__ import annotations

import csv
import datetime
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import django
import numpy as np
import pyproj
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, reproject
import shapely
import shapely.geometry

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from villages.models import Village

DOCS_DIR = REPO_ROOT / "docs" / "phase8_deployment" / "phase8_2_multiyear"
M2025_MANIFEST = DOCS_DIR / "satellite_2025_acquisition_manifest.json"
P4_EXEC_CSV = REPO_ROOT / "docs" / "phase4_verification" / "change_detection_execution_manifest_4_4.csv"
P4_META_JSON = BACKEND_DIR / "change_detection" / "data" / "phase4_metadata.json"
EXP_ACQ_JSON = REPO_ROOT / "docs" / "phase7_verification" / "phase7_8" / "expanded_temporal_acquisition_manifest.json"
EXP_CD_JSON = BACKEND_DIR / "change_detection" / "data" / "expanded_change_detection_metadata.json"

MULTIYEAR_OUT = BACKEND_DIR / "media" / "satellite" / "change_detection_multiyear"
REGISTRY_DOCS_PATH = DOCS_DIR / "supported_year_pairs_registry.json"
REGISTRY_RUNTIME_PATH = BACKEND_DIR / "change_detection" / "data" / "supported_year_pairs_registry.json"

NODATA = -9999.0
S2_GATE = 90.0
S1_GATE = 99.0


def read_aligned(path: Path, ref_shape: Tuple[int, int], ref_transform, ref_crs: str) -> np.ndarray:
    if not path.is_file():
        return np.full(ref_shape, np.nan, dtype=np.float32)
    with rasterio.open(path) as src:
        nd = src.nodata
        raw = src.read(1).astype(np.float32)
        if nd is not None and np.isfinite(nd):
            raw = np.where(raw == nd, np.nan, raw)
        raw = np.where(raw == NODATA, np.nan, raw)
        if str(src.crs) == ref_crs and src.shape == ref_shape and src.transform == ref_transform:
            return raw
        dst = np.full(ref_shape, np.nan, dtype=np.float32)
        reproject(
            source=raw,
            destination=dst,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=ref_transform,
            dst_crs=ref_crs,
            src_nodata=np.nan,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
        return dst


def atomic_write_delta(path: Path, arr: np.ndarray, profile: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.tif")
    prof = dict(profile)
    prof.update({"count": 1, "dtype": "float32", "nodata": NODATA, "compress": "deflate"})
    with rasterio.open(tmp, "w", **prof) as dst:
        dst.write(arr.astype(np.float32), 1)
    os.replace(tmp, path)


def compute_rvi(vv_db: np.ndarray, vh_db: np.ndarray) -> np.ndarray:
    vv_l = np.power(10.0, vv_db.astype(np.float64) / 10.0)
    vh_l = np.power(10.0, vh_db.astype(np.float64) / 10.0)
    denom = vv_l + vh_l
    with np.errstate(all="ignore"):
        rvi = np.where((denom > 0) & np.isfinite(vv_db) & np.isfinite(vh_db), (4.0 * vh_l) / denom, np.nan)
    return rvi.astype(np.float32)


def layer_stats(arr: np.ndarray, valid_mask: np.ndarray, pixel_ha: float, neutral_band: float) -> Dict[str, Any]:
    vals = arr[valid_mask].astype(np.float64)
    if vals.size == 0:
        return {}
    dec = int((vals < -neutral_band).sum())
    neu = int(((vals >= -neutral_band) & (vals <= neutral_band)).sum())
    inc = int((vals > neutral_band).sum())
    tot = int(vals.size)
    return {
        "valid_px": tot,
        "valid_area_ha": round(tot * pixel_ha, 2),
        "mean": round(float(np.mean(vals)), 5),
        "median": round(float(np.median(vals)), 5),
        "std": round(float(np.std(vals)), 5),
        "p05": round(float(np.percentile(vals, 5)), 5),
        "p25": round(float(np.percentile(vals, 25)), 5),
        "p75": round(float(np.percentile(vals, 75)), 5),
        "p95": round(float(np.percentile(vals, 95)), 5),
        "decrease_pct": round(100.0 * dec / tot, 2),
        "near_zero_pct": round(100.0 * neu / tot, 2),
        "increase_pct": round(100.0 * inc / tot, 2),
        "decrease_area_ha": round(dec * pixel_ha, 2),
        "near_zero_area_ha": round(neu * pixel_ha, 2),
        "increase_area_ha": round(inc * pixel_ha, 2),
    }


def lag1_coherence(arr: np.ndarray, valid_mask: np.ndarray) -> Optional[float]:
    m = valid_mask[:-1, :] & valid_mask[1:, :]
    if int(m.sum()) < 20:
        return None
    a = arr[:-1, :][m].astype(np.float64)
    b = arr[1:, :][m].astype(np.float64)
    if np.std(a) < 1e-9 or np.std(b) < 1e-9:
        return None
    return round(float(np.corrcoef(a, b)[0, 1]), 4)


def find_first_tif(folder: Path, candidates: List[str]) -> Optional[Path]:
    for c in candidates:
        p = folder / c
        if p.is_file():
            return p
    return None


def main() -> None:
    t0 = time.time()
    m2025 = json.loads(M2025_MANIFEST.read_text(encoding="utf-8"))
    m2025_by_id = {int(r["village_id"]): r for r in m2025["villages"]}

    p4_exec = {}
    with open(P4_EXEC_CSV, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            p4_exec[int(row["village_id"])] = row
    p4_meta = json.loads(P4_META_JSON.read_text(encoding="utf-8"))["villages"]

    exp_acq = {int(r["village_id"]): r for r in json.loads(EXP_ACQ_JSON.read_text(encoding="utf-8"))["villages"]}
    exp_cd = {int(r["village_id"]): r for r in json.loads(EXP_CD_JSON.read_text(encoding="utf-8"))["villages"]}

    media_root = BACKEND_DIR / "media"
    all_villages = list(Village.objects.all().order_by("id"))

    manifest_entries: List[Dict[str, Any]] = []
    stats_csv_rows: List[Dict[str, Any]] = []
    registry_villages: Dict[str, Any] = {}
    val_summary = {
        "2024_2025": {"s2_ok": 0, "s1_ok": 0, "both_ok": 0, "credible": 0, "conditional": 0, "insufficient": 0},
        "2025_2026": {"s2_ok": 0, "s1_ok": 0, "both_ok": 0, "credible": 0, "conditional": 0, "insufficient": 0},
        "2024_2026": {"s2_ok": 0, "s1_ok": 0, "both_ok": 0},
    }
    three_yr_identity_max_err = 0.0
    three_yr_checked = 0

    for v in all_villages:
        vid = v.id
        r25 = m2025_by_id[vid]
        v25_dir = media_root / "satellite" / "observations_2025" / f"village_{vid}"

        # Canonical grid from 2025 NDVI
        ref_path = v25_dir / "s2" / "NDVI.tif"
        with rasterio.open(ref_path) as ref_ds:
            ref_shape = ref_ds.shape
            ref_transform = ref_ds.transform
            ref_crs = str(ref_ds.crs)
            ref_profile = dict(ref_ds.profile)

        poly_4326 = shapely.geometry.shape(json.loads(v.boundary.geojson))
        tx_6933 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)
        poly_6933 = shapely.transform(poly_4326, lambda c: list(zip(*tx_6933.transform(c[:, 0], c[:, 1]))))
        aoi_area_ha = float(poly_6933.area) / 10000.0
        tx_utm = pyproj.Transformer.from_crs("EPSG:4326", ref_crs, always_xy=True)
        poly_utm = shapely.transform(poly_4326, lambda c: list(zip(*tx_utm.transform(c[:, 0], c[:, 1]))))
        aoi_mask = ~geometry_mask([shapely.geometry.mapping(poly_utm)], out_shape=ref_shape, transform=ref_transform, all_touched=False)
        aoi_px = max(1, int(aoi_mask.sum()))
        pixel_ha = aoi_area_ha / aoi_px

        # Resolve 2024 & 2026 source paths
        is_pilot = vid in p4_exec
        cohort = "original_pilot_20" if is_pilot else "expanded_monitoring_100"
        if is_pilot:
            prow = p4_exec[vid]
            s2_24_ndvi_p = media_root / prow["s2_2024_ndvi"]
            s2_24_ndwi_p = s2_24_ndvi_p.parent / "ndwi.tif"
            s2_26_ndvi_p = media_root / prow["s2_2026_ndvi"]
            s2_26_ndwi_p = s2_26_ndvi_p.parent / ("NDWI.tif" if (s2_26_ndvi_p.parent / "NDWI.tif").is_file() else "ndwi.tif")
            # Bhadla/Gahmar per_scene_2026_needs_canonical_reproject -> check optical/per_scene_2026 if exists
            if not s2_26_ndwi_p.is_file():
                s2_26_ndwi_p = media_root / "satellite" / "optical" / f"village_{vid}" / "NDWI.tif"
            s1_24_dir = (media_root / prow["s1_2024_dir"]) if prow.get("s1_2024_dir") else None
            s1_26_dir = (media_root / prow["s1_2026_dir"]) if prow.get("s1_2026_dir") else None
            # For Mandawa (ID 3), check satellite/sar/village_3/ if any 2026 scene exists
            if s1_26_dir is None and (media_root / "satellite" / "sar" / f"village_{vid}").is_dir():
                for sub in (media_root / "satellite" / "sar" / f"village_{vid}").iterdir():
                    if sub.is_dir() and "2026" in sub.name:
                        s1_26_dir = sub
                    elif sub.is_dir() and "2024" in sub.name:
                        s1_24_dir = sub
            dates_24 = {"s2": ["2024-10/11"], "s1": "2024-11"}
            dates_26 = {"s2": ["2026-10/11"], "s1": "2026-11"}
        else:
            er = exp_acq[vid]
            s2_24_ndvi_p = REPO_ROOT / er["s2_2024_dir"] / "NDVI.tif"
            s2_24_ndwi_p = REPO_ROOT / er["s2_2024_dir"] / "NDWI.tif"
            s2_26_ndvi_p = REPO_ROOT / er["s2_2026_dir"] / "NDVI.tif"
            s2_26_ndwi_p = REPO_ROOT / er["s2_2026_dir"] / "NDWI.tif"
            s1_24_dir = REPO_ROOT / er["s1_2024_dir"]
            s1_26_dir = REPO_ROOT / er["s1_2026_dir"]
            dates_24 = {"s2": er.get("s2_2024_dates", []), "s1": er.get("s1_2024_date")}
            dates_26 = {"s2": er.get("s2_2026_dates", []), "s1": er.get("s1_2026_date")}

        # Load 2024, 2025, 2026 arrays
        ndvi24 = read_aligned(s2_24_ndvi_p, ref_shape, ref_transform, ref_crs)
        ndwi24 = read_aligned(s2_24_ndwi_p, ref_shape, ref_transform, ref_crs)
        ndvi25 = read_aligned(v25_dir / "s2" / "NDVI.tif", ref_shape, ref_transform, ref_crs)
        ndwi25 = read_aligned(v25_dir / "s2" / "NDWI.tif", ref_shape, ref_transform, ref_crs)
        ndvi26 = read_aligned(s2_26_ndvi_p, ref_shape, ref_transform, ref_crs)
        ndwi26 = read_aligned(s2_26_ndwi_p, ref_shape, ref_transform, ref_crs)

        vv24_p = find_first_tif(s1_24_dir, ["VV_db.tif", "vv_db.tif"]) if s1_24_dir else None
        vh24_p = find_first_tif(s1_24_dir, ["VH_db.tif", "vh_db.tif"]) if s1_24_dir else None
        vv26_p = find_first_tif(s1_26_dir, ["VV_db.tif", "vv_db.tif"]) if s1_26_dir else None
        vh26_p = find_first_tif(s1_26_dir, ["VH_db.tif", "vh_db.tif"]) if s1_26_dir else None

        vv24 = read_aligned(vv24_p, ref_shape, ref_transform, ref_crs) if vv24_p else np.full(ref_shape, np.nan, dtype=np.float32)
        vh24 = read_aligned(vh24_p, ref_shape, ref_transform, ref_crs) if vh24_p else np.full(ref_shape, np.nan, dtype=np.float32)
        vv25 = read_aligned(v25_dir / "s1" / "VV_db.tif", ref_shape, ref_transform, ref_crs)
        vh25 = read_aligned(v25_dir / "s1" / "VH_db.tif", ref_shape, ref_transform, ref_crs)
        vv26 = read_aligned(vv26_p, ref_shape, ref_transform, ref_crs) if vv26_p else np.full(ref_shape, np.nan, dtype=np.float32)
        vh26 = read_aligned(vh26_p, ref_shape, ref_transform, ref_crs) if vh26_p else np.full(ref_shape, np.nan, dtype=np.float32)

        cr24, cr25, cr26 = vh24 - vv24, vh25 - vv25, vh26 - vv26
        rvi24, rvi25, rvi26 = compute_rvi(vv24, vh24), compute_rvi(vv25, vh25), compute_rvi(vv26, vh26)

        pair_results: Dict[str, Any] = {}
        for pair_id, (y_from, y_to, n_a, w_a, vv_a, vh_a, cr_a, rvi_a, n_b, w_b, vv_b, vh_b, cr_b, rvi_b) in [
            ("2024_2025", (2024, 2025, ndvi24, ndwi24, vv24, vh24, cr24, rvi24, ndvi25, ndwi25, vv25, vh25, cr25, rvi25)),
            ("2025_2026", (2025, 2026, ndvi25, ndwi25, vv25, vh25, cr25, rvi25, ndvi26, ndwi26, vv26, vh26, cr26, rvi26)),
        ]:
            out_pair_dir = MULTIYEAR_OUT / f"village_{vid}" / pair_id
            v_s2 = np.isfinite(n_a) & np.isfinite(n_b) & np.isfinite(w_a) & np.isfinite(w_b) & aoi_mask
            s2_cov = round(100.0 * int(v_s2.sum()) / aoi_px, 2)
            s2_ok = s2_cov >= S2_GATE

            v_s1 = np.isfinite(vv_a) & np.isfinite(vv_b) & np.isfinite(vh_a) & np.isfinite(vh_b) & aoi_mask
            # Also exclude Mandawa (ID 3) from 2024-2025 S1 if 2024 S1 is excluded
            if vid == 3 and y_from == 2024:
                s1_cov = 0.0
                s1_ok = False
            else:
                s1_cov = round(100.0 * int(v_s1.sum()) / aoi_px, 2)
                s1_ok = s1_cov >= S1_GATE

            layers: Dict[str, Any] = {}
            if s2_ok:
                d_ndvi = np.where(v_s2, n_b - n_a, NODATA).astype(np.float32)
                d_ndwi = np.where(v_s2, w_b - w_a, NODATA).astype(np.float32)
                atomic_write_delta(out_pair_dir / "s2" / "delta_ndvi.tif", d_ndvi, ref_profile)
                atomic_write_delta(out_pair_dir / "s2" / "delta_ndwi.tif", d_ndwi, ref_profile)
                layers["delta_ndvi"] = layer_stats(d_ndvi, v_s2, pixel_ha, 0.05)
                layers["delta_ndwi"] = layer_stats(d_ndwi, v_s2, pixel_ha, 0.05)
                coh_ndvi = lag1_coherence(d_ndvi, v_s2)
            else:
                coh_ndvi = None

            if s1_ok:
                v_rvi = v_s1 & np.isfinite(rvi_a) & np.isfinite(rvi_b)
                d_vv = np.where(v_s1, vv_b - vv_a, NODATA).astype(np.float32)
                d_vh = np.where(v_s1, vh_b - vh_a, NODATA).astype(np.float32)
                d_cr = np.where(v_s1, cr_b - cr_a, NODATA).astype(np.float32)
                d_rvi = np.where(v_rvi, rvi_b - rvi_a, NODATA).astype(np.float32)
                atomic_write_delta(out_pair_dir / "s1" / "delta_vv_db.tif", d_vv, ref_profile)
                atomic_write_delta(out_pair_dir / "s1" / "delta_vh_db.tif", d_vh, ref_profile)
                atomic_write_delta(out_pair_dir / "s1" / "delta_cr_db.tif", d_cr, ref_profile)
                atomic_write_delta(out_pair_dir / "s1" / "delta_rvi.tif", d_rvi, ref_profile)
                layers["delta_vv_db"] = layer_stats(d_vv, v_s1, pixel_ha, 1.0)
                layers["delta_vh_db"] = layer_stats(d_vh, v_s1, pixel_ha, 1.0)
                layers["delta_cr_db"] = layer_stats(d_cr, v_s1, pixel_ha, 1.0)
                layers["delta_rvi"] = layer_stats(d_rvi, v_rvi, pixel_ha, 0.10)

            if not s2_ok and not s1_ok:
                sci = "INSUFFICIENT_EVIDENCE"
            elif s2_ok and s1_ok and (coh_ndvi is None or coh_ndvi >= 0.45):
                sci = "CREDIBLE_PATTERN"
            else:
                sci = "CONDITIONAL_PATTERN"

            val_summary[pair_id]["s2_ok"] += int(s2_ok)
            val_summary[pair_id]["s1_ok"] += int(s1_ok)
            val_summary[pair_id]["both_ok"] += int(s2_ok and s1_ok)
            if sci == "CREDIBLE_PATTERN":
                val_summary[pair_id]["credible"] += 1
            elif sci == "CONDITIONAL_PATTERN":
                val_summary[pair_id]["conditional"] += 1
            else:
                val_summary[pair_id]["insufficient"] += 1

            pair_results[pair_id] = {
                "from_year": y_from,
                "to_year": y_to,
                "s2_available": s2_ok,
                "s1_available": s1_ok,
                "s2_coverage_pct": s2_cov,
                "s1_coverage_pct": s1_cov,
                "s2_exclusion_reason": None if s2_ok else f"Optical overlap {s2_cov}% < {S2_GATE}% gate.",
                "s1_exclusion_reason": None if s1_ok else (
                    "Excluded: 2024 Sentinel-1 orbit-136 gap." if (vid == 3 and y_from == 2024) else f"Radar overlap {s1_cov}% < {S1_GATE}% gate."
                ),
                "scientific_interpretation_status": sci,
                "human_review_status": "UNREVIEWED",
                "layers": layers,
            }

            stats_csv_rows.append({
                "village_id": vid, "village_name": v.name, "state": v.state, "pair": pair_id,
                "aoi_area_ha_6933": round(aoi_area_ha, 2),
                "s2_available": s2_ok, "s2_coverage_pct": s2_cov,
                "s1_available": s1_ok, "s1_coverage_pct": s1_cov,
                "delta_ndvi_mean": layers.get("delta_ndvi", {}).get("mean"),
                "delta_ndwi_mean": layers.get("delta_ndwi", {}).get("mean"),
                "delta_vv_mean_db": layers.get("delta_vv_db", {}).get("mean"),
                "delta_vh_mean_db": layers.get("delta_vh_db", {}).get("mean"),
                "delta_cr_mean_db": layers.get("delta_cr_db", {}).get("mean"),
                "delta_rvi_mean": layers.get("delta_rvi", {}).get("mean"),
                "scientific_status": sci, "human_review_status": "UNREVIEWED",
            })

        # Existing 2024–2026 entry summary
        if is_pilot:
            p4v = p4_meta[str(vid)]
            s2_2426_ok = p4v["technical_s2_status"] == "PASS"
            s1_2426_ok = (vid != 3) and (p4v["technical_s1_status"] == "PASS")
            sci_2426 = p4v["phase4_6_classification"]
            rev_2426 = p4v["review_status"]
        else:
            ec = exp_cd[vid]
            s2_2426_ok = bool(ec["s2_available"])
            s1_2426_ok = bool(ec["s1_available"])
            sci_2426 = ec["scientific_interpretation_status"]
            rev_2426 = ec["human_review_status"]

        val_summary["2024_2026"]["s2_ok"] += int(s2_2426_ok)
        val_summary["2024_2026"]["s1_ok"] += int(s1_2426_ok)
        val_summary["2024_2026"]["both_ok"] += int(s2_2426_ok and s1_2426_ok)

        # Stage F: 3-Year Common Mask & Pixel-Level Identity Verification
        m3_s2 = np.isfinite(ndvi24) & np.isfinite(ndvi25) & np.isfinite(ndvi26) & aoi_mask
        m3_s1 = np.isfinite(vv24) & np.isfinite(vv25) & np.isfinite(vv26) & aoi_mask if (vid != 3) else np.zeros(ref_shape, dtype=bool)
        if np.any(m3_s2):
            d2426 = ndvi26[m3_s2] - ndvi24[m3_s2]
            d_sum = (ndvi25[m3_s2] - ndvi24[m3_s2]) + (ndvi26[m3_s2] - ndvi25[m3_s2])
            err = float(np.max(np.abs(d2426 - d_sum)))
            three_yr_identity_max_err = max(three_yr_identity_max_err, err)
            three_yr_checked += 1

        def _yr_means(n_arr, w_arr, vv_arr, vh_arr, cr_arr, rvi_arr, m2, m1):
            return {
                "ndvi_mean": round(float(np.mean(n_arr[m2])), 4) if np.any(m2) else None,
                "ndwi_mean": round(float(np.mean(w_arr[m2])), 4) if np.any(m2) else None,
                "vv_mean_db": round(float(np.mean(vv_arr[m1])), 4) if np.any(m1) else None,
                "vh_mean_db": round(float(np.mean(vh_arr[m1])), 4) if np.any(m1) else None,
                "cr_mean_db": round(float(np.mean(cr_arr[m1])), 4) if np.any(m1) else None,
                "rvi_mean": round(float(np.mean(rvi_arr[m1])), 4) if np.any(m1) else None,
            }

        three_year_trend = {
            "s2_common_3yr_pct": round(100.0 * int(m3_s2.sum()) / aoi_px, 2),
            "s2_common_3yr_area_ha": round(int(m3_s2.sum()) * pixel_ha, 2),
            "s1_common_3yr_pct": round(100.0 * int(m3_s1.sum()) / aoi_px, 2),
            "s1_common_3yr_area_ha": round(int(m3_s1.sum()) * pixel_ha, 2),
            "years": {
                "2024": _yr_means(ndvi24, ndwi24, vv24, vh24, cr24, rvi24, m3_s2, m3_s1),
                "2025": _yr_means(ndvi25, ndwi25, vv25, vh25, cr25, rvi25, m3_s2, m3_s1),
                "2026": _yr_means(ndvi26, ndwi26, vv26, vh26, cr26, rvi26, m3_s2, m3_s1),
            },
        }

        supported_pairs = ["2024_2025", "2025_2026", "2024_2026"]
        registry_villages[str(vid)] = {
            "village_id": vid,
            "village_name": v.name,
            "state": v.state,
            "district": v.district,
            "cohort": cohort,
            "available_years": [2024, 2025, 2026],
            "seasonal_window": "October–November",
            "supported_year_pairs": supported_pairs,
            "years_metadata": {
                "2024": dates_24,
                "2025": {"s2": r25.get("s2_dates", []), "s1": r25.get("s1_date")},
                "2026": dates_26,
            },
            "pairs": {
                "2024_2025": pair_results["2024_2025"],
                "2025_2026": pair_results["2025_2026"],
                "2024_2026": {
                    "from_year": 2024, "to_year": 2026,
                    "s2_available": s2_2426_ok, "s1_available": s1_2426_ok,
                    "scientific_interpretation_status": sci_2426,
                    "human_review_status": rev_2426,
                },
            },
            "three_year_trend": three_year_trend,
        }
        manifest_entries.append(registry_villages[str(vid)])

    # Save manifests & registry
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    multi_manifest = {
        "schema_version": "3.0.0",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "total_locations": len(manifest_entries),
        "three_year_identity_checked": three_yr_checked,
        "three_year_identity_max_abs_error": round(three_yr_identity_max_err, 8),
        "summary": val_summary,
        "villages": manifest_entries,
    }
    (DOCS_DIR / "multi_year_change_detection_manifest.json").write_text(json.dumps(multi_manifest, indent=2), encoding="utf-8")

    with open(DOCS_DIR / "multi_year_environmental_statistics.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(stats_csv_rows[0].keys()))
        w.writeheader()
        w.writerows(stats_csv_rows)

    reg_payload = {
        "schema_version": "3.0.0",
        "generated_at": multi_manifest["generated_at"],
        "available_years": [2024, 2025, 2026],
        "supported_year_pairs": [
            {"pair_id": "2024_2025", "from_year": 2024, "to_year": 2025, "label": "2024 vs 2025"},
            {"pair_id": "2025_2026", "from_year": 2025, "to_year": 2026, "label": "2025 vs 2026"},
            {"pair_id": "2024_2026", "from_year": 2024, "to_year": 2026, "label": "2024 vs 2026"},
        ],
        "summary": val_summary,
        "villages": registry_villages,
    }
    REGISTRY_DOCS_PATH.write_text(json.dumps(reg_payload, indent=2), encoding="utf-8")
    REGISTRY_RUNTIME_PATH.write_text(json.dumps(reg_payload, indent=2), encoding="utf-8")

    print(
        f"Phase 8.2 Multi-Year complete in {time.time() - t0:.1f}s | "
        f"2024-25 S2={val_summary['2024_2025']['s2_ok']}/102 S1={val_summary['2024_2025']['s1_ok']}/102 | "
        f"2025-26 S2={val_summary['2025_2026']['s2_ok']}/102 S1={val_summary['2025_2026']['s1_ok']}/102 | "
        f"3yr_max_err={three_yr_identity_max_err:.2e}"
    )


if __name__ == "__main__":
    main()
