/**
 * Pure presentation and stale-guard helpers for Phase 4.8D per-village reports.
 * Missing or non-finite numeric values always render as "Not available", never 0.
 */

export const UNAVAILABLE_TEXT = 'Not available';

export function formatReportMetric(value, decimals = 4, { signed = false } = {}) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return UNAVAILABLE_TEXT;
  }
  const fixed = value.toFixed(decimals);
  return signed && value > 0 ? `+${fixed}` : fixed;
}

export function formatReportInteger(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return UNAVAILABLE_TEXT;
  }
  return Math.trunc(value).toLocaleString();
}

export function formatReportPercent(value, decimals = 2) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return UNAVAILABLE_TEXT;
  }
  return `${value.toFixed(decimals)}%`;
}

export function buildOpticalMetricRows(s2Data) {
  const specs = [
    { key: 'ndvi', label: 'NDVI (Vegetation-Sensitive Index)', unit: 'dimensionless' },
    { key: 'ndwi', label: 'NDWI (Water-Sensitive Index)', unit: 'dimensionless' },
  ];

  return specs.map(({ key, label, unit }) => {
    const block = s2Data?.[key];
    if (!block || typeof block !== 'object') {
      return {
        key,
        label,
        unit,
        available: false,
      };
    }

    const e24 = block.epoch_2024 || {};
    const e26 = block.epoch_2026 || {};
    const delta = block.delta || {};
    const dist = block.distribution || {};

    return {
      key,
      label,
      unit,
      available: true,
      validPixelCount: formatReportInteger(block.valid_pixel_count),
      validCoveragePct: formatReportPercent(block.valid_coverage_pct),
      epoch2024Mean: formatReportMetric(e24.mean, 4, { signed: true }),
      epoch2024Median: formatReportMetric(e24.median, 4, { signed: true }),
      epoch2026Mean: formatReportMetric(e26.mean, 4, { signed: true }),
      epoch2026Median: formatReportMetric(e26.median, 4, { signed: true }),
      deltaMean: formatReportMetric(delta.mean, 4, { signed: true }),
      deltaMedian: formatReportMetric(delta.median, 4, { signed: true }),
      deltaStd: formatReportMetric(delta.std, 4),
      deltaMin: formatReportMetric(delta.min, 4, { signed: true }),
      deltaMax: formatReportMetric(delta.max, 4, { signed: true }),
      p10: formatReportMetric(delta.p10, 4, { signed: true }),
      p25: formatReportMetric(delta.p25, 4, { signed: true }),
      p75: formatReportMetric(delta.p75, 4, { signed: true }),
      p90: formatReportMetric(delta.p90, 4, { signed: true }),
      distribution: {
        threshold: typeof dist.near_zero_threshold === 'number' && Number.isFinite(dist.near_zero_threshold)
          ? dist.near_zero_threshold
          : 0.05,
        negativeCount: formatReportInteger(dist.negative_count),
        nearZeroCount: formatReportInteger(dist.near_zero_count),
        positiveCount: formatReportInteger(dist.positive_count),
        negativePct: typeof dist.negative_pct === 'number' && Number.isFinite(dist.negative_pct)
          ? dist.negative_pct
          : null,
        nearZeroPct: typeof dist.near_zero_pct === 'number' && Number.isFinite(dist.near_zero_pct)
          ? dist.near_zero_pct
          : null,
        positivePct: typeof dist.positive_pct === 'number' && Number.isFinite(dist.positive_pct)
          ? dist.positive_pct
          : null,
        negativePctText: formatReportPercent(dist.negative_pct),
        nearZeroPctText: formatReportPercent(dist.near_zero_pct),
        positivePctText: formatReportPercent(dist.positive_pct),
        note: dist.note || null,
      },
    };
  });
}

