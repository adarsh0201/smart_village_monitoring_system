export const UNAVAILABLE_LABEL = 'Unavailable';

export const NODATA_EXPLANATION =
  'No usable satellite observation is available for this location.';

export const ENV_LAYERS = Object.freeze({
  satellite: {
    id: 'satellite',
    shortLabel: 'Satellite Imagery',
    label: 'Satellite Imagery',
    panelTitle: 'Understanding Satellite Imagery',
    simpleExplanation:
      'Satellite imagery provides a visual view of the village and its surrounding landscape. It helps users explore fields, settlements, vegetation, and visible water bodies.',
    colourMeaning:
      'Natural-colour overhead view: darker greens typically show trees or dense crops, browns show bare or harvested soil, and grey/white clusters show buildings and roads.',
    interpretationBullets: [
      'Use the visual basemap as geographic context to locate roads, fields, ponds, and settlements.',
      'The basemap is a reference mosaic and may not have been captured on the exact same date as the analytical Sentinel-2 or Sentinel-1 rasters.',
    ],
    limitation:
      'Visual satellite imagery helps orient the map, but it does not by itself measure crop yield, water depth, or official administrative boundaries.',
    legend: {
      type: 'categorical',
      unit: 'True-colour reference',
      items: [
        { color: '#2d5a27', label: 'Trees & greener vegetation' },
        { color: '#9c7e54', label: 'Bare or harvested soil' },
        { color: '#9ca3af', label: 'Settlements & roads' },
        { color: '#1e4e79', label: 'Visible surface water' },
      ],
    },
    technicalDetails: {
      fullName: 'Esri World Imagery Reference Basemap',
      formula: 'RGB visual mosaic (not used for index calculations)',
      bands: 'Visible Red, Green, Blue (composite mosaic)',
      range: 'Visual reference only',
      unit: 'RGB',
      notes:
        'Analytical calculations use Sentinel-2 Level-2A and Sentinel-1 RTC rasters rather than the visual basemap tiles.',
    },
  },
  ndvi: {
    id: 'ndvi',
    shortLabel: 'Vegetation — NDVI',
    label: 'Vegetation — NDVI',
    panelTitle: 'Understanding Vegetation',
    simpleExplanation:
      'NDVI is a satellite-based measurement that helps us understand how green vegetation appears across an area.',
    colourMeaning:
      'Lighter browns and yellows show lower vegetation signals (bare soil, harvested plots, or built-up surfaces), while deeper greens show higher vegetation signals.',
    interpretationBullets: [
      'Higher values generally indicate greener, denser vegetation.',
      'Values near zero may indicate sparse vegetation, bare soil, or built-up surfaces.',
      'Negative values may occur over water or other non-vegetated surfaces.',
    ],
    limitation:
      'NDVI does not directly measure crop yield, plant health, or agricultural productivity.',
    legend: {
      type: 'gradient',
      unit: 'Index (display −0.2 to +0.9)',
      gradient: 'linear-gradient(90deg, #8c510a 0%, #dfc27d 22%, #f6e8c3 45%, #a6d96a 72%, #1a9641 100%)',
      stops: [
        { value: '−0.2', label: 'Lower vegetation signal' },
        { value: '+0.3', label: 'Moderate vegetation signal' },
        { value: '+0.9', label: 'Higher vegetation signal' },
      ],
    },
    technicalDetails: {
      fullName: 'Normalized Difference Vegetation Index',
      formula: '(B08 − B04) / (B08 + B04)',
      bands: 'Sentinel-2 B08 (Near-Infrared, 842 nm) and B04 (Red, 665 nm)',
      range: '−1.0 to +1.0',
      unit: 'Dimensionless index',
      notes:
        'Season, crop type, irrigation timing, soil background, and atmospheric conditions all influence NDVI values.',
    },
  },
  ndwi: {
    id: 'ndwi',
    shortLabel: 'Surface Water — NDWI',
    label: 'Surface Water — NDWI',
    panelTitle: 'Understanding Surface Water',
    simpleExplanation:
      'NDWI uses satellite measurements to help identify surface water-related signals across ponds, canals, and damp ground.',
    colourMeaning:
      'Warm beige and light tones indicate dry land or vegetation, while deeper blue tones indicate stronger surface water signals.',
    interpretationBullets: [
      'Higher positive values generally indicate open surface water or very wet surfaces (McFeeters Green − NIR formulation).',
      'Values near zero or negative typically represent vegetation, dry soil, or built-up surfaces.',
      'Small ponds or narrow canals may blend with surrounding soil at 10 m pixel resolution.',
    ],
    limitation:
      'NDWI does not directly measure groundwater levels, water depth, or the amount of water available in a village.',
    legend: {
      type: 'gradient',
      unit: 'Index (display −0.8 to +0.5)',
      gradient: 'linear-gradient(90deg, #a6611a 0%, #dfc27d 35%, #f5f5f5 62%, #80cdc1 82%, #018571 100%)',
      stops: [
        { value: '−0.8', label: 'Dry land / vegetation' },
        { value: '0.0', label: 'Transitional moisture' },
        { value: '+0.5', label: 'Stronger water signal' },
      ],
    },
    technicalDetails: {
      fullName: 'Normalized Difference Water Index (McFeeters, 1996)',
      formula: '(B03 − B08) / (B03 + B08)',
      bands: 'Sentinel-2 B03 (Green, 560 nm) and B08 (Near-Infrared, 842 nm)',
      range: '−1.0 to +1.0',
      unit: 'Dimensionless index',
      notes:
        'Because water absorbs near-infrared light and reflects green light, open water produces higher positive values under the McFeeters formulation.',
    },
  },
  sar_vv: {
    id: 'sar_vv',
    shortLabel: 'Radar — VV',
    label: 'Radar — VV',
    panelTitle: 'Understanding Radar Observations',
    simpleExplanation:
      'Radar satellites send microwave signals towards the Earth\'s surface and measure the signals reflected back. VV radar helps explore surface roughness, moisture-related conditions, and open water.',
    colourMeaning:
      'VV measurements are expressed in decibels (dB). Neither higher nor lower values are automatically better—smooth water typically reflects less signal, while rough soil or built-up structures reflect more.',
    interpretationBullets: [
      'VV sends and receives vertical radar waves and is especially sensitive to surface roughness, soil moisture, and smooth water surfaces.',
      'Radar works through clouds, making it useful when optical satellites are obstructed.',
      'Display range is −22 dB to 0 dB clipped strictly to the mapped village polygon; higher or lower backscatter is not automatically better.',
    ],
    limitation:
      'Radar measurements are affected by vegetation structure, surface roughness, soil moisture, and viewing geometry, and cannot independently prove environmental health or soil moisture.',
    legend: {
      type: 'gradient',
      unit: 'Decibels (dB, −22 to 0 dB)',
      gradient: 'linear-gradient(90deg, #111827 0%, #374151 35%, #9ca3af 70%, #f3f4f6 100%)',
      stops: [
        { value: '−22 dB', label: 'Smoother / calmer surface' },
        { value: '−11 dB', label: 'Mixed land cover' },
        { value: '0 dB', label: 'Rougher / built-up surface' },
      ],
    },
    technicalDetails: {
      fullName: 'Sentinel-1 Interferometric Wide (IW) VV Polarization Backscatter',
      formula: '10 × log10(γ0_VV) in decibels (dB), Radiometrically Terrain Corrected (RTC)',
      bands: 'C-band SAR (~5.405 GHz), Vertical-Transmit / Vertical-Receive (VV)',
      range: 'Typically −25 dB to 0 dB over land',
      unit: 'dB',
      notes:
        'Mandawa (ID 3) is excluded from Phase 4 Sentinel-1 comparisons due to a documented 1.27% orbit-136 boundary gap.',
    },
  },
  sar_vh: {
    id: 'sar_vh',
    shortLabel: 'Radar — VH',
    label: 'Radar — VH',
    panelTitle: 'Understanding Radar Observations',
    simpleExplanation:
      'Radar satellites send microwave signals towards the Earth\'s surface and measure the signals reflected back. VH radar is more sensitive to how signals scatter inside vegetation canopies and crop structures.',
    colourMeaning:
      'VH measurements are expressed in decibels (dB). Higher or lower backscatter is not automatically good or bad—it reflects changes in canopy structure, moisture, and surface texture.',
    interpretationBullets: [
      'VH sends vertical waves and receives horizontal waves, which respond strongly to volume scattering inside plants and trees.',
      'Combining VH with VV helps researchers separate vegetation structure from bare-surface roughness.',
      'Display range is −28 dB to −6 dB clipped strictly to the mapped village polygon; higher or lower backscatter is not automatically better.',
    ],
    limitation:
      'Radar measurements are affected by multiple physical factors and cannot independently determine vegetation density, crop yield, or soil moisture.',
    legend: {
      type: 'gradient',
      unit: 'Decibels (dB, −28 to −6 dB)',
      gradient: 'linear-gradient(90deg, #1e1b4b 0%, #4338ca 40%, #818cf8 75%, #e0e7ff 100%)',
      stops: [
        { value: '−28 dB', label: 'Low volume scattering' },
        { value: '−17 dB', label: 'Moderate canopy / surface' },
        { value: '−6 dB', label: 'Stronger canopy scattering' },
      ],
    },
    technicalDetails: {
      fullName: 'Sentinel-1 Interferometric Wide (IW) VH Polarization Backscatter',
      formula: '10 × log10(γ0_VH) in decibels (dB), Radiometrically Terrain Corrected (RTC)',
      bands: 'C-band SAR (~5.405 GHz), Vertical-Transmit / Horizontal-Receive (VH)',
      range: 'Typically −30 dB to −5 dB over land',
      unit: 'dB',
      notes:
        'Mandawa (ID 3) is excluded from Phase 4 Sentinel-1 comparisons due to a documented 1.27% orbit-136 boundary gap.',
    },
  },
  lulc: {
    id: 'lulc',
    shortLabel: 'Land Cover',
    label: 'Land Cover (ML Exploratory)',
    panelTitle: 'Understanding Land Cover',
    simpleExplanation:
      'Land cover maps group satellite pixels into broad categories such as cropland, trees, water, bare ground, and built-up areas so users can see the overall landscape mix.',
    colourMeaning:
      'Each colour represents an exploratory machine-learning land-cover category predicted from multi-band satellite features.',
    interpretationBullets: [
      'This layer is a machine-learning prediction (uncalibrated Random Forest), NOT an official revenue or cadastral land-use record.',
      'ESA WorldCover 2021 was used as a historical 2021 training reference—never treat 2021 reference labels as confirmed 2026 ground truth.',
      'Model probabilities are uncalibrated scores and should not be interpreted as verified accuracy.',
    ],
    limitation:
      'Exploratory ML land cover is not field-validated ground truth and must not be used as an official land-use classification.',
    legend: {
      type: 'categorical',
      unit: '10 m exploratory classes',
      items: [
        { color: '#228b22', label: 'Trees / Forest' },
        { color: '#f096ff', label: 'Cropland' },
        { color: '#fa0000', label: 'Built-up / Settlements' },
        { color: '#0064c8', label: 'Water Bodies' },
        { color: '#b4b4b4', label: 'Bare / Sparse Vegetation' },
        { color: '#ffff4c', label: 'Grassland / Shrubland' },
      ],
    },
    technicalDetails: {
      fullName: 'Exploratory 10 m Multi-Sensor Random Forest Land Cover',
      formula: '10-feature stack (Sentinel-2 optical + Sentinel-1 SAR + DEM/Slope)',
      bands: 'B02, B03, B04, B08, B11, B12, VV, VH, Elevation, Slope',
      range: 'Discrete land-cover classes',
      unit: 'Hectares (ha) / % area',
      notes:
        'Trained against ESA WorldCover 2021 reference labels. Distinguish reference datasets (2021), ML predictions (exploratory), and official administrative land-use records.',
    },
  },
});

