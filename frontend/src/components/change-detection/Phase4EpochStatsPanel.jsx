import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  EyeOff,
  FileSpreadsheet,
  Info,
  RefreshCw,
  Satellite,
  ShieldAlert,
} from 'lucide-react';
import {
  UNAVAILABLE_TEXT,
  buildGovernancePresentation,
  buildOpticalMetricRows,
  buildSarReportPresentation,
  formatReportInteger,
} from '../../utils/phase4ReportPresentation';

function DistributionBar({ label, dist }) {
  if (!dist) return null;
  const hasPcts =
    typeof dist.negativePct === 'number' &&
    typeof dist.nearZeroPct === 'number' &&
    typeof dist.positivePct === 'number';

  return (
    <div style={{ marginTop: 8 }}>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          fontSize: '11px',
          color: 'var(--color-text-secondary)',
          marginBottom: 4,
          gap: 8,
          flexWrap: 'wrap',
        }}
      >
        <strong style={{ color: 'var(--color-text-primary)' }}>{label}</strong>
        <span>
          Near-zero threshold: &plusmn;{dist.threshold} (descriptive convention)
        </span>
      </div>

      {hasPcts ? (
        <div
          role="img"
          aria-label={`${label}: ${dist.negativePctText} negative, ${dist.nearZeroPctText} near zero, ${dist.positivePctText} positive`}
          style={{
            display: 'flex',
            height: '12px',
            borderRadius: '6px',
            overflow: 'hidden',
            border: '1px solid var(--color-border)',
            background: 'var(--color-surface-muted)',
          }}
        >
          <div style={{ width: `${Math.max(0, Math.min(100, dist.negativePct))}%`, background: '#b91c1c' }} />
          <div style={{ width: `${Math.max(0, Math.min(100, dist.nearZeroPct))}%`, background: '#94a3b8' }} />
          <div style={{ width: `${Math.max(0, Math.min(100, dist.positivePct))}%`, background: '#15803d' }} />
        </div>
      ) : (
        <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)' }}>
          Distribution percentages: {UNAVAILABLE_TEXT}
        </div>
      )}

      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '8px',
          marginTop: 4,
          fontSize: '11px',
          fontFamily: 'var(--font-mono)',
          color: 'var(--color-text-secondary)',
        }}
      >
        <span>
          Negative (&lt; -{dist.threshold}): {dist.negativePctText} ({dist.negativeCount} px)
        </span>
        <span>
          Near-zero (|&Delta;| &le; {dist.threshold}): {dist.nearZeroPctText} ({dist.nearZeroCount} px)
        </span>
        <span>
          Positive (&gt; +{dist.threshold}): {dist.positivePctText} ({dist.positiveCount} px)
        </span>
      </div>
    </div>
  );
}

