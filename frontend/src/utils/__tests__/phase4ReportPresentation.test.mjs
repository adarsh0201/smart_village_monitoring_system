import test from 'node:test';
import assert from 'node:assert/strict';

import {
  UNAVAILABLE_TEXT,
  buildGovernancePresentation,
  buildOpticalMetricRows,
  buildSarReportPresentation,
  formatReportMetric,
  selectCurrentVillageReport,
} from '../phase4ReportPresentation.js';

test('buildOpticalMetricRows formats valid optical statistics and never converts missing values to zero', () => {
  const rows = buildOpticalMetricRows({
    ndvi: {
      valid_pixel_count: 27180,
      valid_coverage_pct: 99.52,
      epoch_2024: { mean: 0.5787, median: 0.5925 },
      epoch_2026: { mean: 0.3515, median: 0.3441 },
      delta: {
        mean: -0.2272,
        median: -0.2288,
        std: 0.0697,
        min: -0.5666,
        max: 0.1741,
        p10: -0.3137,
        p25: -0.276,
        p75: -0.182,
        p90: -0.1421,
      },
      distribution: {
        near_zero_threshold: 0.05,
        negative_count: 26893,
        near_zero_count: 257,
        positive_count: 30,
        negative_pct: 98.94,
        near_zero_pct: 0.95,
        positive_pct: 0.11,
      },
    },
    ndwi: {
      valid_pixel_count: 27180,
      valid_coverage_pct: 99.52,
      epoch_2024: { mean: null, median: undefined },
      epoch_2026: { mean: -0.4726, median: -0.4761 },
      delta: { mean: 0.0942, median: Number.NaN },
      distribution: {},
    },
  });

  assert.equal(rows.length, 2);
  const ndvi = rows[0];
  assert.equal(ndvi.available, true);
  assert.equal(ndvi.epoch2024Mean, '+0.5787');
  assert.equal(ndvi.epoch2026Mean, '+0.3515');
  assert.equal(ndvi.deltaMean, '-0.2272');
  assert.equal(ndvi.p10, '-0.3137');
  assert.equal(ndvi.p90, '-0.1421');
  assert.equal(ndvi.distribution.threshold, 0.05);
  assert.equal(ndvi.distribution.negativePctText, '98.94%');

  const ndwi = rows[1];
  assert.equal(ndwi.epoch2024Mean, UNAVAILABLE_TEXT);
  assert.equal(ndwi.epoch2024Median, UNAVAILABLE_TEXT);
  assert.equal(ndwi.deltaMedian, UNAVAILABLE_TEXT);
  assert.equal(ndwi.p10, UNAVAILABLE_TEXT);
  assert.equal(ndwi.distribution.negativePct, null);
  assert.equal(ndwi.distribution.negativePctText, UNAVAILABLE_TEXT);
  assert.equal(formatReportMetric(0, 4), '0.0000');
  assert.equal(formatReportMetric(null, 4), UNAVAILABLE_TEXT);
});

test('buildSarReportPresentation preserves Mandawa exclusion reason and does not emit zeros', () => {
  const mandawaSar = buildSarReportPresentation({
    status: 'excluded_with_reason',
    available: false,
    exclusion_reason: 'EXCLUDED_WITH_REASON: Sentinel-1 SAR excluded due to 1.27% orbit-136 boundary gap.',
    metrics: null,
  });

  assert.equal(mandawaSar.available, false);
  assert.equal(mandawaSar.status, 'excluded_with_reason');
  assert.match(mandawaSar.exclusionReason, /1\.27% orbit-136 boundary gap/);
  assert.deepEqual(mandawaSar.layers, []);

  const validSar = buildSarReportPresentation({
    status: 'available',
    available: true,
    metrics: {
      delta_vv_db: {
        valid_pixel_count: 27310,
        valid_coverage_pct: 100.0,
        mean: -0.3477,
        median: -0.3227,
        std: 2.6141,
        min: -10.4256,
        max: 10.2805,
        p10: -3.6921,
        p25: -2.1231,
        p75: 1.418,
        p90: 2.9559,
      },
    },
  });
  assert.equal(validSar.available, true);
  assert.equal(validSar.layers[0].unit, 'dB');
  assert.equal(validSar.layers[0].mean, '-0.3477');
  assert.equal(validSar.layers[1].available, false);
});

test('buildGovernancePresentation keeps automated and human-review separate and preserves Tulsipur non-visual agreement', () => {
  const tulsipur = buildGovernancePresentation({
    scientific_audit: {
      phase4_6_classification: 'CONDITIONAL_PATTERN',
      technical_s2_status: 'PASS',
      technical_s1_status: 'PASS',
      ndvi_neighbor_corr: 0.9229,
      edge_to_interior_ratio: 0.879,
      explanation: 'High spatial variability reflects mixed positive/negative field patches.',
    },
    human_review: {
      human_decision: 'AGREE',
      visual_inspection_completed: false,
      review_status: 'AGREE_NOT_VISUALLY_INSPECTED',
      reviewer_observations: ['Did not upload or inspect the Tulsipur map pair during this review.'],
      limitations: 'Not visually inspected during this review.',
    },
    phase4_8d_interpretation: {
      automated_status: 'CONDITIONAL_PATTERN',
      human_review_status: 'AGREE_NOT_VISUALLY_INSPECTED',
      visually_inspected: false,
    },
  });

  assert.equal(tulsipur.automated.classification, 'CONDITIONAL_PATTERN');
  assert.equal(tulsipur.humanReview.reviewStatus, 'AGREE_NOT_VISUALLY_INSPECTED');
  assert.equal(tulsipur.humanReview.visuallyInspected, false);
  assert.match(tulsipur.humanReview.visualInspectionLabel, /^Visually inspected: No/);
});

test('selectCurrentVillageReport prevents stale report data from appearing when selected village changes', () => {
  const reportsById = {
    1: { status: 'success', data: { village_id: 1, village_name: 'Piplantri' }, error: null },
  };

  const piplantri = selectCurrentVillageReport(reportsById, 1, true);
  assert.equal(piplantri.status, 'success');
  assert.equal(piplantri.report.village_name, 'Piplantri');

  const mandawa = selectCurrentVillageReport(reportsById, 3, true);
  assert.equal(mandawa.status, 'loading');
  assert.equal(mandawa.loading, true);
  assert.equal(mandawa.report, null);

  const empty = selectCurrentVillageReport(reportsById, '', true);
  assert.equal(empty.status, 'empty');
  assert.equal(empty.report, null);
});