export function formatEnvValue(value, digits = 3, unit = '') {
  if (value === null || value === undefined || value === '') {
    return UNAVAILABLE_LABEL;
  }
  const num = Number(value);
  if (!Number.isFinite(num) || num <= -9000) {
    return UNAVAILABLE_LABEL;
  }
  const formatted = num.toFixed(digits);
  return unit ? `${formatted}${unit}` : formatted;
}

export function computeObservationCoveragePct(record, fallbackPct = null) {
  if (
    record &&
    Number.isFinite(Number(record.valid_pixel_count)) &&
    Number.isFinite(Number(record.total_pixel_count)) &&
    Number(record.total_pixel_count) > 0
  ) {
    const pct = (Number(record.valid_pixel_count) / Number(record.total_pixel_count)) * 100;
    return Math.max(0, Math.min(100, pct));
  }
  if (fallbackPct !== null && fallbackPct !== undefined && Number.isFinite(Number(fallbackPct))) {
    return Math.max(0, Math.min(100, Number(fallbackPct)));
  }
  return null;
}

export function getGeoJsonBounds(geojson) {
  if (!geojson || typeof geojson !== 'object') return null;
  let minLat = Infinity;
  let maxLat = -Infinity;
  let minLng = Infinity;
  let maxLng = -Infinity;

  const visit = (coords) => {
    if (!Array.isArray(coords)) return;
    if (
      coords.length >= 2 &&
      typeof coords[0] === 'number' &&
      typeof coords[1] === 'number' &&
      Number.isFinite(coords[0]) &&
      Number.isFinite(coords[1])
    ) {
      const [lng, lat] = coords;
      if (lat < minLat) minLat = lat;
      if (lat > maxLat) maxLat = lat;
      if (lng < minLng) minLng = lng;
      if (lng > maxLng) maxLng = lng;
      return;
    }
    coords.forEach(visit);
  };

  if (geojson.type === 'Feature') {
    visit(geojson.geometry?.coordinates);
  } else if (geojson.type === 'FeatureCollection' && Array.isArray(geojson.features)) {
    geojson.features.forEach((f) => visit(f?.geometry?.coordinates));
  } else {
    visit(geojson.coordinates);
  }

  if (!Number.isFinite(minLat) || !Number.isFinite(maxLat)) return null;
  return [
    [minLat, minLng],
    [maxLat, maxLng],
  ];
}

export function getVillageBoundaryNotice(village) {
  if (!village) return null;
  const id = Number(village.id);
  const name = String(village.name || '').trim().toLowerCase();

  if (id === 5 || name === 'kuldhara') {
    return 'Kuldhara uses a project-defined mapped analysis area (~688.85 ha). No established official administrative village boundary is available.';
  }
  if (id === 4 || name === 'bhadla') {
    return 'Bhadla uses a synthetic 1.5 km analysis buffer rather than an official administrative village boundary.';
  }
  if (id === 3 || name === 'mandawa') {
    return 'Mandawa is excluded from Phase 4 Sentinel-1 temporal comparisons due to a 1.27% orbit-136 boundary gap. Registry boundary remains unverified.';
  }
  return 'This village belongs to the 20-village pilot across Rajasthan and Uttar Pradesh. Its boundary is currently unverified and is not an official cadastral record.';
}
