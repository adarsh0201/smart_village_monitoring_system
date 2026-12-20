import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildDivergingIndicatorGroups,
  buildSelectedYearsPairData,
  computeSymmetricScaleMax,
  extractDonutDistribution,
  resolveNormalizedLayers,
} from './multiYearChartHelpers.js';

test('buildDivergingIndicatorGroups separates units and handles positive, negative, zero, small, large, and missing values', () => {
  const groups = buildDivergingIndicatorGroups({
    delta_ndvi: { mean: 0.0842 },
    delta_ndwi: { mean: -0.0015 }, // very small negative
    delta_vv_db: { mean: 0 }, // exact zero
    delta_vh_db: { mean: -6.2 }, // extreme negative > default 4.0 dB
    delta_cr_db: null, // missing
    delta_rvi: { mean: 0.145 },
  });

  assert.equal(groups.length, 3);
  assert.equal(groups[0].title, 'Optical Indicators — Dimensionless');
  assert.equal(groups[0].scaleMax, 0.25);
  assert.equal(groups[0].rows[0].direction, 'positive');
  assert.equal(groups[0].rows[0].halfWidthPct > 0, true);
  assert.equal(groups[0].rows[1].direction, 'negative-near-zero');

  // Radar dB group expands symmetric scale cleanly beyond 4.0 so -6.2 dB is never clipped
  assert.equal(groups[1].title, 'Radar Indicators — dB');
  assert.equal(groups[1].scaleMax > 6.2, true);
  assert.equal(groups[1].rows[0].direction, 'zero');
  assert.equal(groups[1].rows[0].halfWidthPct, 0);
  assert.equal(groups[1].rows[1].direction, 'negative');
  assert.equal(groups[1].rows[1].halfWidthPct <= 50, true);
  assert.equal(groups[1].rows[2].available, false);
  assert.equal(groups[1].rows[2].formattedValue, 'Unavailable');

  assert.equal(groups[2].title, 'Radar Vegetation Index — Dimensionless');
  assert.equal(groups[2].rows[0].direction, 'positive');
});

test('computeSymmetricScaleMax preserves default when within bounds and expands for extremes', () => {
  assert.equal(computeSymmetricScaleMax([0.1, -0.2], 0.25), 0.25);
  assert.equal(computeSymmetricScaleMax([0.45, -0.1], 0.25) > 0.45, true);
});

test('buildSelectedYearsPairData returns only the two selected years', () => {
  const trend = {
    years: {
      2024: { ndvi_mean: 0.52, ndwi_mean: -0.48 },
      2025: { ndvi_mean: 0.55, ndwi_mean: -0.50 },
      2026: { ndvi_mean: 0.49, ndwi_mean: -0.45 },
    },
  };
  const pair = buildSelectedYearsPairData(trend, 2024, 2025);
  assert.equal(pair.fromYear, 2024);
  assert.equal(pair.toYear, 2025);
  assert.equal(pair.indicators[0].fromVal, 0.52);
  assert.equal(pair.indicators[0].toVal, 0.55);
  assert.equal(pair.indicators[1].fromVal, -0.48);
  assert.equal(pair.indicators[1].toVal, -0.50);
});

test('extractDonutDistribution identifies dominant category and resolveNormalizedLayers handles pilot 2024-2026 reports', () => {
  const layers = resolveNormalizedLayers(null, {
    optical: {
      valid_pixel_count: 1000,
      metrics: {
        ndvi: {
          delta: { mean: 0.041 },
          valid_pixel_count: 1000,
          distribution: {
            positive_pct: 58.4,
            near_zero_pct: 30.1,
            negative_pct: 11.5,
            near_zero_threshold: 0.05,
          },
        },
      },
    },
    sar: {
      available: true,
      metrics: {
        delta_vv_db: { mean: -1.25 },
      },
    },
  });

  const dist = extractDonutDistribution(layers.delta_ndvi, 0.05);
  assert.equal(dist.dominantLabel, 'Increase');
  assert.equal(dist.dominantPct, 58.4);
  assert.equal(dist.validPx, 1000);
  assert.equal(layers.delta_vv_db.mean, -1.25);
});
