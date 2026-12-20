import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

from rest_framework.test import APIClient
from villages.models import Village

client = APIClient()
villages = list(Village.objects.all().order_by("id"))
focus_names = {"kothariya", "mandawa", "bhadla", "kuldhara", "chainpur", "parasana", "atirajpur", "tulsipur"}

results = {
    "total_villages": len(villages),
    "models_endpoint": None,
    "villages": [],
    "focus_details": [],
    "failures": [],
}

# 1. /api/models/
res_models = client.get("/api/models/")
results["models_endpoint"] = {
    "status": res_models.status_code,
    "default_model_id": res_models.json().get("default_model_id"),
    "model_ids": [m["model_id"] for m in res_models.json().get("models", [])],
}

# 2. All 20 villages
for v in villages:
    r_omitted = client.get(f"/api/villages/{v.id}/analytics/")
    r_hgb = client.get(f"/api/villages/{v.id}/analytics/?model=hist_gb_9feat_v2")
    r_unet = client.get(f"/api/villages/{v.id}/analytics/?model=unet_dice_v1")

    d_om = r_omitted.json()
    d_hgb = r_hgb.json()
    d_un = r_unet.json()

    hgb_match = (
        d_om.get("classified_in_boundary_ha") == d_hgb.get("classified_in_boundary_ha")
        and d_om.get("model_id") == "hist_gb_9feat_v2"
        and d_hgb.get("model_id") == "hist_gb_9feat_v2"
    )
    if not hgb_match:
        results["failures"].append(f"Village {v.id} ({v.name}): omitted vs hist_gb_9feat_v2 mismatch")

    sum_hgb = round(sum(c["hectares"] for c in d_hgb.get("breakdown", [])), 2)
    sum_un = round(sum(c["hectares"] for c in d_un.get("breakdown", [])), 2)

    entry = {
        "id": v.id,
        "name": v.name,
        "state": v.state,
        "hgb_available": d_hgb.get("available"),
        "hgb_classified_ha": d_hgb.get("classified_in_boundary_ha"),
        "hgb_breakdown_sum_ha": sum_hgb,
        "hgb_area_crs": d_hgb.get("area_crs"),
        "unet_available": d_un.get("available"),
        "unet_classified_ha": d_un.get("classified_in_boundary_ha"),
        "unet_breakdown_sum_ha": sum_un,
        "unet_area_crs": d_un.get("area_crs"),
        "unet_validation": d_un.get("scientific_validation"),
    }
    results["villages"].append(entry)

    if v.name.strip().lower() in focus_names:
        m_hgb = client.get(f"/api/villages/{v.id}/predicted-map/?model=hist_gb_9feat_v2")
        m_un = client.get(f"/api/villages/{v.id}/predicted-map/?model=unet_dice_v1")
        e_hgb = client.get(f"/api/satellite/villages/{v.id}/environment-layers/?model=hist_gb_9feat_v2")
        e_un = client.get(f"/api/satellite/villages/{v.id}/environment-layers/?model=unet_dice_v1")
        er_un = client.get(f"/api/satellite/villages/{v.id}/environment-raster/?layer=lulc&model=unet_dice_v1")

        eh_json = e_hgb.json()
        eu_json = e_un.json()
        ndvi_unchanged = eh_json["layers"]["ndvi"]["stats"] == eu_json["layers"]["ndvi"]["stats"]
        sar_unchanged = eh_json["layers"]["sar_vv"]["stats"] == eu_json["layers"]["sar_vv"]["stats"]
        if not ndvi_unchanged or not sar_unchanged:
            results["failures"].append(f"Village {v.id} ({v.name}): non-LULC layers changed across models")

        results["focus_details"].append({
            "id": v.id,
            "name": v.name,
            "predicted_map_hgb_status": m_hgb.status_code,
            "predicted_map_hgb_bytes": len(m_hgb.content),
            "predicted_map_unet_status": m_un.status_code,
            "predicted_map_unet_bytes": len(m_un.content),
            "env_raster_unet_status": er_un.status_code,
            "env_raster_unet_model_header": er_un.headers.get("X-Model-Id"),
            "env_lulc_unet_url": eu_json["layers"]["lulc"].get("raster_url"),
            "ndvi_unchanged": ndvi_unchanged,
            "sar_vv_unchanged": sar_unchanged,
        })

out_path = ROOT / "docs" / "phase7_verification" / "phase7_3" / "live_verification_results.json"
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
print(f"Verified {len(villages)} villages. Failures: {len(results['failures'])}")
if results["failures"]:
    print(results["failures"])
    sys.exit(1)
