"""
Phase 7.9A — Read-Only Scientific Consistency Verification (A1–A4).
Verifies temporal provenance, difference direction, scientific assessment criteria,
model/area consistency (100 admin + 2 special = 102), and regional aggregate counts.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import django
import numpy as np
import rasterio

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from ml.model_registry import resolve_village_model_raster
from villages.models import Village

ACQ_PATH = REPO_ROOT / "docs" / "phase7_verification" / "phase7_8" / "expanded_temporal_acquisition_manifest.json"
CD_PATH = REPO_ROOT / "docs" / "phase7_verification" / "phase7_8" / "expanded_change_detection_manifest.json"
P4_PATH = BACKEND_DIR / "change_detection" / "data" / "phase4_metadata.json"


def in_oct_nov(date_str: str, year: str) -> bool:
    return date_str.startswith(f"{year}-10-") or date_str.startswith(f"{year}-11-")


def main() -> None:
    acq = json.loads(ACQ_PATH.read_text(encoding="utf-8"))
    cd = json.loads(CD_PATH.read_text(encoding="utf-8"))
    p4 = json.loads(P4_PATH.read_text(encoding="utf-8"))

    # A1: Temporal Provenance across all 82 expanded villages
    bad_dates = []
    for r in acq["villages"]:
        vid = r["village_id"]
        for d in r.get("s2_2024_dates", []):
            if not in_oct_nov(d, "2024"):
                bad_dates.append((vid, "s2_2024", d))
        for d in r.get("s2_2026_dates", []):
            if not in_oct_nov(d, "2026"):
                bad_dates.append((vid, "s2_2026", d))
        if r.get("s1_2024_date") and not in_oct_nov(r["s1_2024_date"], "2024"):
            bad_dates.append((vid, "s1_2024", r["s1_2024_date"]))
        if r.get("s1_2026_date") and not in_oct_nov(r["s1_2026_date"], "2026"):
            bad_dates.append((vid, "s1_2026", r["s1_2026_date"]))

    # Verify exact pixel arithmetic (2026 - 2024) on representative expanded villages
    diff_checks = []
    for vid in [42, 52, 71, 121]:
        ar = next(x for x in acq["villages"] if x["village_id"] == vid)
        s2_24 = REPO_ROOT / ar["s2_2024_dir"] / "NDVI.tif"
        s2_26 = REPO_ROOT / ar["s2_2026_dir"] / "NDVI.tif"
        d_ndvi_p = BACKEND_DIR / "media" / "satellite" / "change_detection_v2" / f"village_{vid}" / "s2_2024_2026" / "delta_ndvi.tif"
        with rasterio.open(s2_24) as a, rasterio.open(s2_26) as b, rasterio.open(d_ndvi_p) as c:
            va, vb, vc = a.read(1), b.read(1), c.read(1)
            m = np.isfinite(va) & np.isfinite(vb) & (vc != -9999.0) & np.isfinite(vc)
            max_err = float(np.max(np.abs((vb[m] - va[m]) - vc[m]))) if np.any(m) else 999.0
            diff_checks.append((vid, str(c.crs), c.nodata, str(c.dtypes[0]), round(max_err, 7)))

    # A2: Scientific Assessment Consistency
    cred = sum(1 for v in cd["villages"] if v["scientific_interpretation_status"] == "CREDIBLE_PATTERN")
    cond = sum(1 for v in cd["villages"] if v["scientific_interpretation_status"] == "CONDITIONAL_PATTERN")
    insuff = sum(1 for v in cd["villages"] if v["scientific_interpretation_status"] == "INSUFFICIENT_EVIDENCE")
    unrev = sum(1 for v in cd["villages"] if v["human_review_status"] == "UNREVIEWED")

    # A3: Model & Area Consistency
    all_v = list(Village.objects.all().order_by("id"))
    special_v = [v for v in all_v if v.monitoring_area_category == "special_monitoring_area"]
    admin_v = [v for v in all_v if v.monitoring_area_category != "special_monitoring_area"]

    hgb_ok = 0
    unet_ok = 0
    for v in admin_v:
        if resolve_village_model_raster(v.id, "hist_gb_9feat_v2").get("available"):
            hgb_ok += 1
        if resolve_village_model_raster(v.id, "unet_dice_v1").get("available"):
            unet_ok += 1

    # A4: Regional Aggregate Consistency (Original 20 + Expanded 82)
    p4_list = list(p4["villages"].values())
    p4_s2 = sum(1 for x in p4_list if x["technical_s2_status"] == "PASS")
    p4_s1 = sum(1 for x in p4_list if x["technical_s1_status"] == "PASS" and x["village_id"] != 3)
    p4_both = sum(1 for x in p4_list if x["technical_s2_status"] == "PASS" and x["technical_s1_status"] == "PASS" and x["village_id"] != 3)

    exp_s2 = sum(1 for x in cd["villages"] if x["s2_available"])
    exp_s1 = sum(1 for x in cd["villages"] if x["s1_available"])
    exp_both = sum(1 for x in cd["villages"] if x["s2_available"] and x["s1_available"])

    print(f"A1_BAD_DATES={len(bad_dates)} {bad_dates[:5]}")
    print(f"A1_DIFF_CHECKS={diff_checks}")
    print(f"A2_COUNTS: total={len(cd['villages'])}, CREDIBLE={cred}, CONDITIONAL={cond}, INSUFFICIENT={insuff}, UNREVIEWED={unrev}")
    print(f"A3_COUNTS: total={len(all_v)}, admin={len(admin_v)}, special={len(special_v)} ({[v.id for v in special_v]}), HGB={hgb_ok}/{len(admin_v)}, UNET={unet_ok}/{len(admin_v)}")
    print(f"A4_COUNTS: pilot=({p4_s2},{p4_s1},{p4_both})/20, expanded=({exp_s2},{exp_s1},{exp_both})/82, combined=({p4_s2+exp_s2},{p4_s1+exp_s1},{p4_both+exp_both})/102")


if __name__ == "__main__":
    main()
