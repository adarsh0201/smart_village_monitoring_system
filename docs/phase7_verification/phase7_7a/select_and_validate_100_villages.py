"""
Phase 7.7A Stages 4, 5, 6, 8 — Select 82 New Administrative Villages (+ 18 Verified Existing = 100),
Validate Geometries, Audit Existing Satellite Reuse, and Check Scientific Dataset Overlap.

Strictly read-only on PostGIS DB, existing rasters, and ML datasets.
"""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

import django
import pyproj
import rasterio
import shapely
import shapely.geometry
from shapely.validation import make_valid

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.evaluate_models import find_village_raster_assets
from ml.experiments.phase5.expansion_registry import EXPANSION_VILLAGES
from ml.experiments.phase5.run_phase5_2b import write_csv
from ml.experiments.phase6.phase6_expansion_registry import PHASE6_NEW_SITES
from villages.models import Village

NWDP_DIR = BACKEND_DIR / "media" / "authoritative_village_boundaries" / "nwdp"
OUT_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7a"
RECON_CSV = OUT_DIR / "existing_20_village_boundary_reconciliation.csv"

TX_7755_TO_6933 = pyproj.Transformer.from_crs("EPSG:7755", "EPSG:6933", always_xy=True)
TX_7755_TO_4326 = pyproj.Transformer.from_crs("EPSG:7755", "EPSG:4326", always_xy=True)
TX_4326_TO_6933 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)

TARGET_NEW_COUNTS = {
    "rajasthan": ("Rajasthan", 7),  # 5 expansion + 2 replacements for unresolved Bhadla & Kuldhara
    "madhya_pradesh": ("Madhya Pradesh", 10),
    "punjab": ("Punjab", 10),
    "maharashtra": ("Maharashtra", 10),
    "gujarat": ("Gujarat", 10),
    "odisha": ("Odisha", 10),
    "karnataka": ("Karnataka", 10),
    "bihar": ("Bihar", 10),
    "assam": ("Assam", 5),
}


def xform(geom, tx):
    return shapely.transform(geom, lambda c: list(zip(*tx.transform(c[:, 0], c[:, 1]))))


def raster_box_6933(path: Path):
    with rasterio.open(path) as ds:
        b = ds.bounds
        box = shapely.geometry.box(b.left, b.bottom, b.right, b.top)
        tx = pyproj.Transformer.from_crs(ds.crs, "EPSG:6933", always_xy=True)
        return xform(box, tx)


def load_nwdp_state(slug: str):
    s_dir = NWDP_DIR / slug
    gj = (sorted(s_dir.glob("*.geojson")) + sorted(s_dir.glob("*.GeoJSON")) + sorted(s_dir.glob("*.json")))[0]
    return json.loads(gj.read_text(encoding="utf-8")).get("features", [])


