import api from './api.js';

export const PHASE4_LAYER_IDS = Object.freeze([
  'delta_ndvi',
  'delta_ndwi',
  'delta_vv_db',
  'delta_vh_db',
  'delta_cr_db',
  'delta_rvi',
]);

export const PHASE4_REPORT_ENDPOINTS = Object.freeze({
  METADATA: 'change-detection/phase4/reports/metadata/',
  REGIONS: 'change-detection/phase4/reports/regions/',
  VILLAGES_CSV: 'change-detection/phase4/reports/villages.csv',
  REGIONAL_JSON: 'change-detection/phase4/reports/regional.json',
  ENVIRONMENTAL_REPORT_MD: 'change-detection/phase4/reports/environmental-report.md',
});

export function validateVillageId(villageId) {
  if (typeof villageId === 'boolean' || villageId === null || villageId === undefined) {
    throw new Error('A valid positive integer villageId is required.');
  }
  const normalized = typeof villageId === 'string' ? villageId.trim() : villageId;
  if (normalized === '') {
    throw new Error('A valid positive integer villageId is required.');
  }
  const num = Number(normalized);
  if (!Number.isInteger(num) || num <= 0) {
    throw new Error(`Invalid villageId: ${String(villageId)}`);
  }
  return num;
}

export function validateLayerId(layerId) {
  if (typeof layerId !== 'string' || !PHASE4_LAYER_IDS.includes(layerId)) {
    throw new Error(
      `Invalid Phase 4 layerId "${String(layerId)}". Expected one of: ${PHASE4_LAYER_IDS.join(', ')}.`
    );
  }
  return layerId;
}

export function validateCoordinates(latitude, longitude) {
  const parseCoord = (value, name, min, max) => {
    if (typeof value === 'boolean' || value === null || value === undefined) {
      throw new Error(`A valid numeric ${name} is required.`);
    }
    const normalized = typeof value === 'string' ? value.trim() : value;
    if (normalized === '') {
      throw new Error(`A valid numeric ${name} is required.`);
    }
    const num = Number(normalized);
    if (!Number.isFinite(num) || num < min || num > max) {
      throw new Error(`Invalid ${name}: ${String(value)}. Must be between ${min} and ${max}.`);
    }
    return num;
  };

  return {
    lat: parseCoord(latitude, 'latitude', -90, 90),
    lon: parseCoord(longitude, 'longitude', -180, 180),
  };
}

function assertObjectPayload(data, context) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error(`Malformed ${context} response payload.`);
  }
  return data;
}

function parseDownloadFilename(contentDisposition, fallbackName) {
  if (typeof contentDisposition !== 'string' || !contentDisposition) {
    return fallbackName;
  }
  const match = /filename\*?=(?:UTF-8'')?"?([^";\r\n]+)"?/i.exec(contentDisposition);
  return match?.[1]?.trim() || fallbackName;
}

/**
 * Parse backend X-Bounds-WGS84-Leaflet header (`[[south, west], [north, east]]`).
 */
export function parseLeafletBoundsHeader(rawHeader) {
  if (!rawHeader) {
    throw new Error('Missing X-Bounds-WGS84-Leaflet response header.');
  }
  let parsed;
  try {
    parsed = typeof rawHeader === 'string' ? JSON.parse(rawHeader) : rawHeader;
  } catch (err) {
    throw new Error(`Invalid X-Bounds-WGS84-Leaflet JSON: ${err.message}`);
  }
  if (
    !Array.isArray(parsed) ||
    parsed.length !== 2 ||
    !Array.isArray(parsed[0]) ||
    !Array.isArray(parsed[1]) ||
    parsed[0].length !== 2 ||
    parsed[1].length !== 2
  ) {
    throw new Error('Malformed X-Bounds-WGS84-Leaflet coordinate array.');
  }
  const [south, west] = parsed[0].map(Number);
  const [north, east] = parsed[1].map(Number);
  if (![south, west, north, east].every(Number.isFinite)) {
    throw new Error('Non-finite coordinates in X-Bounds-WGS84-Leaflet.');
  }
  if (south >= north || west >= east) {
    throw new Error('Invalid bounding box ordering in X-Bounds-WGS84-Leaflet.');
  }
  return [
    [south, west],
    [north, east],
  ];
}

function getHeader(headers, name) {
  if (!headers) return undefined;
  if (typeof headers.get === 'function') {
    return headers.get(name) ?? headers.get(name.toLowerCase());
  }
  return headers[name] ?? headers[name.toLowerCase()];
}

