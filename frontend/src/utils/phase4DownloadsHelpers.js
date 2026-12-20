import {
  downloadPhase4EnvironmentalReportMd,
  downloadPhase4RegionalJson,
  downloadPhase4VillagesCsv,
} from '../services/phase4Api.js';

export const DOWNLOAD_UNAVAILABLE = 'Not available';

export const PHASE4_DOWNLOAD_SPECS = Object.freeze([
  {
    key: 'villages_csv',
    category: 'Village Environmental Reports & Analytical Data',
    title: 'Pilot Village Comparison Table',
    format: 'CSV',
    scope: '20 Pilot Villages (Rajasthan & Uttar Pradesh)',
    period: 'Oct–Nov 2024 vs. Oct–Nov 2026',
    description:
      'Tabular dataset for all 20 pilot villages covering baseline and comparison statistics, signal differences, Sentinel-1 eligibility, and assessment statuses.',
    endpoint: 'GET /api/change-detection/phase4/reports/villages.csv',
    checksumKey: 'phase4_8d_village_interpretation.csv',
    fetcher: downloadPhase4VillagesCsv,
  },
  {
    key: 'regional_json',
    category: 'Regional Comparison Reports',
    title: 'Regional Comparison Summary',
    format: 'JSON',
    scope: 'Rajasthan (5), Uttar Pradesh (15), and All-Pilot (20)',
    period: 'Oct–Nov 2024 vs. Oct–Nov 2026',
    description:
      'Structured regional summary preserving separated equal-village averages and pooled-pixel statistics.',
    endpoint: 'GET /api/change-detection/phase4/reports/regional.json',
    checksumKey: 'phase4_8d_regional_interpretation.json',
    fetcher: downloadPhase4RegionalJson,
  },
  {
    key: 'environmental_report_md',
    category: 'Scientific Validation & Methodology Reports',
    title: 'Environmental Change & Validation Report',
    format: 'Markdown (.md)',
    scope: '20-Village Pilot & Regional Synthesis',
    period: 'Oct–Nov 2024 vs. Oct–Nov 2026',
    description:
      'Complete written interpretation report documenting methodology, sensor exclusions, boundary provenance, and scientific limitations.',
    endpoint: 'GET /api/change-detection/phase4/reports/environmental-report.md',
    checksumKey: 'phase4_8d_environmental_change_report.md',
    fetcher: downloadPhase4EnvironmentalReportMd,
  },
]);

export function formatBytes(bytes) {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) {
    return DOWNLOAD_UNAVAILABLE;
  }
  if (bytes < 1024) return `${bytes} B`;
  return `${(bytes / 1024).toFixed(1)} KB`;
}

export function buildMetadataProvenanceSummary(metadata, regional) {
  const meta = metadata && typeof metadata === 'object' ? metadata : null;
  const reg = regional && typeof regional === 'object' ? regional : null;

  const autoCounts = meta?.automated_status_counts || {};
  const reviewCounts = meta?.human_review_counts || {};
  const sourceChecksums = meta?.source_checksums || {};
  const outputChecksums = meta?.output_checksums || {};
  const statDefs = meta?.statistical_definitions || reg?.statistical_definitions || {};

  const checksumEntries = [
    ...Object.entries(outputChecksums).map(([name, info]) => ({
      kind: 'Output (Phase 4.8D)',
      filename: info?.filename || name,
      sha256: info?.sha256 || DOWNLOAD_UNAVAILABLE,
    })),
    ...Object.entries(sourceChecksums).map(([name, info]) => ({
      kind: 'Source (Phase 4.8C)',
      filename: info?.filename || name,
      sha256: info?.sha256 || DOWNLOAD_UNAVAILABLE,
    })),
  ];

  return {
    available: Boolean(meta),
    schemaVersion: meta?.schema_version || reg?.schema_version || DOWNLOAD_UNAVAILABLE,
    validationStatus: meta?.validation_status || DOWNLOAD_UNAVAILABLE,
    generatedAt: meta?.generated_at || reg?.generated_at || DOWNLOAD_UNAVAILABLE,
    villageCount: meta?.village_count ?? DOWNLOAD_UNAVAILABLE,
    s2EligibleCount: meta?.s2_eligible_count ?? DOWNLOAD_UNAVAILABLE,
    s1EligibleCount: meta?.s1_eligible_count ?? DOWNLOAD_UNAVAILABLE,
    automatedCounts: {
      credible: autoCounts.CREDIBLE_PATTERN ?? DOWNLOAD_UNAVAILABLE,
      conditional: autoCounts.CONDITIONAL_PATTERN ?? DOWNLOAD_UNAVAILABLE,
    },
    humanReviewCounts: {
      visuallyInspected: reviewCounts.AGREE_VISUALLY_INSPECTED ?? DOWNLOAD_UNAVAILABLE,
      agreedNotVisuallyInspected: reviewCounts.AGREE_NOT_VISUALLY_INSPECTED ?? DOWNLOAD_UNAVAILABLE,
      unreviewed: reviewCounts.UNREVIEWED ?? DOWNLOAD_UNAVAILABLE,
    },
    statisticalDefinitions: {
      accumulatorDtype: statDefs.accumulator_dtype || DOWNLOAD_UNAVAILABLE,
      stdDdof: statDefs.std_ddof ?? DOWNLOAD_UNAVAILABLE,
      percentileMethod: statDefs.percentile_method || DOWNLOAD_UNAVAILABLE,
      nearZeroThreshold: statDefs.near_zero_threshold ?? DOWNLOAD_UNAVAILABLE,
      nearZeroNote: statDefs.near_zero_note || null,
    },
    checksumEntries,
    knownCaveats: Array.isArray(meta?.known_caveats) ? meta.known_caveats : [],
    scientificLimitations: Array.isArray(reg?.scientific_limitations) ? reg.scientific_limitations : [],
  };
}
