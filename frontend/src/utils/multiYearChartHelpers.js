/**
 * Pure data-transformation helpers for Yearly Change Detection charts.
 * Ensures unit-separated scales, non-clipping symmetric bounds, strict two-year
 * selection, and explicit handling of unavailable/null values.
 */

export function computeSymmetricScaleMax(values, defaultMax) {
  const finiteAbs = (values || [])
    .filter((v) => typeof v === 'number' && Number.isFinite(v))
    .map((v) => Math.abs(v));
  if (finiteAbs.length === 0) return defaultMax;
  const maxObs = Math.max(...finiteAbs);
  if (maxObs <= defaultMax) return defaultMax;
  const magnitude = Math.pow(10, Math.floor(Math.log10(maxObs)));
  return Math.ceil((maxObs * 1.15) / (magnitude * 0.25)) * (magnitude * 0.25);
}

export function formatAxisTick(val, decimals = 2) {
  if (typeof val !== 'number' || !Number.isFinite(val)) return '0';
  if (val === 0) return '0';
  const sign = val > 0 ? '+' : '';
  return `${sign}${val.toFixed(decimals)}`;
}

export function formatSignedValue(val, unit = '', decimals = 4) {
  if (typeof val !== 'number' || !Number.isFinite(val)) return 'Unavailable';
  const sign = val > 0 ? '+' : '';
  const suffix = unit ? ` ${unit}` : '';
  return `${sign}${val.toFixed(decimals)}${suffix}`;
}

export const DIVERGING_GROUP_DEFS = [
  {
    id: 'optical_index',
    title: 'Optical Indicators — Dimensionless',
    unitLabel: 'index',
    defaultScaleMax: 0.25,
    tickDecimals: 2,
    valueDecimals: 4,
    nearZeroThreshold: 0.02,
    items: [
      { key: 'delta_ndvi', code: 'NDVI', name: 'Vegetation Greenness (ΔNDVI)' },
      { key: 'delta_ndwi', code: 'NDWI', name: 'Surface Water Signal (ΔNDWI)' },
    ],
  },
  {
    id: 'radar_db',
    title: 'Radar Indicators — dB',
    unitLabel: 'dB',
    defaultScaleMax: 4.0,
    tickDecimals: 1,
    valueDecimals: 3,
    nearZeroThreshold: 0.5,
    items: [
      { key: 'delta_vv_db', code: 'VV', name: 'Co-Polarized Backscatter (ΔVV)' },
      { key: 'delta_vh_db', code: 'VH', name: 'Cross-Polarized Backscatter (ΔVH)' },
      { key: 'delta_cr_db', code: 'CR', name: 'Cross-Polarization Ratio (ΔCR)' },
    ],
  },
  {
    id: 'radar_rvi',
    title: 'Radar Vegetation Index — Dimensionless',
    unitLabel: 'index',
    defaultScaleMax: 0.5,
    tickDecimals: 2,
    valueDecimals: 4,
    nearZeroThreshold: 0.05,
    items: [
      { key: 'delta_rvi', code: 'RVI', name: 'Radar Vegetation Index (ΔRVI)' },
    ],
  },
];

function extractMeanValue(layer) {
  if (!layer || typeof layer !== 'object') return null;
  if (typeof layer.mean === 'number' && Number.isFinite(layer.mean)) return layer.mean;
  if (typeof layer.mean_delta === 'number' && Number.isFinite(layer.mean_delta)) return layer.mean_delta;
  return null;
}

export function buildDivergingIndicatorGroups(layers = {}) {
  return DIVERGING_GROUP_DEFS.map((group) => {
    const rawValues = group.items.map((item) => extractMeanValue(layers?.[item.key]));
    const scaleMax = computeSymmetricScaleMax(rawValues, group.defaultScaleMax);

    const rows = group.items.map((item, idx) => {
      const val = rawValues[idx];
      const available = typeof val === 'number' && Number.isFinite(val);
      let direction = 'unavailable';
      let halfWidthPct = 0;

      if (available) {
        if (val === 0) {
          direction = 'zero';
        } else if (Math.abs(val) <= group.nearZeroThreshold * 0.25) {
          direction = val > 0 ? 'positive-near-zero' : 'negative-near-zero';
        } else {
          direction = val > 0 ? 'positive' : 'negative';
        }
        const ratio = Math.min(1, Math.abs(val) / scaleMax);
        halfWidthPct = val === 0 ? 0 : Math.max(1.5, ratio * 50);
      }

      return {
        ...item,
        value: val,
        available,
        direction,
        halfWidthPct,
        formattedValue: formatSignedValue(val, group.unitLabel === 'dB' ? 'dB' : '', group.valueDecimals),
      };
    });

    return {
      ...group,
      scaleMax,
      ticks: [-scaleMax, -scaleMax / 2, 0, scaleMax / 2, scaleMax],
      rows,
    };
  });
}

