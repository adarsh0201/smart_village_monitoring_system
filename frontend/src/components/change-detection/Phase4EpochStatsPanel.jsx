import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  EyeOff,
  FileSpreadsheet,
  Info,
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

function DistributionBar({ label, dist, validPixelCount, validCoveragePct, aoiDenominatorPx }) {
  if (!dist) return null;
  const hasPcts =
    typeof dist.negativePct === 'number' &&
    typeof dist.nearZeroPct === 'number' &&
    typeof dist.positivePct === 'number';

  return (
    <div
      style={{
        marginTop: 8,
        border: '1px solid var(--color-border)',
        borderRadius: 'var(--radius-sm)',
        padding: '10px 12px',
        background: 'var(--color-surface-muted)',
      }}
    >
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          fontSize: '12px',
          color: 'var(--color-text-secondary)',
          marginBottom: 6,
          gap: 8,
          flexWrap: 'wrap',
        }}
      >
        <strong style={{ color: 'var(--color-text-primary)' }}>{label}</strong>
        <span style={{ fontSize: '11px' }}>
          Denominator: <strong>{validPixelCount || UNAVAILABLE_TEXT}</strong> valid px
          {aoiDenominatorPx ? ` of ${aoiDenominatorPx} AOI px` : ''}
          {validCoveragePct ? ` (${validCoveragePct})` : ''} &bull; Near-zero threshold: &plusmn;{dist.threshold}
        </span>
      </div>

      {hasPcts ? (
        <div
          role="img"
          aria-label={`${label}: ${dist.negativePctText} decrease, ${dist.nearZeroPctText} near zero, ${dist.positivePctText} increase`}
          style={{
            display: 'flex',
            height: '14px',
            borderRadius: '6px',
            overflow: 'hidden',
            border: '1px solid var(--color-border)',
            background: 'var(--color-surface)',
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
          marginTop: 6,
          fontSize: '11px',
          fontFamily: 'var(--font-mono)',
          color: 'var(--color-text-secondary)',
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <span style={{ width: 8, height: 8, borderRadius: 2, background: '#b91c1c', display: 'inline-block' }} />
          Decrease (&lt; -{dist.threshold}): {dist.negativePctText} ({dist.negativeCount} px)
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <span style={{ width: 8, height: 8, borderRadius: 2, background: '#94a3b8', display: 'inline-block' }} />
          Near-zero (|&Delta;| &le; {dist.threshold}): {dist.nearZeroPctText} ({dist.nearZeroCount} px)
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <span style={{ width: 8, height: 8, borderRadius: 2, background: '#15803d', display: 'inline-block' }} />
          Increase (&gt; +{dist.threshold}): {dist.positivePctText} ({dist.positiveCount} px)
        </span>
      </div>
    </div>
  );
}

export function Phase4EpochStatsPanel({
  villageName,
  reportState,
  onRetry: _onRetry,
}) {
  const { status, loading, report } = reportState || {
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
            <h2 className="card-title">Per-Village Environmental Change Report</h2>
            <p className="card-subtitle">Select a village above to inspect epoch and difference statistics</p>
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
            <h2 className="card-title">Per-Village Environmental Change Report</h2>
            <p className="card-subtitle">Loading epoch and difference metrics for {villageName || 'selected village'}</p>
          </div>
        </div>
        <div role="status" style={{ fontSize: '13px', color: 'var(--color-text-secondary)' }}>
          Loading validated village change statistics...
        </div>
      </div>
    );
  }

  if (status === 'error') {
    return (
      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">Historical Comparison Pending</h2>
            <p className="card-subtitle">
              Validated two-period statistical reports are not yet available for {villageName || 'this location'}
            </p>
          </div>
        </div>
        <div className="alert-banner alert-info" style={{ marginBottom: 0 }}>
          <Info size={16} />
          <span style={{ fontSize: '12.5px' }}>
            Current satellite imagery is tracked separately in Environment Analytics; historical 2024 vs 2026 statistical reports will appear once validated temporal products are available.
          </span>
        </div>
      </div>
    );
  }

  if (!report) return null;

  if (report.cohort === 'expanded_monitoring_100') {
    const layers = report.layers || {};
    const expRows = [
      { key: 'delta_ndvi', label: 'Vegetation Greenness (ΔNDVI)', unit: 'index', avail: report.s2_available },
      { key: 'delta_ndwi', label: 'Surface Moisture Signal (ΔNDWI)', unit: 'index', avail: report.s2_available },
      { key: 'delta_vv_db', label: 'Radar Backscatter (ΔVV)', unit: 'dB', avail: report.s1_available },
      { key: 'delta_vh_db', label: 'Radar Backscatter (ΔVH)', unit: 'dB', avail: report.s1_available },
      { key: 'delta_cr_db', label: 'Radar Cross-Ratio (ΔCR)', unit: 'dB', avail: report.s1_available },
      { key: 'delta_rvi', label: 'Radar Vegetation Index (ΔRVI)', unit: 'index', avail: report.s1_available },
    ];
    return (
      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">Per-Village Environmental Change Report — {report.village_name}</h2>
            <p className="card-subtitle">
              {report.state} &bull; Area: {report.aoi_area_ha_6933 ?? 'N/A'} ha (EPSG:6933) &bull; {report.comparison_period}
            </p>
          </div>
          <span className="badge badge-blue">
            {report.scientific_interpretation_status === 'CREDIBLE_PATTERN' ? 'Credible Observed Pattern' : 'Interpret with Caution'}
          </span>
        </div>
        <div style={{ fontSize: '12.5px', color: 'var(--color-text-secondary)', marginBottom: '12px', display: 'flex', flexWrap: 'wrap', gap: '14px' }}>
          <span><strong>Optical Dates (2024 &rarr; 2026):</strong> {(report.s2_2024_dates || []).join(', ') || 'N/A'} &rarr; {(report.s2_2026_dates || []).join(', ') || 'N/A'}</span>
          <span><strong>Radar Dates (2024 &rarr; 2026):</strong> {report.s1_2024_date || 'N/A'} &rarr; {report.s1_2026_date || 'N/A'}</span>
          <span><strong>Human Review:</strong> {report.human_review_status || 'UNREVIEWED'}</span>
        </div>
        <div className="table-responsive">
          <table className="data-table">
            <thead>
              <tr>
                <th>Indicator</th>
                <th>Mean</th>
                <th>Median</th>
                <th>Std Dev</th>
                <th>Decrease %</th>
                <th>Near-Zero %</th>
                <th>Increase %</th>
              </tr>
            </thead>
            <tbody>
              {expRows.map((row) => {
                const st = layers[row.key];
                return (
                  <tr key={row.key}>
                    <td><strong>{row.label}</strong></td>
                    <td>{row.avail && st ? `${st.mean} ${row.unit}` : 'Excluded / Unavailable'}</td>
                    <td>{row.avail && st ? `${st.median} ${row.unit}` : '—'}</td>
                    <td>{row.avail && st ? `${st.std} ${row.unit}` : '—'}</td>
                    <td>{row.avail && st ? `${st.decrease_pct}% (${st.decrease_area_ha} ha)` : '—'}</td>
                    <td>{row.avail && st ? `${st.near_zero_pct}% (${st.near_zero_area_ha} ha)` : '—'}</td>
                    <td>{row.avail && st ? `${st.increase_pct}% (${st.increase_area_ha} ha)` : '—'}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  const opticalRows = buildOpticalMetricRows(report.s2);
  const ndviRow = opticalRows.find((r) => r.key === 'ndvi');
  const ndwiRow = opticalRows.find((r) => r.key === 'ndwi');
  const sarPres = buildSarReportPresentation(report.s1);
  const vvLayer = sarPres.layers?.find((l) => l.key === 'delta_vv_db');
  const rviLayer = sarPres.layers?.find((l) => l.key === 'delta_rvi');
  const governance = buildGovernancePresentation(report);
  const prov = report.provenance || {};
  const obsStats = prov.s2_2026_observation_count_stats || {};
  const aoiDenomText = formatReportInteger(report.aoi_denominator_px);
  const assessmentHeadline =
    governance.automated.classification === 'CREDIBLE_PATTERN'
      ? 'Credible observed pattern'
      : governance.automated.classification === 'CONDITIONAL_PATTERN'
        ? 'Interpret with caution'
        : governance.automated.classification;
  const humanReviewHeadline =
    governance.humanReview.reviewStatus === 'AGREE_VISUALLY_INSPECTED'
      ? 'Visually inspected and reviewed'
      : governance.humanReview.reviewStatus === 'AGREE_NOT_VISUALLY_INSPECTED'
        ? 'Reviewed without visual inspection'
        : 'Not yet reviewed';

  return (
    <div className="card" style={{ marginBottom: '16px' }}>
      <div className="card-header">
        <div className="card-title-group">
          <h2 className="card-title">
            <FileSpreadsheet size={18} />
            Environmental Change Summary &amp; Statistics — {report.village_name} ({report.state})
          </h2>
          <p className="card-subtitle">
            AOI Denominator: {aoiDenomText} px &bull; Baseline: Oct–Nov 2024 &bull; Comparison: Oct–Nov 2026
          </p>
        </div>
        <span className={`badge ${governance.automated.classification === 'CREDIBLE_PATTERN' ? 'badge-blue' : 'badge-amber'}`}>
          {assessmentHeadline}
        </span>
      </div>

      {/* Stage 1: Concise Environmental Change Summary */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '12px',
          marginBottom: '16px',
        }}
      >
        <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '12px', background: 'var(--color-surface-muted)' }}>
          <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--color-text-secondary)', textTransform: 'uppercase', letterSpacing: '0.03em' }}>
            Vegetation Greenness (NDVI)
          </div>
          <div style={{ fontSize: '20px', fontWeight: 700, fontFamily: 'var(--font-mono)', margin: '4px 0', color: 'var(--color-text-primary)' }}>
            {ndviRow?.available ? ndviRow.deltaMean : UNAVAILABLE_TEXT}
            <span style={{ fontSize: '11px', fontWeight: 400, color: 'var(--color-text-muted)', marginLeft: 6 }}>dimensionless</span>
          </div>
          <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
            Mean change (2026 minus 2024). Positive values indicate greener vegetation signals; negative values indicate less greenness.
          </div>
        </div>

        <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '12px', background: 'var(--color-surface-muted)' }}>
          <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--color-text-secondary)', textTransform: 'uppercase', letterSpacing: '0.03em' }}>
            Surface Water Signal (NDWI)
          </div>
          <div style={{ fontSize: '20px', fontWeight: 700, fontFamily: 'var(--font-mono)', margin: '4px 0', color: 'var(--color-text-primary)' }}>
            {ndwiRow?.available ? ndwiRow.deltaMean : UNAVAILABLE_TEXT}
            <span style={{ fontSize: '11px', fontWeight: 400, color: 'var(--color-text-muted)', marginLeft: 6 }}>dimensionless</span>
          </div>
          <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
            Mean change (2026 minus 2024). Reflects surface water and moisture signals, not water volume or groundwater storage.
          </div>
        </div>

        <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '12px', background: 'var(--color-surface-muted)' }}>
          <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--color-text-secondary)', textTransform: 'uppercase', letterSpacing: '0.03em' }}>
            Radar Signal Change (Sentinel-1)
          </div>
          {sarPres.available ? (
            <>
              <div style={{ fontSize: '16px', fontWeight: 700, fontFamily: 'var(--font-mono)', margin: '4px 0', color: 'var(--color-text-primary)' }}>
                &Delta;VV: {vvLayer?.available ? `${vvLayer.mean} dB` : UNAVAILABLE_TEXT}
                <div style={{ fontSize: '13px', fontWeight: 600, marginTop: 2 }}>
                  &Delta;RVI: {rviLayer?.available ? rviLayer.mean : UNAVAILABLE_TEXT}
                </div>
              </div>
              <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
                Cloud-independent backscatter and vegetation structure difference.
              </div>
            </>
          ) : (
            <>
              <div style={{ fontSize: '15px', fontWeight: 700, margin: '4px 0', color: 'var(--color-warning)' }}>
                {UNAVAILABLE_TEXT}
              </div>
              <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
                {sarPres.exclusionReason || 'Radar comparison excluded for this village.'}
              </div>
            </>
          )}
        </div>

        <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '12px', background: 'var(--color-surface-muted)' }}>
          <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--color-text-secondary)', textTransform: 'uppercase', letterSpacing: '0.03em' }}>
            Observation Coverage &amp; Audit
          </div>
          <div style={{ fontSize: '16px', fontWeight: 700, fontFamily: 'var(--font-mono)', margin: '4px 0', color: 'var(--color-text-primary)' }}>
            Optical: {ndviRow?.available ? ndviRow.validCoveragePct : UNAVAILABLE_TEXT}
          </div>
          <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
            {ndviRow?.available ? `${ndviRow.validPixelCount} of ${aoiDenomText} AOI px.` : 'Optical coverage unavailable.'}{' '}
            Assessment: <strong>{assessmentHeadline}</strong>.
          </div>
        </div>
      </div>

      {/* Stage 2: Baseline vs Comparison Period Banner */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
          gap: '10px',
          marginBottom: '16px',
          padding: '10px 12px',
          borderRadius: 'var(--radius-md)',
          border: '1px solid var(--color-border)',
          background: 'var(--color-surface)',
          fontSize: '12px',
        }}
      >
        <div>
          <strong style={{ color: 'var(--color-text-primary)' }}>Baseline: October–November 2024</strong>
          <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', marginTop: 2 }}>
            S2 Date: {prov.s2_2024_acquisition_date || UNAVAILABLE_TEXT}
          </div>
        </div>
        <div>
          <strong style={{ color: 'var(--color-text-primary)' }}>Comparison: October–November 2026</strong>
          <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', marginTop: 2 }}>
            S2 Dates: {Array.isArray(prov.s2_2026_observation_dates) && prov.s2_2026_observation_dates.length
              ? prov.s2_2026_observation_dates.join(', ')
              : UNAVAILABLE_TEXT}
          </div>
        </div>
        <div>
          <strong style={{ color: 'var(--color-text-primary)' }}>Measured Difference: 2026 minus 2024</strong>
          <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', marginTop: 2 }}>
            Two-period comparison only; does not independently prove cause or degradation.
          </div>
        </div>
      </div>

      {/* 1. Optical Statistics (Sentinel-2) */}
      <div style={{ marginBottom: '18px' }}>
        <h3 style={{ fontSize: '14px', fontWeight: 700, marginBottom: '8px' }}>
          1. Optical Indicators: Baseline vs. Comparison (Sentinel-2, dimensionless)
        </h3>
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Spectral Index</th>
                <th>Valid Pixels (Coverage)</th>
                <th>Baseline (Oct–Nov 2024) Mean / Median</th>
                <th>Comparison (Oct–Nov 2026) Mean / Median</th>
                <th>Measured Difference (2026 &minus; 2024) Mean / Median</th>
                <th>Difference SD</th>
                <th>Difference [Min, Max]</th>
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
              <DistributionBar
                key={r.key}
                label={`${r.key.toUpperCase()} Observed Change Distribution`}
                dist={r.distribution}
                validPixelCount={r.validPixelCount}
                validCoveragePct={r.validCoveragePct}
                aoiDenominatorPx={aoiDenomText}
              />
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
        {/* Automated Interpretation */}
        <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '14px', background: 'var(--color-surface-muted)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ fontSize: '13px', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <CheckCircle2 size={15} /> Scientific Assessment
            </strong>
            <span className={`badge ${governance.automated.classification === 'CREDIBLE_PATTERN' ? 'badge-blue' : 'badge-amber'}`}>
              {assessmentHeadline}
            </span>
          </div>
          <div style={{ fontSize: '12px', display: 'grid', gap: '6px', color: 'var(--color-text-secondary)' }}>
            <div>
              <strong>Optical (S2):</strong> {governance.automated.technicalS2Status} &bull;{' '}
              <strong>Radar (S1):</strong> {governance.automated.technicalS1Status}
            </div>
            <p style={{ margin: 0, lineHeight: 1.45, color: 'var(--color-text-primary)' }}>
              {governance.automated.explanation}
            </p>
            <details style={{ borderTop: '1px solid var(--color-border)', paddingTop: 6 }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600, fontSize: '11px', color: 'var(--color-text-primary)' }}>
                Technical Assessment Details
              </summary>
              <div style={{ marginTop: 4, display: 'grid', gap: 3, fontSize: '11px' }}>
                <div><strong>Audit Code:</strong> <code>{governance.automated.classification}</code></div>
                <div>
                  <strong>Neighbor Corr:</strong> {governance.automated.ndviNeighborCorr} &bull;{' '}
                  <strong>Edge/Interior:</strong> {governance.automated.edgeToInteriorRatio}
                </div>
              </div>
            </details>
          </div>
        </div>

        {/* Human Review — strictly separate */}
        <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '14px', background: 'var(--color-surface-muted)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ fontSize: '13px', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              {governance.humanReview.visuallyInspected ? <Eye size={15} /> : <EyeOff size={15} />}
              Human Review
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
              {humanReviewHeadline}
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
            <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
              Status code: <code>{governance.humanReview.reviewStatus}</code>
            </div>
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
