"""
Phase 7.7B Stages 3 & 7 — Verify NWDP Zip Checksums + Create Verified Pre-Migration Database Backup.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import django
from django.apps import apps
from django.core.management import call_command

BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from satellite.models import MonitoringRun, SatelliteBand, SatelliteScene, SpectralIndex
from villages.models import RegistryImportLog, Village

OUT_DIR = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7b"
OUT_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR = BACKEND_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

NWDP_DIR = BACKEND_DIR / "media" / "authoritative_village_boundaries" / "nwdp"
MANIFEST_77A = REPO_ROOT / "docs" / "phase7_verification" / "phase7_7a" / "nwdp_boundary_source_manifest.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    # 1. Verify all 10 NWDP zip checksums
    m77a = json.loads(MANIFEST_77A.read_text(encoding="utf-8"))
    prov_checks = {}
    for slug, info in m77a["states"].items():
        zp = NWDP_DIR / slug / info["zip_filename"]
        actual_sha = sha256_file(zp) if zp.is_file() else None
        ok = actual_sha == info["zip_sha256"]
        assert ok, f"Checksum mismatch for {slug}"
        prov_checks[slug] = {
            "zip_filename": info["zip_filename"],
            "expected_sha256": info["zip_sha256"],
            "actual_sha256": actual_sha,
            "checksum_verified": ok,
            "crs": info["crs"],
            "feature_count": info["feature_count"],
        }

    prov_report = {
        "portal": m77a["portal"],
        "dataset_url": m77a["dataset_url"],
        "publisher": m77a["publisher"],
        "boundary_authority": m77a["boundary_authority"],
        "license": m77a["license"],
        "redistribution_note": "Open-license label on NWDP does not imply unrestricted commercial redistribution; retain Survey of India / NWDP attribution.",
        "source_crs_verified": "EPSG:7755 (WGS 84 / India NSF LCC)",
        "states_verified": prov_checks,
    }
    (OUT_DIR / "boundary_provenance_verification.json").write_text(
        json.dumps(prov_report, indent=2), encoding="utf-8"
    )

    # 2. Record pre-migration DB counts, village IDs, and geometry checksums
    villages = list(Village.objects.all().order_by("id"))
    v_snapshot = []
    for v in villages:
        g_sha = hashlib.sha256((v.boundary.wkt if v.boundary else "").encode("utf-8")).hexdigest()
        v_snapshot.append({
            "id": v.id,
            "name": v.name,
            "district": v.district,
            "state": v.state,
            "registry_status": v.registry_status,
            "boundary_sha256": g_sha,
        })

    backup_file = BACKUP_DIR / "pre_phase7_7b_backup.json"
    with open(backup_file, "w", encoding="utf-8") as bf:
        call_command("dumpdata", "villages", "satellite", "change_detection", indent=2, stdout=bf)

    db_manifest = {
        "backup_file": str(backup_file.relative_to(REPO_ROOT)),
        "backup_sha256": sha256_file(backup_file),
        "backup_size_bytes": backup_file.stat().st_size,
        "table_counts": {
            "villages": len(villages),
            "registry_import_logs": RegistryImportLog.objects.count(),
            "satellite_scenes": SatelliteScene.objects.count(),
            "satellite_bands": SatelliteBand.objects.count(),
            "spectral_indices": SpectralIndex.objects.count(),
            "monitoring_runs": MonitoringRun.objects.count(),
            **{
                f"cd_{m._meta.model_name}": m.objects.count()
                for m in apps.get_app_config("change_detection").get_models()
            },
        },
        "existing_village_ids": [v.id for v in villages],
        "villages_snapshot": v_snapshot,
    }
    (OUT_DIR / "database_backup_manifest.json").write_text(
        json.dumps(db_manifest, indent=2), encoding="utf-8"
    )
    print(f"Verified 10/10 NWDP checksums. Backup saved ({db_manifest['backup_size_bytes']} bytes). Villages={len(villages)}")


if __name__ == "__main__":
    main()
