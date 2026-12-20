import test from 'node:test';
import assert from 'node:assert/strict';

import {
  ENV_LAYERS,
  NODATA_EXPLANATION,
  UNAVAILABLE_LABEL,
  computeObservationCoveragePct,
  formatEnvValue,
  getGeoJsonBounds,
  getVillageBoundaryNotice,
} from '../environmentAnalyticsHelpers.js';

test('formatEnvValue returns Unavailable for null, NaN, and NoData sentinels instead of zero', () => {
  assert.equal(formatEnvValue(null), UNAVAILABLE_LABEL);
  assert.equal(formatEnvValue(undefined), UNAVAILABLE_LABEL);
  assert.equal(formatEnvValue(Number.NaN), UNAVAILABLE_LABEL);
  assert.equal(formatEnvValue(-9999), UNAVAILABLE_LABEL);
  assert.equal(formatEnvValue(0, 3), '0.000');
  assert.equal(formatEnvValue(-11.4234, 2, ' dB'), '-11.42 dB');
});

test('ENV_LAYERS documents McFeeters NDWI, NDVI, SAR VV/VH, and LULC caveats accurately', () => {
  assert.equal(ENV_LAYERS.ndwi.technicalDetails.formula, '(B03 − B08) / (B03 + B08)');
  assert.equal(ENV_LAYERS.ndvi.technicalDetails.formula, '(B08 − B04) / (B08 + B04)');
  assert.match(ENV_LAYERS.ndvi.limitation, /crop yield/i);
  assert.match(ENV_LAYERS.ndwi.limitation, /groundwater/i);
  assert.equal(ENV_LAYERS.sar_vv.technicalDetails.unit, 'dB');
  assert.equal(ENV_LAYERS.sar_vh.technicalDetails.unit, 'dB');
  assert.match(ENV_LAYERS.lulc.technicalDetails.notes, /ESA WorldCover 2021/);
  assert.equal(
    NODATA_EXPLANATION,
    'No usable satellite observation is available for this location.'
  );
});

test('computeObservationCoveragePct and getGeoJsonBounds compute accurate values', () => {
  assert.equal(
    computeObservationCoveragePct({ valid_pixel_count: 9253, total_pixel_count: 10000 }),
    92.53
  );
  assert.equal(computeObservationCoveragePct(null, 98.4), 98.4);
  assert.equal(computeObservationCoveragePct(null, null), null);

  const bounds = getGeoJsonBounds({
    type: 'Polygon',
    coordinates: [
      [
        [75.1, 26.2],
        [75.4, 26.2],
        [75.4, 26.5],
        [75.1, 26.5],
        [75.1, 26.2],
      ],
    ],
  });
  assert.deepEqual(bounds, [
    [26.2, 75.1],
    [26.5, 75.4],
  ]);
});

test('getVillageBoundaryNotice discloses Kuldhara, Bhadla, Mandawa, and unverified pilot status', () => {
  assert.match(getVillageBoundaryNotice({ id: 5, name: 'Kuldhara' }), /project-defined/i);
  assert.match(getVillageBoundaryNotice({ id: 4, name: 'Bhadla' }), /synthetic 1\.5 km/i);
  assert.match(getVillageBoundaryNotice({ id: 3, name: 'Mandawa' }), /excluded/i);
  assert.match(getVillageBoundaryNotice({ id: 28, name: 'Chainpur' }), /20-village pilot/i);
});
