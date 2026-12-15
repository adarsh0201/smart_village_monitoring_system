import test from 'node:test';
import assert from 'node:assert/strict';

import api from '../api.js';
import {
  PHASE4_LAYER_IDS,
  PHASE4_REPORT_ENDPOINTS,
  downloadPhase4EnvironmentalReportMd,
  downloadPhase4RegionalJson,
  downloadPhase4VillagesCsv,
  fetchPhase4DeltaMap,
  getPhase4MetadataOverview,
  getPhase4RegionalReport,
  getPhase4ReportDownloadUrl,
  getPhase4ReportMetadata,
  getVillagePhase4Report,
  getVillagePhase4Summary,
  normalizePhase4ApiError,
  parseLeafletBoundsHeader,
  parsePhase4VillageCsv,
  probePhase4DeltaPixel,
} from '../phase4Api.js';

test('parseLeafletBoundsHeader parses valid WGS84 bounds and rejects malformed bounds', () => {
  const parsed = parseLeafletBoundsHeader('[[26.684029, 83.742464], [26.695253, 83.764574]]');
  assert.deepEqual(parsed, [
    [26.684029, 83.742464],
    [26.695253, 83.764574],
  ]);

  assert.throws(() => parseLeafletBoundsHeader(null), /Missing/);
  assert.throws(() => parseLeafletBoundsHeader('{bad'), /Invalid/);
  assert.throws(() => parseLeafletBoundsHeader('[[27, 83], [26, 84]]'), /Invalid bounding box/);
});

test('getPhase4MetadataOverview and getVillagePhase4Summary call canonical endpoints', async () => {
  const origGet = api.get;
  const calls = [];
  api.get = async (url, cfg) => {
    calls.push({ url, cfg });
    if (url === 'change-detection/phase4/metadata/') {
      return {
        data: {
          record_counts: { total_villages: 20, credible_pattern: 2, conditional_pattern: 18, unreviewed: 12 },
        },
      };
    }
    return {
      data: {
        village_identity: { village_id: 3, village_name: 'Mandawa' },
        optical_layers: { available: true, layers: { delta_ndvi: { available: true }, delta_ndwi: { available: true } } },
        sar_layers: { available: false, status: 'EXCLUDED_WITH_REASON', exclusion_reason: '1.27% orbit-136 gap' },
        automated_scientific_interpretation: { phase4_6_classification: 'CONDITIONAL_PATTERN' },
        human_review: { review_status: 'UNREVIEWED', visual_inspection_completed: false },
      },
    };
  };

  try {
    const overview = await getPhase4MetadataOverview();
    assert.equal(overview.record_counts.total_villages, 20);
    assert.equal(overview.record_counts.unreviewed, 12);

    const summary = await getVillagePhase4Summary(3);
    assert.equal(summary.sar_layers.status, 'EXCLUDED_WITH_REASON');
    assert.equal(summary.optical_layers.available, true);
    assert.equal(summary.automated_scientific_interpretation.phase4_6_classification, 'CONDITIONAL_PATTERN');
    assert.equal(summary.human_review.review_status, 'UNREVIEWED');
    assert.equal(calls.length, 2);
  } finally {
    api.get = origGet;
  }
});

test('fetchPhase4DeltaMap handles PNG blob, headers, and object URL lifecycle', async () => {
  const origGet = api.get;
  const origCreate = URL.createObjectURL;
  const origRevoke = URL.revokeObjectURL;
  const revoked = [];

  URL.createObjectURL = () => 'blob:mock-png-url';
  URL.revokeObjectURL = (u) => revoked.push(u);
  api.get = async () => ({
    data: new Blob(['png-bytes'], { type: 'image/png' }),
    headers: {
      'x-bounds-wgs84-leaflet': '[[26.684029, 83.742464], [26.695253, 83.764574]]',
      'x-rendering-crs': 'EPSG:3857',
      'x-image-width': '220',
      'x-image-height': '125',
      etag: '"abc123"',
    },
  });

  try {
    const res = await fetchPhase4DeltaMap(28, 'delta_ndvi');
    assert.equal(res.objectUrl, 'blob:mock-png-url');
    assert.deepEqual(res.boundsWgs84Leaflet, [
      [26.684029, 83.742464],
      [26.695253, 83.764574],
    ]);
    assert.equal(res.renderingCrs, 'EPSG:3857');
    assert.equal(res.width, 220);
    assert.equal(res.height, 125);
    URL.revokeObjectURL(res.objectUrl);
    assert.deepEqual(revoked, ['blob:mock-png-url']);
  } finally {
    api.get = origGet;
    URL.createObjectURL = origCreate;
    URL.revokeObjectURL = origRevoke;
  }
});

