import test from 'node:test';
import assert from 'node:assert/strict';

import {
  downloadPhase4EnvironmentalReportMd,
  downloadPhase4RegionalJson,
  downloadPhase4VillagesCsv,
} from '../../services/phase4Api.js';
import {
  DOWNLOAD_UNAVAILABLE,
  PHASE4_DOWNLOAD_SPECS,
  buildMetadataProvenanceSummary,
  formatBytes,
} from '../phase4DownloadsHelpers.js';

test('PHASE4_DOWNLOAD_SPECS wires the three canonical download helpers and endpoints', () => {
  assert.equal(PHASE4_DOWNLOAD_SPECS.length, 3);
  assert.equal(PHASE4_DOWNLOAD_SPECS[0].fetcher, downloadPhase4VillagesCsv);
  assert.equal(PHASE4_DOWNLOAD_SPECS[0].endpoint, 'GET /api/change-detection/phase4/reports/villages.csv');
  assert.equal(PHASE4_DOWNLOAD_SPECS[1].fetcher, downloadPhase4RegionalJson);
  assert.equal(PHASE4_DOWNLOAD_SPECS[1].endpoint, 'GET /api/change-detection/phase4/reports/regional.json');
  assert.equal(PHASE4_DOWNLOAD_SPECS[2].fetcher, downloadPhase4EnvironmentalReportMd);
  assert.equal(
    PHASE4_DOWNLOAD_SPECS[2].endpoint,
    'GET /api/change-detection/phase4/reports/environmental-report.md'
  );
  assert.equal(formatBytes(20708), '20.2 KB');
  assert.equal(formatBytes(null), DOWNLOAD_UNAVAILABLE);
});

test('buildMetadataProvenanceSummary formats verified metadata, checksums, and caveats', () => {
  const summary = buildMetadataProvenanceSummary(
    {
      schema_version: '1.0.0',
      validation_status: 'VALID',
      generated_at: '2026-12-14T17:15:50.204905+00:00',
      village_count: 20,
      s2_eligible_count: 20,
      s1_eligible_count: 19,
      automated_status_counts: { CREDIBLE_PATTERN: 2, CONDITIONAL_PATTERN: 18 },
      human_review_counts: {
        AGREE_VISUALLY_INSPECTED: 7,
        AGREE_NOT_VISUALLY_INSPECTED: 1,
        UNREVIEWED: 12,
      },
      statistical_definitions: {
        accumulator_dtype: 'float64',
        std_ddof: 0,
        percentile_method: 'linear',
        near_zero_threshold: 0.05,
      },
      source_checksums: {
        'phase4_8c_village_comparison.json': { filename: 'phase4_8c_village_comparison.json', sha256: 'abc' },
      },
      output_checksums: {
        'phase4_8d_village_interpretation.csv': { filename: 'phase4_8d_village_interpretation.csv', sha256: 'def' },
      },
      known_caveats: [
        'Mandawa (ID 3) has no eligible SAR comparison.',
        'Sonbarsa (ID 29) has 92.53% optical coverage.',
      ],
    },
    {
      scientific_limitations: ['Pilot sample is not representative.'],
    }
  );

  assert.equal(summary.available, true);
  assert.equal(summary.schemaVersion, '1.0.0');
  assert.equal(summary.validationStatus, 'VALID');
  assert.equal(summary.villageCount, 20);
  assert.equal(summary.s1EligibleCount, 19);
  assert.equal(summary.automatedCounts.credible, 2);
  assert.equal(summary.humanReviewCounts.visuallyInspected, 7);
  assert.equal(summary.humanReviewCounts.agreedNotVisuallyInspected, 1);
  assert.equal(summary.humanReviewCounts.unreviewed, 12);
  assert.equal(summary.checksumEntries.length, 2);
  assert.equal(summary.knownCaveats.length, 2);
  assert.equal(summary.scientificLimitations.length, 1);
});

test('buildMetadataProvenanceSummary handles missing/unavailable metadata without inventing values or zeros', () => {
  const empty = buildMetadataProvenanceSummary(null, null);
  assert.equal(empty.available, false);
  assert.equal(empty.schemaVersion, DOWNLOAD_UNAVAILABLE);
  assert.equal(empty.validationStatus, DOWNLOAD_UNAVAILABLE);
  assert.equal(empty.generatedAt, DOWNLOAD_UNAVAILABLE);
  assert.equal(empty.villageCount, DOWNLOAD_UNAVAILABLE);
  assert.equal(empty.s1EligibleCount, DOWNLOAD_UNAVAILABLE);
  assert.equal(empty.humanReviewCounts.visuallyInspected, DOWNLOAD_UNAVAILABLE);
  assert.deepEqual(empty.checksumEntries, []);
  assert.deepEqual(empty.knownCaveats, []);
  assert.deepEqual(empty.scientificLimitations, []);
});
