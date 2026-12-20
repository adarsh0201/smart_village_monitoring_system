import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  Info,
  Layers,
  RefreshCw,
  Satellite,
  ShieldAlert,
} from 'lucide-react';

const REGION_ORDER = ['all_pilot_villages', 'rajasthan', 'uttar_pradesh'];

function formatMetric(value, decimals = 4) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return 'N/A';
  }
  return value.toFixed(decimals);
}

function formatSigned(value, decimals = 4) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return 'N/A';
  }
  const fixed = value.toFixed(decimals);
  return value > 0 ? `+${fixed}` : fixed;
}

function formatInt(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return 'N/A';
  }
  return value.toLocaleString();
}

function DistributionBar({ label, distribution }) {
  if (!distribution) return null;
  const negPct = Number(distribution.negative_pct) || 0;
  const nzPct = Number(distribution.near_zero_pct) || 0;
  const posPct = Number(distribution.positive_pct) || 0;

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
          Threshold: &plusmn;{distribution.near_zero_threshold ?? 0.05} (descriptive convention)
        </span>
      </div>

      <div
        role="img"
        aria-label={`${label} distribution: ${negPct.toFixed(2)}% negative, ${nzPct.toFixed(2)}% near zero, ${posPct.toFixed(2)}% positive`}
        style={{
          display: 'flex',
          height: '12px',
          borderRadius: '6px',
          overflow: 'hidden',
          border: '1px solid var(--color-border)',
          background: 'var(--color-surface-muted)',
        }}
      >
        <div
          style={{ width: `${Math.max(0, Math.min(100, negPct))}%`, background: '#b91c1c' }}
          title={`Negative (< -0.05): ${negPct.toFixed(2)}%`}
        />
        <div
          style={{ width: `${Math.max(0, Math.min(100, nzPct))}%`, background: '#94a3b8' }}
          title={`Near zero ([-0.05, +0.05]): ${nzPct.toFixed(2)}%`}
        />
        <div
          style={{ width: `${Math.max(0, Math.min(100, posPct))}%`, background: '#15803d' }}
          title={`Positive (> +0.05): ${posPct.toFixed(2)}%`}
        />
      </div>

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
          &lt; -0.05: {negPct.toFixed(2)}% ({formatInt(distribution.negative_count)} px)
        </span>
        <span>
          |&Delta;| &le; 0.05: {nzPct.toFixed(2)}% ({formatInt(distribution.near_zero_count)} px)
        </span>
        <span>
          &gt; +0.05: {posPct.toFixed(2)}% ({formatInt(distribution.positive_count)} px)
        </span>
      </div>
    </div>
  );
}

function CoverageBar({ label, validCount, totalCount, pct }) {
  const safePct = typeof pct === 'number' && Number.isFinite(pct) ? Math.max(0, Math.min(100, pct)) : 0;
  return (
    <div style={{ marginTop: 6 }}>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          fontSize: '11px',
          color: 'var(--color-text-secondary)',
          marginBottom: 3,
          gap: 8,
          flexWrap: 'wrap',
        }}
      >
        <span>{label}</span>
        <strong style={{ fontFamily: 'var(--font-mono)', color: 'var(--color-text-primary)' }}>
          {safePct.toFixed(2)}% ({formatInt(validCount)} / {formatInt(totalCount)} px)
        </strong>
      </div>
      <div
        role="img"
        aria-label={`${label}: ${safePct.toFixed(2)} percent`}
        style={{
          height: '8px',
          borderRadius: '4px',
          overflow: 'hidden',
          border: '1px solid var(--color-border)',
          background: 'var(--color-surface-muted)',
        }}
      >
        <div
          style={{
            width: `${safePct}%`,
            height: '100%',
            background: safePct >= 99 ? '#15803d' : '#b45309',
          }}
        />
      </div>
    </div>
  );
}

function EqualVillageOpticalRow({ label, block }) {
  if (!block) return null;
  const e24 = block.epoch_2024;
  const e26 = block.epoch_2026;
  const d = block.delta;
  return (
    <tr>
      <td><strong>{label}</strong></td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(e24?.mean_of_village_means)}</td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(e26?.mean_of_village_means)}</td>
      <td style={{ fontFamily: 'var(--font-mono)' }}><strong>{formatSigned(d?.mean_of_village_means)}</strong></td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(d?.median_of_village_means)}</td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>{formatMetric(d?.std_across_village_means_ddof0)}</td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>
        [{formatSigned(d?.min_village_mean)}, {formatSigned(d?.max_village_mean)}]
      </td>
    </tr>
  );
}

