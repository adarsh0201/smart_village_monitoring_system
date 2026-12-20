"""
Phase 7.8F — API & Regression Verification for Expanded Change Detection.
Writes docs/phase7_verification/phase7_8/expanded_change_detection_api_verification.csv.
"""
from __future__ import annotations

import csv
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

OUT_CSV = REPO_ROOT / "docs" / "phase7_verification" / "phase7_8" / "expanded_change_detection_api_verification.csv"

TEST_CASES = [
    # (village_id, note)
    (42, "Neemra (Rajasthan, expanded complete)"),
    (22, "Gahmar (Uttar Pradesh, original pilot complete)"),
    (3, "Mandawa (Rajasthan, original pilot S1 excluded)"),
    (4, "Bhadla (Rajasthan, special monitoring area)"),
    (5, "Kuldhara (Rajasthan, special monitoring area)"),
    (52, "Sardarpur (Madhya Pradesh, expanded complete)"),
    (59, "Khizarpura (Punjab, expanded complete)"),
    (71, "Sawargaon Jahagir (Maharashtra, expanded complete)"),
    (84, "Sodvadar (Gujarat, expanded S1 excluded)"),
    (87, "Sipur (Gujarat, expanded S2 excluded)"),
    (90, "Khairpali (Odisha, expanded complete)"),
    (100, "Narasaihna Agrahara (Karnataka, expanded complete)"),
    (115, "Madhukar Chak Parmanandpur (Bihar, expanded complete)"),
    (121, "Birsing Halanga Char Pt I (Assam, expanded complete)"),
]


def main() -> None:
    client = APIClient()
    rows = []

    r_meta = client.get("/api/change-detection/phase4/metadata/")
    assert r_meta.status_code == 200, f"metadata status={r_meta.status_code}"
    meta_json = r_meta.json()
    assert len(meta_json["villages"]) == 20
    assert len(meta_json["expanded_villages"]) == 82
    assert meta_json["total_monitoring_locations"] == 102

    r_reg = client.get("/api/change-detection/phase4/reports/regions/")
    assert r_reg.status_code == 200, f"regions status={r_reg.status_code}"
    reg_json = r_reg.json()
    assert "regions" in reg_json and "expanded_regions" in reg_json
    assert len(reg_json["expanded_regions"]) == 10  # 9 states + all_expanded_villages

    for vid, note in TEST_CASES:
        v = Village.objects.get(pk=vid)
        cx, cy = v.boundary.centroid.x, v.boundary.centroid.y

        rs = client.get(f"/api/change-detection/villages/{vid}/phase4-summary/")
        rr = client.get(f"/api/change-detection/villages/{vid}/phase4-report/")
        rm_s2 = client.get(f"/api/change-detection/villages/{vid}/delta-map/?layer=delta_ndvi")
        rm_s1 = client.get(f"/api/change-detection/villages/{vid}/delta-map/?layer=delta_vv_db")
        rp_s2 = client.get(f"/api/change-detection/villages/{vid}/delta-probe/?layer=delta_ndvi&lat={cy}&lon={cx}")
        rp_s1 = client.get(f"/api/change-detection/villages/{vid}/delta-probe/?layer=delta_vv_db&lat={cy}&lon={cx}")

        assert rs.status_code == 200, f"v{vid} summary={rs.status_code}"
        assert rr.status_code == 200, f"v{vid} report={rr.status_code}"
        s_json = rs.json()
        s2_ok = s_json["optical_layers"]["available"]
        s1_ok = s_json["sar_layers"]["available"]

        assert rm_s2.status_code == (200 if s2_ok else 409), f"v{vid} rm_s2={rm_s2.status_code} expected s2_ok={s2_ok}"
        assert rm_s1.status_code == (200 if s1_ok else 409), f"v{vid} rm_s1={rm_s1.status_code} expected s1_ok={s1_ok}"
        assert rp_s2.status_code == (200 if s2_ok else 409), f"v{vid} rp_s2={rp_s2.status_code}"
        assert rp_s1.status_code == (200 if s1_ok else 409), f"v{vid} rp_s1={rp_s1.status_code}"

        rows.append({
            "village_id": vid,
            "village_name": v.name,
            "state": v.state,
            "cohort": s_json.get("cohort"),
            "summary_status": rs.status_code,
            "report_status": rr.status_code,
            "s2_available": s2_ok,
            "s1_available": s1_ok,
            "delta_ndvi_map_status": rm_s2.status_code,
            "delta_vv_map_status": rm_s1.status_code,
            "probe_ndvi_status": rp_s2.status_code,
            "probe_vv_status": rp_s1.status_code,
            "note": note,
        })

    with open(OUT_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"Phase 7.8F API Verification PASS: {len(rows)} representative villages across all 10 states verified.")


if __name__ == "__main__":
    main()
