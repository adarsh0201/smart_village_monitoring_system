import { getMonitoringStatusDisplay, getRegistryStatusDisplay } from './registryStatus.js';

export const REGISTRY_UNAVAILABLE = 'Unavailable';

export function isSentinel2Scene(scene) {
  if (!scene) return false;
  const sid = String(scene.scene_id || '').toUpperCase();
  const col = String(scene.collection || '').toLowerCase();
  const isS1 = sid.includes('S1A') || sid.includes('S1B') || sid.includes('S1D') || col.includes('sentinel-1') || col.includes('sar');
  const isS2 = sid.includes('S2A') || sid.includes('S2B') || col.includes('sentinel-2') || col.includes('s2');
  return isS2 && !isS1;
}

export function isSentinel1Scene(scene) {
  if (!scene) return false;
  const sid = String(scene.scene_id || '').toUpperCase();
  const col = String(scene.collection || '').toLowerCase();
  return sid.includes('S1A') || sid.includes('S1B') || sid.includes('S1D') || col.includes('sentinel-1') || col.includes('sar');
}

export function getVillageSensorAvailability(village, scenes = []) {
  const vid = village?.id;
  const villageScenes = Array.isArray(scenes)
    ? scenes.filter((s) => String(s.village) === String(vid))
    : [];

  const s2Scenes = villageScenes.filter(isSentinel2Scene);
  const s1Scenes = villageScenes.filter(isSentinel1Scene);
  const isMandawa = vid === 3 || String(village?.name || '').trim().toLowerCase() === 'mandawa';

  const s2Available = s2Scenes.length > 0;
  const s1Available = !isMandawa && s1Scenes.length > 0;

  return {
    totalScenes: villageScenes.length,
    s2SceneCount: s2Scenes.length,
    s2Available,
    s2Label: s2Available ? `Available (${s2Scenes.length})` : REGISTRY_UNAVAILABLE,
    s1SceneCount: s1Scenes.length,
    s1Available,
    s1Excluded: isMandawa,
    s1Label: isMandawa
      ? 'Excluded (1.27% orbit-136 gap)'
      : s1Available
        ? `Available (${s1Scenes.length})`
        : REGISTRY_UNAVAILABLE,
    s1Note: isMandawa
      ? 'Mandawa (ID 3) is excluded from Phase 4 Sentinel-1 temporal comparisons due to a 1.27% orbit-136 boundary gap.'
      : null,
  };
}

export function summarizeRegistryCounts(villages = []) {
  const list = Array.isArray(villages) ? villages : [];
  const monitoring = { completed: 0, processing: 0, scheduled: 0, failed: 0, idle: 0 };
  const registry = { verified: 0, unverified: 0, pending_review: 0, duplicate_flagged: 0 };
  let rajasthan = 0;
  let uttarPradesh = 0;
  let adminVillages = 0;
  let specialAreas = 0;
  const stateSet = new Set();

  for (const v of list) {
    if (v?.state) stateSet.add(v.state);
    if (v?.state === 'Rajasthan') rajasthan += 1;
    else if (v?.state === 'Uttar Pradesh') uttarPradesh += 1;

    if (v?.monitoring_area_category === 'special_monitoring_area') specialAreas += 1;
    else adminVillages += 1;

    const mon = getMonitoringStatusDisplay(v).key;
    monitoring[mon] = (monitoring[mon] || 0) + 1;

    const reg = getRegistryStatusDisplay(v).key;
    registry[reg] = (registry[reg] || 0) + 1;
  }

  return {
    total: list.length,
    stateCount: stateSet.size,
    adminVillages,
    specialAreas,
    rajasthan,
    uttarPradesh,
    monitoring,
    registry,
  };
}