test('normalizePhase4ApiError distinguishes network, 404, 409, and 503 errors', async () => {
  const netErr = await normalizePhase4ApiError({ message: 'Network Error' });
  assert.equal(netErr.code, 'NETWORK_ERROR');

  const notFound = await normalizePhase4ApiError({
    response: { status: 404, data: { error: 'Village ID 999 not found' } },
  });
  assert.equal(notFound.code, 'NOT_FOUND');

  const excluded = await normalizePhase4ApiError({
    response: {
      status: 409,
      data: new Blob([JSON.stringify({ status: 'EXCLUDED_WITH_REASON', exclusion_reason: 'Mandawa S1 excluded' })]),
    },
  });
  assert.equal(excluded.code, 'EXCLUDED_WITH_REASON');
  assert.match(excluded.message, /Mandawa S1 excluded/);

  const srvErr = await normalizePhase4ApiError({
    response: { status: 503, data: { error: 'Unavailable' } },
  });
  assert.equal(srvErr.code, 'SERVER_ERROR');
});

test('probePhase4DeltaPixel constructs query params, validates 6 layers/coords/villageId, and preserves NoData', async () => {
  const origGet = api.get;
  const calls = [];

  api.get = async (url, cfg) => {
    calls.push({ url, cfg });
    return {
      data: {
        village_id: 28,
        layer: cfg.params.layer,
        value: null,
        is_valid: false,
        nodata: true,
        row: 12,
        col: 34,
        native_crs: 'EPSG:32644',
        native_x: 773455.0,
        native_y: 2954125.0,
      },
    };
  };

  try {
    for (const layerId of PHASE4_LAYER_IDS) {
      const res = await probePhase4DeltaPixel(28, layerId, 26.6895, '83.7512');
      assert.equal(res.layer, layerId);
      assert.equal(res.value, null);
      assert.equal(res.nodata, true);
      assert.equal(res.row, 12);
      assert.equal(res.col, 34);
    }
    assert.equal(calls.length, 6);
    assert.equal(calls[0].url, 'change-detection/villages/28/delta-probe/');
    assert.deepEqual(calls[0].cfg.params, { layer: 'delta_ndvi', lat: 26.6895, lon: 83.7512 });

    await assert.rejects(() => probePhase4DeltaPixel(0, 'delta_ndvi', 26.68, 83.75), /Invalid villageId/);
    await assert.rejects(() => probePhase4DeltaPixel(-5, 'delta_ndvi', 26.68, 83.75), /Invalid villageId/);
    await assert.rejects(() => probePhase4DeltaPixel(true, 'delta_ndvi', 26.68, 83.75), /villageId/);
    await assert.rejects(() => probePhase4DeltaPixel('abc', 'delta_ndvi', 26.68, 83.75), /Invalid villageId/);
    await assert.rejects(() => probePhase4DeltaPixel(28, 'delta_invalid', 26.68, 83.75), /Invalid Phase 4 layerId/);
    await assert.rejects(() => probePhase4DeltaPixel(28, 'delta_ndvi', 95, 83.75), /Invalid latitude/);
    await assert.rejects(() => probePhase4DeltaPixel(28, 'delta_ndvi', 26.68, -181), /Invalid longitude/);
    await assert.rejects(() => probePhase4DeltaPixel(28, 'delta_ndvi', Number.NaN, 83.75), /Invalid latitude/);
    await assert.rejects(() => probePhase4DeltaPixel(28, 'delta_ndvi', false, 83.75), /latitude/);
  } finally {
    api.get = origGet;
  }
});

