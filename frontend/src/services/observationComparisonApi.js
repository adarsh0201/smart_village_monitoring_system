import api from './api.js';

export async function getVillageObservations(villageId, { signal } = {}) {
  const res = await api.get(`satellite/villages/${villageId}/observations/`, { signal });
  return res.data;
}

export async function compareVillageObservations(villageId, fromObs, toObs, { signal } = {}) {
  const res = await api.get(`satellite/villages/${villageId}/compare/`, {
    params: { from_obs: fromObs, to_obs: toObs },
    signal,
  });
  return res.data;
}

export async function fetchComparisonMapOverlay(
  villageId,
  { fromObs, toObs, index = 'ndvi', mode = 'difference', opacity = 0.85, highlight = '' },
  { signal } = {}
) {
  const res = await api.get(`satellite/villages/${villageId}/compare-map/`, {
    params: {
      from_obs: fromObs,
      to_obs: toObs,
      index,
      mode,
      opacity,
      ...(highlight ? { highlight } : {}),
    },
    responseType: 'blob',
    signal,
  });
  const boundsRaw = res.headers['x-bounds-wgs84'];
  let bounds = null;
  if (boundsRaw) {
    try {
      bounds = JSON.parse(boundsRaw);
    } catch {
      bounds = null;
    }
  }
  return {
    objectUrl: URL.createObjectURL(res.data),
    bounds,
    validPixels: Number(res.headers['x-valid-pixels'] || 0),
  };
}

export async function probeComparisonPixel(
  villageId,
  { fromObs, toObs, index = 'ndvi', lat, lon },
  { signal } = {}
) {
  const res = await api.get(`satellite/villages/${villageId}/compare-probe/`, {
    params: { from_obs: fromObs, to_obs: toObs, index, lat, lon },
    signal,
  });
  return res.data;
}

export function getComparisonExportUrl(villageId, fromObs, toObs, format = 'csv') {
  const base = api.defaults.baseURL || 'http://127.0.0.1:8001/api/';
  const cleanBase = base.endsWith('/') ? base : `${base}/`;
  return `${cleanBase}satellite/villages/${villageId}/compare-export/?from_obs=${encodeURIComponent(fromObs)}&to_obs=${encodeURIComponent(toObs)}&export_format=${encodeURIComponent(format)}`;
}
