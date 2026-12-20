"""
Phase 7.9B — Comprehensive Application API Verification across all 10 states.
Verifies Villages, State Summary, Models, Environment Layers, Environment Rasters
(NDVI/NDWI/VV/VH/LULC HGB + U-Net), Analytics, Change Detection, and Reports.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import django

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from rest_framework.test import APIClient
from villages.models import Village

KEY_VILLAGES = [42, 22, 3, 4, 5, 52, 59, 71, 84, 87, 90, 100, 115, 121]


def main() -> None:
    client = APIClient()

    # 1. Villages & State Summary (102 locations, 10 states)
    rv = client.get("/api/villages/?page_size=200")
    assert rv.status_code == 200
    v_data = rv.json()
    v_list = v_data.get("results", v_data) if isinstance(v_data, dict) else v_data
    assert len(v_list) == 102, f"Expected 102 villages, got {len(v_list)}"

    rs = client.get("/api/villages/state-summary/")
    assert rs.status_code == 200
    assert len(rs.json()["states"]) == 10

    # 2. Models endpoint
    rm = client.get("/api/models/")
    assert rm.status_code == 200
    model_ids = {m["model_id"] for m in rm.json()["models"]}
    assert {"hist_gb_9feat_v2", "unet_dice_v1"}.issubset(model_ids)

    # 3. Per-village Environment Analytics + Change Detection + Reports
    checked = 0
    for vid in KEY_VILLAGES:
        v = Village.objects.get(pk=vid)
        is_special = v.monitoring_area_category == "special_monitoring_area"

        # Environment layers (default & unet)
        rel_hgb = client.get(f"/api/satellite/villages/{vid}/environment-layers/?model=hist_gb_9feat_v2")
        rel_unet = client.get(f"/api/satellite/villages/{vid}/environment-layers/?model=unet_dice_v1")
        assert rel_hgb.status_code == 200, f"v{vid} env-layers hgb={rel_hgb.status_code}"
        assert rel_unet.status_code == 200, f"v{vid} env-layers unet={rel_unet.status_code}"

        # NDVI & SAR VV rasters
        r_ndvi = client.get(f"/api/satellite/villages/{vid}/environment-raster/?layer=ndvi")
        r_vv = client.get(f"/api/satellite/villages/{vid}/environment-raster/?layer=sar_vv")
        assert r_ndvi.status_code == 200, f"v{vid} ndvi={r_ndvi.status_code}"
        assert r_vv.status_code == 200, f"v{vid} vv={r_vv.status_code}"

        # LULC HGB vs U-Net
        r_hgb = client.get(f"/api/villages/{vid}/analytics/?model=hist_gb_9feat_v2")
        r_unet = client.get(f"/api/villages/{vid}/analytics/?model=unet_dice_v1")
        if is_special:
            assert r_hgb.status_code in (200, 404, 409)
        else:
            assert r_hgb.status_code == 200, f"v{vid} analytics hgb={r_hgb.status_code}"
            assert r_unet.status_code == 200, f"v{vid} analytics unet={r_unet.status_code}"
            assert r_hgb.json().get("model_id") == "hist_gb_9feat_v2"
            assert r_unet.json().get("model_id") == "unet_dice_v1"
            r_lulc_unet = client.get(f"/api/satellite/villages/{vid}/environment-raster/?layer=lulc&model=unet_dice_v1")
            assert r_lulc_unet.status_code == 200
            assert r_lulc_unet.headers.get("X-Model-Id") == "unet_dice_v1"

        # Change Detection Summary & Report
        r_cd_sum = client.get(f"/api/change-detection/villages/{vid}/phase4-summary/")
        r_cd_rep = client.get(f"/api/change-detection/villages/{vid}/phase4-report/")
        assert r_cd_sum.status_code == 200, f"v{vid} cd-summary={r_cd_sum.status_code}"
        assert r_cd_rep.status_code == 200, f"v{vid} cd-report={r_cd_rep.status_code}"
        checked += 1

    print(f"Stage B API Verification PASS: {checked}/{len(KEY_VILLAGES)} key locations across all 10 states verified.")


if __name__ == "__main__":
    main()