export function filterAndSortRegistryVillages(
  villages = [],
  scenes = [],
  {
    searchQuery = '',
    stateFilter = 'ALL',
    districtFilter = 'ALL',
    sensorFilter = 'ALL',
    monitoringFilter = 'ALL',
    registryFilter = 'ALL',
    sortKey = 'id',
    sortDirection = 'asc',
  } = {}
) {
  const list = Array.isArray(villages) ? villages : [];
  const q = typeof searchQuery === 'string' ? searchQuery.trim().toLowerCase() : '';

  const filtered = list.filter((v) => {
    if (stateFilter !== 'ALL' && v.state !== stateFilter) return false;
    if (districtFilter !== 'ALL' && v.district !== districtFilter) return false;
    if (sensorFilter !== 'ALL') {
      const avail = getVillageSensorAvailability(v, scenes);
      if (sensorFilter === 'BOTH' && !(avail.s2Available && avail.s1Available)) return false;
      if (sensorFilter === 'S2_ONLY' && (!avail.s2Available || avail.s1Available)) return false;
      if (sensorFilter === 'S1_EXCLUDED' && !avail.s1Excluded) return false;
    }
    if (monitoringFilter !== 'ALL' && getMonitoringStatusDisplay(v).key !== monitoringFilter) {
      return false;
    }
    if (registryFilter !== 'ALL' && getRegistryStatusDisplay(v).key !== registryFilter) {
      return false;
    }
    if (q) {
      const nameMatch = String(v.name || '').toLowerCase().includes(q);
      const distMatch = String(v.district || '').toLowerCase().includes(q);
      const idMatch = v.id != null && String(v.id).includes(q);
      const lgdMatch = v.lgd_code != null && String(v.lgd_code).toLowerCase().includes(q);
      if (!nameMatch && !distMatch && !idMatch && !lgdMatch) return false;
    }
    return true;
  });

  const dir = sortDirection === 'desc' ? -1 : 1;

  const getAreaVal = (v) => {
    const raw = v?.analysis_area_hectares ?? v?.area_hectares;
    if (raw === null || raw === undefined || raw === '') return null;
    const num = Number(raw);
    return Number.isFinite(num) ? num : null;
  };

  return [...filtered].sort((a, b) => {
    let valA;
    let valB;

    if (sortKey === 'name') {
      valA = a.name || null;
      valB = b.name || null;
    } else if (sortKey === 'state') {
      valA = a.state || null;
      valB = b.state || null;
    } else if (sortKey === 'district') {
      valA = a.district || null;
      valB = b.district || null;
    } else if (sortKey === 'area') {
      valA = getAreaVal(a);
      valB = getAreaVal(b);
    } else if (sortKey === 'monitoring') {
      valA = getMonitoringStatusDisplay(a).label;
      valB = getMonitoringStatusDisplay(b).label;
    } else if (sortKey === 'registry') {
      valA = getRegistryStatusDisplay(a).label;
      valB = getRegistryStatusDisplay(b).label;
    } else if (sortKey === 's2') {
      valA = getVillageSensorAvailability(a, scenes).s2Available ? 1 : 0;
      valB = getVillageSensorAvailability(b, scenes).s2Available ? 1 : 0;
    } else if (sortKey === 's1') {
      valA = getVillageSensorAvailability(a, scenes).s1Available ? 1 : 0;
      valB = getVillageSensorAvailability(b, scenes).s1Available ? 1 : 0;
    } else {
      valA = a.id ?? null;
      valB = b.id ?? null;
    }

    const missA = valA === null || valA === undefined;
    const missB = valB === null || valB === undefined;
    if (missA && missB) return (a.id ?? 0) - (b.id ?? 0);
    if (missA) return 1;
    if (missB) return -1;

    if (typeof valA === 'string' && typeof valB === 'string') {
      const cmp = valA.localeCompare(valB);
      if (cmp !== 0) return cmp * dir;
    } else if (valA !== valB) {
      return (valA < valB ? -1 : 1) * dir;
    }

    return (a.id ?? 0) - (b.id ?? 0);
  });
}
