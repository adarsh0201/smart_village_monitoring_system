"""
Native float32 pixel-probe service for Phase 4.5 difference GeoTIFFs.

Samples the original GeoTIFF directly using a 1x1 Rasterio Window read
after transforming EPSG:4326 (lat, lon) into the raster's native UTM CRS.
Never samples the warped EPSG:3857 PNG and never loads entire rasters.
"""

import math
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.windows import Window

from change_detection.services.phase4_metadata_service import (
    Phase4MetadataError,
    get_village_change_detection_record,
    get_village_year_pair_record,
    load_phase4_metadata_artifact,
)
from change_detection.services.raster_inventory import (
    EXCLUDED_S1_VILLAGE_IDS,
    RasterPathSecurityError,
    inspect_raster_file,
    resolve_controlled_raster_path,
)
from change_detection.services.raster_renderer import (
    LayerExcludedError,
    RasterUnavailableError,
    UnknownVillageOrLayerError,
)
from change_detection.visualization_config import (
    NODATA_VALUE,
    S1_LAYER_IDS,
    get_layer_config,
)

PROBE_UNITS: Dict[str, str] = {
    "delta_ndvi": "unitless index difference",
    "delta_ndwi": "unitless index difference",
    "delta_vv_db": "dB difference",
    "delta_vh_db": "dB difference",
    "delta_cr_db": "dB difference",
    "delta_rvi": "unitless index difference",
}


def validate_coordinates(lat: float, lon: float) -> None:
    """Validate finite EPSG:4326 latitude and longitude bounds."""
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise ValueError("Latitude and longitude must be finite numbers.")
    if not (-90.0 <= lat <= 90.0):
        raise ValueError(f"Latitude out of valid range [-90, 90]: {lat}")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError(f"Longitude out of valid range [-180, 180]: {lon}")


