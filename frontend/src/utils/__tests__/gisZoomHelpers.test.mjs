import test from 'node:test';
import assert from 'node:assert/strict';

import {
  GEOGRAPHIC_STEPS,
  INDIA_CAMERA,
  TARGET_VILLAGE_ZOOM,
  clampZoomProgress,
  getGeographicStep,
  getVillageLatLng,
  getZoomPhaseInfo,
  interpolateCamera,
  shouldShowVillageBoundary,
} from '../gisZoomHelpers.js';

const CHAINPUR = {
  id: 28,
  name: 'Chainpur',
  district: 'Deoria',
  state: 'Uttar Pradesh',
  latitude: 26.6895,
  longitude: 83.7512,
};

test('clampZoomProgress bounds values to [0, 1] and handles invalid numbers', () => {
  assert.equal(clampZoomProgress(-0.5), 0);
  assert.equal(clampZoomProgress(1.8), 1);
  assert.equal(clampZoomProgress(Number.NaN), 0);
  assert.equal(clampZoomProgress(0.42), 0.42);
});

test('interpolateCamera transitions smoothly from India view to actual village coordinates', () => {
  const start = interpolateCamera(0, CHAINPUR);
  assert.equal(start.lat, INDIA_CAMERA.lat);
  assert.equal(start.lng, INDIA_CAMERA.lng);
  assert.equal(start.zoom, INDIA_CAMERA.zoom);
  assert.equal(start.hasTarget, true);

  const mid = interpolateCamera(0.5, CHAINPUR);
  assert.ok(mid.lat > INDIA_CAMERA.lat && mid.lat < CHAINPUR.latitude);
  assert.ok(mid.zoom > INDIA_CAMERA.zoom && mid.zoom < TARGET_VILLAGE_ZOOM);

  const end = interpolateCamera(1, CHAINPUR);
  assert.equal(end.lat, CHAINPUR.latitude);
  assert.equal(end.lng, CHAINPUR.longitude);
  assert.equal(end.zoom, TARGET_VILLAGE_ZOOM);

  const missing = interpolateCamera(1, { id: 99, name: 'NoCoords' });
  assert.equal(missing.hasTarget, false);
  assert.equal(missing.zoom, INDIA_CAMERA.zoom);
  assert.equal(getVillageLatLng({ location: { coordinates: [70.78, 26.86] } }).lat, 26.86);
});

test('getZoomPhaseInfo and shouldShowVillageBoundary update across stages', () => {
  assert.equal(getZoomPhaseInfo(0.1, CHAINPUR).key, 'india');
  assert.equal(getZoomPhaseInfo(0.35, CHAINPUR).label, 'Uttar Pradesh Approach');
  assert.equal(getZoomPhaseInfo(0.7, CHAINPUR).label, 'Deoria Context');
  assert.equal(getZoomPhaseInfo(0.95, CHAINPUR).label, 'Chainpur Boundary Focused');

  assert.equal(shouldShowVillageBoundary(0.4), false);
  assert.equal(shouldShowVillageBoundary(0.55), true);
  assert.equal(shouldShowVillageBoundary(1), true);

  assert.equal(GEOGRAPHIC_STEPS.length, 3);
  assert.equal(getGeographicStep(0), 0);
  assert.equal(getGeographicStep(0.35), 1);
  assert.equal(getGeographicStep(0.75), 2);
});