function PooledOpticalRow({ label, block }) {
  if (!block) return null;
  const e24 = block.epoch_2024;
  const e26 = block.epoch_2026;
  const d = block.delta;
  return (
    <tr>
      <td><strong>{label}</strong></td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(e24?.mean)}</td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(e26?.mean)}</td>
      <td style={{ fontFamily: 'var(--font-mono)' }}><strong>{formatSigned(d?.mean)}</strong></td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(d?.median)}</td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>{formatMetric(d?.std)}</td>
      <td style={{ fontFamily: 'var(--font-mono)' }}>
        [{formatSigned(d?.p25)}, {formatSigned(d?.p75)}]
      </td>
    </tr>
  );
}

function RegionalMetricComparisonBar({ label, unit, rows, maxAbs }) {
  const safeMax = maxAbs > 0 ? maxAbs : 0.1;
  return (
    <div
      style={{
        border: '1px solid var(--color-border)',
        borderRadius: 'var(--radius-sm)',
        padding: '10px 12px',
        background: 'var(--color-surface-muted)',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8, flexWrap: 'wrap' }}>
        <strong style={{ fontSize: '12px', color: 'var(--color-text-primary)' }}>{label}</strong>
        <span style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Unit: {unit}</span>
      </div>
      <div style={{ display: 'grid', gap: '8px' }}>
        {rows.map((row) => {
          const eqVal = typeof row.equalVillage === 'number' && Number.isFinite(row.equalVillage) ? row.equalVillage : null;
          const ppVal = typeof row.pooledPixel === 'number' && Number.isFinite(row.pooledPixel) ? row.pooledPixel : null;
          const eqPct = eqVal !== null ? Math.min(100, (Math.abs(eqVal) / safeMax) * 100) : 0;
          const ppPct = ppVal !== null ? Math.min(100, (Math.abs(ppVal) / safeMax) * 100) : 0;
          return (
            <div key={row.regionLabel} style={{ fontSize: '11px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 3, gap: 8 }}>
                <span style={{ fontWeight: 600, color: 'var(--color-text-primary)' }}>{row.regionLabel}</span>
                <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--color-text-secondary)' }}>
                  Equal-village: <strong>{eqVal !== null ? formatSigned(eqVal) : 'N/A'}</strong> &bull; Pooled-pixel:{' '}
                  <strong>{ppVal !== null ? formatSigned(ppVal) : 'N/A'}</strong>
                </span>
              </div>
              <div style={{ display: 'grid', gap: '3px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <span style={{ width: 78, fontSize: '10px', color: 'var(--color-text-muted)' }}>Equal-village</span>
                  <div style={{ flex: 1, height: 7, background: 'var(--color-surface)', borderRadius: 4, border: '1px solid var(--color-border)', overflow: 'hidden' }}>
                    <div style={{ width: `${eqPct}%`, height: '100%', background: '#1B4D3E' }} />
                  </div>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <span style={{ width: 78, fontSize: '10px', color: 'var(--color-text-muted)' }}>Pooled-pixel</span>
                  <div style={{ flex: 1, height: 7, background: 'var(--color-surface)', borderRadius: 4, border: '1px solid var(--color-border)', overflow: 'hidden' }}>
                    <div style={{ width: `${ppPct}%`, height: '100%', background: '#0369a1' }} />
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function RegionalComparisonCharts({ regions }) {
  if (!regions) return null;
  const ordered = REGION_ORDER.map((k) => regions[k]).filter(Boolean);
  if (ordered.length === 0) return null;

  const ndviRows = ordered.map((r) => ({
    regionLabel: r.region_label,
    equalVillage: r.equal_village?.s2?.ndvi?.delta?.mean_of_village_means,
    pooledPixel: r.pooled_pixel?.s2?.ndvi?.delta?.mean,
  }));
  const ndwiRows = ordered.map((r) => ({
    regionLabel: r.region_label,
    equalVillage: r.equal_village?.s2?.ndwi?.delta?.mean_of_village_means,
    pooledPixel: r.pooled_pixel?.s2?.ndwi?.delta?.mean,
  }));
  const vvRows = ordered.map((r) => ({
    regionLabel: r.region_label,
    equalVillage: r.equal_village?.s1?.delta_vv_db?.mean_of_village_means,
    pooledPixel: r.pooled_pixel?.s1?.delta_vv_db?.mean,
  }));
  const rviRows = ordered.map((r) => ({
    regionLabel: r.region_label,
    equalVillage: r.equal_village?.s1?.delta_rvi?.mean_of_village_means,
    pooledPixel: r.pooled_pixel?.s1?.delta_rvi?.mean,
  }));

  const maxOptical = Math.max(
    0.05,
    ...ndviRows.flatMap((r) => [Math.abs(r.equalVillage || 0), Math.abs(r.pooledPixel || 0)]),
    ...ndwiRows.flatMap((r) => [Math.abs(r.equalVillage || 0), Math.abs(r.pooledPixel || 0)])
  );
  const maxVv = Math.max(
    0.5,
    ...vvRows.flatMap((r) => [Math.abs(r.equalVillage || 0), Math.abs(r.pooledPixel || 0)])
  );
  const maxRvi = Math.max(
    0.05,
    ...rviRows.flatMap((r) => [Math.abs(r.equalVillage || 0), Math.abs(r.pooledPixel || 0)])
  );

  return (
    <div style={{ marginBottom: '16px' }}>
      <div style={{ marginBottom: '10px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.5 }}>
        <strong>Regional Comparison (Equal-Village vs. Pooled-Pixel):</strong>{' '}
        Equal-village averages weight each pilot village equally (1/N), while pooled-pixel averages weight each village by its valid pixel area. Both estimands are shown separately and never combined.
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '12px' }}>
        <RegionalMetricComparisonBar
          label="Mean Vegetation Greenness Difference (ΔNDVI)"
          unit="dimensionless"
          rows={ndviRows}
          maxAbs={maxOptical}
        />
        <RegionalMetricComparisonBar
          label="Mean Surface Water Signal Difference (ΔNDWI)"
          unit="dimensionless"
          rows={ndwiRows}
          maxAbs={maxOptical}
        />
        <RegionalMetricComparisonBar
          label="Mean Radar Co-Polarized Difference (ΔVV)"
          unit="dB"
          rows={vvRows}
          maxAbs={maxVv}
        />
        <RegionalMetricComparisonBar
          label="Mean Radar Vegetation Index Difference (ΔRVI)"
          unit="dimensionless"
          rows={rviRows}
          maxAbs={maxRvi}
        />
      </div>
    </div>
  );
}

function RegionCard({ region }) {
  if (!region) return null;
  const eqS2 = region.equal_village?.s2;
  const eqS1 = region.equal_village?.s1;
  const ppS2 = region.pooled_pixel?.s2;
  const ppS1 = region.pooled_pixel?.s1;
  const dirCounts = region.village_direction_counts_by_mean_ndvi;

  return (
    <div className="card" style={{ marginBottom: '16px' }}>
      <div className="card-header">
        <div className="card-title-group">
          <h3 className="card-title">
            <Layers size={16} />
            {region.region_label}
          </h3>
          <p className="card-subtitle">
            {region.village_count} pilot villages &bull; Sentinel-1 included: {region.s1_included_village_count} of {region.village_count}
          </p>
        </div>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <span className="badge badge-blue">S2: {region.village_count} villages</span>
          <span className={`badge ${region.s1_excluded_villages?.length ? 'badge-amber' : 'badge-green'}`}>
            S1: {region.s1_included_village_count} / {region.village_count}
          </span>
        </div>
      </div>

      {region.pilot_sample_warning && (
        <div className="alert-banner alert-warning" style={{ marginBottom: '12px', padding: '10px 12px' }}>
          <AlertTriangle size={16} style={{ flexShrink: 0 }} />
          <span style={{ fontSize: '12px' }}>{region.pilot_sample_warning}</span>
        </div>
      )}

      {region.s1_excluded_villages?.length > 0 && (
        <div
          style={{
            marginBottom: '12px',
            padding: '10px 12px',
            borderRadius: 'var(--radius-sm)',
            border: '1px solid var(--color-border)',
            background: 'var(--color-surface-muted)',
            fontSize: '12px',
          }}
        >
          <strong>Sentinel-1 Exclusions:</strong>{' '}
          {region.s1_excluded_villages.map((ex) => (
            <span key={ex.village_id}>
              {ex.village_name} (ID {ex.village_id}) — {ex.reason}
            </span>
          ))}
        </div>
      )}

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '14px',
          alignItems: 'start',
        }}
      >
        <div
          style={{
            border: '1px solid var(--color-border)',
            borderRadius: 'var(--radius-md)',
            padding: '14px',
            background: 'var(--color-surface)',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ fontSize: '13px' }}>Equal-Village Estimand (1/N per village)</strong>
            <span className="badge badge-gray">Unweighted across villages</span>
          </div>
          <p style={{ margin: '0 0 10px', fontSize: '11px', color: 'var(--color-text-secondary)' }}>
            {eqS2?.ndvi?.delta?.aggregation_note ||
              'Statistics across village-level means (equal weight 1/N per village), not pooled-pixel statistics.'}
          </p>

          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Index</th>
                  <th>2024 Mean</th>
                  <th>2026 Mean</th>
                  <th>&Delta; Mean</th>
                  <th>&Delta; Median</th>
                  <th>&Delta; SD</th>
                  <th>Min / Max Mean</th>
                </tr>
              </thead>
              <tbody>
                <EqualVillageOpticalRow label="NDVI" block={eqS2?.ndvi} />
                <EqualVillageOpticalRow label="NDWI" block={eqS2?.ndwi} />
              </tbody>
            </table>
          </div>

          {eqS1 && (
            <div className="table-container" style={{ marginTop: 10 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>S1 Layer ({region.s1_included_village_count} villages)</th>
                    <th>&Delta; Mean</th>
                    <th>&Delta; Median</th>
                    <th>&Delta; SD</th>
                    <th>Min / Max Mean</th>
                  </tr>
                </thead>
                <tbody>
                  {['delta_vv_db', 'delta_vh_db', 'delta_cr_db', 'delta_rvi'].map((k) => {
                    const row = eqS1[k];
                    if (!row) return null;
                    return (
                      <tr key={k}>
                        <td><code>{k}</code></td>
                        <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(row.mean_of_village_means)}</td>
                        <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(row.median_of_village_means)}</td>
                        <td style={{ fontFamily: 'var(--font-mono)' }}>{formatMetric(row.std_across_village_means_ddof0)}</td>
                        <td style={{ fontFamily: 'var(--font-mono)' }}>
                          [{formatSigned(row.min_village_mean)}, {formatSigned(row.max_village_mean)}]
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div
          style={{
            border: '1px solid var(--color-border)',
            borderRadius: 'var(--radius-md)',
            padding: '14px',
            background: 'var(--color-surface)',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ fontSize: '13px' }}>Pooled-Pixel Estimand (Area-Weighted)</strong>
            <span className="badge badge-blue">All valid AOI pixels</span>
          </div>
          <p style={{ margin: '0 0 8px', fontSize: '11px', color: 'var(--color-text-secondary)' }}>
            Pools every valid 10 m pixel across included villages; larger villages carry proportionally more weight.
          </p>

          <CoverageBar
            label="Pooled Sentinel-2 Valid Coverage"
            validCount={ppS2?.ndvi?.valid_pixel_count}
            totalCount={ppS2?.ndvi?.total_aoi_denominator_px}
            pct={ppS2?.ndvi?.valid_coverage_pct}
          />
          {ppS1?.delta_vv_db && (
            <CoverageBar
              label={`Pooled Sentinel-1 Valid Coverage (${region.s1_included_village_count} villages)`}
              validCount={ppS1.delta_vv_db.valid_pixel_count}
              totalCount={ppS1.delta_vv_db.total_aoi_denominator_px}
              pct={ppS1.delta_vv_db.valid_coverage_pct}
            />
          )}

          <div className="table-container" style={{ marginTop: 10 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Index</th>
                  <th>2024 Mean</th>
                  <th>2026 Mean</th>
                  <th>&Delta; Mean</th>
                  <th>&Delta; Median</th>
                  <th>&Delta; SD</th>
                  <th>IQR [P25, P75]</th>
                </tr>
              </thead>
              <tbody>
                <PooledOpticalRow label="NDVI" block={ppS2?.ndvi} />
                <PooledOpticalRow label="NDWI" block={ppS2?.ndwi} />
              </tbody>
            </table>
          </div>

          <DistributionBar label="Pooled ΔNDVI Pixel Distribution" distribution={ppS2?.ndvi?.distribution} />
          <DistributionBar label="Pooled ΔNDWI Pixel Distribution" distribution={ppS2?.ndwi?.distribution} />

          {ppS1 && (
            <div className="table-container" style={{ marginTop: 10 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Pooled S1 Layer</th>
                    <th>&Delta; Mean</th>
                    <th>&Delta; Median</th>
                    <th>&Delta; SD</th>
                    <th>[P10, P90]</th>
                  </tr>
                </thead>
                <tbody>
                  {['delta_vv_db', 'delta_vh_db', 'delta_cr_db', 'delta_rvi'].map((k) => {
                    const row = ppS1[k];
                    if (!row) return null;
                    return (
                      <tr key={k}>
                        <td><code>{k}</code></td>
                        <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(row.mean)}</td>
                        <td style={{ fontFamily: 'var(--font-mono)' }}>{formatSigned(row.median)}</td>
                        <td style={{ fontFamily: 'var(--font-mono)' }}>{formatMetric(row.std)}</td>
                        <td style={{ fontFamily: 'var(--font-mono)' }}>
                          [{formatSigned(row.p10)}, {formatSigned(row.p90)}]
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {dirCounts && (
        <div
          style={{
            marginTop: '12px',
            fontSize: '12px',
            color: 'var(--color-text-secondary)',
            display: 'flex',
            flexWrap: 'wrap',
            gap: '12px',
          }}
        >
          <strong>Village Mean ΔNDVI Direction Counts:</strong>
          <span>Mean &lt; -0.05: {dirCounts.negative_mean_lt_neg005}</span>
          <span>|Mean| &le; 0.05: {dirCounts.near_zero_mean_abs_le_005}</span>
          <span>Mean &gt; +0.05: {dirCounts.positive_mean_gt_pos005}</span>
        </div>
      )}
    </div>
  );
}

export function Phase4RegionalDashboard({
  metadataState,
  regionalState,
  onRetryMetadata,
  onRetryRegional,
}) {
  const metaLoading = metadataState.status === 'idle' || metadataState.status === 'loading';
  const regLoading = regionalState.status === 'idle' || regionalState.status === 'loading';
  const meta = metadataState.data;
  const reg = regionalState.data;

  const autoCounts = meta?.automated_status_counts || {};
  const reviewCounts = meta?.human_review_counts || {};
  const totalVillages = meta?.village_count;
  const rajasthanCount = reg?.regions?.rajasthan?.village_count;
  const upCount = reg?.regions?.uttar_pradesh?.village_count;
  const visuallyInspected = reviewCounts.AGREE_VISUALLY_INSPECTED ?? 0;
  const agreedNotInspected = reviewCounts.AGREE_NOT_VISUALLY_INSPECTED ?? 0;
  const unreviewed = reviewCounts.UNREVIEWED ?? 0;
  const reviewDenom = visuallyInspected + agreedNotInspected + unreviewed || 1;

  return (
    <div>
      <div className="alert-banner alert-warning" style={{ marginBottom: '16px', alignItems: 'flex-start' }}>
        <Info size={18} style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ fontSize: '12px', lineHeight: 1.5 }}>
          <strong>Two-Period Regional Summary (October–November 2024 vs October–November 2026):</strong>{' '}
          Summarizes spectral-index and radar-backscatter differences across the 20 original pilot locations and the 82 expanded administrative villages across 10 states. Results are reported separately by cohort and do not establish environmental improvement, degradation, water volume, groundwater storage, or LULC transition accuracy.
        </div>
      </div>

      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">Monitoring Cohort Summary &amp; Governance Status</h2>
            <p className="card-subtitle">
              Verified counts from validated comparison metadata
              {meta?.schema_version ? ` (Schema v${meta.schema_version})` : ''}
            </p>
          </div>
          {metadataState.status === 'error' && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetryMetadata}>
              <RefreshCw size={13} /> Retry Metadata
            </button>
          )}
        </div>

        {metaLoading && (
          <div role="status" style={{ fontSize: '13px', color: 'var(--color-text-secondary)' }}>
            Loading regional comparison metadata...
          </div>
        )}

        {!metaLoading && metadataState.status === 'error' && (
          <div role="alert" className="alert-banner alert-warning" style={{ marginBottom: 0 }}>
            <AlertTriangle size={16} />
            <span style={{ fontSize: '12px' }}>
              {metadataState.error?.message || 'Unable to load regional comparison metadata.'}
            </span>
          </div>
        )}

        {!metaLoading && metadataState.status === 'success' && !meta && (
          <div style={{ fontSize: '13px', color: 'var(--color-text-secondary)' }}>
            No pilot metadata returned.
          </div>
        )}

        {!metaLoading && meta && (
          <>
            <div className="kpi-grid" style={{ marginBottom: '16px' }}>
              <div className="kpi-card">
                <div className="kpi-icon-box green">
                  <Layers size={22} />
                </div>
                <div className="kpi-content">
                  <div className="kpi-label">Total Monitored Villages</div>
                  <div className="kpi-value">{totalVillages ?? 'N/A'} Villages</div>
                  <div className="kpi-subtext">
                    Rajasthan: {rajasthanCount ?? 'N/A'} &bull; Uttar Pradesh: {upCount ?? 'N/A'}
                  </div>
                </div>
              </div>

              <div className="kpi-card">
                <div className="kpi-icon-box emerald">
                  <Satellite size={22} />
                </div>
                <div className="kpi-content">
                  <div className="kpi-label">Sensor Availability</div>
                  <div className="kpi-value">
                    Optical: {meta.s2_eligible_count ?? 'N/A'} / {totalVillages ?? 'N/A'}
                  </div>
                  <div className="kpi-subtext">
                    Radar (S1): {meta.s1_eligible_count ?? 'N/A'} / {totalVillages ?? 'N/A'} (Mandawa excluded)
                  </div>
                </div>
              </div>

              <div className="kpi-card">
                <div className="kpi-icon-box blue">
                  <CheckCircle2 size={22} />
                </div>
                <div className="kpi-content">
                  <div className="kpi-label">Scientific Assessment</div>
                  <div className="kpi-value">
                    {autoCounts.CREDIBLE_PATTERN ?? 0} Credible
                  </div>
                  <div className="kpi-subtext">
                    {autoCounts.CREDIBLE_PATTERN ?? 0} Credible observed pattern &bull; {autoCounts.CONDITIONAL_PATTERN ?? 0} Interpret with caution
                  </div>
                </div>
              </div>

              <div className="kpi-card">
                <div className="kpi-icon-box amber">
                  <Eye size={22} />
                </div>
                <div className="kpi-content">
                  <div className="kpi-label">Human Review Progress</div>
                  <div className="kpi-value">
                    {visuallyInspected} Visually Inspected
                  </div>
                  <div className="kpi-subtext">
                    {visuallyInspected} visually inspected &bull; {agreedNotInspected} without visual inspection &bull; {unreviewed} not yet reviewed
                  </div>
                </div>
              </div>
            </div>

            <div
              style={{
                padding: '12px 14px',
                borderRadius: 'var(--radius-md)',
                border: '1px solid var(--color-border)',
                background: 'var(--color-surface-muted)',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, fontSize: '12px', marginBottom: 6 }}>
                <strong>Human Review Breakdown (Explicit Visual-Inspection Separation)</strong>
                <span style={{ fontFamily: 'var(--font-mono)' }}>
                  {visuallyInspected} visually inspected &bull; {agreedNotInspected} agreed without visual inspection &bull; {unreviewed} unreviewed
                </span>
              </div>
              <div
                role="img"
                aria-label={`Human review breakdown: ${visuallyInspected} agreed and visually inspected, ${agreedNotInspected} agreed without visual inspection, ${unreviewed} unreviewed`}
                style={{
                  display: 'flex',
                  height: '12px',
                  borderRadius: '6px',
                  overflow: 'hidden',
                  border: '1px solid var(--color-border)',
                }}
              >
                <div style={{ width: `${(visuallyInspected / reviewDenom) * 100}%`, background: '#15803d' }} />
                <div style={{ width: `${(agreedNotInspected / reviewDenom) * 100}%`, background: '#d97706' }} />
                <div style={{ width: `${(unreviewed / reviewDenom) * 100}%`, background: '#94a3b8' }} />
              </div>
            </div>
          </>
        )}
      </div>

      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">Regional Aggregation: Equal-Village vs Pooled-Pixel</h2>
            <p className="card-subtitle">
              Equal-village and pooled-pixel estimands are reported side by side and never combined
            </p>
          </div>
          {regionalState.status === 'error' && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetryRegional}>
              <RefreshCw size={13} /> Retry Regional Data
            </button>
          )}
        </div>

        {regLoading && (
          <div role="status" style={{ fontSize: '13px', color: 'var(--color-text-secondary)' }}>
            Loading regional comparison statistics...
          </div>
        )}

        {!regLoading && regionalState.status === 'error' && (
          <div role="alert" className="alert-banner alert-warning" style={{ marginBottom: 0 }}>
            <AlertTriangle size={16} />
            <span style={{ fontSize: '12px' }}>
              {regionalState.error?.message || 'Unable to load regional comparison statistics.'}
            </span>
          </div>
        )}

        {!regLoading && regionalState.status === 'success' && !reg?.regions && (
          <div style={{ fontSize: '13px', color: 'var(--color-text-secondary)' }}>
            No regional statistics returned.
          </div>
        )}

        {!regLoading && reg?.regions && (
          <div>
            <RegionalComparisonCharts regions={reg.regions} />
            {REGION_ORDER.map((key) => (
              <RegionCard key={key} region={reg.regions[key]} />
            ))}
          </div>
        )}

        {!regLoading && reg?.expanded_regions && (
          <div style={{ marginTop: '18px' }}>
            <h3 style={{ fontSize: '14px', margin: '0 0 8px 0' }}>
              Expanded Administrative Villages (Equal-Village Averages by State)
            </h3>
            <div className="table-responsive">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>State / Cohort</th>
                    <th>Villages</th>
                    <th>Optical (S2)</th>
                    <th>Radar (S1)</th>
                    <th>Mean ΔNDVI</th>
                    <th>Mean ΔNDWI</th>
                    <th>Mean ΔVV (dB)</th>
                    <th>Mean ΔVH (dB)</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(reg.expanded_regions).map(([key, st]) => (
                    <tr key={key}>
                      <td><strong>{st.region_label}</strong></td>
                      <td>{st.village_count}</td>
                      <td>{st.s2_available_count}/{st.village_count}</td>
                      <td>{st.s1_available_count}/{st.village_count}</td>
                      <td>{st.equal_village_mean_delta_ndvi ?? '—'}</td>
                      <td>{st.equal_village_mean_delta_ndwi ?? '—'}</td>
                      <td>{st.equal_village_mean_delta_vv_db ?? '—'}</td>
                      <td>{st.equal_village_mean_delta_vh_db ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-header">
          <div className="card-title-group">
            <h3 className="card-title">
              <ShieldAlert size={16} />
              Scientific Caveats &amp; Boundary Provenance Guardrails
            </h3>
            <p className="card-subtitle">
              Mandatory scope, boundary, sensor, and statistical interpretation disclosures
            </p>
          </div>
        </div>

        <ul style={{ margin: '0 0 12px', paddingLeft: '18px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.6 }}>
          <li>Two-period comparison only (October–November 2024 vs October–November 2026); not a continuous trend.</li>
          <li>20-village pilot is not statistically representative of Rajasthan, Uttar Pradesh, or India.</li>
          <li>Sentinel-1 SAR covers 19 of 20 villages; Mandawa (ID 3) is excluded due to a 1.27% orbit-136 boundary gap.</li>
          <li>All 20 village boundaries carry <code>registry_status = unverified</code>; Kuldhara (ID 5) uses a project-defined analysis area (no official boundary) and Bhadla (ID 4) uses a synthetic analysis boundary.</li>
          <li><code>BOA_ADD_OFFSET</code> correction status is <code>UNKNOWN</code> across all 20 villages; LULC model probabilities remain uncalibrated.</li>
        </ul>

        {meta?.known_caveats?.length > 0 && (
          <div style={{ marginTop: 8 }}>
            <strong style={{ fontSize: '12px', display: 'block', marginBottom: 4 }}>
              Reported Artifact Caveats ({meta.known_caveats.length}):
            </strong>
            <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.55 }}>
              {meta.known_caveats.map((caveat, idx) => (
                <li key={idx}>{caveat}</li>
              ))}
            </ul>
          </div>
        )}

        {reg?.scientific_limitations?.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <strong style={{ fontSize: '12px', display: 'block', marginBottom: 4 }}>
              Regional Statistical Limitations ({reg.scientific_limitations.length}):
            </strong>
            <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.55 }}>
              {reg.scientific_limitations.map((lim, idx) => (
                <li key={idx}>{lim}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}

export default Phase4RegionalDashboard;

