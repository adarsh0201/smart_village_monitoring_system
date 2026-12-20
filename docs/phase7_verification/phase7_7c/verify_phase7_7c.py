"""
Phase 7.7C C4–C5 — Post-Import Validation & Acceptance Gate.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

import django

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from rest_framework.test import APIClient
from ml.experiments.phase5.run_phase5_2b import write_csv
from satellite.models import SatelliteBand, SatelliteScene, SpectralIndex
from villages.models import RegistryImportLog, Village

OUT_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7c"
OUT_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_MANIFEST_77B = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7b" / "database_backup_manifest.json"


def main() -> None:
    all_v = list(Village.objects.all().order_by("id"))
    verified = [v for v in all_v if v.monitoring_area_category == "verified_administrative_village"]
    special = [v for v in all_v if v.monitoring_area_category == "special_monitoring_area"]

    assert len(all_v) == 102, f"Expected 102 total, got {len(all_v)}"
    assert len(verified) == 100, f"Expected 100 verified, got {len(verified)}"
    assert len(special) == 2, f"Expected 2 special, got {len(special)}"

    state_dist = dict(Counter(v.state for v in verified))
    expected_dist = {
        "Rajasthan": 10, "Uttar Pradesh": 15, "Madhya Pradesh": 10, "Punjab": 10,
        "Maharashtra": 10, "Gujarat": 10, "Odisha": 10, "Karnataka": 10, "Bihar": 10, "Assam": 5,
    }
    assert state_dist == expected_dist, f"State mismatch: {state_dist}"

    census_codes = [v.census_village_code for v in verified]
    assert all(c and len(c) >= 1 for c in census_codes)
    assert len(set(census_codes)) == 100, "Duplicate census_village_code!"
    assert all(v.lgd_code is None for v in all_v), "lgd_code should remain None!"
    assert all(v.boundary and v.boundary.valid for v in all_v), "Invalid boundary!"

    # Verify original 20 IDs & geometry checksums preserved
    prev_m = json.loads(BACKUP_MANIFEST_77B.read_text(encoding="utf-8"))
    for snap in prev_m["villages_snapshot"]:
        v = Village.objects.get(pk=snap["id"])
        g_sha = hashlib.sha256((v.boundary.wkt if v.boundary else "").encode("utf-8")).hexdigest()
        assert g_sha == snap["boundary_sha256"], f"Geometry changed for existing village {v.id}"

    # Verify API compatibility on a newly registered village (no satellite data)
    client = APIClient()
    new_v = next(v for v in verified if v.id not in prev_m["existing_village_ids"])
    r_list = client.get("/api/villages/")
    assert r_list.status_code == 200 and len(r_list.json()) == 102
    r_an = client.get(f"/api/villages/{new_v.id}/analytics/")
    assert r_an.status_code == 200 and r_an.json()["available"] is False
    r_env = client.get(f"/api/satellite/villages/{new_v.id}/environment-layers/")
    assert r_env.status_code == 200 and r_env.json()["layers"]["ndvi"]["available"] is False

    # Write deliverables
    reg_rows = [
        {
            "id": v.id,
            "name": v.name,
            "district": v.district,
            "subdistrict": v.subdistrict,
            "state": v.state,
            "monitoring_area_category": v.monitoring_area_category,
            "registry_status": v.registry_status,
            "census_village_code": v.census_village_code or "",
            "source_identifier_namespace": v.source_identifier_namespace,
            "lgd_code": v.lgd_code or "",
            "area_hectares": v.area_hectares,
            "monitoring_status": v.monitoring_status,
        }
        for v in all_v
    ]
    write_csv(OUT_DIR / "registered_102_monitoring_locations.csv", list(reg_rows[0].keys()), reg_rows)

    integrity = {
        "gate_status": "PASS",
        "total_monitoring_locations": len(all_v),
        "verified_administrative_villages": len(verified),
        "special_monitoring_areas": len(special),
        "state_distribution": state_dist,
        "unique_census_codes": len(set(census_codes)),
        "existing_20_geometries_preserved": True,
        "satellite_scenes_count": SatelliteScene.objects.count(),
        "satellite_bands_count": SatelliteBand.objects.count(),
        "spectral_indices_count": SpectralIndex.objects.count(),
        "api_102_villages_compatible": True,
    }
    (OUT_DIR / "database_integrity_verification.json").write_text(json.dumps(integrity, indent=2), encoding="utf-8")
    (OUT_DIR / "authoritative_village_import_manifest.json").write_text(
        json.dumps(
            {
                "phase": "7.7C",
                "imported_new_villages": 82,
                "existing_verified_villages": 18,
                "special_monitoring_areas": 2,
                "identifier_correction": "Stored Survey of India vlcode in census_village_code (namespace=census_2011_vlcode); lgd_code kept None.",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("Phase 7.7C Gate PASS: 100 verified + 2 special = 102 monitoring locations.")


if __name__ == "__main__":
    main()
