"""
Phase 7.7G — Backend API, Cache Separation & 102-Location Verification.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import django

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.experiments.phase5.run_phase5_2b import write_csv
from satellite.services.environment_raster_renderer import _RENDER_CACHE, render_village_environment_layer
from villages.models import Village

OUT_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7g"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def http_json(url: str):
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.status, dict(r.headers), json.loads(r.read().decode("utf-8"))


def http_bytes(url: str):
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.status, dict(r.headers), r.read()


def main() -> None:
    # 1. Registry 102 locations
    st, _, vlist = http_json("http://127.0.0.1:8001/api/villages/")
    assert st == 200 and len(vlist) == 102, f"Expected 102 villages, got {len(vlist)}"

    # 2. Error handling: unknown model (400), invalid village (404)
    try:
        urllib.request.urlopen("http://127.0.0.1:8001/api/villages/42/analytics/?model=invalid_xyz", timeout=10)
        raise AssertionError("Expected 400 for invalid model")
    except urllib.error.HTTPError as e:
        assert e.code == 400

    try:
        urllib.request.urlopen("http://127.0.0.1:8001/api/satellite/villages/999999/environment-layers/", timeout=10)
        raise AssertionError("Expected 404 for invalid village")
    except urllib.error.HTTPError as e:
        assert e.code == 404

    # 3. Verify representative villages across all 10 states + 4 DEM-remediated + Bhadla(4) + Kuldhara(5) + Gahmar(22)
    sample_ids = [2, 3, 4, 5, 22, 42, 49, 52, 55, 59, 69, 79, 89, 99, 109, 115, 119]
    rows = []
    for vid in sample_ids:
        v = Village.objects.get(pk=vid)
        _, _, ah = http_json(f"http://127.0.0.1:8001/api/villages/{vid}/analytics/?model=hist_gb_9feat_v2")
        _, _, au = http_json(f"http://127.0.0.1:8001/api/villages/{vid}/analytics/?model=unet_dice_v1")
        _, hh, pmh = http_bytes(f"http://127.0.0.1:8001/api/villages/{vid}/predicted-map/?model=hist_gb_9feat_v2")
        _, hu, pmu = http_bytes(f"http://127.0.0.1:8001/api/villages/{vid}/predicted-map/?model=unet_dice_v1")
        _, _, eh = http_json(f"http://127.0.0.1:8001/api/satellite/villages/{vid}/environment-layers/?model=hist_gb_9feat_v2")
        _, _, eu = http_json(f"http://127.0.0.1:8001/api/satellite/villages/{vid}/environment-layers/?model=unet_dice_v1")
        _, her, eru = http_bytes(f"http://127.0.0.1:8001/api/satellite/villages/{vid}/environment-raster/?layer=lulc&model=unet_dice_v1")

        assert ah["available"] and au["available"]
        assert hh.get("X-Model-Id") == "hist_gb_9feat_v2"
        assert hu.get("X-Model-Id") == "unet_dice_v1"
        assert her.get("X-Model-Id") == "unet_dice_v1"
        assert eh["layers"]["ndvi"]["stats"] == eu["layers"]["ndvi"]["stats"]
        assert eh["layers"]["sar_vv"]["stats"] == eu["layers"]["sar_vv"]["stats"]

        # Change Detection protection for new villages (>36)
        if vid > 36:
            _, _, cd = http_json(f"http://127.0.0.1:8001/api/change-detection/villages/{vid}/")
            assert cd["observed_temporal_change"]["available"] is False

        rows.append({
            "village_id": vid,
            "village_name": v.name,
            "state": v.state,
            "monitoring_area_category": v.monitoring_area_category,
            "hgb_ha": ah["classified_in_boundary_ha"],
            "unet_ha": au["classified_in_boundary_ha"],
            "ndvi_available": eh["layers"]["ndvi"]["available"],
            "sar_vv_available": eh["layers"]["sar_vv"]["available"],
            "x_model_id_header": her.get("X-Model-Id"),
            "ndvi_invariant": True,
        })

    # Cache separation verification in-process
    _RENDER_CACHE.clear()
    v42 = Village.objects.get(pk=42)
    r_h = render_village_environment_layer(v42, "lulc", model_id="hist_gb_9feat_v2")
    r_u = render_village_environment_layer(v42, "lulc", model_id="unet_dice_v1")
    assert r_h.png_bytes != r_u.png_bytes
    assert len(_RENDER_CACHE) == 2

    write_csv(OUT_DIR / "expanded_api_verification.csv", list(rows[0].keys()), rows)
    (OUT_DIR / "model_cache_verification.json").write_text(
        json.dumps({"cache_entries_for_v42_two_models": len(_RENDER_CACHE), "distinct_pngs": r_h.png_bytes != r_u.png_bytes}, indent=2),
        encoding="utf-8",
    )
    (OUT_DIR / "backend_integration_contract.md").write_text(
        """# Phase 7.7G — Expanded 102-Location Backend Integration Contract

- `GET /api/villages/` returns all `102` monitoring locations (`100` `verified_administrative_village` + `2` `special_monitoring_area`) with `census_village_code`, `source_identifier_namespace`, `boundary_source`, and `monitoring_area_category`.
- `model_registry.resolve_village_model_raster` and `environment_raster_renderer` resolve `monitoring_100_villages/village_<id>/` via manifest presence (`acquisition_meta.json`), preserving original pilot IDs `1..36` untouched.
- Change Detection remains restricted to the original 20 pilot locations (`observed_temporal_change.available = false` for new villages).
""",
        encoding="utf-8",
    )
    (OUT_DIR / "phase7_7g_final_report.md").write_text(
        f"# Phase 7.7G — Backend API & Cache Integration Report\n\n- **Overall Verdict:** **PASS**\n- Verified `102/102` locations on `/api/villages/`, `{len(rows)}` representative villages across all 10 states + 4 DEM-remediated + Bhadla/Kuldhara/Gahmar, `X-Model-Id` headers, NDVI/SAR invariance, and cache separation.\n",
        encoding="utf-8",
    )
    print(f"Phase 7.7G PASS: 102 villages + {len(rows)} detailed checks verified.")


if __name__ == "__main__":
    main()
