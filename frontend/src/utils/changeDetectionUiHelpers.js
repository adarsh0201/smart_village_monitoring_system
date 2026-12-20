/**
 * Phase 7.1-R — Change Detection UI Helpers (exact ChangeDetection.jsx contract)
 */

export function buildAvailableDatesForVillage(scenes = [], villageId = '') {
  const list = Array.isArray(scenes) ? scenes : [];
  const filtered = list.filter(
    (s) => !villageId || String(s.village_id ?? s.village ?? '') === String(villageId)
  );
  const out = [];
  const seen = new Set();
  for (const s of filtered) {
    const rawDate = s.acquisition_date || s.date || '';
    const date = String(rawDate).slice(0, 10);
    if (!date) continue;
    const col = String(s.collection || s.sensor || '').toLowerCase();
    const sensor = col.includes('sentinel-1') || col.includes('s1') ? 'Sentinel-1' : 'Sentinel-2';
    const key = `${date}|${sensor}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ date, sensor, scene_id: s.scene_id || s.id || '' });
  }
  return out.sort((a, b) => a.date.localeCompare(b.date));
}

export function pickPresetDates(sensorDates = [], _preset = 'last_2_years') {
  if (!Array.isArray(sensorDates) || sensorDates.length === 0) {
    return { from: '', to: '' };
  }
  return {
    from: sensorDates[0].date || '',
    to: sensorDates[sensorDates.length - 1].date || '',
  };
}

export function summarizePlainLanguageChange(reportData, activeVillageObj) {
  const vName = activeVillageObj?.name || reportData?.village_name || 'Selected Village';
  if (!reportData) {
    return {
      headline: `${vName}: Loading or unavailable`,
      confidence: 'Pending',
      isHighConfidence: false,
      tiles: [],
      meaningText: 'Select a village to inspect October–November 2024 versus October–November 2026 satellite observations.',
      suggestedStep: 'Select a registered monitoring village from the dropdown.',
    };
  }

  const ndviMean = reportData?.s2?.ndvi?.delta?.mean;
  const ndwiMean = reportData?.s2?.ndwi?.delta?.mean;
  const s1Avail = Boolean(reportData?.s1?.available);
  const interpStatus = reportData?.interpretation?.status || 'CONDITIONAL_PATTERN';

  const fmt = (v) => (v === null || v === undefined || Number.isNaN(Number(v)) ? 'Unavailable' : `${Number(v) >= 0 ? '+' : ''}${Number(v).toFixed(3)}`);

  return {
    headline: `${vName}: Observed 2024–2026 Spectral & Radar Summary`,
    confidence: interpStatus,
    isHighConfidence: interpStatus === 'CREDIBLE_PATTERN',
    tiles: [
      { id: 'ndvi', label: 'Mean ΔNDVI', value: fmt(ndviMean), subtitle: 'Vegetation index difference' },
      { id: 'ndwi', label: 'Mean ΔNDWI', value: fmt(ndwiMean), subtitle: 'Water index difference' },
      { id: 's1', label: 'Sentinel-1 SAR', value: s1Avail ? 'Available' : 'Unavailable', subtitle: s1Avail ? 'VV / VH / CR / RVI' : 'Excluded (e.g., Mandawa)' },
    ],
    meaningText: `Observed ΔNDVI is ${fmt(ndviMean)} and ΔNDWI is ${fmt(ndwiMean)} between Oct–Nov 2024 and Oct–Nov 2026. These are observed satellite differences, not independently verified causation.`,
    suggestedStep: 'Inspect the spatial delta map and scientific caveats before drawing land-management conclusions.',
  };
}