def probe_difference_pixel(
    village_id: int,
    layer_id: str,
    latitude: float,
    longitude: float,
    media_root: Optional[str] = None,
    metadata_path: Optional[Path] = None,
    pair_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Sample a single pixel from the original Phase 4.5 float32 GeoTIFF.

    Transforms (longitude, latitude) from EPSG:4326 to the source raster CRS,
    checks raster bounds, and performs a 1x1 windowed read without loading the
    full raster into memory.
    """
    validate_coordinates(latitude, longitude)

    try:
        get_layer_config(layer_id)
    except KeyError as exc:
        raise UnknownVillageOrLayerError(f"Unknown layer identifier: {layer_id!r}") from exc

    if isinstance(village_id, bool) or not isinstance(village_id, int) or village_id <= 0:
        raise UnknownVillageOrLayerError(f"Invalid village_id: {village_id!r}")

    village_name = f"Village {village_id}"
    cohort = None
    exclusion_reason = None
    default_meta = Path(__file__).resolve().parents[1] / "data" / "phase4_metadata.json"
    if pair_id in ("2024_2025", "2025_2026"):
        yr_rec = get_village_year_pair_record(village_id, pair_id)
        if yr_rec is None:
            raise UnknownVillageOrLayerError(f"Unsupported year pair {pair_id} for village {village_id}")
        village_name = yr_rec["village_entry"]["village_name"]
        cohort = yr_rec["village_entry"]["cohort"]
        pdata = yr_rec["pair_data"]
        exclusion_reason = pdata.get("s1_exclusion_reason") if layer_id in S1_LAYER_IDS else pdata.get("s2_exclusion_reason")
    elif metadata_path is not None or default_meta.is_file():
        try:
            if metadata_path is not None:
                artifact = load_phase4_metadata_artifact(metadata_path=metadata_path)
                vrec = artifact["villages"].get(str(village_id))
                if vrec is None:
                    raise UnknownVillageOrLayerError(f"Unknown village_id: {village_id}")
                village_name = vrec["village_name"]
                cohort = "original_pilot_20"
            else:
                resolved = get_village_change_detection_record(village_id)
                if resolved is None:
                    raise UnknownVillageOrLayerError(f"Unknown village_id: {village_id}")
                cohort = resolved["cohort"]
                vrec = resolved["record"]
                village_name = vrec["village_name"]
                if cohort == "expanded_monitoring_100":
                    exclusion_reason = (
                        vrec.get("s1_exclusion_reason")
                        if layer_id in S1_LAYER_IDS
                        else vrec.get("s2_exclusion_reason")
                    )
        except Phase4MetadataError:
            pass

    if exclusion_reason is None and pair_id in (None, "2024_2026") and village_id in EXCLUDED_S1_VILLAGE_IDS and layer_id in S1_LAYER_IDS:
        exclusion_reason = EXCLUDED_S1_VILLAGE_IDS[village_id]

    if exclusion_reason is not None:
        raise LayerExcludedError(
            f"Layer {layer_id} is excluded for {village_name} (ID {village_id}): {exclusion_reason}",
            exclusion_reason=exclusion_reason,
        )

    try:
        inv = inspect_raster_file(
            village_id=village_id,
            village_name=village_name,
            layer_id=layer_id,
            media_root=media_root,
            cohort=cohort,
            exclusion_reason=exclusion_reason,
            pair_id=pair_id,
        )
        raster_path = resolve_controlled_raster_path(
            village_id=village_id,
            layer_id=layer_id,
            media_root=media_root,
            cohort=cohort,
            pair_id=pair_id,
        )
    except RasterPathSecurityError as exc:
        raise UnknownVillageOrLayerError(str(exc)) from exc

    if not inv.get("available"):
        status = inv.get("status", "unavailable")
        if status == "excluded_with_reason":
            raise LayerExcludedError(
                inv.get("exclusion_reason", "Layer excluded"),
                exclusion_reason=inv.get("exclusion_reason", "EXCLUDED_WITH_REASON"),
            )
        raise RasterUnavailableError(
            inv.get("error") or f"Raster unavailable ({status}) for village {village_id}, layer {layer_id}"
        )

    try:
        with rasterio.open(raster_path) as src:
            if src.crs is None:
                raise RasterUnavailableError("Source raster has no CRS.")
            native_crs = src.crs.to_string()
            src_dtype = str(src.dtypes[0]) if src.dtypes else "float32"
            src_nodata = float(src.nodata) if src.nodata is not None and np.isfinite(src.nodata) else NODATA_VALUE

            tx = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
            x_native, y_native = tx.transform(longitude, latitude)
            row, col = src.index(x_native, y_native)

            if row < 0 or row >= src.height or col < 0 or col >= src.width:
                return {
                    "village_id": village_id,
                    "layer": layer_id,
                    "coordinates": {
                        "latitude": latitude,
                        "longitude": longitude,
                        "crs": "EPSG:4326",
                    },
                    "source_pixel": {
                        "valid": False,
                        "status": "outside_raster",
                        "value": None,
                        "row": int(row),
                        "col": int(col),
                        "dtype": src_dtype,
                        "crs": native_crs,
                        "nodata": src_nodata,
                    },
                    "interpretation": {
                        "comparison": "2026 minus 2024",
                        "unit": PROBE_UNITS[layer_id],
                        "note": (
                            "Selected coordinates fall outside the village analysis raster extent; "
                            "no neighboring pixel was sampled."
                        ),
                    },
                }

            window_arr = src.read(1, window=Window(col, row, 1, 1))
            raw_val = float(window_arr[0, 0])
            is_valid = bool(
                np.isfinite(raw_val)
                and raw_val != src_nodata
                and raw_val != NODATA_VALUE
            )

            return {
                "village_id": village_id,
                "layer": layer_id,
                "coordinates": {
                    "latitude": latitude,
                    "longitude": longitude,
                    "crs": "EPSG:4326",
                },
                "source_pixel": {
                    "valid": is_valid,
                    "status": "ok" if is_valid else "nodata",
                    "value": raw_val if is_valid else None,
                    "row": int(row),
                    "col": int(col),
                    "dtype": src_dtype,
                    "crs": native_crs,
                    "nodata": src_nodata,
                },
                "interpretation": {
                    "comparison": "2026 minus 2024",
                    "unit": PROBE_UNITS[layer_id],
                    "note": (
                        "Single-pixel difference between October–November 2026 and "
                        "October–November 2024 observations; does not represent the entire "
                        "village or establish environmental causation."
                        if is_valid
                        else "Pixel is masked/NoData in the source GeoTIFF."
                    ),
                },
            }
    except (LayerExcludedError, UnknownVillageOrLayerError, RasterUnavailableError):
        raise
    except Exception as exc:
        raise RasterUnavailableError(
            f"Failed to sample source GeoTIFF for village {village_id}, layer {layer_id}: {exc}"
        ) from exc
