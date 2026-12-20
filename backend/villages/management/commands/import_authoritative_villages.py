"""
Phase 7.7B Stage 8 — Idempotent, Dry-Run Capable Management Command for Importing
the 82 Proposed Authoritative Survey of India Villages.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

import pyproj
import shapely
import shapely.geometry
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, Point, Polygon
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from villages.models import RegistryImportLog, Village

EXPECTED_NEW_STATE_COUNTS = {
    "Rajasthan": 7,
    "Madhya Pradesh": 10,
    "Punjab": 10,
    "Maharashtra": 10,
    "Gujarat": 10,
    "Odisha": 10,
    "Karnataka": 10,
    "Bihar": 10,
    "Assam": 5,
}

TX_4326_TO_6933 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True)


class Command(BaseCommand):
    help = "Validate and (when --commit is passed) import 82 authoritative NWDP villages."

    def add_arguments(self, parser):
        default_gj = (
            Path(__file__).resolve().parents[4]
            / "docs"
            / "phase7_verification"
            / "phase7_7a"
            / "proposed_100_village_boundaries.geojson"
        )
        parser.add_argument("--geojson", type=str, default=str(default_gj))
        parser.add_argument("--dry-run", action="store_true", default=False)
        parser.add_argument("--commit", action="store_true", default=False)
        parser.add_argument("--report-csv", type=str, default="")

    def handle(self, *args, **options):
        dry_run = options["dry_run"] or not options["commit"]
        gj_path = Path(options["geojson"])
        if not gj_path.is_file():
            raise CommandError(f"GeoJSON not found: {gj_path}")

        data = json.loads(gj_path.read_text(encoding="utf-8"))
        features = data.get("features", [])
        new_features = [f for f in features if not (f.get("properties") or {}).get("existing_village_id")]

        existing_census = set(
            Village.objects.exclude(census_village_code__isnull=True)
            .exclude(census_village_code="")
            .values_list("census_village_code", flat=True)
        )
        existing_nds = set(Village.objects.values_list("name", "district", "state"))
        existing_geoms = [
            (v.id, v.name, shapely.geometry.shape(json.loads(v.boundary.geojson)))
            for v in Village.objects.exclude(boundary__isnull=True)
        ]

        seen_vlcodes = set()
        state_counts = Counter()
        report_rows = []
        valid_records = []

        for f in new_features:
            props = f.get("properties") or {}
            vc = str(props.get("vlcode", "")).strip()
            vname = str(props.get("village_name", "")).strip()
            subdist = str(props.get("subdistrict", "")).strip()
            dist = str(props.get("district", "")).strip()
            state = str(props.get("state", "")).strip()

            errors = []
            if not vc:
                errors.append("missing_vlcode")
            elif vc in seen_vlcodes or vc in existing_census:
                errors.append("duplicate_vlcode")
            seen_vlcodes.add(vc)

            if not vname or not dist or not state:
                errors.append("missing_hierarchy")
            if (vname, dist, state) in existing_nds:
                errors.append("duplicate_name_district_state")

            shp = shapely.geometry.shape(f.get("geometry"))
            if shp.is_empty or not shp.is_valid or shp.geom_type not in ("Polygon", "MultiPolygon"):
                errors.append("invalid_geometry")

            g6933 = shapely.transform(shp, lambda c: list(zip(*TX_4326_TO_6933.transform(c[:, 0], c[:, 1]))))
            area_ha = round(g6933.area / 10000.0, 4)
            if area_ha <= 0.0:
                errors.append("non_positive_area")

            overlap_names = [
                ename for _, ename, egeom in existing_geoms if shp.intersects(egeom) and shp.intersection(egeom).area > 0
            ]
            if overlap_names:
                errors.append(f"overlaps:{','.join(overlap_names)}")

            state_counts[state] += 1
            status_str = "READY_FOR_IMPORT" if not errors else f"REJECTED:{';'.join(errors)}"
            c4326 = shp.centroid
            report_rows.append({
                "village_uid": props.get("village_uid", ""),
                "vlcode": vc,
                "village_name": vname,
                "subdistrict": subdist,
                "district": dist,
                "state": state,
                "area_epsg6933_ha": area_ha,
                "centroid_lat": round(c4326.y, 6),
                "centroid_lon": round(c4326.x, 6),
                "validation_status": status_str,
            })

            if not errors:
                geos = GEOSGeometry(json.dumps(f["geometry"]), srid=4326)
                if isinstance(geos, Polygon):
                    geos = MultiPolygon(geos, srid=4326)
                valid_records.append({
                    "name": vname,
                    "district": dist,
                    "subdistrict": subdist,
                    "state": state,
                    "lgd_code": None,
                    "census_village_code": vc,
                    "source_identifier_namespace": "census_2011_vlcode",
                    "boundary_source": "Survey of India (via NWDP)",
                    "boundary_version": "2025-05-02",
                    "registry_status": "verified",
                    "monitoring_area_category": "verified_administrative_village",
                    "location": Point(c4326.x, c4326.y, srid=4326),
                    "boundary": geos,
                    "area_hectares": area_ha,
                })

        if dict(state_counts) != EXPECTED_NEW_STATE_COUNTS:
            raise CommandError(
                f"State distribution mismatch: expected {EXPECTED_NEW_STATE_COUNTS}, got {dict(state_counts)}"
            )

        if options["report_csv"]:
            out_p = Path(options["report_csv"])
            out_p.parent.mkdir(parents=True, exist_ok=True)
            with open(out_p, "w", newline="", encoding="utf-8") as cf:
                writer = csv.DictWriter(cf, fieldnames=list(report_rows[0].keys()))
                writer.writeheader()
                writer.writerows(report_rows)

        if len(valid_records) != len(new_features):
            raise CommandError(
                f"Validation failed for {len(new_features) - len(valid_records)} of {len(new_features)} villages."
            )

        if dry_run:
            self.stdout.write(
                self.style.SUCCESS(
                    f"[DRY-RUN] Validated {len(valid_records)}/82 new authoritative villages. Zero DB mutations."
                )
            )
            return

        with transaction.atomic():
            for rec in valid_records:
                Village.objects.create(**rec)
            RegistryImportLog.objects.create(
                source_organization="Survey of India (via NWDP)",
                dataset_name="NWDP Village Boundary 82-Village Expansion",
                source_url="https://nwdp.nwic.gov.in/dataset/village-boundary",
                dataset_version="2025-05-02",
                total_source_records=len(new_features),
                imported_records=len(valid_records),
            )
        self.stdout.write(self.style.SUCCESS(f"[COMMIT] Imported {len(valid_records)} new authoritative villages."))