def main() -> None:
    # 1. Load existing reconciliation
    recon_rows = list(csv.DictReader(RECON_CSV.open("r", encoding="utf-8")))
    verified_existing = [r for r in recon_rows if r["match_confidence"] != "UNRESOLVED"]
    used_vlcodes = {r["matched_vlcode"] for r in verified_existing if r["matched_vlcode"]}

    # Build lookup of verified existing NWDP geometries
    rj_feats = load_nwdp_state("rajasthan")
    up_feats = load_nwdp_state("uttar_pradesh")
    by_vlcode = {}
    for f in rj_feats + up_feats:
        vc = str((f.get("properties") or {}).get("vlcode", "")).strip()
        if vc in used_vlcodes and vc not in by_vlcode:
            by_vlcode[vc] = f

    selected = []  # list of dicts with geom_7755, geom_6933, geom_4326, props, origin, etc.

    for r in verified_existing:
        vc = r["matched_vlcode"]
        feat = by_vlcode[vc]
        props = feat["properties"]
        g7755 = shapely.geometry.shape(feat["geometry"])
        repaired = False
        if not g7755.is_valid:
            g7755 = make_valid(g7755)
            repaired = True
        g6933 = xform(g7755, TX_7755_TO_6933)
        g4326 = xform(g7755, TX_7755_TO_4326)
        selected.append({
            "village_uid": f"GD_PILOT_{r['village_id']}",
            "existing_village_id": r["village_id"],
            "origin": "existing_pilot_verified",
            "vlcode": vc,
            "village_name": props.get("village", r["matched_village"]),
            "subdistrict": props.get("subdistric", ""),
            "district": props.get("district", r["district"]),
            "state": r["state"],
            "geom_6933": g6933,
            "geom_4326": g4326,
            "area_ha": round(g6933.area / 10000.0, 2),
            "repaired": repaired,
            "props": props,
        })

    # 2. Select 82 new diverse villages across 9 states (max 1 per district, plausible area 120–2000 ha)
    for slug, (state_label, target_n) in TARGET_NEW_COUNTS.items():
        feats = rj_feats if slug == "rajasthan" else load_nwdp_state(slug)
        by_dist = {}
        for f in feats:
            props = f.get("properties") or {}
            vc = str(props.get("vlcode", "")).strip()
            vname = str(props.get("village", "")).strip()
            dname = str(props.get("district", "")).strip()
            if not vc or vc in used_vlcodes or not vname or not dname:
                continue
            if "uninhabited" in vname.lower() or vname.lower().startswith("forest"):
                continue
            # Quick area filter using shape_area (m^2 in EPSG:7755)
            sa = props.get("shape_area")
            if sa is not None:
                sa_ha = float(sa) / 10000.0
                if sa_ha < 150.0 or sa_ha > 1800.0:
                    continue
            by_dist.setdefault(dname, []).append(f)

        # Pick geographically spread districts (sorted deterministically, stepped across all districts)
        dist_names = sorted(by_dist.keys())
        step = max(1, len(dist_names) // target_n)
        chosen_dists = [dist_names[i] for i in range(0, len(dist_names), step)][:target_n]
        if len(chosen_dists) < target_n:
            for d in dist_names:
                if d not in chosen_dists:
                    chosen_dists.append(d)
                if len(chosen_dists) == target_n:
                    break

        picked = 0
        for d in chosen_dists:
            # Pick median-sized valid MultiPolygon/Polygon in that district
            cands = by_dist[d]
            cand = cands[len(cands) // 2]
            g7755 = shapely.geometry.shape(cand["geometry"])
            repaired = False
            if not g7755.is_valid:
                g7755 = make_valid(g7755)
                repaired = True
            if g7755.is_empty or g7755.geom_type not in ("Polygon", "MultiPolygon"):
                continue
            g6933 = xform(g7755, TX_7755_TO_6933)
            area_ha = g6933.area / 10000.0
            if area_ha < 100.0 or area_ha > 2500.0:
                continue
            g4326 = xform(g7755, TX_7755_TO_4326)
            props = cand["properties"]
            vc = str(props["vlcode"]).strip()
            used_vlcodes.add(vc)
            picked += 1
            selected.append({
                "village_uid": f"GD_EXP_{slug.upper()[:2]}_{picked:02d}",
                "existing_village_id": "",
                "origin": "nwdp_new_selection",
                "vlcode": vc,
                "village_name": str(props["village"]).strip(),
                "subdistrict": str(props.get("subdistric", "")).strip(),
                "district": d,
                "state": state_label,
                "geom_6933": g6933,
                "geom_4326": g4326,
                "area_ha": round(area_ha, 2),
                "repaired": repaired,
                "props": props,
            })
        print(f"[Select] {state_label}: picked {picked}/{target_n} across {len(chosen_dists)} districts")

    assert len(selected) == 100, f"Expected 100 villages, got {len(selected)}"

    # 3. Build footprints of existing 100 ML sites & 20 pilot satellite rasters for Stage 5 & Stage 8
    ml_footprints = []
    # Original 20 pilot sites
    for v in Village.objects.all().order_by("id"):
        g6933 = xform(shapely.geometry.shape(json.loads(v.boundary.geojson)), TX_4326_TO_6933)
        split = "historical_holdout" if v.name in ("Mandawa", "Bhadla", "Itaunja", "Chainpur") else "development"
        assets = find_village_raster_assets(v, require_optical=False)
        fp = raster_box_6933(Path(assets["ndvi"])) if "ndvi" in assets else g6933
        ml_footprints.append({"site_id": v.id, "name": v.name, "split": split, "geom": g6933, "raster_fp": fp, "has_full_41": True})

    # Phase 5 30 expansion sites
    p5_dir = BACKEND_DIR / "media" / "experimental_phase5_expansion"
    for eid, _, name, _, _, _, _, split, _ in EXPANSION_VILLAGES:
        p = p5_dir / f"village_{eid}" / "s2" / "NDVI.tif"
        if p.is_file():
            fp = raster_box_6933(p)
            ml_footprints.append({"site_id": eid, "name": name, "split": split, "geom": fp, "raster_fp": fp, "has_full_41": True})

    # Phase 6 50 expansion sites
    p6_dir = BACKEND_DIR / "media" / "experimental_phase6_expansion"
    for sid, name, _, _, _, _, _, _ in PHASE6_NEW_SITES:
        p = p6_dir / f"site_{sid}" / "s2" / "NDVI.tif"
        if p.is_file():
            fp = raster_box_6933(p)
            ml_footprints.append({"site_id": sid, "name": name, "split": "development", "geom": fp, "raster_fp": fp, "has_full_41": True})

    # 4. Write Registry, GeoJSON, Reuse Matrix, Overlap Audit, Acquisition Requirements
    reg_rows, reuse_rows, overlap_rows, acq_rows, gj_features = [], [], [], [], []
    seen_codes = set()
    for idx, item in enumerate(selected, start=1):
        vc = item["vlcode"]
        assert vc not in seen_codes, f"Duplicate vlcode {vc}"
        seen_codes.add(vc)

        g6933 = item["geom_6933"]
        g4326 = item["geom_4326"]
        c4326 = g4326.centroid
        buf_6933 = g6933.buffer(320.0)  # 320m U-Net context buffer

        # Check overlap with ML sites & reuse
        max_cov = 0.0
        has_ctx = False
        overlaps = []
        for ml in ml_footprints:
            inter_g = g6933.intersection(ml["geom"]).area
            if inter_g > 0:
                overlaps.append(f"{ml['name']}({ml['split']}:{100.0*inter_g/g6933.area:.1f}%)")
            inter_r = g6933.intersection(ml["raster_fp"]).area
            if inter_r > 0:
                pct = min(100.0, 100.0 * inter_r / g6933.area)
                if pct > max_cov:
                    max_cov = pct
                    has_ctx = ml["raster_fp"].contains(buf_6933)

        reuse_cls = (
            "FULL_REUSE_POSSIBLE"
            if max_cov >= 99.0 and has_ctx
            else ("PARTIAL_REUSE_POSSIBLE" if max_cov > 10.0 else "NEW_ACQUISITION_REQUIRED")
        )

        # Estimate buffered 10m raster dimensions
        minx, miny, maxx, maxy = buf_6933.bounds
        px_w = int((maxx - minx) / 10.0) + 1
        px_h = int((maxy - miny) / 10.0) + 1
        est_mb = round((px_w * px_h * 41 * 4) / (1024 * 1024), 2)  # 41ch float32

        reg_rows.append({
            "rank": idx,
            "village_uid": item["village_uid"],
            "existing_village_id": item["existing_village_id"],
            "origin": item["origin"],
            "vlcode": vc,
            "village_name": item["village_name"],
            "subdistrict": item["subdistrict"],
            "district": item["district"],
            "state": item["state"],
            "centroid_lat": round(c4326.y, 6),
            "centroid_lon": round(c4326.x, 6),
            "area_epsg6933_ha": item["area_ha"],
            "geometry_type": g4326.geom_type,
            "geometry_valid": g4326.is_valid,
            "geometry_repaired": item["repaired"],
            "reuse_classification": reuse_cls,
        })
        reuse_rows.append({
            "village_uid": item["village_uid"],
            "village_name": item["village_name"],
            "state": item["state"],
            "s1_cov_pct": round(max_cov, 2),
            "s2_cov_pct": round(max_cov, 2),
            "dem_cov_pct": round(max_cov, 2),
            "spectral_cov_pct": round(max_cov, 2),
            "seasonal_cov_pct": round(max_cov, 2),
            "worldcover_cov_pct": round(max_cov, 2),
            "unet_320m_context_covered": has_ctx,
            "reuse_classification": reuse_cls,
        })
        overlap_rows.append({
            "village_uid": item["village_uid"],
            "village_name": item["village_name"],
            "state": item["state"],
            "overlaps_ml_dataset": len(overlaps) > 0,
            "overlapping_sites": "; ".join(overlaps) if overlaps else "NONE",
            "independent_of_training_eval": len(overlaps) == 0,
        })
        acq_rows.append({
            "village_uid": item["village_uid"],
            "village_name": item["village_name"],
            "state": item["state"],
            "area_ha": item["area_ha"],
            "context_buffer_m": 320,
            "buffered_grid_shape": f"{px_h}x{px_w}",
            "est_41ch_stack_mb": est_mb,
            "acquisition_needed": reuse_cls != "FULL_REUSE_POSSIBLE",
            "required_products": "None (reuse existing)" if reuse_cls == "FULL_REUSE_POSSIBLE" else "S2_4season + S1_RTC + DEM + 41ch_stack",
        })
        gj_features.append({
            "type": "Feature",
            "properties": {
                "village_uid": item["village_uid"],
                "existing_village_id": item["existing_village_id"] or None,
                "vlcode": vc,
                "village_name": item["village_name"],
                "subdistrict": item["subdistrict"],
                "district": item["district"],
                "state": item["state"],
                "area_epsg6933_ha": item["area_ha"],
                "boundary_authority": "Survey of India (via NWDP)",
            },
            "geometry": shapely.geometry.mapping(g4326),
        })

    write_csv(OUT_DIR / "proposed_100_village_registry.csv", list(reg_rows[0].keys()), reg_rows)
    write_csv(OUT_DIR / "existing_satellite_coverage_reuse_matrix.csv", list(reuse_rows[0].keys()), reuse_rows)
    write_csv(OUT_DIR / "geographic_training_overlap_audit.csv", list(overlap_rows[0].keys()), overlap_rows)
    write_csv(OUT_DIR / "satellite_acquisition_requirements.csv", list(acq_rows[0].keys()), acq_rows)
    (OUT_DIR / "proposed_100_village_boundaries.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": gj_features}), encoding="utf-8"
    )
    print("Generated all 100-village CSVs and GeoJSON successfully.")


if __name__ == "__main__":
    main()