test('Phase 4.8E reporting APIs call canonical endpoints and validate payloads', async () => {
  const origGet = api.get;
  const calls = [];

  api.get = async (url, cfg) => {
    calls.push({ url, cfg });
    if (url === PHASE4_REPORT_ENDPOINTS.METADATA) {
      return { data: { report_version: 'phase4_8d_v1', village_count: 20, sar_eligible_count: 19 } };
    }
    if (url === PHASE4_REPORT_ENDPOINTS.REGIONS) {
      return {
        data: {
          regions: {
            rajasthan: { equal_village_mean: { delta_ndvi: -0.02 }, pooled_pixel_mean: { delta_ndvi: -0.01 } },
            uttar_pradesh: { equal_village_mean: { delta_ndvi: -0.04 }, pooled_pixel_mean: { delta_ndvi: -0.03 } },
          },
        },
      };
    }
    if (url === 'change-detection/villages/3/phase4-report/') {
      return {
        data: {
          village_id: 3,
          village_name: 'Mandawa',
          sar_eligible: false,
          sar_exclusion_reason: '1.27% orbit-136 gap',
        },
      };
    }
    return {
      data: {
        village_id: 34,
        village_name: 'Tulsipur',
        human_review_decision: 'AGREE_NOT_VISUALLY_INSPECTED',
      },
    };
  };

  try {
    const metadata = await getPhase4ReportMetadata();
    assert.equal(metadata.village_count, 20);
    assert.equal(metadata.sar_eligible_count, 19);

    const regions = await getPhase4RegionalReport();
    assert.ok(regions.regions.rajasthan.equal_village_mean);
    assert.ok(regions.regions.rajasthan.pooled_pixel_mean);

    const mandawa = await getVillagePhase4Report(3);
    assert.equal(mandawa.sar_eligible, false);
    assert.match(mandawa.sar_exclusion_reason, /orbit-136/);

    const tulsipur = await getVillagePhase4Report('34');
    assert.equal(tulsipur.human_review_decision, 'AGREE_NOT_VISUALLY_INSPECTED');

    assert.deepEqual(
      calls.map((c) => c.url),
      [
        'change-detection/phase4/reports/metadata/',
        'change-detection/phase4/reports/regions/',
        'change-detection/villages/3/phase4-report/',
        'change-detection/villages/34/phase4-report/',
      ]
    );

    await assert.rejects(() => getVillagePhase4Report(0), /Invalid villageId/);
    await assert.rejects(() => getVillagePhase4Report(1.5), /Invalid villageId/);
  } finally {
    api.get = origGet;
  }
});

test('Phase 4.8E download URLs and Blob helpers preserve baseURL, filenames, and error status without creating object URLs', async () => {
  const origGet = api.get;
  const origCreate = URL.createObjectURL;
  let createObjectUrlCalled = false;
  URL.createObjectURL = () => {
    createObjectUrlCalled = true;
    return 'blob:unexpected';
  };

  assert.equal(
    getPhase4ReportDownloadUrl(PHASE4_REPORT_ENDPOINTS.VILLAGES_CSV),
    'http://127.0.0.1:8001/api/change-detection/phase4/reports/villages.csv'
  );
  assert.equal(
    getPhase4ReportDownloadUrl(PHASE4_REPORT_ENDPOINTS.REGIONAL_JSON),
    'http://127.0.0.1:8001/api/change-detection/phase4/reports/regional.json'
  );
  assert.equal(
    getPhase4ReportDownloadUrl(PHASE4_REPORT_ENDPOINTS.ENVIRONMENTAL_REPORT_MD),
    'http://127.0.0.1:8001/api/change-detection/phase4/reports/environmental-report.md'
  );

  api.get = async (url, cfg) => {
    assert.equal(cfg.responseType, 'blob');
    if (url === PHASE4_REPORT_ENDPOINTS.VILLAGES_CSV) {
      return {
        data: new Blob(['village_id,village_name\n3,Mandawa\n'], { type: 'text/csv' }),
        headers: {
          'content-type': 'text/csv; charset=utf-8',
          'content-disposition': 'attachment; filename="phase4_8d_village_interpretation.csv"',
        },
      };
    }
    if (url === PHASE4_REPORT_ENDPOINTS.REGIONAL_JSON) {
      return {
        data: new Blob(['{"regions":{}}'], { type: 'application/json' }),
        headers: {
          'content-type': 'application/json',
          'content-disposition': 'attachment; filename="phase4_8d_regional_interpretation.json"',
        },
      };
    }
    return {
      data: new Blob(['# Phase 4.8D Report\n'], { type: 'text/markdown' }),
      headers: {
        'content-type': 'text/markdown; charset=utf-8',
        'content-disposition': 'attachment; filename="phase4_8d_environmental_change_report.md"',
      },
    };
  };

  try {
    const csv = await downloadPhase4VillagesCsv();
    assert.equal(csv.filename, 'phase4_8d_village_interpretation.csv');
    assert.equal(csv.contentType, 'text/csv; charset=utf-8');
    assert.ok(csv.size > 0);

    const json = await downloadPhase4RegionalJson();
    assert.equal(json.filename, 'phase4_8d_regional_interpretation.json');

    const md = await downloadPhase4EnvironmentalReportMd();
    assert.equal(md.filename, 'phase4_8d_environmental_change_report.md');
    assert.equal(createObjectUrlCalled, false);
  } finally {
    api.get = origGet;
    URL.createObjectURL = origCreate;
  }
});

