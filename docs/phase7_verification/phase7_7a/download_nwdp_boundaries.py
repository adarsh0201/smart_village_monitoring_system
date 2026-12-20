"""
Phase 7.7A Stage 2 — Controlled Download of Survey of India Village Boundaries from NWDP.

Saves original zip files unchanged to:
  backend/media/authoritative_village_boundaries/nwdp/<state_slug>/
Extracts GeoJSON, inspects CRS/fields/feature count, and updates nwdp_boundary_source_manifest.json.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEST_ROOT = ROOT / "backend" / "media" / "authoritative_village_boundaries" / "nwdp"
OUT_DIR = ROOT / "docs" / "phase7_verification" / "phase7_7a"
MANIFEST_PATH = OUT_DIR / "nwdp_boundary_source_manifest.json"

STATE_RESOURCES = {
    "rajasthan": (
        "Rajasthan",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/fac4d409-954a-477d-8124-6607fcbd5a74/download/vb_soi_rj_geojson.zip",
    ),
    "uttar_pradesh": (
        "Uttar Pradesh",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/4756a27b-afc6-470f-af40-b418d830e298/download/vb_soi_up_geojson.zip",
    ),
    "madhya_pradesh": (
        "Madhya Pradesh",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/6312f443-cbb0-4bad-b889-daf09d45d39f/download/vb_soi_mp_geojson.zip",
    ),
    "punjab": (
        "Punjab",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/2d014771-e5ff-4ee4-8b3d-730daa2e0d88/download/vb_soi_pb_geojson.zip",
    ),
    "maharashtra": (
        "Maharashtra",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/41bc7681-d90c-4338-8fdc-35f5f98bc417/download/vb_soi_mh_geojson.zip",
    ),
    "gujarat": (
        "Gujarat",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/4ce4dc83-fe99-4394-b4db-55b51554828c/download/vb_soi_gj_geojson.zip",
    ),
    "odisha": (
        "Odisha",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/8b78c6a6-1e58-485f-bb37-c7812fb93d18/download/vb_soi_or_geojson.zip",
    ),
    "karnataka": (
        "Karnataka",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/1fd9b5a0-2a73-4404-9e45-7c1f3968e545/download/vb_soi_ka_geojson.zip",
    ),
    "bihar": (
        "Bihar",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/6f68ad30-a395-4037-a64a-ff42b3fd5a25/download/vb_soi_br_geojson.zip",
    ),
    "assam": (
        "Assam",
        "https://nwdp.nwic.gov.in/dataset/9bad17f2-9d88-428d-98ad-831ef01ae2e4/resource/bd9571d5-4874-4cfd-a78e-9d1fdddbe0b2/download/vb_soi_as_geojson.zip",
    ),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--states", nargs="+", required=True)
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DEST_ROOT.mkdir(parents=True, exist_ok=True)

    manifest = (
        json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if MANIFEST_PATH.is_file()
        else {
            "portal": "National Water Data Portal (NWDP)",
            "dataset_url": "https://nwdp.nwic.gov.in/dataset/village-boundary",
            "publisher": "Geological Survey of India (via NWDP)",
            "boundary_authority": "Survey of India",
            "license": "Other (Open)",
            "metadata_created": "2025-05-01T11:00:03.203845",
            "metadata_modified": "2025-05-02T12:08:59.039899",
            "states": {},
        }
    )

    for slug in args.states:
        state_name, url = STATE_RESOURCES[slug]
        s_dir = DEST_ROOT / slug
        s_dir.mkdir(parents=True, exist_ok=True)
        zip_name = url.split("/")[-1]
        zip_path = s_dir / zip_name

        if not zip_path.is_file() or zip_path.stat().st_size == 0:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=180) as resp, open(zip_path, "wb") as out_f:
                while True:
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    out_f.write(chunk)
            ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        else:
            ts = manifest.get("states", {}).get(slug, {}).get("download_timestamp_utc") or datetime.datetime.now(
                datetime.timezone.utc
            ).isoformat()

        # Extract GeoJSON if not already extracted
        with zipfile.ZipFile(zip_path, "r") as zf:
            geojson_members = [m for m in zf.namelist() if m.lower().endswith((".geojson", ".json"))]
            for m in geojson_members:
                target = s_dir / Path(m).name
                if not target.is_file():
                    with zf.open(m) as src, open(target, "wb") as dst:
                        while True:
                            chunk = src.read(1024 * 256)
                            if not chunk:
                                break
                            dst.write(chunk)

        gj_files = sorted(s_dir.glob("*.geojson")) + sorted(s_dir.glob("*.json"))
        gj_path = gj_files[0]

        # Inspect GeoJSON metadata via json
        data = json.loads(gj_path.read_text(encoding="utf-8"))
        feats = data.get("features", [])
        feat_count = len(feats)
        crs_obj = data.get("crs", {})
        crs_str = (
            crs_obj.get("properties", {}).get("name")
            if isinstance(crs_obj, dict)
            else None
        ) or "urn:ogc:def:crs:OGC:1.3:CRS84 (WGS84)"
        first_feat = feats[0] if feats else {}
        geom_type = first_feat.get("geometry", {}).get("type", "Unknown")
        first_props = dict(first_feat.get("properties") or {})
        props = list(first_props.keys())

        manifest["states"][slug] = {
            "state": state_name,
            "source_url": url,
            "zip_filename": zip_name,
            "zip_size_bytes": zip_path.stat().st_size,
            "zip_sha256": sha256_file(zip_path),
            "geojson_filename": gj_path.name,
            "geojson_size_bytes": gj_path.stat().st_size,
            "download_timestamp_utc": ts,
            "crs": crs_str,
            "geometry_type": geom_type,
            "feature_count": feat_count,
            "property_fields": props,
            "sample_properties": first_props,
        }
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"[NWDP] {state_name}: {feat_count} features | CRS={crs_str} | fields={props[:8]}")


if __name__ == "__main__":
    main()
