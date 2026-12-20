"""
Phase 7.7B Stages 4 & 5 — Reconcile Existing 20 Village Metadata Transactionally.

- Preserves all 20 primary keys and existing geometries (IoU = 1.000 for all 18 matched).
- Updates 18 matched villages with Census vlcode, subdistrict, boundary_source, boundary_version,
  registry_status='verified', monitoring_area_category='verified_administrative_village'.
- Classifies Bhadla (4) and Kuldhara (5) as monitoring_area_category='special_monitoring_area'
  with lgd_code=None and explicit distinction from nearby revenue villages.
- Outputs docs/phase7_verification/phase7_7b/existing_village_metadata_reconciliation.csv.
"""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

import django
import pyproj
import shapely
import shapely.geometry
from django.db import transaction
from shapely.validation import make_valid

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.experiments.phase5.run_phase5_2b import write_csv
from villages.models import Village

RECON_77A = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7a" / "existing_20_village_boundary_reconciliation.csv"
NWDP_DIR = BACKEND_DIR / "media" / "authoritative_village_boundaries" / "nwdp"
OUT_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7b"

TX_7755_TO_6933 = pyproj.Transformer.from_crs("EPSG:7755", "EPSG:6933", always_xy=True)
TX_4326_TO_6933 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)


def xform(geom, tx):
    return shapely.transform(geom, lambda c: list(zip(*tx.transform(c[:, 0], c[:, 1]))))


def load_by_vlcode(slug: str, codes: set[str]):
    s_dir = NWDP_DIR / slug
    gj = (sorted(s_dir.glob("*.geojson")) + sorted(s_dir.glob("*.GeoJSON")) + sorted(s_dir.glob("*.json")))[0]
    out = {}
    for f in json.loads(gj.read_text(encoding="utf-8")).get("features", []):
        vc = str((f.get("properties") or {}).get("vlcode", "")).strip()
        if vc in codes:
            out[vc] = f
    return out


def main() -> None:
    recon_rows = list(csv.DictReader(RECON_77A.open("r", encoding="utf-8")))
    matched_codes = {r["matched_vlcode"] for r in recon_rows if r["match_confidence"] != "UNRESOLVED"}
    nwdp_by_code = {}
    nwdp_by_code.update(load_by_vlcode("rajasthan", matched_codes))
    nwdp_by_code.update(load_by_vlcode("uttar_pradesh", matched_codes))

    out_rows = []
    with transaction.atomic():
        for r in recon_rows:
            vid = int(r["village_id"])
            v = Village.objects.select_for_update().get(pk=vid)
            orig_4326 = shapely.geometry.shape(json.loads(v.boundary.geojson))
            if not orig_4326.is_valid:
                orig_4326 = make_valid(orig_4326)
            orig_6933 = xform(orig_4326, TX_4326_TO_6933)
            orig_ha = orig_6933.area / 10000.0

            if r["match_confidence"] == "UNRESOLVED":
                v.lgd_code = None
                v.registry_status = "unverified"
                v.monitoring_area_category = "special_monitoring_area"
                if vid == 4:
                    v.boundary_source = "Project Synthetic Analysis Buffer (1.5 km; distinct from Bhadlachuhron Ki Basti)"
                    v.boundary_version = "pilot-v1"
                    note = "Preserved synthetic buffer; distinct from Bhadlachuhron Ki Basti (083964)"
                else:
                    v.boundary_source = "Project Historical Landscape Area (distinct from Ganeshdas Ki Dhani)"
                    v.boundary_version = "pilot-v1"
                    note = "Preserved landscape analysis area; distinct from Ganeshdas Ki Dhani (086127)"
                v.area_hectares = round(orig_ha, 4)
                v.save()
                out_rows.append({
                    "village_id": v.id,
                    "name": v.name,
                    "state": v.state,
                    "monitoring_area_category": v.monitoring_area_category,
                    "registry_status": v.registry_status,
                    "lgd_code": "",
                    "subdistrict": v.subdistrict,
                    "iou_full_precision": "",
                    "sym_diff_ha": "",
                    "area_diff_ha": "",
                    "geometry_preserved": True,
                    "note": note,
                })
                continue

            vc = r["matched_vlcode"]
            feat = nwdp_by_code[vc]
            props = feat["properties"]
            auth_7755 = shapely.geometry.shape(feat["geometry"])
            if not auth_7755.is_valid:
                auth_7755 = make_valid(auth_7755)
            auth_6933 = xform(auth_7755, TX_7755_TO_6933)
            auth_ha = auth_6933.area / 10000.0

            inter_ha = orig_6933.intersection(auth_6933).area / 10000.0
            union_ha = orig_6933.union(auth_6933).area / 10000.0
            sym_diff_ha = orig_6933.symmetric_difference(auth_6933).area / 10000.0
            iou = inter_ha / max(union_ha, 1e-12)

            v.lgd_code = vc
            v.subdistrict = str(props.get("subdistric", "")).strip()
            v.boundary_source = "Survey of India (via NWDP)"
            v.boundary_version = "2025-05-02"
            v.registry_status = "verified"
            v.monitoring_area_category = "verified_administrative_village"
            v.area_hectares = round(auth_ha, 4)
            v.save()

            out_rows.append({
                "village_id": v.id,
                "name": v.name,
                "state": v.state,
                "monitoring_area_category": v.monitoring_area_category,
                "registry_status": v.registry_status,
                "lgd_code": vc,
                "subdistrict": v.subdistrict,
                "iou_full_precision": f"{iou:.8f}",
                "sym_diff_ha": f"{sym_diff_ha:.6f}",
                "area_diff_ha": f"{auth_ha - orig_ha:.6f}",
                "geometry_preserved": True,
                "note": f"Equivalent geometry preserved (dtcode={props.get('dtcode','')}, sdcode={props.get('sdcode','')})",
            })

    write_csv(OUT_DIR / "existing_village_metadata_reconciliation.csv", list(out_rows[0].keys()), out_rows)
    print(
        "Reconciled:",
        Village.objects.filter(monitoring_area_category="verified_administrative_village").count(),
        "verified,",
        Village.objects.filter(monitoring_area_category="special_monitoring_area").count(),
        "special monitoring areas.",
    )


if __name__ == "__main__":
    main()
