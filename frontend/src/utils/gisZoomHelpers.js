export const INDIA_CAMERA = Object.freeze({
  lat: 22.5,
  lng: 79.0,
  zoom: 5,
});

export const TARGET_VILLAGE_ZOOM = 13.5;

export function clampZoomProgress(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return 0;
  }
  return Math.max(0, Math.min(1, value));
}

export function easeInOutCubic(t) {
  const x = clampZoomProgress(t);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
}

export function getVillageLatLng(village) {
  if (!village || typeof village !== 'object') return null;
  const lat = village.latitude ?? village.location?.coordinates?.[1];
  const lng = village.longitude ?? village.location?.coordinates?.[0];
  if (
    typeof lat === 'number' &&
    typeof lng === 'number' &&
    Number.isFinite(lat) &&
    Number.isFinite(lng) &&
    lat >= -90 &&
    lat <= 90 &&
    lng >= -180 &&
    lng <= 180
  ) {
    return { lat, lng };
  }
  return null;
}

export function interpolateCamera(progress, village) {
  const p = clampZoomProgress(progress);
  const target = getVillageLatLng(village);
  if (!target) {
    return { ...INDIA_CAMERA, hasTarget: false };
  }
  const t = easeInOutCubic(p);
  return {
    lat: INDIA_CAMERA.lat + (target.lat - INDIA_CAMERA.lat) * t,
    lng: INDIA_CAMERA.lng + (target.lng - INDIA_CAMERA.lng) * t,
    zoom: INDIA_CAMERA.zoom + (TARGET_VILLAGE_ZOOM - INDIA_CAMERA.zoom) * t,
    hasTarget: true,
  };
}

export function getZoomPhaseInfo(progress, village) {
  const p = clampZoomProgress(progress);
  if (p < 0.25) {
    return {
      key: 'india',
      label: 'India Satellite Context',
      detail: '20-pilot village monitoring overview',
    };
  }
  if (p < 0.55) {
    return {
      key: 'state',
      label: `${village?.state || 'Regional'} Approach`,
      detail: 'Moving toward pilot state corridor',
    };
  }
  if (p < 0.85) {
    return {
      key: 'district',
      label: `${village?.district || 'District'} Context`,
      detail: 'Approaching mapped village analysis perimeter',
    };
  }
  return {
    key: 'village',
    label: `${village?.name || 'Village'} Boundary Focused`,
    detail: 'Scroll down to open interactive GIS layers & analytics',
  };
}

export function shouldShowVillageBoundary(progress) {
  return clampZoomProgress(progress) >= 0.55;
}

export const GEOGRAPHIC_STEPS = Object.freeze([
  { id: 'india', label: 'India', targetProgress: 0 },
  { id: 'region', label: 'Region', targetProgress: 0.5 },
  { id: 'village', label: 'Village', targetProgress: 1 },
]);

export function getGeographicStep(progress) {
  const p = clampZoomProgress(progress);
  if (p < 0.35) return 0;
  if (p < 0.75) return 1;
  return 2;
}
