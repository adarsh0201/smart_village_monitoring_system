import test from 'node:test';
import assert from 'node:assert/strict';

import {
  filterAndSortRegistryVillages,
  getVillageSensorAvailability,
  summarizeRegistryCounts,
} from '../villageRegistryHelpers.js';

const SAMPLE_VILLAGES = [
  {
    id: 3,
    name: 'Mandawa',
    district: 'Jhunjhunu',
    state: 'Rajasthan',
    registry_status: 'unverified',
    monitoring_status: 'completed',
    analysis_area_hectares: 450.12,
  },
  {
    id: 4,
    name: 'Bhadla',
    district: 'Phalodi',
    state: 'Rajasthan',
    registry_status: 'unverified',
    monitoring_status: 'completed',
    analysis_area_hectares: 706.86,
  },
  {
    id: 5,
    name: 'Kuldhara',
    district: 'Jaisalmer',
    state: 'Rajasthan',
    registry_status: 'unverified',
    monitoring_status: 'completed',
    analysis_area_hectares: 688.85,
  },
  {
    id: 28,
    name: 'Chainpur',
    district: 'Deoria',
    state: 'Uttar Pradesh',
    registry_status: 'unverified',
    monitoring_status: 'completed',
    analysis_area_hectares: null,
  },
];

const SAMPLE_SCENES = [
  { id: 1, village: 3, scene_id: 'S2B_43REM_20241028_0_L2A', collection: 'sentinel-2-l2a' },
  { id: 2, village: 3, scene_id: 'S1A_IW_GRDH_1SDV_20261012', collection: 'sentinel-1-rtc' },
  { id: 3, village: 28, scene_id: 'S2A_44RQU_20261104_0_L2A', collection: 'sentinel-2-l2a' },
  { id: 4, village: 28, scene_id: 'S1A_IW_GRDH_1SDV_20261108', collection: 'sentinel-1-rtc' },
];

test('getVillageSensorAvailability preserves Mandawa S1 exclusion and S2 availability', () => {
  const mandawa = getVillageSensorAvailability(SAMPLE_VILLAGES[0], SAMPLE_SCENES);
  assert.equal(mandawa.s2Available, true);
  assert.equal(mandawa.s1Available, false);
  assert.equal(mandawa.s1Excluded, true);
  assert.match(mandawa.s1Label, /1\.27% orbit-136 gap/);

  const chainpur = getVillageSensorAvailability(SAMPLE_VILLAGES[3], SAMPLE_SCENES);
  assert.equal(chainpur.s2Available, true);
  assert.equal(chainpur.s1Available, true);
  assert.equal(chainpur.s1Excluded, false);
});

test('summarizeRegistryCounts computes state, monitoring, and registry counts accurately', () => {
  const summary = summarizeRegistryCounts(SAMPLE_VILLAGES);
  assert.equal(summary.total, 4);
  assert.equal(summary.rajasthan, 3);
  assert.equal(summary.uttarPradesh, 1);
  assert.equal(summary.monitoring.completed, 4);
  assert.equal(summary.registry.unverified, 4);
  assert.equal(summary.registry.verified, 0);
});

test('filterAndSortRegistryVillages filters and sorts while keeping missing area values last', () => {
  const rj = filterAndSortRegistryVillages(SAMPLE_VILLAGES, SAMPLE_SCENES, {
    stateFilter: 'Rajasthan',
    sortKey: 'name',
    sortDirection: 'asc',
  });
  assert.deepEqual(
    rj.map((v) => v.name),
    ['Bhadla', 'Kuldhara', 'Mandawa']
  );

  const search = filterAndSortRegistryVillages(SAMPLE_VILLAGES, SAMPLE_SCENES, {
    searchQuery: 'kuld',
  });
  assert.equal(search.length, 1);
  assert.equal(search[0].id, 5);

  const areaAsc = filterAndSortRegistryVillages(SAMPLE_VILLAGES, SAMPLE_SCENES, {
    sortKey: 'area',
    sortDirection: 'asc',
  });
  assert.equal(areaAsc[areaAsc.length - 1].name, 'Chainpur');

  const areaDesc = filterAndSortRegistryVillages(SAMPLE_VILLAGES, SAMPLE_SCENES, {
    sortKey: 'area',
    sortDirection: 'desc',
  });
  assert.equal(areaDesc[0].name, 'Bhadla');
  assert.equal(areaDesc[areaDesc.length - 1].name, 'Chainpur');

  const byDistrict = filterAndSortRegistryVillages(SAMPLE_VILLAGES, SAMPLE_SCENES, {
    districtFilter: 'Deoria',
  });
  assert.deepEqual(byDistrict.map((v) => v.name), ['Chainpur']);

  const s1Excluded = filterAndSortRegistryVillages(SAMPLE_VILLAGES, SAMPLE_SCENES, {
    sensorFilter: 'S1_EXCLUDED',
  });
  assert.deepEqual(s1Excluded.map((v) => v.name), ['Mandawa']);

  const bothSensors = filterAndSortRegistryVillages(SAMPLE_VILLAGES, SAMPLE_SCENES, {
    sensorFilter: 'BOTH',
  });
  assert.deepEqual(bothSensors.map((v) => v.name), ['Chainpur']);
});
