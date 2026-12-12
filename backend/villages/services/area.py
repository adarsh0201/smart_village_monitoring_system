"""
Validated Projected & Equal-Area Calculation Utilities.

Ensures areas are NEVER computed directly from geographic degrees (EPSG:4326).
Uses WGS 84 / NSIDC EASE-Grid 2.0 Global Equal Area (EPSG:6933) for vector
geometries and verifies meter-based CRS units for raster pixel area calculations.
"""

from pyproj import CRS, Transformer
import shapely.geometry
from shapely.ops import transform


EQUAL_AREA_CRS = "EPSG:6933"


def calculate_geometry_area_hectares(geom_wgs84):
    """
    Compute exact area in hectares and km^2 for a WGS84 (EPSG:4326) geometry
    by projecting into an equal-area projection (EPSG:6933, meters^2).
    """
    if geom_wgs84 is None:
        return {"area_hectares": 0.0, "area_sq_km": 0.0, "method": EQUAL_AREA_CRS}

    if hasattr(geom_wgs84, "geojson"):
        import json
        shp = shapely.geometry.shape(json.loads(geom_wgs84.geojson))
    else:
        shp = geom_wgs84

    transformer = Transformer.from_crs("EPSG:4326", EQUAL_AREA_CRS, always_xy=True)
    projected = transform(transformer.transform, shp)
    area_m2 = float(projected.area)
    area_ha = area_m2 / 10000.0
    return {
        "area_hectares": round(area_ha, 4),
        "area_sq_km": round(area_ha / 100.0, 6),
        "method": EQUAL_AREA_CRS,
    }


def get_raster_pixel_area_hectares(crs, affine_transform):
    """
    Compute pixel area in hectares from a raster CRS and affine transform.
    Raises ValueError if the raster is in geographic degrees instead of meters.
    """
    if crs is None:
        raise ValueError("Raster CRS is missing; cannot verify linear units for area calculation.")
    parsed_crs = CRS.from_user_input(crs)
    if parsed_crs.is_geographic:
        raise ValueError(
            f"Cannot compute pixel area directly from geographic degree CRS ({parsed_crs.to_string()}). "
            "Reproject to a projected meter-based CRS (e.g. UTM or EPSG:6933) first."
        )
    pixel_width_m = abs(float(affine_transform.a))
    pixel_height_m = abs(float(affine_transform.e))
    pixel_area_m2 = pixel_width_m * pixel_height_m
    return pixel_area_m2 / 10000.0