test('Phase 4.8E helpers reject missing/malformed payloads and normalize 404/503 errors', async () => {
  const origGet = api.get;

  try {
    api.get = async () => ({ data: null });
    await assert.rejects(() => getPhase4ReportMetadata(), /Malformed Phase 4 report metadata/);

    api.get = async () => ({ data: ['unexpected-array'] });
    await assert.rejects(() => getPhase4RegionalReport(), /Malformed Phase 4 regional report/);

    api.get = async () => ({ data: new Blob([], { type: 'text/csv' }), headers: {} });
    await assert.rejects(() => downloadPhase4VillagesCsv(), /Malformed or empty download payload/);

    const blob404 = await normalizePhase4ApiError({
      response: {
        status: 404,
        data: new Blob([JSON.stringify({ error: 'Village 999 not found in Phase 4 reports.' })]),
      },
    });
    assert.equal(blob404.status, 404);
    assert.equal(blob404.code, 'NOT_FOUND');
    assert.match(blob404.message, /Village 999 not found/);

    const blob503 = await normalizePhase4ApiError({
      response: {
        status: 503,
        data: new Blob([JSON.stringify({ error: 'Phase 4.8D artifact checksum mismatch.' })]),
      },
    });
    assert.equal(blob503.status, 503);
    assert.equal(blob503.code, 'SERVER_ERROR');
    assert.match(blob503.message, /checksum mismatch/);
  } finally {
    api.get = origGet;
  }
});

test('probePhase4DeltaPixel preserves nested backend schema, handles 409 exclusion, and supports AbortController cancellation', async () => {
  const origGet = api.get;

  try {
    api.get = async (url, cfg) => {
      assert.equal(url, 'change-detection/villages/28/delta-probe/');
      assert.ok(cfg.signal instanceof AbortSignal);
      return {
        data: {
          village_id: 28,
          layer: cfg.params.layer,
          coordinates: { latitude: 26.6895, longitude: 83.7512, crs: 'EPSG:4326' },
          source_pixel: {
            valid: false,
            status: 'nodata',
            value: null,
            row: 15,
            col: 22,
            dtype: 'float32',
            crs: 'EPSG:32644',
            nodata: -9999.0,
          },
          interpretation: {
            comparison: '2026 minus 2024',
            unit: 'dimensionless',
            note: 'Pixel is masked/NoData in the source GeoTIFF.',
          },
        },
      };
    };

    const controller = new AbortController();
    const res = await probePhase4DeltaPixel(28, 'delta_ndvi', 26.6895, 83.7512, {
      signal: controller.signal,
    });
    assert.equal(res.source_pixel.valid, false);
    assert.equal(res.source_pixel.status, 'nodata');
    assert.equal(res.source_pixel.value, null);
    assert.equal(res.source_pixel.crs, 'EPSG:32644');
    assert.equal(res.interpretation.unit, 'dimensionless');

    const excluded = await normalizePhase4ApiError({
      response: {
        status: 409,
        data: {
          error: 'Layer delta_vv_db is excluded for Mandawa (ID 3)',
          status: 'EXCLUDED_WITH_REASON',
          exclusion_reason: '1.27% orbit-136 gap',
        },
      },
    });
    assert.equal(excluded.status, 409);
    assert.equal(excluded.code, 'EXCLUDED_WITH_REASON');
    assert.match(excluded.message, /1\.27% orbit-136 gap/);

    const canceled = await normalizePhase4ApiError({ name: 'CanceledError', code: 'ERR_CANCELED' });
    assert.equal(canceled.code, 'CANCELED');
  } finally {
    api.get = origGet;
  }
});