export async function normalizePhase4ApiError(err) {
  if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') {
    return { status: 0, code: 'CANCELED', message: 'Request canceled.' };
  }
  if (!err?.response) {
    return {
      status: 0,
      code: 'NETWORK_ERROR',
      message: 'Unable to reach the Phase 4 backend service.',
    };
  }

  const { status, data } = err.response;
  let payload = data;
  if (typeof Blob !== 'undefined' && data instanceof Blob) {
    try {
      const text = await data.text();
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  const detail = payload?.error || payload?.exclusion_reason || err.message || 'Request failed.';
  if (status === 404) {
    return { status, code: 'NOT_FOUND', message: detail };
  }
  if (status === 409) {
    return {
      status,
      code: payload?.status || 'EXCLUDED_WITH_REASON',
      message: payload?.exclusion_reason || detail,
    };
  }
  if (status >= 500) {
    return { status, code: 'SERVER_ERROR', message: detail };
  }
  return { status, code: 'BAD_REQUEST', message: detail };
}

export async function getPhase4MetadataOverview({ signal } = {}) {
  const response = await api.get('change-detection/phase4/metadata/', { signal });
  return response.data;
}

export async function getYearPairsRegistry(villageId = null, { signal } = {}) {
  const params = {};
  if (villageId !== null && villageId !== undefined && villageId !== '') {
    params.village_id = validateVillageId(villageId);
  }
  const response = await api.get('change-detection/year-pairs/', { params, signal });
  return assertObjectPayload(response?.data, 'year pairs registry');
}

function buildYearPairParams(fromYear, toYear) {
  if (fromYear !== undefined && fromYear !== null && toYear !== undefined && toYear !== null) {
    return { from_year: Number(fromYear), to_year: Number(toYear) };
  }
  return {};
}

export async function getVillagePhase4Summary(villageId, { fromYear, toYear, signal } = {}) {
  const response = await api.get(`change-detection/villages/${villageId}/phase4-summary/`, {
    params: buildYearPairParams(fromYear, toYear),
    signal,
  });
  return response.data;
}

export async function fetchPhase4DeltaMap(
  villageId,
  layerId,
  { opacity = 0.85, fromYear, toYear, signal } = {}
) {
  const response = await api.get(`change-detection/villages/${villageId}/delta-map/`, {
    params: { layer: layerId, opacity, ...buildYearPairParams(fromYear, toYear) },
    responseType: 'blob',
    signal,
  });

  const boundsRaw = getHeader(response.headers, 'X-Bounds-WGS84-Leaflet');
  const boundsWgs84Leaflet = parseLeafletBoundsHeader(boundsRaw);
  const renderingCrs = getHeader(response.headers, 'X-Rendering-CRS') || 'EPSG:3857';
  const etag = getHeader(response.headers, 'ETag') || null;
  const width = Number(getHeader(response.headers, 'X-Image-Width')) || null;
  const height = Number(getHeader(response.headers, 'X-Image-Height')) || null;
  const scaleRaw = getHeader(response.headers, 'X-Display-Scale');
  let displayScale = null;
  if (scaleRaw) {
    try {
      displayScale = JSON.parse(scaleRaw);
    } catch {
      displayScale = null;
    }
  }

  const objectUrl = URL.createObjectURL(response.data);
  return {
    objectUrl,
    boundsWgs84Leaflet,
    renderingCrs,
    etag,
    width,
    height,
    displayScale,
  };
}

/**
 * Probe native GeoTIFF value and coordinates for a village/layer at WGS84 (lat, lon).
 * Preserves NoData/null and native pixel metadata without coercing invalid values to zero.
 */
export async function probePhase4DeltaPixel(
  villageId,
  layerId,
  latitude,
  longitude,
  { fromYear, toYear, signal } = {}
) {
  const validVillageId = validateVillageId(villageId);
  const validLayerId = validateLayerId(layerId);
  const { lat, lon } = validateCoordinates(latitude, longitude);

  const response = await api.get(
    `change-detection/villages/${validVillageId}/delta-probe/`,
    {
      params: { layer: validLayerId, lat, lon, ...buildYearPairParams(fromYear, toYear) },
      signal,
    }
  );
  return assertObjectPayload(response?.data, 'pixel probe');
}

export async function getPhase4ReportMetadata({ signal } = {}) {
  const response = await api.get(PHASE4_REPORT_ENDPOINTS.METADATA, { signal });
  return assertObjectPayload(response?.data, 'Phase 4 report metadata');
}

export async function getPhase4RegionalReport({ signal } = {}) {
  const response = await api.get(PHASE4_REPORT_ENDPOINTS.REGIONS, { signal });
  return assertObjectPayload(response?.data, 'Phase 4 regional report');
}

export async function getVillagePhase4Report(villageId, { fromYear, toYear, signal } = {}) {
  const validVillageId = validateVillageId(villageId);
  const response = await api.get(
    `change-detection/villages/${validVillageId}/phase4-report/`,
    {
      params: buildYearPairParams(fromYear, toYear),
      signal,
    }
  );
  return assertObjectPayload(response?.data, 'village Phase 4 report');
}

export function getPhase4ReportDownloadUrl(relativePath) {
  if (typeof relativePath !== 'string' || !relativePath.trim()) {
    throw new Error('A valid Phase 4 report endpoint path is required.');
  }
  const base = api.defaults?.baseURL;
  if (typeof base !== 'string' || !base.trim()) {
    throw new Error('API baseURL is not configured.');
  }
  return new URL(relativePath.replace(/^\/+/, ''), base.endsWith('/') ? base : `${base}/`).toString();
}

async function downloadPhase4ReportBlob(relativePath, fallbackFilename, { signal } = {}) {
  const response = await api.get(relativePath, {
    responseType: 'blob',
    signal,
  });
  const blob = response?.data;
  if (!(blob instanceof Blob) || blob.size === 0) {
    throw new Error(`Malformed or empty download payload for ${fallbackFilename}.`);
  }
  const contentType =
    getHeader(response.headers, 'Content-Type') || blob.type || 'application/octet-stream';
  const contentDisposition = getHeader(response.headers, 'Content-Disposition');
  const filename = parseDownloadFilename(contentDisposition, fallbackFilename);
  return {
    blob,
    filename,
    contentType,
    size: blob.size,
  };
}

export async function downloadPhase4VillagesCsv({ signal } = {}) {
  return downloadPhase4ReportBlob(
    PHASE4_REPORT_ENDPOINTS.VILLAGES_CSV,
    'phase4_8d_village_interpretation.csv',
    { signal }
  );
}

export async function downloadPhase4RegionalJson({ signal } = {}) {
  return downloadPhase4ReportBlob(
    PHASE4_REPORT_ENDPOINTS.REGIONAL_JSON,
    'phase4_8d_regional_interpretation.json',
    { signal }
  );
}

export async function downloadPhase4EnvironmentalReportMd({ signal } = {}) {
  return downloadPhase4ReportBlob(
    PHASE4_REPORT_ENDPOINTS.ENVIRONMENTAL_REPORT_MD,
    'phase4_8d_environmental_change_report.md',
    { signal }
  );
}

/**
 * Parse RFC-4180-compatible Phase 4.8D village CSV text into an array of raw-string
 * objects keyed by header names. Preserves all cell values as strings.
 */
export function parsePhase4VillageCsv(csvText) {
  if (typeof csvText !== 'string' || csvText.trim() === '') {
    throw new Error('CSV input must be a non-empty string.');
  }

  const text = csvText.charCodeAt(0) === 0xfeff ? csvText.slice(1) : csvText;
  const rows = [];
  let currentRow = [];
  let currentField = '';
  let inQuotes = false;
  let justClosedQuote = false;

  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    const next = text[i + 1];

    if (inQuotes) {
      if (ch === '"') {
        if (next === '"') {
          currentField += '"';
          i += 1;
        } else {
          inQuotes = false;
          justClosedQuote = true;
        }
      } else {
        currentField += ch;
      }
      continue;
    }

    if (justClosedQuote) {
      if (ch === ',') {
        currentRow.push(currentField);
        currentField = '';
        justClosedQuote = false;
        continue;
      }
      if (ch === '\r' || ch === '\n') {
        if (ch === '\r' && next === '\n') {
          i += 1;
        }
        currentRow.push(currentField);
        rows.push(currentRow);
        currentRow = [];
        currentField = '';
        justClosedQuote = false;
        continue;
      }
      throw new Error(`Malformed quoted field near character index ${i}.`);
    }

    if (ch === '"') {
      if (currentField.length > 0) {
        throw new Error(`Unexpected quote inside unquoted field near character index ${i}.`);
      }
      inQuotes = true;
    } else if (ch === ',') {
      currentRow.push(currentField);
      currentField = '';
    } else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && next === '\n') {
        i += 1;
      }
      currentRow.push(currentField);
      rows.push(currentRow);
      currentRow = [];
      currentField = '';
    } else {
      currentField += ch;
    }
  }

  if (inQuotes) {
    throw new Error('Unclosed quoted field in CSV.');
  }

  if (currentField.length > 0 || currentRow.length > 0 || justClosedQuote) {
    currentRow.push(currentField);
    rows.push(currentRow);
  }

  if (rows.length === 0) {
    throw new Error('CSV contains no header row.');
  }

  const headers = rows[0];
  const seenHeaders = new Set();
  for (let c = 0; c < headers.length; c += 1) {
    const header = headers[c];
    if (header.trim() === '') {
      throw new Error(`Empty CSV header at column ${c + 1}.`);
    }
    if (seenHeaders.has(header)) {
      throw new Error(`Duplicate CSV header "${header}".`);
    }
    seenHeaders.add(header);
  }

  const records = [];
  for (let r = 1; r < rows.length; r += 1) {
    const row = rows[r];
    if (row.length !== headers.length) {
      throw new Error(
        `Inconsistent CSV column count at row ${r + 1}: expected ${headers.length}, got ${row.length}.`
      );
    }
    const obj = {};
    for (let c = 0; c < headers.length; c += 1) {
      obj[headers[c]] = row[c];
    }
    records.push(obj);
  }

  return records;
}
