/**
 * Pure normalization, filtering, and sorting helpers for the Phase 4.8D
 * 20-village CSV comparison table. Missing values stay null ("Not available"),
 * never coerced to zero.
 */

export const COMPARISON_UNAVAILABLE = 'Not available';

export function parseCsvFiniteNumber(raw) {
  if (typeof raw === 'number') {
    return Number.isFinite(raw) ? raw : null;
  }
  if (typeof raw !== 'string' || raw.trim() === '') {
    return null;
  }
  const num = Number(raw.trim());
  return Number.isFinite(num) ? num : null;
}

export function parseCsvBooleanFlag(raw) {
  if (typeof raw === 'boolean') return raw;
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim().toLowerCase();
  if (trimmed === 'true') return true;
  if (trimmed === 'false') return false;
  return null;
}

export function formatComparisonNumber(value, decimals = 4, { signed = false } = {}) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return COMPARISON_UNAVAILABLE;
  }
  const fixed = value.toFixed(decimals);
  return signed && value > 0 ? `+${fixed}` : fixed;
}

export function formatComparisonPercent(value, decimals = 2) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return COMPARISON_UNAVAILABLE;
  }
  return `${value.toFixed(decimals)}%`;
}

export function normalizeComparisonRow(rawRow) {
  if (!rawRow || typeof rawRow !== 'object') {
    throw new Error('Comparison CSV row must be an object.');
  }

  const villageId = parseCsvFiniteNumber(rawRow.village_id);
  const s1Available = parseCsvBooleanFlag(rawRow.s1_available);
  const visuallyInspected = parseCsvBooleanFlag(rawRow.visually_inspected);

  return {
    villageId,
    villageName: rawRow.village_name || COMPARISON_UNAVAILABLE,
    district: rawRow.district || '',
    state: rawRow.state || COMPARISON_UNAVAILABLE,
    ndviCoveragePct: parseCsvFiniteNumber(rawRow.ndvi_coverage_pct),
    deltaNdviMean: parseCsvFiniteNumber(rawRow.delta_ndvi_mean),
    deltaNdviMedian: parseCsvFiniteNumber(rawRow.delta_ndvi_median),
    deltaNdviStd: parseCsvFiniteNumber(rawRow.delta_ndvi_std),
    ndwiCoveragePct: parseCsvFiniteNumber(rawRow.ndwi_coverage_pct),
    deltaNdwiMean: parseCsvFiniteNumber(rawRow.delta_ndwi_mean),
    deltaNdwiMedian: parseCsvFiniteNumber(rawRow.delta_ndwi_median),
    s1Available,
    s1Status: rawRow.s1_status || (s1Available === false ? 'excluded_with_reason' : COMPARISON_UNAVAILABLE),
    s1ExclusionReason: rawRow.s1_exclusion_reason || '',
    deltaVvMean: parseCsvFiniteNumber(rawRow.delta_vv_db_mean ?? rawRow.s1_delta_vv_mean),
    deltaVhMean: parseCsvFiniteNumber(rawRow.delta_vh_db_mean ?? rawRow.s1_delta_vh_mean),
    deltaRviMean: parseCsvFiniteNumber(rawRow.delta_rvi_mean ?? rawRow.s1_delta_rvi_mean),
    s2Date2024: rawRow.s2_2024_acquisition_date || '',
    s2Dates2026: rawRow.s2_2026_observation_dates || '',
    automatedStatus: rawRow.automated_status || COMPARISON_UNAVAILABLE,
    humanReviewStatus: rawRow.human_review_status || 'UNREVIEWED',
    visuallyInspected,
    caveats: rawRow.caveats || '',
  };
}

export function filterComparisonRows(
  rows,
  {
    stateFilter = 'ALL',
    automatedFilter = 'ALL',
    reviewFilter = 'ALL',
    radarFilter = 'ALL',
    searchQuery = '',
  } = {}
) {
  if (!Array.isArray(rows)) return [];
  const query = typeof searchQuery === 'string' ? searchQuery.trim().toLowerCase() : '';

  return rows.filter((row) => {
    if (stateFilter !== 'ALL' && row.state !== stateFilter) {
      return false;
    }
    if (automatedFilter !== 'ALL' && row.automatedStatus !== automatedFilter) {
      return false;
    }
    if (reviewFilter !== 'ALL' && row.humanReviewStatus !== reviewFilter) {
      return false;
    }
    if (radarFilter === 'AVAILABLE' && row.s1Available !== true) {
      return false;
    }
    if (radarFilter === 'EXCLUDED' && row.s1Available !== false) {
      return false;
    }
    if (query) {
      const nameMatch = String(row.villageName || '').toLowerCase().includes(query);
      const idMatch = row.villageId !== null && String(row.villageId).includes(query);
      if (!nameMatch && !idMatch) {
        return false;
      }
    }
    return true;
  });
}

const SORT_EXTRACTORS = {
  village_name: (row) => row.villageName,
  state: (row) => row.state,
  delta_ndvi_mean: (row) => row.deltaNdviMean,
  delta_ndvi_median: (row) => row.deltaNdviMedian,
  delta_ndwi_mean: (row) => row.deltaNdwiMean,
  delta_ndwi_median: (row) => row.deltaNdwiMedian,
  ndvi_coverage_pct: (row) => row.ndviCoveragePct,
  s1_available: (row) => (row.s1Available === null ? null : row.s1Available ? 1 : 0),
};

export function sortComparisonRows(rows, sortKey = 'village_name', sortDirection = 'asc') {
  if (!Array.isArray(rows)) return [];
  const extractor = SORT_EXTRACTORS[sortKey] || SORT_EXTRACTORS.village_name;
  const dir = sortDirection === 'desc' ? -1 : 1;

  return [...rows].sort((a, b) => {
    const valA = extractor(a);
    const valB = extractor(b);

    const missingA = valA === null || valA === undefined || valA === COMPARISON_UNAVAILABLE;
    const missingB = valB === null || valB === undefined || valB === COMPARISON_UNAVAILABLE;

    if (missingA && missingB) {
      return (a.villageId ?? 0) - (b.villageId ?? 0);
    }
    if (missingA) return 1;
    if (missingB) return -1;

    if (typeof valA === 'string' && typeof valB === 'string') {
      const cmp = valA.localeCompare(valB);
      if (cmp !== 0) return cmp * dir;
    } else if (valA !== valB) {
      return (valA < valB ? -1 : 1) * dir;
    }

    return (a.villageId ?? 0) - (b.villageId ?? 0);
  });
}
