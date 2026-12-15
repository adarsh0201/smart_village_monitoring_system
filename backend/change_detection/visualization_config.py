"""
Centralized scientific visualization configuration for Phase 4.5 difference layers.

Defines the six approved global symmetric diverging color scales, units,
NoData behavior, pole-clamping disclosures, and two-period temporal metadata.
"""

from dataclasses import dataclass, asdict
from typing import Dict, Any, Optional


COMPARISON_DESIGN: Dict[str, Any] = {
    "epoch_t1": "October–November 2024",
    "epoch_t2": "October–November 2026",
    "label": "October–November 2024 vs October–November 2026",
    "two_period_only": True,
    "limitation": (
        "Two-period bi-temporal comparison only (October–November 2024 vs "
        "October–November 2026); does not represent a continuous multi-year trend "
        "or establish environmental causation."
    ),
}

NEUTRAL_ZERO_COLOR = "#f5f5f4"
NODATA_VALUE = -9999.0


@dataclass(frozen=True)
class LayerVisualizationConfig:
    """Immutable specification for a single Phase 4.5 difference layer."""

    layer_id: str
    sensor: str
    subfolder: str
    filename: str
    display_name: str
    formula: str
    unit: str
    min_val: float
    max_val: float
    neutral_val: float
    negative_color: str
    neutral_color: str
    positive_color: str
    nodata_value: float
    nodata_behavior: str
    pole_clamping_disclosure: str
    scientific_caveat: str
    clipping_statistics: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


LAYER_VISUALIZATION_CONFIGS: Dict[str, LayerVisualizationConfig] = {
    "delta_ndvi": LayerVisualizationConfig(
        layer_id="delta_ndvi",
        sensor="Sentinel-2",
        subfolder="s2_2024_2026",
        filename="delta_ndvi.tif",
        display_name="ΔNDVI (Vegetation Greenness Difference)",
        formula="NDVI_2026 - NDVI_2024",
        unit="index",
        min_val=-0.70,
        max_val=0.70,
        neutral_val=0.0,
        negative_color="#b45309",
        neutral_color=NEUTRAL_ZERO_COLOR,
        positive_color="#15803d",
        nodata_value=NODATA_VALUE,
        nodata_behavior="Transparent (alpha=0) for -9999.0, NaN, and non-finite pixels.",
        pole_clamping_disclosure=(
            "Fixed global scale [-0.70, +0.70]; values beyond ±0.70 are visually "
            "clamped at pole colors without altering underlying float32 raster values."
        ),
        scientific_caveat=(
            "Spectral greenness shift does not establish permanent crop or "
            "tree-cover conversion without ground-truth verification; intra-window "
            "phenology offsets (e.g., 34–36 days) can influence values."
        ),
        clipping_statistics={
            "pooled_clipping_pct": 0.09,
            "village_equal_weighted_clipping_pct": 0.22,
            "worst_village_id": 28,
            "worst_village_name": "Chainpur",
            "worst_village_clipping_pct": 2.92,
            "note": "Visualization display clipping statistics only; not environmental accuracy metrics.",
        },
    ),
    "delta_ndwi": LayerVisualizationConfig(
        layer_id="delta_ndwi",
        sensor="Sentinel-2",
        subfolder="s2_2024_2026",
        filename="delta_ndwi.tif",
        display_name="ΔNDWI (Surface Moisture / Water Index Difference)",
        formula="NDWI_2026 - NDWI_2024",
        unit="index",
        min_val=-0.50,
        max_val=0.50,
        neutral_val=0.0,
        negative_color="#c2410c",
        neutral_color=NEUTRAL_ZERO_COLOR,
        positive_color="#0369a1",
        nodata_value=NODATA_VALUE,
        nodata_behavior="Transparent (alpha=0) for -9999.0, NaN, and non-finite pixels.",
        pole_clamping_disclosure=(
            "Fixed global scale [-0.50, +0.50]; values beyond ±0.50 are visually "
            "clamped at pole colors without altering underlying float32 raster values."
        ),
        scientific_caveat=(
            "Moisture and surface-water index shift does not represent verified "
            "water-volume or hydrological storage change."
        ),
    ),
    "delta_vv_db": LayerVisualizationConfig(
        layer_id="delta_vv_db",
        sensor="Sentinel-1",
        subfolder="s1_2024_2026",
        filename="delta_vv_db.tif",
        display_name="ΔVV (Co-Polarized SAR Backscatter Difference)",
        formula="VV_dB_2026 - VV_dB_2024",
        unit="dB",
        min_val=-7.00,
        max_val=7.00,
        neutral_val=0.0,
        negative_color="#7c2d12",
        neutral_color=NEUTRAL_ZERO_COLOR,
        positive_color="#1d4ed8",
        nodata_value=NODATA_VALUE,
        nodata_behavior="Transparent (alpha=0) for -9999.0, NaN, and non-finite pixels.",
        pole_clamping_disclosure=(
            "Fixed global scale [-7.00, +7.00] dB; values beyond ±7.00 dB are visually "
            "clamped at pole colors without altering underlying float32 raster values."
        ),
        scientific_caveat=(
            "Sensitive to surface roughness, soil moisture, and incidence angle; "
            "interpret cautiously alongside optical imagery."
        ),
    ),
    "delta_vh_db": LayerVisualizationConfig(
        layer_id="delta_vh_db",
        sensor="Sentinel-1",
        subfolder="s1_2024_2026",
        filename="delta_vh_db.tif",
        display_name="ΔVH (Cross-Polarized SAR Backscatter Difference)",
        formula="VH_dB_2026 - VH_dB_2024",
        unit="dB",
        min_val=-7.00,
        max_val=7.00,
        neutral_val=0.0,
        negative_color="#9a3412",
        neutral_color=NEUTRAL_ZERO_COLOR,
        positive_color="#0f766e",
        nodata_value=NODATA_VALUE,
        nodata_behavior="Transparent (alpha=0) for -9999.0, NaN, and non-finite pixels.",
        pole_clamping_disclosure=(
            "Fixed global scale [-7.00, +7.00] dB; values beyond ±7.00 dB are visually "
            "clamped at pole colors without altering underlying float32 raster values."
        ),
        scientific_caveat=(
            "Reflects volume-scattering shifts; soil moisture and crop phenology "
            "can mimic structural canopy changes."
        ),
    ),
    "delta_cr_db": LayerVisualizationConfig(
        layer_id="delta_cr_db",
        sensor="Sentinel-1",
        subfolder="s1_2024_2026",
        filename="delta_cr_db.tif",
        display_name="ΔCR (SAR Cross-Ratio VH - VV Difference)",
        formula="CR_dB_2026 - CR_dB_2024",
        unit="dB",
        min_val=-8.00,
        max_val=8.00,
        neutral_val=0.0,
        negative_color="#991b1b",
        neutral_color=NEUTRAL_ZERO_COLOR,
        positive_color="#047857",
        nodata_value=NODATA_VALUE,
        nodata_behavior="Transparent (alpha=0) for -9999.0, NaN, and non-finite pixels.",
        pole_clamping_disclosure=(
            "Fixed global scale [-8.00, +8.00] dB; values beyond ±8.00 dB are visually "
            "clamped at pole colors without altering underlying float32 raster values."
        ),
        scientific_caveat=(
            "Cross-ratio (VH - VV in dB) difference; interpret alongside ΔVV_dB and ΔVH_dB."
        ),
    ),
    "delta_rvi": LayerVisualizationConfig(
        layer_id="delta_rvi",
        sensor="Sentinel-1",
        subfolder="s1_2024_2026",
        filename="delta_rvi.tif",
        display_name="ΔRVI (Radar Vegetation Index Difference)",
        formula="RVI_2026 - RVI_2024",
        unit="index",
        min_val=-1.00,
        max_val=1.00,
        neutral_val=0.0,
        negative_color="#a16207",
        neutral_color=NEUTRAL_ZERO_COLOR,
        positive_color="#166534",
        nodata_value=NODATA_VALUE,
        nodata_behavior="Transparent (alpha=0) for -9999.0, NaN, and non-finite pixels.",
        pole_clamping_disclosure=(
            "Fixed global scale [-1.00, +1.00]; values beyond ±1.00 are visually "
            "clamped at pole colors without altering underlying float32 raster values."
        ),
        scientific_caveat=(
            "Radar Vegetation Index difference; sensitive to soil moisture, "
            "speckle, and canopy geometry."
        ),
    ),
}

