"""
Phase 7.7A Stage 3 — Reconcile Existing 20 Pilot Villages Against Survey of India NWDP Boundaries.

Read-only: does NOT modify PostGIS villages or replace any existing boundaries.
Outputs:
  docs/phase7_verification/phase7_7a/existing_20_village_boundary_reconciliation.csv
"""
from __future__ import annotations

import json
import os
import sys
from difflib import SequenceMatcher
from pathlib import Path

import django
import pyproj
import rasterio
import shapely.geometry
from shapely.ops import transform as shapely_transform
from shapely.validation import make_valid

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.evaluate_models import find_village_raster_assets
from ml.experiments.phase5.run_phase5_2b import write_csv
from villages.models import Village

NWDP_DIR = BACKEND_DIR / "media" / "authoritative_village_boundaries" / "nwdp"
OUT_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7a"

TX_4326_TO_7755 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:7755", always_xy=True).transform
TX_7755_TO_6933 = pyproj.Transformer.from_crs("EPSG:7755", "EPSG:6933", always_xy=True).transform
TX_4326_TO_6933 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True).transform


def norm_name(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def name_sim(a: str, b: str) -> float:
    return SequenceMatcher(None, norm_name(a), norm_name(b)).ratio()


def load_state_features(slug: str):
    s_dir = NWDP_DIR / slug
    gj_path = (sorted(s_dir.glob("*.geojson")) + sorted(s_dir.glob("*.GeoJSON")) + sorted(s_dir.glob("*.json")))[0]
    data = json.loads(gj_path.read_text(encoding="utf-8"))
    out = []
    for feat in data.get("features", []):
        geom = feat.get("geometry")
        if not geom:
            continue
        shp = shapely.geometry.shape(geom)
        if not shp.is_valid:
            shp = make_valid(shp)
        out.append((shp, shp.bounds, feat.get("properties") or {}))
    return out


def raster_footprint_6933(raster_path: Path):
    with rasterio.open(raster_path) as ds:
        b = ds.bounds
        box = shapely.geometry.box(b.left, b.bottom, b.right, b.top)
        tx = pyproj.Transformer.from_crs(ds.crs, "EPSG:6933", always_xy=True).transform
        return shapely_transform(tx, box)


def main() -> None:
    rj_feats = load_state_features("rajasthan")
    up_feats = load_state_features("uttar_pradesh")

    rows = []
    for v in Village.objects.all().order_by("id"):
        feats = rj_feats if v.state.lower() == "rajasthan" else up_feats
        pt_4326 = shapely.geometry.Point(v.longitude, v.latitude)
        pt_7755 = shapely_transform(TX_4326_TO_7755, pt_4326)
        orig_4326 = shapely.geometry.shape(json.loads(v.boundary.geojson))
        if not orig_4326.is_valid:
            orig_4326 = make_valid(orig_4326)
        orig_7755 = shapely_transform(TX_4326_TO_7755, orig_4326)
        orig_6933 = shapely_transform(TX_4326_TO_6933, orig_4326)
        orig_ha = orig_6933.area / 10000.0
        ob = orig_7755.bounds

        # Candidate search via bbox intersection or point containment or exact name+district
        cands = []
        for shp, (minx, miny, maxx, maxy), props in feats:
            bbox_hit = not (maxx < ob[0] or minx > ob[2] or maxy < ob[1] or miny > ob[3])
            pt_hit = minx <= pt_7755.x <= maxx and miny <= pt_7755.y <= maxy
            v_sim = name_sim(v.name, props.get("village", ""))
            d_sim = name_sim(v.district, props.get("district", ""))
            if bbox_hit or pt_hit or (v_sim >= 0.85 and d_sim >= 0.75):
                inter = orig_7755.intersection(shp).area if bbox_hit else 0.0
                contains_pt = shp.contains(pt_7755)
                score = (2.0 if contains_pt else 0.0) + (inter / max(orig_7755.area, 1.0)) + v_sim + 0.5 * d_sim
                cands.append((score, contains_pt, v_sim, d_sim, shp, props))

        cands.sort(key=lambda x: x[0], reverse=True)
        best = cands[0] if cands else None

        if best is None or (not best[1] and best[2] < 0.75 and orig_7755.intersection(best[4]).area == 0):
            rows.append({
                "village_id": v.id,
                "existing_name": v.name,
                "district": v.district,
                "state": v.state,
                "matched_vlcode": "",
                "matched_village": "",
                "matched_district": "",
                "matched_subdistrict": "",
                "match_confidence": "UNRESOLVED",
                "orig_area_ha": round(orig_ha, 2),
                "auth_area_ha": "",
                "intersection_ha": "",
                "boundary_iou": "",
                "area_diff_ha": "",
                "existing_raster_cov_pct": "",
                "imagery_requirement": "UNRESOLVED_BOUNDARY",
            })
            continue

        _, contains_pt, v_sim, d_sim, auth_7755, props = best
        auth_6933 = shapely_transform(TX_7755_TO_6933, auth_7755)
        auth_ha = auth_6933.area / 10000.0
        inter_ha = orig_6933.intersection(auth_6933).area / 10000.0
        union_ha = orig_6933.union(auth_6933).area / 10000.0
        iou = inter_ha / max(union_ha, 1e-6)

        if v_sim >= 0.85 and (iou >= 0.5 or contains_pt):
            conf = "HIGH_EXACT_MATCH"
        elif iou >= 0.3 or (contains_pt and v_sim >= 0.5):
            conf = "MEDIUM_GEOM_MATCH"
        elif v_sim >= 0.85 and d_sim >= 0.75:
            conf = "LOW_NAME_ONLY_OFFSET"
        else:
            conf = "UNRESOLVED"

        # Check existing satellite raster coverage of authoritative polygon
        assets = find_village_raster_assets(v, require_optical=False)
        cov_pct = 0.0
        if "ndvi" in assets:
            fp_6933 = raster_footprint_6933(Path(assets["ndvi"]))
            cov_pct = min(100.0, 100.0 * (auth_6933.intersection(fp_6933).area / max(auth_6933.area, 1e-6)))

        img_req = "FULL_REUSE_POSSIBLE" if cov_pct >= 99.0 else ("PARTIAL_REUSE_POSSIBLE" if cov_pct >= 50.0 else "NEW_ACQUISITION_REQUIRED")

        rows.append({
            "village_id": v.id,
            "existing_name": v.name,
            "district": v.district,
            "state": v.state,
            "matched_vlcode": props.get("vlcode", ""),
            "matched_village": props.get("village", ""),
            "matched_district": props.get("district", ""),
            "matched_subdistrict": props.get("subdistric", ""),
            "match_confidence": conf,
            "orig_area_ha": round(orig_ha, 2),
            "auth_area_ha": round(auth_ha, 2),
            "intersection_ha": round(inter_ha, 2),
            "boundary_iou": round(iou, 4),
            "area_diff_ha": round(auth_ha - orig_ha, 2),
            "existing_raster_cov_pct": round(cov_pct, 2),
            "imagery_requirement": img_req,
        })
        print(f"[{v.id}] {v.name} -> {props.get('village')} ({props.get('vlcode')}) | conf={conf} | IoU={iou:.3f} | auth={auth_ha:.1f}ha | cov={cov_pct:.1f}%")

    write_csv(OUT_DIR / "existing_20_village_boundary_reconciliation.csv", list(rows[0].keys()), rows)
    print("Saved", OUT_DIR / "existing_20_village_boundary_reconciliation.csv")


if __name__ == "__main__":
    main()
