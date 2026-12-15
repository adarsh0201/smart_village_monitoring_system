import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { parsePhase4VillageCsv } from '../../services/phase4Api.js';
import {
  COMPARISON_UNAVAILABLE,
  filterComparisonRows,
  formatComparisonNumber,
  formatComparisonPercent,
  normalizeComparisonRow,
  sortComparisonRows,
} from '../phase4ComparisonHelpers.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REAL_CSV_PATH = path.resolve(
  __dirname,
  '../../../../docs/phase4_verification/phase4_8d/phase4_8d_village_interpretation.csv'
);

test('all 20 production Phase 4.8D CSV rows parse and preserve Mandawa S1 exclusion and Tulsipur non-visual review', () => {
  const csvText = fs.readFileSync(REAL_CSV_PATH, 'utf-8');
  const rows = parsePhase4VillageCsv(csvText).map(normalizeComparisonRow);

  assert.equal(rows.length, 20);

  const mandawa = rows.find((r) => r.villageId === 3);
  assert.ok(mandawa);
  assert.equal(mandawa.villageName, 'Mandawa');
  assert.equal(mandawa.s1Available, false);
  assert.equal(mandawa.s1Status, 'excluded_with_reason');
  assert.match(mandawa.s1ExclusionReason, /1\.27% orbit-136/);

  const tulsipur = rows.find((r) => r.villageId === 34);
  assert.ok(tulsipur);
  assert.equal(tulsipur.villageName, 'Tulsipur');
  assert.equal(tulsipur.humanReviewStatus, 'AGREE_NOT_VISUALLY_INSPECTED');
  assert.equal(tulsipur.visuallyInspected, false);
});

test('filterComparisonRows supports state, automated status, human review status, and search query', () => {
  const csvText = fs.readFileSync(REAL_CSV_PATH, 'utf-8');
  const rows = parsePhase4VillageCsv(csvText).map(normalizeComparisonRow);

  const rajasthan = filterComparisonRows(rows, { stateFilter: 'Rajasthan' });
  assert.equal(rajasthan.length, 5);

  const up = filterComparisonRows(rows, { stateFilter: 'Uttar Pradesh' });
  assert.equal(up.length, 15);

  const credible = filterComparisonRows(rows, { automatedFilter: 'CREDIBLE_PATTERN' });
  assert.equal(credible.length, 2);

  const nonVisual = filterComparisonRows(rows, { reviewFilter: 'AGREE_NOT_VISUALLY_INSPECTED' });
  assert.equal(nonVisual.length, 1);
  assert.equal(nonVisual[0].villageName, 'Tulsipur');

  const search = filterComparisonRows(rows, { searchQuery: 'sonb' });
  assert.equal(search.length, 1);
  assert.equal(search[0].villageName, 'Sonbarsa');
});

test('sortComparisonRows handles ascending/descending order and keeps missing numeric values null and sorted last', () => {
  const synthetic = [
    normalizeComparisonRow({
      village_id: '10',
      village_name: 'Alpha',
      state: 'Rajasthan',
      delta_ndvi_mean: '-0.10',
      ndvi_coverage_pct: '99.5',
      s1_available: 'True',
    }),
    normalizeComparisonRow({
      village_id: '11',
      village_name: 'Beta',
      state: 'Uttar Pradesh',
      delta_ndvi_mean: '',
      ndvi_coverage_pct: '',
      s1_available: 'False',
    }),
    normalizeComparisonRow({
      village_id: '12',
      village_name: 'Gamma',
      state: 'Rajasthan',
      delta_ndvi_mean: '0.05',
      ndvi_coverage_pct: '92.53',
      s1_available: 'True',
    }),
  ];

  assert.equal(synthetic[1].deltaNdviMean, null);
  assert.equal(formatComparisonNumber(synthetic[1].deltaNdviMean, 4), COMPARISON_UNAVAILABLE);
  assert.equal(formatComparisonPercent(synthetic[1].ndviCoveragePct), COMPARISON_UNAVAILABLE);
  assert.equal(formatComparisonNumber(0, 4), '0.0000');

  const asc = sortComparisonRows(synthetic, 'delta_ndvi_mean', 'asc');
  assert.deepEqual(
    asc.map((r) => r.villageName),
    ['Alpha', 'Gamma', 'Beta']
  );

  const desc = sortComparisonRows(synthetic, 'delta_ndvi_mean', 'desc');
  assert.deepEqual(
    desc.map((r) => r.villageName),
    ['Gamma', 'Alpha', 'Beta']
  );

  const s1Asc = sortComparisonRows(synthetic, 's1_available', 'asc');
  assert.equal(s1Asc[0].s1Available, false);
});