EXPECTED_LAYER_IDS = tuple(LAYER_VISUALIZATION_CONFIGS.keys())
S2_LAYER_IDS = ("delta_ndvi", "delta_ndwi")
S1_LAYER_IDS = ("delta_vv_db", "delta_vh_db", "delta_cr_db", "delta_rvi")


def validate_visualization_configs() -> None:
    """Validate symmetry, neutral center, and required fields for all 6 layers."""
    if len(LAYER_VISUALIZATION_CONFIGS) != 6:
        raise ValueError(f"Expected 6 visualization configs, got {len(LAYER_VISUALIZATION_CONFIGS)}")
    for layer_id, cfg in LAYER_VISUALIZATION_CONFIGS.items():
        if cfg.layer_id != layer_id:
            raise ValueError(f"Mismatched layer_id {cfg.layer_id} != {layer_id}")
        if cfg.neutral_val != 0.0:
            raise ValueError(f"Neutral value must be 0.0 for {layer_id}")
        if round(cfg.min_val + cfg.max_val, 8) != 0.0 or cfg.max_val <= 0.0:
            raise ValueError(f"Scale for {layer_id} must be symmetric around 0")
        if cfg.neutral_color != NEUTRAL_ZERO_COLOR:
            raise ValueError(f"Neutral color for {layer_id} must be {NEUTRAL_ZERO_COLOR}")


def get_layer_config(layer_id: str) -> LayerVisualizationConfig:
    """Return validated LayerVisualizationConfig or raise KeyError."""
    if layer_id not in LAYER_VISUALIZATION_CONFIGS:
        raise KeyError(f"Unsupported layer identifier: {layer_id}")
    return LAYER_VISUALIZATION_CONFIGS[layer_id]


def get_all_layer_configs_dict() -> Dict[str, Dict[str, Any]]:
    """Return JSON-serializable dictionary of all 6 layer configurations."""
    validate_visualization_configs()
    return {k: v.to_dict() for k, v in LAYER_VISUALIZATION_CONFIGS.items()}