test('parsePhase4VillageCsv parses RFC-4180 rows, quotes, commas, newlines, CRLF/LF, and empty cells while preserving raw strings', () => {
  const header = 'village_id,village_name,state,automated_status,human_review_status,visually_inspected,ndvi_coverage_pct,delta_ndvi_mean,s1_available,s1_exclusion_reason,caveats';
  const row1 = '1,Piplantri,Rajasthan,CONDITIONAL_PATTERN,UNREVIEWED,False,99.52,-0.2272,True,,"Unverified registry status; valid geometry."';
  const row2 = '3,Mandawa,Rajasthan,CONDITIONAL_PATTERN,UNREVIEWED,False,99.94,-0.0319,False,"EXCLUDED_WITH_REASON: 1.27% orbit-136 gap, below >=99% gate","Line 1 ""quoted"" note\nLine 2 caveat"';

  const lfCsv = `${header}\n${row1}\n${row2}\n`;
  const lfRows = parsePhase4VillageCsv(lfCsv);
  assert.equal(lfRows.length, 2);
  assert.equal(lfRows[0].village_id, '1');
  assert.equal(typeof lfRows[0].village_id, 'string');
  assert.equal(lfRows[0].visually_inspected, 'False');
  assert.equal(lfRows[0].ndvi_coverage_pct, '99.52');
  assert.equal(lfRows[0].delta_ndvi_mean, '-0.2272');
  assert.equal(lfRows[0].s1_exclusion_reason, '');
  assert.equal(lfRows[1].s1_available, 'False');
  assert.equal(lfRows[1].s1_exclusion_reason, 'EXCLUDED_WITH_REASON: 1.27% orbit-136 gap, below >=99% gate');
  assert.equal(lfRows[1].caveats, 'Line 1 "quoted" note\nLine 2 caveat');

  const crlfCsv = `${header}\r\n${row1}\r\n${row2}`;
  const crlfRows = parsePhase4VillageCsv(crlfCsv);
  assert.deepEqual(crlfRows, lfRows);
});

test('parsePhase4VillageCsv rejects empty input, inconsistent columns, unclosed quotes, malformed quotes, and duplicate/empty headers', () => {
  assert.throws(() => parsePhase4VillageCsv(''), /non-empty string/);
  assert.throws(() => parsePhase4VillageCsv('   \n  '), /non-empty string/);
  assert.throws(() => parsePhase4VillageCsv(null), /non-empty string/);

  assert.throws(
    () => parsePhase4VillageCsv('village_id,village_name,village_id\n1,Piplantri,1\n'),
    /Duplicate CSV header "village_id"/
  );
  assert.throws(
    () => parsePhase4VillageCsv('village_id,,state\n1,Piplantri,Rajasthan\n'),
    /Empty CSV header/
  );
  assert.throws(
    () => parsePhase4VillageCsv('village_id,village_name,state\n1,Piplantri\n'),
    /Inconsistent CSV column count at row 2/
  );
  assert.throws(
    () => parsePhase4VillageCsv('village_id,caveats\n1,"Unclosed quote\n'),
    /Unclosed quoted field/
  );
  assert.throws(
    () => parsePhase4VillageCsv('village_id,caveats\n1,"bad"trailing\n'),
    /Malformed quoted field/
  );
});
