"""
Django Management Command: acquire_sentinel2_optical

Acquires, clips, and processes Sentinel-2 Level-2A optical imagery (B02, B03, B04, B08, B11, B12, SCL)
for a target village. Computes Phase 4 spectral indices (NDVI, NDWI, SAVI, MNDWI) with cloud masking,
and aligns NDVI, NDWI, and SCL rasters to the village reference grid for Phase 8 Random Forest classification.

Usage:
  python backend/manage.py acquire_sentinel2_optical --village Gahmar
  python backend/manage.py acquire_sentinel2_optical --village Piplantri --max-cloud 20.0
  python backend/manage.py acquire_sentinel2_optical --village Saifai --force
  python backend/manage.py acquire_sentinel2_optical --all
"""

import os
import logging
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from django.utils import timezone

from villages.models import Village
from satellite.models import SatelliteScene, SpectralIndex
from satellite.services.concurrency import advisory_lock
from satellite.services.monitoring import has_valid_optical_artifacts
from satellite.services.quality import (
    validate_scene_band_artifacts,
    validate_scene_index_artifacts,
)
from satellite.services.search import search_sentinel2_scenes
from satellite.services.ingestion import ingest_sentinel2_scene
from satellite.services.indices import compute_scene_indices
from ml.train_random_forest import derive_and_align_optical_indices, resolve_village_instance

logger = logging.getLogger("satellite.optical")