export function buildSelectedYearsPairData(threeYearTrend, fromYear, toYear) {
  const yearsMap = threeYearTrend?.years || {};
  const fyKey = String(fromYear);
  const tyKey = String(toYear);
  const fromRec = yearsMap[fyKey] || null;
  const toRec = yearsMap[tyKey] || null;

  const getMetric = (rec, primary, fallback) => {
    if (!rec) return null;
    const v = rec[primary] ?? rec[fallback];
    return typeof v === 'number' && Number.isFinite(v) ? v : null;
  };

  return {
    fromYear: Number(fromYear),
    toYear: Number(toYear),
    indicators: [
      {
        id: 'ndvi',
        label: 'Mean NDVI',
        unit: 'index',
        fromVal: getMetric(fromRec, 'ndvi_mean', 'mean_ndvi'),
        toVal: getMetric(toRec, 'ndvi_mean', 'mean_ndvi'),
      },
      {
        id: 'ndwi',
        label: 'Mean NDWI',
        unit: 'index',
        fromVal: getMetric(fromRec, 'ndwi_mean', 'mean_ndwi'),
        toVal: getMetric(toRec, 'ndwi_mean', 'mean_ndwi'),
      },
    ],
  };
}

export function extractDonutDistribution(layer, defaultThreshold = null) {
  if (!layer || typeof layer !== 'object') return null;
  const src = layer.distribution && typeof layer.distribution === 'object' ? layer.distribution : layer;

  const inc = src.positive_pct ?? src.increase_pct;
  const near = src.near_zero_pct;
  const dec = src.negative_pct ?? src.decrease_pct;

  if (
    typeof inc !== 'number' || !Number.isFinite(inc) ||
    typeof near !== 'number' || !Number.isFinite(near) ||
    typeof dec !== 'number' || !Number.isFinite(dec)
  ) {
    return null;
  }

  const categories = [
    { key: 'increase', label: 'Increase', pct: inc },
    { key: 'near_zero', label: 'Near-zero', pct: near },
    { key: 'decrease', label: 'Decrease', pct: dec },
  ];
  const dominant = categories.reduce((best, cur) => (cur.pct > best.pct ? cur : best), categories[0]);

  return {
    increasePct: inc,
    nearZeroPct: near,
    decreasePct: dec,
    increaseHa: src.increase_area_ha ?? null,
    nearZeroHa: src.near_zero_area_ha ?? null,
    decreaseHa: src.decrease_area_ha ?? null,
    validPx: layer.valid_px ?? layer.valid_pixel_count ?? null,
    validAreaHa: layer.valid_area_ha ?? null,
    threshold: src.threshold ?? src.near_zero_threshold ?? defaultThreshold,
    dominantLabel: dominant.label,
    dominantPct: dominant.pct,
  };
}

/**
 * Normalize layer metrics across both multi-year/expanded payloads (metrics.layers / reportData.layers)
 * and original-pilot 2024-2026 report payloads (reportData.optical.metrics / reportData.sar.metrics).
 */
export function resolveNormalizedLayers(summary = null, reportData = null) {
  const directLayers =
    summary?.coverage_and_quality_caveats?.metrics?.layers ||
    reportData?.layers;
  if (directLayers && typeof directLayers === 'object' && Object.keys(directLayers).length > 0) {
    return directLayers;
  }

  const normalized = {};
  const optMetrics = reportData?.optical?.metrics;
  if (optMetrics) {
    for (const [shortKey, layerKey] of [
      ['ndvi', 'delta_ndvi'],
      ['ndwi', 'delta_ndwi'],
    ]) {
      const m = optMetrics[shortKey];
      if (m && typeof m === 'object') {
        normalized[layerKey] = {
          mean: m.delta?.mean ?? null,
          valid_pixel_count: m.valid_pixel_count ?? reportData?.optical?.valid_pixel_count ?? null,
          valid_area_ha: m.valid_area_ha ?? null,
          distribution: m.distribution || null,
        };
      }
    }
  }

  const sarMetrics = reportData?.sar?.metrics;
  if (sarMetrics && reportData?.sar?.available !== false) {
    for (const key of ['delta_vv_db', 'delta_vh_db', 'delta_cr_db', 'delta_rvi']) {
      const m = sarMetrics[key];
      if (m && typeof m === 'object') {
        normalized[key] = {
          mean: m.mean ?? null,
          valid_pixel_count: m.valid_pixel_count ?? null,
        };
      }
    }
  }

  return normalized;
}
