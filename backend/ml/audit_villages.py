"""
Audit all registered villages across PostgreSQL and local GeoTIFF storage.
Produces a machine-readable JSON inventory and human-readable console summary.
"""

import json
import os
import sys

import django
import numpy as np
import rasterio

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.conf import settings  # noqa: E402
from villages.models import Village  # noqa: E402
from villages.views import build_village_data_quality_summary  # noqa: E402
from satellite.models import SatelliteScene  # noqa: E402


def inspect_raster(path):
    if not path or not os.path.isfile(path):
        return {"exists": False}
    try:
        with rasterio.open(path) as src:
            arr = src.read(1)
            nodata = src.nodata
            if np.issubdtype(arr.dtype, np.floating):
                valid = np.isfinite(arr) & (arr != -9999.0)
                if nodata is not None and not np.isnan(nodata):
                    valid &= arr != nodata
            else:
                valid = arr != (nodata if nodata is not None else 0)
            vals = arr[valid]
            return {
                "exists": True,
                "shape": list(src.shape),
                "crs": src.crs.to_string() if src.crs else None,
                "nodata": None if (nodata is not None and isinstance(nodata, float) and np.isnan(nodata)) else nodata,
                "valid_px": int(valid.sum()),
                "total_px": int(arr.size),
                "min": round(float(vals.min()), 4) if vals.size else None,
                "max": round(float(vals.max()), 4) if vals.size else None,
            }
    except Exception as exc:
        return {"exists": True, "error": str(exc)}


def run_audit(output_json=None):
    media = settings.MEDIA_ROOT
    audit = []

    for v in Village.objects.all().order_by("id"):
        s1_scenes = list(
            SatelliteScene.objects.filter(village=v, collection__icontains="sentinel-1").order_by("-acquisition_date")
        )
        s2_scenes = list(
            SatelliteScene.objects.filter(village=v, collection="sentinel-2-l2a").order_by("-acquisition_date")
        )
        dem_dir = os.path.join(media, "satellite", "dem", f"village_{v.id}")
        wc_path = os.path.join(media, "satellite", "worldcover", f"village_{v.id}", "worldcover_aligned.tif")
        if not os.path.isfile(wc_path):
            wc_path = os.path.join(dem_dir, "worldcover_aligned.tif")
        pred_path = os.path.join(media, "satellite", "worldcover", f"village_{v.id}", "rf_predicted_lulc.tif")
        opt_dir = os.path.join(media, "satellite", "optical", f"village_{v.id}")
        sar_dir = os.path.join(media, "satellite", "sar", f"village_{v.id}")
        vv_p, vh_p = None, None
        if os.path.isdir(sar_dir):
            for r, _, files in os.walk(sar_dir):
                if "VV_db.tif" in files and "VH_db.tif" in files:
                    vv_p = os.path.join(r, "VV_db.tif")
                    vh_p = os.path.join(r, "VH_db.tif")
                    break

        dq = build_village_data_quality_summary(
            v.id, lulc_available=os.path.isfile(pred_path), is_rf_model=os.path.isfile(pred_path)
        )

        row = {
            "id": v.id,
            "name": v.name,
            "state": v.state,
            "district": v.district,
            "has_boundary": v.boundary is not None,
            "boundary_srid": v.boundary.srid if v.boundary else None,
            "area_hectares": v.area_hectares,
            "s1_count": len(s1_scenes),
            "s2_count": len(s2_scenes),
            "latest_s1": s1_scenes[0].acquisition_date.strftime("%Y-%m-%d") if s1_scenes else None,
            "latest_s2": s2_scenes[0].acquisition_date.strftime("%Y-%m-%d") if s2_scenes else None,
            "vv": inspect_raster(vv_p),
            "vh": inspect_raster(vh_p),
            "elev": inspect_raster(os.path.join(dem_dir, "elevation_aligned.tif")),
            "slope": inspect_raster(os.path.join(dem_dir, "slope_aligned.tif")),
            "wc": inspect_raster(wc_path),
            "ndvi": inspect_raster(os.path.join(opt_dir, "NDVI.tif")),
            "ndwi": inspect_raster(os.path.join(opt_dir, "NDWI.tif")),
            "scl": inspect_raster(os.path.join(opt_dir, "SCL.tif")),
            "pred": inspect_raster(pred_path),
            "quality_status": dq["status_code"],
            "valid_optical_coverage_pct": dq["valid_optical_coverage_pct"],
        }
        audit.append(row)
        print(
            f"ID={v.id:2d} {v.name:12s} ({v.state[:2]}) | Bnd={str(row['has_boundary']):5s} | "
            f"S1={row['s1_count']} VV={str(row['vv']['exists']):5s} | DEM={str(row['elev']['exists']):5s} | "
            f"WC={str(row['wc']['exists']):5s} | S2={row['s2_count']} NDVI={str(row['ndvi']['exists']):5s} "
            f"(min={row['ndvi'].get('min')}) | Pred={str(row['pred']['exists']):5s} | Status={row['quality_status']}"
        )

    if output_json:
        os.makedirs(os.path.dirname(output_json), exist_ok=True)
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(audit, f, indent=2)
    return audit


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BACKEND_DIR, "data", "village_coverage_audit.json")
    run_audit(out)
