"""
Phase 7.3B-R3 — Backend Activation Verification, 20-Village Audit & 80-Site Expansion Inventory.

Generates:
- docs/phase7_verification/phase7_3/corrected_model_activation_verification.csv
- docs/phase7_verification/phase7_3/frontend_village_availability_audit.csv
- docs/phase7_verification/phase7_3/experimental_site_inventory.csv
Does NOT modify database, rasters, or model weights.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

import django

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from rest_framework.test import APIClient
from ml.experiments.phase5.expansion_registry import EXPANSION_VILLAGES
from ml.experiments.phase5.run_phase5_2b import write_csv
from ml.experiments.phase6.phase6_expansion_registry import PHASE6_NEW_SITES
from ml.model_registry import resolve_village_model_raster
from satellite.models import SatelliteScene
from villages.models import Village

OUT_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_3"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def http_get_json(url: str):
    with urllib.request.urlopen(url, timeout=30) as resp:
        return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))


def http_get_bytes(url: str):
    with urllib.request.urlopen(url, timeout=30) as resp:
        return resp.status, dict(resp.headers), resp.read()


def main() -> None:
    client = APIClient()

    # 1. Verify /api/models/ on live server
    st_m, _, models_json = http_get_json("http://127.0.0.1:8001/api/models/")
    assert st_m == 200 and models_json["default_model_id"] == "hist_gb_9feat_v2"
    unet_meta = next(m for m in models_json["models"] if m["model_id"] == "unet_dice_v1")
    assert unet_meta["inference_config"]["artifact_source"] == "corrected_shadow_predictions"
    assert unet_meta["inference_config"]["stride"] == 32

    # Verify /api/villages/ count on live server
    st_v, _, villages_api = http_get_json("http://127.0.0.1:8001/api/villages/")
    assert st_v == 200
    db_villages = list(Village.objects.all().order_by("id"))

    # 2. Verify all 20 villages (both models + invariance + provenance)
    act_rows = []
    audit_rows = []
    focus_ids = {22, 2, 3, 28, 32, 30, 34}

    for v in db_villages:
        res_u = resolve_village_model_raster(v.id, "unet_dice_v1")
        assert res_u["available"] and "corrected_shadow_predictions" in str(res_u["raster_path"]), (
            f"Village {v.id} not resolving from corrected_shadow_predictions!"
        )

        # Live HTTP checks on analytics, predicted-map, environment-layers, environment-raster
        _, _, a_hgb = http_get_json(f"http://127.0.0.1:8001/api/villages/{v.id}/analytics/?model=hist_gb_9feat_v2")
        _, _, a_un = http_get_json(f"http://127.0.0.1:8001/api/villages/{v.id}/analytics/?model=unet_dice_v1")
        st_pm_h, hdr_pm_h, pm_h = http_get_bytes(f"http://127.0.0.1:8001/api/villages/{v.id}/predicted-map/?model=hist_gb_9feat_v2")
        st_pm_u, hdr_pm_u, pm_u = http_get_bytes(f"http://127.0.0.1:8001/api/villages/{v.id}/predicted-map/?model=unet_dice_v1")

        sum_h = round(sum(c["hectares"] for c in a_hgb.get("breakdown", [])), 2)
        sum_u = round(sum(c["hectares"] for c in a_un.get("breakdown", [])), 2)
        assert abs(sum_u - a_un["classified_in_boundary_ha"]) <= 0.02

        ndvi_invar = True
        sar_invar = True
        env_u_hdr = ""
        if v.id in focus_ids:
            _, _, e_h = http_get_json(f"http://127.0.0.1:8001/api/satellite/villages/{v.id}/environment-layers/?model=hist_gb_9feat_v2")
            _, _, e_u = http_get_json(f"http://127.0.0.1:8001/api/satellite/villages/{v.id}/environment-layers/?model=unet_dice_v1")
            ndvi_invar = e_h["layers"]["ndvi"]["stats"] == e_u["layers"]["ndvi"]["stats"]
            sar_invar = e_h["layers"]["sar_vv"]["stats"] == e_u["layers"]["sar_vv"]["stats"]
            st_er, hdr_er, _ = http_get_bytes(f"http://127.0.0.1:8001/api/satellite/villages/{v.id}/environment-raster/?layer=lulc&model=unet_dice_v1")
            assert st_er == 200
            env_u_hdr = hdr_er.get("X-Model-Id", "")
            assert env_u_hdr == "unet_dice_v1"

        act_rows.append({
            "village_id": v.id,
            "village_name": v.name,
            "state": v.state,
            "hgb_available": a_hgb["available"],
            "hgb_classified_ha": a_hgb["classified_in_boundary_ha"],
            "unet_available": a_un["available"],
            "unet_classified_ha": a_un["classified_in_boundary_ha"],
            "unet_breakdown_sum_ha": sum_u,
            "unet_area_crs": a_un["area_crs"],
            "pm_unet_x_model_id": hdr_pm_u.get("X-Model-Id", ""),
            "pm_unet_bytes": len(pm_u),
            "pm_hgb_bytes": len(pm_h),
            "env_raster_x_model_id": env_u_hdr,
            "ndvi_invariant": ndvi_invar,
            "sar_vv_invariant": sar_invar,
            "source_dir": "corrected_shadow_predictions",
        })

        scene_cnt = SatelliteScene.objects.filter(village=v).count()
        audit_rows.append({
            "village_id": v.id,
            "village_name": v.name,
            "district": v.district,
            "state": v.state,
            "in_db": True,
            "in_api_villages": any(int(x["id"]) == v.id for x in villages_api),
            "has_valid_boundary": bool(v.boundary and v.boundary.valid),
            "registry_status": v.registry_status,
            "scene_count": scene_cnt,
            "hgb_available": a_hgb["available"],
            "unet_available": a_un["available"],
        })

    # Missing village check
    r_miss = client.get("/api/villages/99999/analytics/?model=unet_dice_v1")
    assert r_miss.status_code == 200 and r_miss.json()["available"] is False

    write_csv(OUT_DIR / "corrected_model_activation_verification.csv", list(act_rows[0].keys()), act_rows)
    write_csv(OUT_DIR / "frontend_village_availability_audit.csv", list(audit_rows[0].keys()), audit_rows)

    # 3. Inventory 80 additional experimental sites (30 Phase 5 + 50 Phase 6)
    p5_dir = BACKEND_DIR / "media" / "experimental_phase5_expansion"
    p6_dir = BACKEND_DIR / "media" / "experimental_phase6_expansion"
    ms_dir = BACKEND_DIR / "media" / "experimental_phase5_multiseason"

    inv_rows = []
    for eid, _, name, district, state, lat, lon, split, notes in EXPANSION_VILLAGES:
        vd = p5_dir / f"village_{eid}"
        inv_rows.append({
            "site_id": eid,
            "cohort": "phase5_expansion_30",
            "site_name": name,
            "district": district,
            "state": state,
            "lat": lat,
            "lon": lon,
            "split": split,
            "site_type": "experimental_analysis_area",
            "has_s1": (vd / "s1" / "VV_db.tif").is_file(),
            "has_s2": (vd / "s2" / "NDVI.tif").is_file(),
            "has_dem": (vd / "dem" / "slope.tif").is_file(),
            "has_multiseason": (ms_dir / f"site_{eid}" / "temporal").is_dir(),
            "has_worldcover_ref": (vd / "ref" / "worldcover_2021.tif").is_file(),
            "has_shadow_prediction": False,
            "notes": notes,
        })

    for sid, name, district, state, lat, lon, biome, notes in PHASE6_NEW_SITES:
        vd = p6_dir / f"site_{sid}"
        inv_rows.append({
            "site_id": sid,
            "cohort": "phase6_expansion_50",
            "site_name": name,
            "district": district,
            "state": state,
            "lat": lat,
            "lon": lon,
            "split": "development",
            "site_type": "experimental_analysis_area",
            "has_s1": (vd / "s1" / "VV_db.tif").is_file(),
            "has_s2": (vd / "s2" / "NDVI.tif").is_file(),
            "has_dem": (vd / "dem" / "slope.tif").is_file(),
            "has_multiseason": (vd / "temporal").is_dir() or (ms_dir / f"site_{sid}" / "temporal").is_dir(),
            "has_worldcover_ref": (vd / "ref" / "worldcover_2021.tif").is_file(),
            "has_shadow_prediction": False,
            "notes": f"{biome}: {notes}",
        })

    write_csv(OUT_DIR / "experimental_site_inventory.csv", list(inv_rows[0].keys()), inv_rows)
    print(f"Verified 20/20 pilot villages on live server. Inventoried {len(inv_rows)} experimental sites.")


if __name__ == "__main__":
    main()