export function buildSarReportPresentation(s1Data) {
  if (!s1Data || s1Data.available !== true || !s1Data.metrics) {
    return {
      available: false,
      status: s1Data?.status || 'unavailable',
      exclusionReason:
        s1Data?.exclusion_reason ||
        'Sentinel-1 SAR statistics are not available for this village.',
      layers: [],
    };
  }

  const specs = [
    { key: 'delta_vv_db', label: 'ΔVV (Co-polarized Backscatter)', unit: 'dB' },
    { key: 'delta_vh_db', label: 'ΔVH (Cross-polarized Backscatter)', unit: 'dB' },
    { key: 'delta_cr_db', label: 'ΔCR (Cross-Ratio VH/VV)', unit: 'dB' },
    { key: 'delta_rvi', label: 'ΔRVI (Radar Vegetation Index)', unit: 'dimensionless' },
  ];

  const layers = specs.map(({ key, label, unit }) => {
    const m = s1Data.metrics?.[key];
    if (!m || typeof m !== 'object') {
      return { key, label, unit, available: false };
    }
    return {
      key,
      label,
      unit,
      available: true,
      validPixelCount: formatReportInteger(m.valid_pixel_count),
      validCoveragePct: formatReportPercent(m.valid_coverage_pct),
      mean: formatReportMetric(m.mean, 4, { signed: true }),
      median: formatReportMetric(m.median, 4, { signed: true }),
      std: formatReportMetric(m.std, 4),
      min: formatReportMetric(m.min, 4, { signed: true }),
      max: formatReportMetric(m.max, 4, { signed: true }),
      p10: formatReportMetric(m.p10, 4, { signed: true }),
      p25: formatReportMetric(m.p25, 4, { signed: true }),
      p75: formatReportMetric(m.p75, 4, { signed: true }),
      p90: formatReportMetric(m.p90, 4, { signed: true }),
    };
  });

  return {
    available: true,
    status: s1Data.status || 'available',
    exclusionReason: null,
    layers,
  };
}

export function buildGovernancePresentation(report) {
  const audit = report?.scientific_audit || {};
  const review = report?.human_review || {};
  const interp = report?.phase4_8d_interpretation || {};

  const reviewStatus = review.review_status || interp.human_review_status || 'UNREVIEWED';
  const visuallyInspected = review.visual_inspection_completed === true && interp.visually_inspected === true;

  let visualInspectionLabel = 'Visually inspected: No (Unreviewed)';
  if (reviewStatus === 'AGREE_VISUALLY_INSPECTED' && visuallyInspected) {
    visualInspectionLabel = 'Visually inspected: Yes';
  } else if (reviewStatus === 'AGREE_NOT_VISUALLY_INSPECTED') {
    visualInspectionLabel = 'Visually inspected: No (Agreed without map visual inspection)';
  } else if (visuallyInspected) {
    visualInspectionLabel = 'Visually inspected: Yes';
  }

  return {
    automated: {
      classification: audit.phase4_6_classification || interp.automated_status || UNAVAILABLE_TEXT,
      technicalS2Status: audit.technical_s2_status || UNAVAILABLE_TEXT,
      technicalS1Status: audit.technical_s1_status || UNAVAILABLE_TEXT,
      ndviNeighborCorr: formatReportMetric(audit.ndvi_neighbor_corr, 4),
      edgeToInteriorRatio: formatReportMetric(audit.edge_to_interior_ratio, 3),
      explanation: audit.explanation || UNAVAILABLE_TEXT,
    },
    humanReview: {
      reviewStatus,
      humanDecision: review.human_decision || UNAVAILABLE_TEXT,
      visuallyInspected,
      visualInspectionLabel,
      observations: Array.isArray(review.reviewer_observations) ? review.reviewer_observations : [],
      limitations: review.limitations || null,
    },
  };
}

export function selectCurrentVillageReport(reportsById, targetVillageId, isTabActive = true) {
  if (!targetVillageId) {
    return { status: 'empty', loading: false, report: null, error: null };
  }
  const entry = reportsById?.[String(targetVillageId)] || null;
  if (!entry) {
    return {
      status: isTabActive ? 'loading' : 'idle',
      loading: Boolean(isTabActive),
      report: null,
      error: null,
    };
  }
  if (entry.status === 'error') {
    return { status: 'error', loading: false, report: null, error: entry.error || null };
  }
  return {
    status: 'success',
    loading: false,
    report: entry.data || null,
    error: null,
  };
}
