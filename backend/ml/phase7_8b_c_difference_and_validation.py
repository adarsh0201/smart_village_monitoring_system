"""
Phase 7.8B & 7.8C — Environmental Difference Generation and Scientific Validation
for the 82 Newly Registered Administrative Villages.

Generates isolated float32 GeoTIFFs (nodata=-9999.0) under:
  backend/media/satellite/change_detection_v2/village_<id>/{s2_2024_2026,s1_2024_2026}/

Layers:
  - s2_2024_2026: delta_ndvi.tif, delta_ndwi.tif (only if s2_ready >= 90%)
  - s1_2024_2026: delta_vv_db.tif, delta_vh_db.tif, delta_cr_db.tif, delta_rvi.tif (only if s1_ready >= 99%)

All area distributions are computed in EPSG:6933 equal-area projection.
All new human review records remain UNREVIEWED.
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
import shapely
import shapely.geometry

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from villages.models import Village

DOCS_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_8"
ACQ_MANIFEST_PATH = DOCS_DIR / "expanded_temporal_acquisition_manifest.json"
CD_MANIFEST_PATH = DOCS_DIR / "expanded_change_detection_manifest.json"
STATS_CSV_PATH = DOCS_DIR / "village_environmental_change_statistics.csv"
VAL_CSV_PATH = DOCS_DIR / "scientific_validation_results.csv"
ACQ_REPORT_PATH = DOCS_DIR / "phase7_8a_temporal_acquisition_report.md"

V2_OUT_ROOT = BACKEND_DIR / "media" / "satellite" / "change_detection_v2"
NODATA = -9999.0


def atomic_write_delta_tif(path: Path, arr: np.ndarray, profile: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.tif")
    prof = dict(profile)
    prof.update({"count": 1, "dtype": "float32", "nodata": NODATA, "compress": "deflate"})
    with rasterio.open(tmp, "w", **prof) as dst:
        dst.write(arr.astype(np.float32), 1)
    os.replace(tmp, path)


def lag1_spatial_coherence(arr: np.ndarray, valid_mask: np.ndarray) -> Optional[float]:
    m = valid_mask[:-1, :] & valid_mask[1:, :]
    if int(m.sum()) < 20:
        return None
    a = arr[:-1, :][m].astype(np.float64)
    b = arr[1:, :][m].astype(np.float64)
    if np.std(a) < 1e-9 or np.std(b) < 1e-9:
        return None
    return round(float(np.corrcoef(a, b)[0, 1]), 4)


def compute_layer_stats(
    arr: np.ndarray,
    valid_mask: np.ndarray,
    pixel_area_ha: float,
    neutral_band: float,
) -> Dict[str, Any]:
    vals = arr[valid_mask].astype(np.float64)
    if vals.size == 0:
        return {}
    dec_px = int((vals < -neutral_band).sum())
    neu_px = int(((vals >= -neutral_band) & (vals <= neutral_band)).sum())
    inc_px = int((vals > neutral_band).sum())
    tot = int(vals.size)
    return {
        "valid_px": tot,
        "valid_area_ha": round(tot * pixel_area_ha, 2),
        "mean": round(float(np.mean(vals)), 5),
        "median": round(float(np.median(vals)), 5),
        "std": round(float(np.std(vals)), 5),
        "p05": round(float(np.percentile(vals, 5)), 5),
        "p25": round(float(np.percentile(vals, 25)), 5),
        "p75": round(float(np.percentile(vals, 75)), 5),
        "p95": round(float(np.percentile(vals, 95)), 5),
        "decrease_pct": round(100.0 * dec_px / tot, 2),
        "near_zero_pct": round(100.0 * neu_px / tot, 2),
        "increase_pct": round(100.0 * inc_px / tot, 2),
        "decrease_area_ha": round(dec_px * pixel_area_ha, 2),
        "near_zero_area_ha": round(neu_px * pixel_area_ha, 2),
        "increase_area_ha": round(inc_px * pixel_area_ha, 2),
        "spatial_coherence": lag1_spatial_coherence(arr, valid_mask),
    }


def compute_rvi_from_db(vv_db: np.ndarray, vh_db: np.ndarray) -> np.ndarray:
    vv_lin = np.power(10.0, vv_db.astype(np.float64) / 10.0)
    vh_lin = np.power(10.0, vh_db.astype(np.float64) / 10.0)
    denom = vv_lin + vh_lin
    with np.errstate(all="ignore"):
        rvi = np.where((denom > 0) & np.isfinite(vv_db) & np.isfinite(vh_db), (4.0 * vh_lin) / denom, np.nan)
    return rvi.astype(np.float32)


def parse_date_safe(s: Optional[str]) -> Optional[datetime.date]:
    if not s:
        return None
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def write_phase7_8a_report(acq_manifest: Dict[str, Any]) -> None:
    rows = acq_manifest["villages"]
    s2_ok = sum(1 for r in rows if r["s2_ready"])
    s1_ok = sum(1 for r in rows if r["s1_ready"])
    both_ok = sum(1 for r in rows if r["s2_ready"] and r["s1_ready"])
    s1_orbit_match = sum(1 for r in rows if r.get("s1_orbit_match"))
    s2_excluded = [r for r in rows if not r["s2_ready"]]
    s1_excluded = [r for r in rows if not r["s1_ready"]]

    lines = [
        "# Phase 7.8A — Expanded Temporal Input Reuse and Acquisition Report",
        "",
        f"**Generated:** {acq_manifest['generated_at']}  ",
        f"**Total Newly Registered Administrative Villages:** `{len(rows)}`  ",
        f"**Sentinel-2 Ready (`>= 90%` AOI valid overlap):** `{s2_ok}/{len(rows)}`  ",
        f"**Sentinel-1 Ready (`>= 99%` AOI valid overlap):** `{s1_ok}/{len(rows)}`  ",
        f"**Complete Both-Sensor Ready:** `{both_ok}/{len(rows)}`  ",
        f"**Sentinel-1 Same-Orbit Match:** `{s1_orbit_match}/{len(rows)}`",
        "",
        "## Methodology",
        "- **Baseline (T1):** October–November 2024 (`s2/` and `s1/` under `monitoring_100_villages/` reused where AOI coverage met Phase 4 gates; remediated into `change_detection_v2_inputs/` otherwise).",
        "- **Comparison (T2):** October–November 2026 (`seasons/post_monsoon/` reused where AOI coverage met Phase 4 gates; remediated into `change_detection_v2_inputs/` otherwise).",
        "- **Preservation:** All existing 20 pilot rasters and `monitoring_100_villages/` files were preserved unmodified.",
        "",
        "## Sensor Exclusions (Gate Failures)",
        "",
        "### Sentinel-2 (`< 90.0%` Valid AOI Overlap)",
    ]
    if s2_excluded:
        for r in s2_excluded:
            lines.append(f"- **ID {r['village_id']} ({r['village_name']}, {r['state']}):** `s2_common_cov_pct = {r['s2_common_cov_pct']}%` (2024: `{r['s2_2024_cov_pct']}%`, 2026: `{r['s2_2026_cov_pct']}%`). Excluded with reason.")
    else:
        lines.append("- None.")
    lines += ["", "### Sentinel-1 (`< 99.0%` Valid AOI Overlap)"]
    if s1_excluded:
        for r in s1_excluded:
            lines.append(f"- **ID {r['village_id']} ({r['village_name']}, {r['state']}):** `s1_common_cov_pct = {r['s1_common_cov_pct']}%` (2024: `{r['s1_2024_cov_pct']}%`, 2026: `{r['s1_2026_cov_pct']}%`). Excluded with reason.")
    else:
        lines.append("- None.")

    ACQ_REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    t0 = time.time()
    acq_manifest = json.loads(ACQ_MANIFEST_PATH.read_text(encoding="utf-8"))
    write_phase7_8a_report(acq_manifest)

    villages_by_id = {v.id: v for v in Village.objects.filter(id__gt=36)}
    cd_villages: List[Dict[str, Any]] = []
    stats_rows: List[Dict[str, Any]] = []
    val_rows: List[Dict[str, Any]] = []

    for rec in acq_manifest["villages"]:
        vid = int(rec["village_id"])
        v = villages_by_id[vid]

        poly_4326 = shapely.geometry.shape(json.loads(v.boundary.geojson))
        tx_6933 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)
        poly_6933 = shapely.transform(poly_4326, lambda c: list(zip(*tx_6933.transform(c[:, 0], c[:, 1]))))
        aoi_area_ha = float(poly_6933.area) / 10000.0

        s2_24_dir = REPO_ROOT / rec["s2_2024_dir"]
        s2_26_dir = REPO_ROOT / rec["s2_2026_dir"]
        s1_24_dir = REPO_ROOT / rec["s1_2024_dir"]
        s1_26_dir = REPO_ROOT / rec["s1_2026_dir"]

        with rasterio.open(s2_24_dir / "NDVI.tif") as ref_ds:
            ref_shape = ref_ds.shape
            ref_transform = ref_ds.transform
            ref_crs = str(ref_ds.crs)
            ref_profile = dict(ref_ds.profile)

        tx_utm = pyproj.Transformer.from_crs("EPSG:4326", ref_crs, always_xy=True)
        poly_utm = shapely.transform(poly_4326, lambda c: list(zip(*tx_utm.transform(c[:, 0], c[:, 1]))))
        aoi_mask = ~geometry_mask([shapely.geometry.mapping(poly_utm)], out_shape=ref_shape, transform=ref_transform, all_touched=False)
        aoi_px = int(aoi_mask.sum())
        pixel_area_ha = aoi_area_ha / max(1, aoi_px)

        out_base = V2_OUT_ROOT / f"village_{vid}"
        layer_stats: Dict[str, Any] = {}
        crs_ok = True
        alignment_ok = True

        # --- S2 Difference Generation ---
        s2_ok = bool(rec["s2_ready"])
        s2_exclusion = None if s2_ok else f"EXCLUDED_WITH_REASON: Optical valid overlap {rec['s2_common_cov_pct']}% < 90.0% gate."
        if s2_ok:
            with rasterio.open(s2_24_dir / "NDVI.tif") as d24, rasterio.open(s2_26_dir / "NDVI.tif") as d26, \
                 rasterio.open(s2_24_dir / "NDWI.tif") as w24, rasterio.open(s2_26_dir / "NDWI.tif") as w26:
                if str(d24.crs) != ref_crs or str(d26.crs) != ref_crs or d24.shape != ref_shape or d26.shape != ref_shape:
                    crs_ok = False
                    alignment_ok = False
                ndvi24, ndvi26 = d24.read(1), d26.read(1)
                ndwi24, ndwi26 = w24.read(1), w26.read(1)

            v_ndvi = np.isfinite(ndvi24) & np.isfinite(ndvi26) & aoi_mask
            v_ndwi = np.isfinite(ndwi24) & np.isfinite(ndwi26) & aoi_mask
            d_ndvi = np.where(v_ndvi, ndvi26 - ndvi24, NODATA).astype(np.float32)
            d_ndwi = np.where(v_ndwi, ndwi26 - ndwi24, NODATA).astype(np.float32)

            atomic_write_delta_tif(out_base / "s2_2024_2026" / "delta_ndvi.tif", d_ndvi, ref_profile)
            atomic_write_delta_tif(out_base / "s2_2024_2026" / "delta_ndwi.tif", d_ndwi, ref_profile)

            layer_stats["delta_ndvi"] = compute_layer_stats(d_ndvi, v_ndvi, pixel_area_ha, neutral_band=0.05)
            layer_stats["delta_ndwi"] = compute_layer_stats(d_ndwi, v_ndwi, pixel_area_ha, neutral_band=0.05)

        # --- S1 Difference Generation ---
        s1_ok = bool(rec["s1_ready"])
        s1_exclusion = None if s1_ok else f"EXCLUDED_WITH_REASON: Sentinel-1 valid overlap {rec['s1_common_cov_pct']}% < 99.0% gate."
        if s1_ok:
            with rasterio.open(s1_24_dir / "VV_db.tif") as vv24_ds, rasterio.open(s1_26_dir / "VV_db.tif") as vv26_ds, \
                 rasterio.open(s1_24_dir / "VH_db.tif") as vh24_ds, rasterio.open(s1_26_dir / "VH_db.tif") as vh26_ds:
                if str(vv24_ds.crs) != ref_crs or str(vv26_ds.crs) != ref_crs or vv24_ds.shape != ref_shape or vv26_ds.shape != ref_shape:
                    crs_ok = False
                    alignment_ok = False
                vv24, vv26 = vv24_ds.read(1), vv26_ds.read(1)
                vh24, vh26 = vh24_ds.read(1), vh26_ds.read(1)

            cr24 = vh24 - vv24
            cr26 = vh26 - vv26
            rvi24 = compute_rvi_from_db(vv24, vh24)
            rvi26 = compute_rvi_from_db(vv26, vh26)

            v_s1 = np.isfinite(vv24) & np.isfinite(vv26) & np.isfinite(vh24) & np.isfinite(vh26) & aoi_mask
            v_rvi = v_s1 & np.isfinite(rvi24) & np.isfinite(rvi26)

            d_vv = np.where(v_s1, vv26 - vv24, NODATA).astype(np.float32)
            d_vh = np.where(v_s1, vh26 - vh24, NODATA).astype(np.float32)
            d_cr = np.where(v_s1, cr26 - cr24, NODATA).astype(np.float32)
            d_rvi = np.where(v_rvi, rvi26 - rvi24, NODATA).astype(np.float32)

            atomic_write_delta_tif(out_base / "s1_2024_2026" / "delta_vv_db.tif", d_vv, ref_profile)
            atomic_write_delta_tif(out_base / "s1_2024_2026" / "delta_vh_db.tif", d_vh, ref_profile)
            atomic_write_delta_tif(out_base / "s1_2024_2026" / "delta_cr_db.tif", d_cr, ref_profile)
            atomic_write_delta_tif(out_base / "s1_2024_2026" / "delta_rvi.tif", d_rvi, ref_profile)

            layer_stats["delta_vv_db"] = compute_layer_stats(d_vv, v_s1, pixel_area_ha, neutral_band=1.0)
            layer_stats["delta_vh_db"] = compute_layer_stats(d_vh, v_s1, pixel_area_ha, neutral_band=1.0)
            layer_stats["delta_cr_db"] = compute_layer_stats(d_cr, v_s1, pixel_area_ha, neutral_band=1.0)
            layer_stats["delta_rvi"] = compute_layer_stats(d_rvi, v_rvi, pixel_area_ha, neutral_band=0.10)

        # --- Phase 7.8C Scientific Assessment ---
        d_s2_24 = parse_date_safe(rec["s2_2024_dates"][0] if rec["s2_2024_dates"] else None)
        d_s2_26 = parse_date_safe(rec["s2_2026_dates"][-1] if rec["s2_2026_dates"] else None)
        s2_day_offset = abs((d_s2_26.replace(year=2024) - d_s2_24).days) if (d_s2_24 and d_s2_26) else None
        d_s1_24 = parse_date_safe(rec.get("s1_2024_date"))
        d_s1_26 = parse_date_safe(rec.get("s1_2026_date"))
        s1_day_offset = abs((d_s1_26.replace(year=2024) - d_s1_24).days) if (d_s1_24 and d_s1_26) else None

        coh_ndvi = layer_stats.get("delta_ndvi", {}).get("spatial_coherence")
        coh_vv = layer_stats.get("delta_vv_db", {}).get("spatial_coherence")

        notes = []
        if not s2_ok:
            notes.append(s2_exclusion)
        if not s1_ok:
            notes.append(s1_exclusion)
        if s1_ok and not rec.get("s1_orbit_match"):
            notes.append(f"SAR orbit difference (2024 orbit={rec.get('s1_2024_orbit')} vs 2026 orbit={rec.get('s1_2026_orbit')}).")
        if s2_day_offset is not None and s2_day_offset > 21:
            notes.append(f"Intra-window optical seasonal offset ({s2_day_offset} days).")
        if s2_ok and len(rec.get("s2_2026_dates", [])) > 1:
            notes.append("2026 optical baseline uses multi-scene SCL-masked median composite.")

        if not s2_ok and not s1_ok:
            sci_status = "INSUFFICIENT_EVIDENCE"
        elif s2_ok and s1_ok and rec.get("s1_orbit_match") and (s2_day_offset is None or s2_day_offset <= 21) and (coh_ndvi is None or coh_ndvi >= 0.45):
            sci_status = "CREDIBLE_PATTERN"
        else:
            sci_status = "CONDITIONAL_PATTERN"

        tech_s2 = "PASS" if s2_ok else "EXCLUDED"
        tech_s1 = "PASS" if s1_ok else "EXCLUDED"

        cd_entry = {
            "village_id": vid,
            "village_name": v.name,
            "state": v.state,
            "district": v.district,
            "cohort": "expanded_monitoring_100",
            "crs": ref_crs,
            "aoi_pixels": aoi_px,
            "aoi_area_ha_6933": round(aoi_area_ha, 2),
            "s2_available": s2_ok,
            "s1_available": s1_ok,
            "s2_exclusion_reason": s2_exclusion,
            "s1_exclusion_reason": s1_exclusion,
            "s2_coverage_pct": rec["s2_common_cov_pct"],
            "s1_coverage_pct": rec["s1_common_cov_pct"],
            "s2_2024_dates": rec["s2_2024_dates"],
            "s2_2026_dates": rec["s2_2026_dates"],
            "s1_2024_date": rec.get("s1_2024_date"),
            "s1_2026_date": rec.get("s1_2026_date"),
            "s1_2024_orbit": rec.get("s1_2024_orbit"),
            "s1_2026_orbit": rec.get("s1_2026_orbit"),
            "s1_orbit_match": rec.get("s1_orbit_match"),
            "s2_seasonal_offset_days": s2_day_offset,
            "s1_seasonal_offset_days": s1_day_offset,
            "technical_s2_status": tech_s2,
            "technical_s1_status": tech_s1,
            "scientific_interpretation_status": sci_status,
            "human_review_status": "UNREVIEWED",
            "caveats": notes,
            "layers": layer_stats,
        }
        cd_villages.append(cd_entry)

        # Stats CSV row
        ndvi_s = layer_stats.get("delta_ndvi", {})
        ndwi_s = layer_stats.get("delta_ndwi", {})
        vv_s = layer_stats.get("delta_vv_db", {})
        vh_s = layer_stats.get("delta_vh_db", {})
        cr_s = layer_stats.get("delta_cr_db", {})
        rvi_s = layer_stats.get("delta_rvi", {})
        stats_rows.append({
            "village_id": vid,
            "village_name": v.name,
            "state": v.state,
            "district": v.district,
            "aoi_area_ha_6933": round(aoi_area_ha, 2),
            "s2_available": s2_ok,
            "s2_coverage_pct": rec["s2_common_cov_pct"],
            "s1_available": s1_ok,
            "s1_coverage_pct": rec["s1_common_cov_pct"],
            "delta_ndvi_mean": ndvi_s.get("mean"),
            "delta_ndvi_median": ndvi_s.get("median"),
            "delta_ndvi_std": ndvi_s.get("std"),
            "delta_ndvi_p05": ndvi_s.get("p05"),
            "delta_ndvi_p95": ndvi_s.get("p95"),
            "delta_ndvi_dec_pct": ndvi_s.get("decrease_pct"),
            "delta_ndvi_neu_pct": ndvi_s.get("near_zero_pct"),
            "delta_ndvi_inc_pct": ndvi_s.get("increase_pct"),
            "delta_ndwi_mean": ndwi_s.get("mean"),
            "delta_ndwi_median": ndwi_s.get("median"),
            "delta_ndwi_std": ndwi_s.get("std"),
            "delta_vv_mean_db": vv_s.get("mean"),
            "delta_vv_median_db": vv_s.get("median"),
            "delta_vv_std_db": vv_s.get("std"),
            "delta_vh_mean_db": vh_s.get("mean"),
            "delta_vh_median_db": vh_s.get("median"),
            "delta_cr_mean_db": cr_s.get("mean"),
            "delta_rvi_mean": rvi_s.get("mean"),
            "s2_2024_dates": ";".join(rec["s2_2024_dates"]),
            "s2_2026_dates": ";".join(rec["s2_2026_dates"]),
            "s1_2024_date": rec.get("s1_2024_date"),
            "s1_2026_date": rec.get("s1_2026_date"),
        })

        val_rows.append({
            "village_id": vid,
            "village_name": v.name,
            "state": v.state,
            "crs": ref_crs,
            "crs_consistent": crs_ok,
            "raster_aligned": alignment_ok,
            "s2_coverage_pct": rec["s2_common_cov_pct"],
            "s1_coverage_pct": rec["s1_common_cov_pct"],
            "technical_s2_status": tech_s2,
            "technical_s1_status": tech_s1,
            "s1_orbit_match": rec.get("s1_orbit_match"),
            "delta_ndvi_coherence": coh_ndvi,
            "delta_vv_coherence": coh_vv,
            "s2_seasonal_offset_days": s2_day_offset,
            "scientific_interpretation_status": sci_status,
            "human_review_status": "UNREVIEWED",
            "notes": " | ".join(notes),
        })

    manifest = {
        "schema_version": "2.0.0",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "cohort": "expanded_monitoring_100",
        "comparison_design": "October–November 2024 vs October–November 2026 (2026 minus 2024)",
        "total_villages": len(cd_villages),
        "s2_available_count": sum(1 for x in cd_villages if x["s2_available"]),
        "s1_available_count": sum(1 for x in cd_villages if x["s1_available"]),
        "complete_both_count": sum(1 for x in cd_villages if x["s2_available"] and x["s1_available"]),
        "credible_count": sum(1 for x in cd_villages if x["scientific_interpretation_status"] == "CREDIBLE_PATTERN"),
        "conditional_count": sum(1 for x in cd_villages if x["scientific_interpretation_status"] == "CONDITIONAL_PATTERN"),
        "insufficient_count": sum(1 for x in cd_villages if x["scientific_interpretation_status"] == "INSUFFICIENT_EVIDENCE"),
        "villages": cd_villages,
    }
    CD_MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    with open(STATS_CSV_PATH, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(stats_rows[0].keys()))
        w.writeheader()
        w.writerows(stats_rows)

    with open(VAL_CSV_PATH, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(val_rows[0].keys()))
        w.writeheader()
        w.writerows(val_rows)

    print(
        f"Phase 7.8B+C complete in {time.time()-t0:.1f}s: "
        f"S2={manifest['s2_available_count']}/82, S1={manifest['s1_available_count']}/82, "
        f"BOTH={manifest['complete_both_count']}/82, "
        f"CREDIBLE={manifest['credible_count']}, CONDITIONAL={manifest['conditional_count']}, "
        f"INSUFFICIENT={manifest['insufficient_count']}"
    )


if __name__ == "__main__":
    main()