class Command(BaseCommand):
    help = (
        "Acquire and process Sentinel-2 Level-2A optical bands (B02, B03, B04, B08, B11, B12, SCL), "
        "compute Phase 4 spectral indices (NDVI, NDWI, SAVI, MNDWI), and align optical rasters for ML."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--village",
            type=str,
            default=None,
            help="Name or ID of the village to process (e.g. 'Gahmar', 'Piplantri')"
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Acquire and process Sentinel-2 optical data for all villages in database"
        )
        parser.add_argument(
            "--scene-id",
            type=str,
            default=None,
            help="Specific Sentinel-2 scene ID to acquire (defaults to cleanest available)"
        )
        parser.add_argument(
            "--max-cloud",
            type=float,
            default=25.0,
            help="Maximum scene cloud cover percentage (default: 25.0)"
        )
        parser.add_argument(
            "--max-scenes",
            type=int,
            default=3,
            help="Maximum Sentinel-2 scenes to acquire/composite for cloud resilience (default: 3)"
        )
        parser.add_argument(
            "--cloud-buffer",
            type=int,
            default=0,
            help="Cloud edge dilation buffer in 10m pixels (default: 0)"
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Force re-download and re-computation even if optical rasters already exist"
        )

    def handle(self, *args, **options):
        village_name = options.get("village")
        process_all = options.get("all")
        scene_id = options.get("scene_id")
        max_cloud = options.get("max_cloud", 25.0)
        max_scenes = options.get("max_scenes", 3)
        cloud_buffer = options.get("cloud_buffer", 0)
        force_refresh = options.get("force", False)

        if not village_name and not process_all:
            raise CommandError("Please specify either --village <name/id> or --all to process all villages.")

        if process_all:
            villages = list(Village.objects.all().order_by("id"))
            self.stdout.write("=" * 80)
            self.stdout.write(f"BULK SENTINEL-2 OPTICAL & SPECTRAL INDICES ACQUISITION ({len(villages)} VILLAGES)")
            self.stdout.write("=" * 80)
            success_count, fail_count = 0, 0
            for idx, v in enumerate(villages, start=1):
                self.stdout.write(f"\n[{idx}/{len(villages)}] Processing '{v.name}' (ID: {v.id})...")
                try:
                    self.process_village(
                        v,
                        scene_id=None,
                        max_cloud=max_cloud,
                        max_scenes=max_scenes,
                        cloud_buffer=cloud_buffer,
                        force_refresh=force_refresh,
                    )
                    success_count += 1
                except Exception as exc:
                    fail_count += 1
                    self.stdout.write(self.style.WARNING(f"  [!] Failed for '{v.name}': {exc}"))
                    logger.warning(f"Error processing optical data for {v.name}: {exc}", exc_info=True)
            self.stdout.write("\n" + "=" * 80)
            self.stdout.write(self.style.SUCCESS(f"Complete: {success_count} succeeded, {fail_count} failed."))
            self.stdout.write("=" * 80)
        else:
            try:
                village = resolve_village_instance(village_name)
            except Exception:
                village = Village.objects.filter(name__iexact=village_name.strip()).first()
                if not village and village_name.isdigit():
                    village = Village.objects.filter(pk=int(village_name)).first()
            if not village:
                raise CommandError(f"Village '{village_name}' not found in database.")

            self.stdout.write("=" * 80)
            self.stdout.write("PHASE 4 & 8: SENTINEL-2 OPTICAL ACQUISITION & SPECTRAL INDICES")
            v_state = getattr(village, "state", "Uttar Pradesh")
            v_dist = getattr(village, "district", "Unknown")
            self.stdout.write(f"Target Village: {village.name} ({v_dist}, {v_state})")
            self.stdout.write("=" * 80)
            self.process_village(
                village,
                scene_id=scene_id,
                max_cloud=max_cloud,
                max_scenes=max_scenes,
                cloud_buffer=cloud_buffer,
                force_refresh=force_refresh,
            )

    def process_village(
        self,
        village,
        scene_id=None,
        max_cloud=25.0,
        max_scenes=3,
        cloud_buffer=0,
        force_refresh=False,
    ):
        with advisory_lock("optical_village", str(village.id)):
            return self._process_village_locked(
                village=village,
                scene_id=scene_id,
                max_cloud=max_cloud,
                max_scenes=max_scenes,
                cloud_buffer=cloud_buffer,
                force_refresh=force_refresh,
            )

    def _process_village_locked(
        self,
        village,
        scene_id=None,
        max_cloud=25.0,
        max_scenes=3,
        cloud_buffer=0,
        force_refresh=False,
    ):
        optical_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "optical", f"village_{village.id}")

        # 1. Idempotency Check (requires valid bands, all 4 spectral index GeoTIFFs+PNGs, & all aligned optical composites)
        has_aligned_optical = has_valid_optical_artifacts(
            village.id, require_provenance=True, require_obs_count=True
        )
        existing_scene = (
            SatelliteScene.objects.filter(village=village, status="completed", collection="sentinel-2-l2a").first()
            or SatelliteScene.objects.filter(village=village, status="completed", scene_id__istartswith="S2").first()
        )

        if (
            has_aligned_optical
            and existing_scene
            and not force_refresh
            and validate_scene_band_artifacts(existing_scene, settings.MEDIA_ROOT)
            and validate_scene_index_artifacts(existing_scene, settings.MEDIA_ROOT)
        ):
            self.stdout.write(
                self.style.SUCCESS(
                    f"  [✓] Optical rasters (NDVI, NDWI, SCL, obs_count, provenance), 7 bands, and 4 spectral indices "
                    f"already exist on disk for '{village.name}' (Scene: {existing_scene.scene_id})."
                )
            )
            return

        # 2. Scene Discovery
        target_scene_ids = []
        if not scene_id:
            self.stdout.write(f"Searching STAC for low-cloud Sentinel-2 scenes over '{village.name}'...")
            now = timezone.now()
            start_date = (now - timedelta(days=180)).strftime("%Y-%m-%d")

            search_res = search_sentinel2_scenes(
                village=village,
                start_date=start_date,
                max_cloud_cover=max_cloud,
                limit=10,
                buffer_km=2.5
            )
            scenes = search_res.get("scenes", [])

            # Broaden search if no scenes meet strict criteria
            if not scenes:
                self.stdout.write("  • No scenes found in last 180 days below cloud threshold; broadening search...")
                search_res = search_sentinel2_scenes(
                    village=village,
                    start_date="2023-01-01",
                    max_cloud_cover=100.0,
                    limit=20,
                    buffer_km=2.5
                )
                scenes = search_res.get("scenes", [])

            if not scenes:
                raise CommandError(f"No Sentinel-2 Level-2A optical scenes found intersecting {village.name}.")

            # Group candidates by MGRS tile so villages crossing tile seams acquire ALL intersecting tiles
            valid_scenes = [s for s in scenes if s.get("required_bands_available", True)] or scenes
            valid_scenes.sort(key=lambda s: (s.get("cloud_cover", 100.0), s.get("acquisition_date", "")))
            scenes_by_tile = {}
            for cand in valid_scenes:
                tid = cand.get("tile_id") or cand["scene_id"]
                scenes_by_tile.setdefault(tid, []).append(cand)

            required_tiles = list(scenes_by_tile.keys())
            budget = max(int(max_scenes), len(required_tiles))
            selected_cands = []
            round_idx = 0
            while len(selected_cands) < budget:
                added_any = False
                for tid in required_tiles:
                    bucket = scenes_by_tile[tid]
                    if round_idx < len(bucket) and len(selected_cands) < budget:
                        selected_cands.append(bucket[round_idx])
                        added_any = True
                if not added_any:
                    break
                round_idx += 1

            sid_to_tile = {}
            for cand in selected_cands:
                target_scene_ids.append(cand["scene_id"])
                sid_to_tile[cand["scene_id"]] = cand.get("tile_id") or cand["scene_id"]
                self.stdout.write(
                    f"  ✓ Candidate scene: {cand['scene_id']} "
                    f"(Tile: {cand.get('tile_id', 'N/A')} | Date: {cand.get('acquisition_date', '')[:10]} | "
                    f"Scene Cloud: {cand.get('cloud_cover', 0)}%)"
                )
        else:
            self.stdout.write(f"Using explicitly specified Sentinel-2 scene: {scene_id}")
            target_scene_ids = [scene_id]
            required_tiles = []
            sid_to_tile = {}

        # 3. Ingest Sentinel-2 Bands & Check Village-AOI Cloud Coverage per MGRS Tile
        ingested_scenes = []
        clean_tiles = set()
        for idx_num, sid in enumerate(target_scene_ids, start=1):
            self.stdout.write(
                f"Downloading/verifying Sentinel-2 Level-2A bands [{idx_num}/{len(target_scene_ids)}] ({sid})..."
            )
            ingest_res = ingest_sentinel2_scene(
                village=village,
                scene_id=sid,
                buffer_km=2.5,
                force_refresh=force_refresh
            )
            scene_record = ingest_res["scene"]
            ingested_scenes.append(scene_record)
            aoi_cloud = scene_record.aoi_cloud_cover
            if aoi_cloud is not None and aoi_cloud <= 5.0:
                tile_tag = sid_to_tile.get(sid) or sid
                clean_tiles.add(tile_tag)
            self.stdout.write(
                self.style.SUCCESS(
                    f"  ✓ Scene {sid}: {scene_record.bands.count()} bands | "
                    f"Village AOI Cloud: {aoi_cloud if aoi_cloud is not None else 'N/A'}%"
                )
            )
            # Only stop early once EVERY intersecting MGRS tile has achieved low-cloud coverage
            if (
                aoi_cloud is not None
                and aoi_cloud <= 5.0
                and not scene_id
                and (not required_tiles or len(clean_tiles) >= len(required_tiles))
            ):
                break

        # 4. Compute Spectral Indices (NDVI, NDWI, SAVI, MNDWI) with SCL Cloud Masking
        best_scene = sorted(
            ingested_scenes,
            key=lambda s: s.aoi_cloud_cover if s.aoi_cloud_cover is not None else s.cloud_cover,
        )[0]
        self.stdout.write(f"Computing Phase 4 spectral indices for best scene '{best_scene.scene_id}'...")
        idx_res = compute_scene_indices(
            scene=best_scene,
            mask_clouds=True,
            overwrite=force_refresh
        )
        computed_count = len(idx_res.get("indices", []))
        self.stdout.write(self.style.SUCCESS(f"  ✓ Computed {computed_count} spectral indices with SCL cloud masking"))

        # 5. Derive Aligned Optical Rasters (NDVI.tif, NDWI.tif, SCL.tif) for ML
        s2_raw_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "villages", str(village.id))
        ref_path = None

        # Check Copernicus DEM elevation first
        dem_elev = os.path.join(settings.MEDIA_ROOT, "satellite", "dem", f"village_{village.id}", "elevation_aligned.tif")
        if os.path.isfile(dem_elev):
            ref_path = dem_elev
        else:
            # Check SAR VV_db.tif
            sar_dir = os.path.join(settings.MEDIA_ROOT, "satellite", "sar", f"village_{village.id}")
            if os.path.isdir(sar_dir):
                for root, _, files in os.walk(sar_dir):
                    if "VV_db.tif" in files:
                        ref_path = os.path.join(root, "VV_db.tif")
                        break

        if ref_path and os.path.isfile(ref_path) and os.path.isdir(s2_raw_dir):
            self.stdout.write(f"Deriving and aligning 10m UTM optical rasters (NDVI, NDWI, SCL) for ML...")
            try:
                derived = derive_and_align_optical_indices(
                    village=village,
                    s2_raw_dir=s2_raw_dir,
                    ref_raster_path=ref_path,
                    optical_dir=optical_dir,
                    force=force_refresh,
                    cloud_buffer_pixels=cloud_buffer,
                )
                self.stdout.write(
                    self.style.SUCCESS(
                        f"  ✓ Saved aligned optical features in {optical_dir}:\n"
                        f"      • {os.path.basename(derived['ndvi'])}\n"
                        f"      • {os.path.basename(derived['ndwi'])}\n"
                        f"      • {os.path.basename(derived['scl'])}"
                    )
                )
            except Exception as align_exc:
                self.stdout.write(
                    self.style.WARNING(
                        f"  [!] Note: Immediate optical grid alignment deferred ({align_exc}). "
                        f"train_rf_model will align automatically."
                    )
                )
        else:
            self.stdout.write(
                "  • Reference grid (DEM/SAR) not yet on disk; "
                "train_rf_model will derive and align NDVI/NDWI/SCL once DEM is acquired."
            )

        self.stdout.write(self.style.SUCCESS(f"✓ Optical acquisition and spectral indices complete for '{village.name}'."))