export function Phase4EpochStatsPanel({
  villageName,
  reportState,
  onRetry,
}) {
  const { status, loading, report, error } = reportState || {
    status: 'empty',
    loading: false,
    report: null,
    error: null,
  };

  if (status === 'empty') {
    return (
      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">Phase 4.8D Per-Village Statistical Report</h2>
            <p className="card-subtitle">Select a pilot village above to inspect epoch and delta statistics</p>
          </div>
        </div>
        <p style={{ margin: 0, fontSize: '13px', color: 'var(--color-text-secondary)' }}>
          No village selected.
        </p>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">Phase 4.8D Per-Village Statistical Report</h2>
            <p className="card-subtitle">Loading epoch and difference metrics for {villageName || 'selected village'}</p>
          </div>
        </div>
        <div role="status" style={{ fontSize: '13px', color: 'var(--color-text-secondary)' }}>
          Loading validated Phase 4.8D village statistics...
        </div>
      </div>
    );
  }

  if (status === 'error') {
    return (
      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">Phase 4.8D Per-Village Statistical Report</h2>
            <p className="card-subtitle">Statistical report unavailable (interactive map above remains operational)</p>
          </div>
          {onRetry && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
              <RefreshCw size={13} /> Retry Report
            </button>
          )}
        </div>
        <div role="alert" className="alert-banner alert-warning" style={{ marginBottom: 0 }}>
          <AlertTriangle size={16} />
          <span style={{ fontSize: '12px' }}>
            {error?.message || 'Unable to load Phase 4.8D village report.'}
          </span>
        </div>
      </div>
    );
  }

  if (!report) return null;

  const opticalRows = buildOpticalMetricRows(report.s2);
  const sarPres = buildSarReportPresentation(report.s1);
  const governance = buildGovernancePresentation(report);
  const prov = report.provenance || {};
  const obsStats = prov.s2_2026_observation_count_stats || {};

  return (
    <div className="card" style={{ marginBottom: '16px' }}>
      <div className="card-header">
        <div className="card-title-group">
          <h2 className="card-title">
            <FileSpreadsheet size={18} />
            Phase 4.8D Per-Village Statistical Report — {report.village_name} ({report.state})
          </h2>
          <p className="card-subtitle">
            Canonical Grid: {report.canonical_crs || UNAVAILABLE_TEXT}
            {Array.isArray(report.canonical_shape) ? ` (${report.canonical_shape.join('×')} px)` : ''}
            {' '}&bull; AOI Denominator: {formatReportInteger(report.aoi_denominator_px)} px
          </p>
        </div>
        <span className="badge badge-gray">Two-Period Delta = 2026 &minus; 2024</span>
      </div>

      {/* Two-Period Warning */}
      <div className="alert-banner alert-info" style={{ marginBottom: '16px', alignItems: 'flex-start' }}>
        <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ fontSize: '12px', lineHeight: 1.5 }}>
          <strong>October–November 2024 vs October–November 2026 (Delta = 2026 &minus; 2024):</strong>{' '}
          Values summarize two-period spectral-index (dimensionless) and radar-backscatter (dB / dimensionless RVI) differences. They do not represent a continuous time series, water volume, groundwater storage, or confirmed land-cover degradation/improvement.
        </div>
      </div>

      {/* 1. Optical Statistics (Sentinel-2) */}
      <div style={{ marginBottom: '18px' }}>
        <h3 style={{ fontSize: '14px', fontWeight: 700, marginBottom: '8px' }}>
          1. Sentinel-2 Optical Spectral-Index Statistics (Unit: dimensionless)
        </h3>
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Spectral Index</th>
                <th>Valid Pixels (Coverage)</th>
                <th>2024 Mean / Median</th>
                <th>2026 Mean / Median</th>
                <th>Delta Mean / Median (2026 &minus; 2024)</th>
                <th>Delta SD</th>
                <th>Delta [Min, Max]</th>
                <th>Percentiles [P10, P25, P75, P90]</th>
              </tr>
            </thead>
            <tbody>
              {opticalRows.map((row) =>
                row.available ? (
                  <tr key={row.key}>
                    <td>
                      <strong>{row.label}</strong>
                      <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Unit: {row.unit}</div>
                    </td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>
                      {row.validPixelCount} ({row.validCoveragePct})
                    </td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>
                      {row.epoch2024Mean} / {row.epoch2024Median}
                    </td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>
                      {row.epoch2026Mean} / {row.epoch2026Median}
                    </td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>
                      <strong>{row.deltaMean}</strong> / {row.deltaMedian}
                    </td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>{row.deltaStd}</td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>
                      [{row.deltaMin}, {row.deltaMax}]
                    </td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>
                      [{row.p10}, {row.p25}, {row.p75}, {row.p90}]
                    </td>
                  </tr>
                ) : (
                  <tr key={row.key}>
                    <td><strong>{row.label}</strong></td>
                    <td colSpan={7} style={{ color: 'var(--color-text-secondary)' }}>
                      {UNAVAILABLE_TEXT}
                    </td>
                  </tr>
                )
              )}
            </tbody>
          </table>
        </div>

        <div style={{ display: 'grid', gap: '10px', marginTop: '10px' }}>
          {opticalRows
            .filter((r) => r.available)
            .map((r) => (
              <DistributionBar key={r.key} label={`${r.key.toUpperCase()} Pixel Delta Distribution`} dist={r.distribution} />
            ))}
        </div>
      </div>

      {/* 2. Sentinel-1 SAR Statistics */}
      <div style={{ marginBottom: '18px' }}>
        <h3 style={{ fontSize: '14px', fontWeight: 700, marginBottom: '8px', display: 'flex', alignItems: 'center', gap: 6 }}>
          <Satellite size={15} />
          2. Sentinel-1 Radar Backscatter &amp; RVI Differences (2026 &minus; 2024)
        </h3>

        {!sarPres.available ? (
          <div role="status" className="alert-banner alert-warning" style={{ marginBottom: 0 }}>
            <AlertTriangle size={16} style={{ flexShrink: 0 }} />
            <div style={{ fontSize: '12px', lineHeight: 1.5 }}>
              <strong>Sentinel-1 SAR {UNAVAILABLE_TEXT} ({sarPres.status}):</strong>{' '}
              {sarPres.exclusionReason}
            </div>
          </div>
        ) : (
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>SAR Difference Layer</th>
                  <th>Unit</th>
                  <th>Valid Pixels (Coverage)</th>
                  <th>Mean / Median</th>
                  <th>SD</th>
                  <th>[Min, Max]</th>
                  <th>Percentiles [P10, P25, P75, P90]</th>
                </tr>
              </thead>
              <tbody>
                {sarPres.layers.map((layer) =>
                  layer.available ? (
                    <tr key={layer.key}>
                      <td><strong>{layer.label}</strong></td>
                      <td><code>{layer.unit}</code></td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>
                        {layer.validPixelCount} ({layer.validCoveragePct})
                      </td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>
                        <strong>{layer.mean}</strong> / {layer.median}
                      </td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>{layer.std}</td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>
                        [{layer.min}, {layer.max}]
                      </td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>
                        [{layer.p10}, {layer.p25}, {layer.p75}, {layer.p90}]
                      </td>
                    </tr>
                  ) : (
                    <tr key={layer.key}>
                      <td><strong>{layer.label}</strong></td>
                      <td><code>{layer.unit}</code></td>
                      <td colSpan={5} style={{ color: 'var(--color-text-secondary)' }}>
                        {UNAVAILABLE_TEXT}
                      </td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 3. Provenance & Separated Governance Interpretation */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))',
          gap: '14px',
          marginBottom: '14px',
        }}
      >
        {/* Automated Interpretation (Phase 4.6) */}
        <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '14px', background: 'var(--color-surface-muted)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ fontSize: '13px', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <CheckCircle2 size={15} /> Automated Scientific Audit (Phase 4.6)
            </strong>
            <span className={`badge ${governance.automated.classification === 'CREDIBLE_PATTERN' ? 'badge-blue' : 'badge-amber'}`}>
              {governance.automated.classification}
            </span>
          </div>
          <div style={{ fontSize: '12px', display: 'grid', gap: '4px', color: 'var(--color-text-secondary)' }}>
            <div>
              <strong>Technical S2:</strong> {governance.automated.technicalS2Status} &bull;{' '}
              <strong>Technical S1:</strong> {governance.automated.technicalS1Status}
            </div>
            <div>
              <strong>Neighbor Corr:</strong> {governance.automated.ndviNeighborCorr} &bull;{' '}
              <strong>Edge/Interior:</strong> {governance.automated.edgeToInteriorRatio}
            </div>
            <p style={{ margin: '4px 0 0', lineHeight: 1.45 }}>{governance.automated.explanation}</p>
          </div>
        </div>

        {/* Human Review (Phase 4.6.2) — strictly separate */}
        <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '14px', background: 'var(--color-surface-muted)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ fontSize: '13px', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              {governance.humanReview.visuallyInspected ? <Eye size={15} /> : <EyeOff size={15} />}
              Human Review (Phase 4.6.2)
            </strong>
            <span
              className={`badge ${
                governance.humanReview.reviewStatus === 'AGREE_VISUALLY_INSPECTED'
                  ? 'badge-green'
                  : governance.humanReview.reviewStatus === 'AGREE_NOT_VISUALLY_INSPECTED'
                    ? 'badge-amber'
                    : 'badge-gray'
              }`}
            >
              {governance.humanReview.reviewStatus}
            </span>
          </div>
          <div style={{ fontSize: '12px', display: 'grid', gap: '4px', color: 'var(--color-text-secondary)' }}>
            <div><strong>{governance.humanReview.visualInspectionLabel}</strong></div>
            <div><strong>Human Decision:</strong> {governance.humanReview.humanDecision}</div>
            {governance.humanReview.observations.map((obs, idx) => (
              <div key={idx} style={{ lineHeight: 1.45 }}>{obs}</div>
            ))}
            {governance.humanReview.limitations && (
              <div style={{ lineHeight: 1.45, color: 'var(--color-text-primary)' }}>
                <strong>Review Limitation:</strong> {governance.humanReview.limitations}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Provenance & Boundary Caveats */}
      <div
        style={{
          border: '1px solid var(--color-border)',
          borderRadius: 'var(--radius-md)',
          padding: '14px',
          background: 'var(--color-surface)',
          fontSize: '12px',
          display: 'grid',
          gap: '6px',
        }}
      >
        <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <ShieldAlert size={15} /> Provenance &amp; Boundary Disclosures
        </strong>
        <div>
          <strong>S2 2024:</strong> <code>{prov.s2_2024_scene_id || UNAVAILABLE_TEXT}</code> ({prov.s2_2024_acquisition_date || UNAVAILABLE_TEXT})
        </div>
        <div>
          <strong>S2 2026:</strong>{' '}
          <code>{Array.isArray(prov.s2_2026_scene_ids) && prov.s2_2026_scene_ids.length ? prov.s2_2026_scene_ids.join(', ') : UNAVAILABLE_TEXT}</code>{' '}
          ({Array.isArray(prov.s2_2026_observation_dates) && prov.s2_2026_observation_dates.length ? prov.s2_2026_observation_dates.join(', ') : UNAVAILABLE_TEXT})
        </div>
        <div>
          <strong>S2 Source Mode:</strong> <code>{prov.s2_2026_source_mode || UNAVAILABLE_TEXT}</code> &bull;{' '}
          <strong>2026 Observation Count (min/med/max):</strong>{' '}
          {obsStats.min_obs ?? UNAVAILABLE_TEXT} / {obsStats.median_obs ?? UNAVAILABLE_TEXT} / {obsStats.max_obs ?? UNAVAILABLE_TEXT} &bull;{' '}
          <strong>BOA_ADD_OFFSET:</strong> <code>{prov.boa_add_offset_corrected || UNAVAILABLE_TEXT}</code>
        </div>
        <div>
          <strong>S1 2024 / 2026 Scenes:</strong>{' '}
          <code>{prov.s1_2024_scene_id || UNAVAILABLE_TEXT}</code> / <code>{prov.s1_2026_scene_id || UNAVAILABLE_TEXT}</code>
        </div>
        <div>
          <strong>Registry &amp; Boundary Caveat:</strong>{' '}
          <code>registry_status = {report.registry_status || UNAVAILABLE_TEXT}</code> — {report.boundary_caveat || UNAVAILABLE_TEXT}
        </div>
        {Array.isArray(report.limitations) && report.limitations.length > 0 && (
          <ul style={{ margin: '4px 0 0', paddingLeft: '18px', color: 'var(--color-text-secondary)', lineHeight: 1.5 }}>
            {report.limitations.map((lim, idx) => (
              <li key={idx}>{lim}</li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

export default Phase4EpochStatsPanel;
