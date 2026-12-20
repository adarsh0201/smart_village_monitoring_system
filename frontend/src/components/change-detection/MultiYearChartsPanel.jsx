import React from 'react';
import { BarChart3, PieChart as PieChartIcon, TrendingUp } from 'lucide-react';

const GREEN = '#15803d';
const TEAL = '#0f766e';
const TERRACOTTA = '#b91c1c';
const NEUTRAL = '#94a3b8';
const FOREST = '#1B4D3E';

function formatNum(val, digits = 4) {
  if (typeof val !== 'number' || !Number.isFinite(val)) return 'N/A';
  return val.toFixed(digits);
}

function formatSigned(val, digits = 4) {
  if (typeof val !== 'number' || !Number.isFinite(val)) return 'N/A';
  return `${val > 0 ? '+' : ''}${val.toFixed(digits)}`;
}

function DonutChart({ title, dist }) {
  if (!dist) {
    return (
      <div
        style={{
          border: '1px solid var(--color-border)',
          borderRadius: 'var(--radius-sm)',
          padding: 12,
          background: 'var(--color-surface-muted)',
          fontSize: 12,
          color: 'var(--color-text-secondary)',
        }}
      >
        <strong style={{ color: 'var(--color-text-primary)', display: 'block', marginBottom: 4 }}>
          {title}
        </strong>
        Distribution data unavailable for this year pair.
      </div>
    );
  }

  const neg = Math.max(0, Number(dist.negative_pct ?? dist.decrease_pct) || 0);
  const zero = Math.max(0, Number(dist.near_zero_pct) || 0);
  const pos = Math.max(0, Number(dist.positive_pct ?? dist.increase_pct) || 0);
  const total = neg + zero + pos || 1;
  const r = 34;
  const c = 2 * Math.PI * r;

  const segs = [
    { label: 'Increase', pct: pos, color: GREEN },
    { label: 'Near-zero', pct: zero, color: NEUTRAL },
    { label: 'Decrease', pct: neg, color: TERRACOTTA },
  ];

  let offset = 0;

  return (
    <div
      style={{
        border: '1px solid var(--color-border)',
        borderRadius: 'var(--radius-sm)',
        padding: 12,
        background: 'var(--color-surface-muted)',
        display: 'flex',
        alignItems: 'center',
        gap: 14,
      }}
    >
      <svg width="88" height="88" viewBox="0 0 88 88" role="img" aria-label={`${title} distribution donut`}>
        <circle cx="44" cy="44" r={r} fill="none" stroke="#e2e8f0" strokeWidth="14" />
        {segs.map((s) => {
          const len = (s.pct / total) * c;
          const el = (
            <circle
              key={s.label}
              cx="44"
              cy="44"
              r={r}
              fill="none"
              stroke={s.color}
              strokeWidth="14"
              strokeDasharray={`${len} ${c - len}`}
              strokeDashoffset={-offset}
              transform="rotate(-90 44 44)"
            />
          );
          offset += len;
          return el;
        })}
        <text
          x="44"
          y="47"
          textAnchor="middle"
          fontSize="11"
          fontWeight="700"
          fill="#0f172a"
        >
          100%
        </text>
      </svg>
      <div style={{ flex: 1, fontSize: 12 }}>
        <div style={{ fontWeight: 700, color: 'var(--color-text-primary)', marginBottom: 6 }}>
          {title}
        </div>
        <div style={{ display: 'grid', gap: 4, fontSize: 11.5 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <span style={{ width: 8, height: 8, borderRadius: 2, background: GREEN, display: 'inline-block' }} />
              Increase
            </span>
            <strong>{pos.toFixed(1)}%</strong>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <span style={{ width: 8, height: 8, borderRadius: 2, background: NEUTRAL, display: 'inline-block' }} />
              Near-zero
            </span>
            <strong>{zero.toFixed(1)}%</strong>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <span style={{ width: 8, height: 8, borderRadius: 2, background: TERRACOTTA, display: 'inline-block' }} />
              Decrease
            </span>
            <strong>{neg.toFixed(1)}%</strong>
          </div>
        </div>
      </div>
    </div>
  );
}

function GroupedYearBarChart({ yearsData }) {
  const years = ['2024', '2025', '2026'];
  const ndviVals = years.map((y) => yearsData?.[y]?.ndvi_mean ?? yearsData?.[y]?.mean_ndvi ?? null);
  const ndwiVals = years.map((y) => yearsData?.[y]?.ndwi_mean ?? yearsData?.[y]?.mean_ndwi ?? null);
  const allVals = [...ndviVals, ...ndwiVals].filter((v) => typeof v === 'number' && Number.isFinite(v));

  if (allVals.length === 0) {
    return (
      <div style={{ fontSize: 12, color: 'var(--color-text-secondary)', padding: 12 }}>
        3-year common-mask optical baseline series unavailable for this location.
      </div>
    );
  }

  const maxAbs = Math.max(0.2, ...allVals.map((v) => Math.abs(v)));
  const zeroY = 78;
  const scale = 56 / maxAbs;

  return (
    <svg width="100%" viewBox="0 0 320 132" role="img" aria-label="Year-wise mean NDVI and NDWI bar chart">
      <line x1="24" y1={zeroY} x2="306" y2={zeroY} stroke="#cbd5e1" strokeWidth="1" />
      {years.map((yr, idx) => {
        const cx = 68 + idx * 92;
        const v1 = ndviVals[idx];
        const v2 = ndwiVals[idx];
        const renderBar = (val, x, color) => {
          if (typeof val !== 'number' || !Number.isFinite(val)) return null;
          const h = Math.max(2, Math.abs(val) * scale);
          const y = val >= 0 ? zeroY - h : zeroY;
          return (
            <g key={x}>
              <rect x={x} y={y} width="20" height={h} rx="3" fill={color} />
              <text
                x={x + 10}
                y={val >= 0 ? y - 4 : y + h + 10}
                textAnchor="middle"
                fontSize="8.5"
                fontWeight="600"
                fill="#334155"
              >
                {val.toFixed(2)}
              </text>
            </g>
          );
        };
        return (
          <g key={yr}>
            {renderBar(v1, cx - 22, FOREST)}
            {renderBar(v2, cx + 2, TEAL)}
            <text x={cx} y="122" textAnchor="middle" fontSize="11" fontWeight="700" fill="#0f172a">
              {yr}
            </text>
          </g>
        );
      })}
      <rect x="26" y="4" width="9" height="9" rx="2" fill={FOREST} />
      <text x="39" y="12" fontSize="9.5" fill="#334155">Mean NDVI</text>
      <rect x="108" y="4" width="9" height="9" rx="2" fill={TEAL} />
      <text x="121" y="12" fontSize="9.5" fill="#334155">Mean NDWI</text>
    </svg>
  );
}

function ThreeYearTrendGraph({ yearsData }) {
  const years = ['2024', '2025', '2026'];
  const ptsNdvi = years.map((y, i) => ({ y, i, val: yearsData?.[y]?.ndvi_mean ?? yearsData?.[y]?.mean_ndvi ?? null }));
  const ptsNdwi = years.map((y, i) => ({ y, i, val: yearsData?.[y]?.ndwi_mean ?? yearsData?.[y]?.mean_ndwi ?? null }));
  const allVals = [...ptsNdvi, ...ptsNdwi]
    .map((p) => p.val)
    .filter((v) => typeof v === 'number' && Number.isFinite(v));

  if (allVals.length < 2) {
    return (
      <div style={{ fontSize: 12, color: 'var(--color-text-secondary)', padding: 12 }}>
        Insufficient multi-year points for trend line.
      </div>
    );
  }

  const minV = Math.min(...allVals) - 0.05;
  const maxV = Math.max(...allVals) + 0.05;
  const span = Math.max(0.1, maxV - minV);
  const toX = (i) => 56 + i * 104;
  const toY = (v) => 94 - ((v - minV) / span) * 66;

  const buildPath = (pts) => {
    const valid = pts.filter((p) => typeof p.val === 'number' && Number.isFinite(p.val));
    if (valid.length < 2) return '';
    return valid.map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${toX(p.i)} ${toY(p.val)}`).join(' ');
  };

  return (
    <svg width="100%" viewBox="0 0 320 132" role="img" aria-label="3-year NDVI and NDWI trend graph">
      <line x1="28" y1="28" x2="296" y2="28" stroke="#f1f5f9" strokeWidth="1" />
      <line x1="28" y1="61" x2="296" y2="61" stroke="#f1f5f9" strokeWidth="1" />
      <line x1="28" y1="94" x2="296" y2="94" stroke="#cbd5e1" strokeWidth="1" />
      <path d={buildPath(ptsNdvi)} fill="none" stroke={FOREST} strokeWidth="2.5" />
      <path d={buildPath(ptsNdwi)} fill="none" stroke={TEAL} strokeWidth="2.5" strokeDasharray="4 3" />
      {ptsNdvi.map((p) =>
        typeof p.val === 'number' ? (
          <g key={`ndvi-${p.y}`}>
            <circle cx={toX(p.i)} cy={toY(p.val)} r="4" fill={FOREST} />
            <text x={toX(p.i)} y={toY(p.val) - 7} textAnchor="middle" fontSize="8.5" fontWeight="600" fill={FOREST}>
              {p.val.toFixed(3)}
            </text>
          </g>
        ) : null
      )}
      {ptsNdwi.map((p) =>
        typeof p.val === 'number' ? (
          <g key={`ndwi-${p.y}`}>
            <circle cx={toX(p.i)} cy={toY(p.val)} r="4" fill={TEAL} />
            <text x={toX(p.i)} y={toY(p.val) + 12} textAnchor="middle" fontSize="8.5" fontWeight="600" fill={TEAL}>
              {p.val.toFixed(3)}
            </text>
          </g>
        ) : null
      )}
      {years.map((y, i) => (
        <text key={y} x={toX(i)} y="122" textAnchor="middle" fontSize="11" fontWeight="700" fill="#0f172a">
          {y}
        </text>
      ))}
      <line x1="28" y1="10" x2="44" y2="10" stroke={FOREST} strokeWidth="2.5" />
      <text x="48" y="13" fontSize="9.5" fill="#334155">NDVI Trend</text>
      <line x1="120" y1="10" x2="136" y2="10" stroke={TEAL} strokeWidth="2.5" strokeDasharray="4 3" />
      <text x="140" y="13" fontSize="9.5" fill="#334155">NDWI Trend</text>
    </svg>
  );
}

export function MultiYearChartsPanel({ summary, reportData, fromYear = 2024, toYear = 2026 }) {
  const trend = summary?.three_year_trend || reportData?.three_year_trend || null;
  const pairMetricsLayers =
    summary?.coverage_and_quality_caveats?.metrics?.layers ||
    reportData?.layers ||
    {};

  const deltaItems = [
    { key: 'delta_ndvi', label: 'ΔNDVI', unit: '' },
    { key: 'delta_ndwi', label: 'ΔNDWI', unit: '' },
    { key: 'delta_vv_db', label: 'ΔVV', unit: ' dB' },
    { key: 'delta_vh_db', label: 'ΔVH', unit: ' dB' },
    { key: 'delta_cr_db', label: 'ΔCR', unit: ' dB' },
    { key: 'delta_rvi', label: 'ΔRVI', unit: '' },
  ].map((item) => {
    const layer = pairMetricsLayers[item.key];
    return {
      ...item,
      mean: typeof layer?.mean === 'number' ? layer.mean : null,
      dist: layer?.distribution || (typeof layer?.decrease_pct === 'number' ? layer : null),
    };
  });

  const ndviLayer = pairMetricsLayers.delta_ndvi;
  const ndwiLayer = pairMetricsLayers.delta_ndwi;

  return (
    <div className="card" style={{ marginBottom: 0 }}>
      <div className="card-header" style={{ flexWrap: 'wrap', gap: 10 }}>
        <div className="card-title-group">
          <h3 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
            <TrendingUp size={17} style={{ color: 'var(--color-primary)' }} />
            Multi-Year Environmental Analytics ({fromYear}–{toYear} &amp; 2024–2026 Trajectory)
          </h3>
          <p className="card-subtitle">
            3-year common-mask baselines (Oct–Nov 2024, 2025, 2026) and directional change distribution for {fromYear}–{toYear}.
          </p>
        </div>
        {trend?.s2_common_3yr_pct != null && (
          <span className="badge badge-gray" style={{ fontSize: 11 }}>
            3-Yr Common Optical Mask: {Number(trend.s2_common_3yr_pct).toFixed(1)}% ({formatNum(trend.s2_common_3yr_area_ha, 1)} ha)
          </span>
        )}
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
          gap: 14,
          marginBottom: 14,
        }}
      >
        <div
          style={{
            border: '1px solid var(--color-border)',
            borderRadius: 'var(--radius-sm)',
            padding: 12,
            background: '#fff',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 12.5, marginBottom: 6 }}>
            <BarChart3 size={14} style={{ color: FOREST }} />
            Year-Wise Mean Indices (2024, 2025, 2026)
          </div>
          <GroupedYearBarChart yearsData={trend?.years} />
        </div>

        <div
          style={{
            border: '1px solid var(--color-border)',
            borderRadius: 'var(--radius-sm)',
            padding: 12,
            background: '#fff',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 12.5, marginBottom: 6 }}>
            <TrendingUp size={14} style={{ color: TEAL }} />
            3-Year Environmental Index Trend
          </div>
          <ThreeYearTrendGraph yearsData={trend?.years} />
        </div>
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
          gap: 14,
        }}
      >
        <div
          style={{
            border: '1px solid var(--color-border)',
            borderRadius: 'var(--radius-sm)',
            padding: 12,
            background: '#fff',
          }}
        >
          <div style={{ fontWeight: 700, fontSize: 12.5, marginBottom: 8 }}>
            Positive / Negative Mean Difference ({toYear} minus {fromYear})
          </div>
          <div style={{ display: 'grid', gap: 6 }}>
            {deltaItems.map((item) => {
              const hasVal = item.mean !== null;
              const isPos = hasVal && item.mean >= 0;
              const norm = hasVal ? Math.min(100, Math.abs(item.mean) * (item.unit ? 25 : 220)) : 0;
              return (
                <div key={item.key} style={{ display: 'grid', gridTemplateColumns: '54px 1fr 78px', alignItems: 'center', gap: 8, fontSize: 11.5 }}>
                  <span style={{ fontWeight: 600 }}>{item.label}</span>
                  <div style={{ height: 10, background: '#f1f5f9', borderRadius: 4, overflow: 'hidden' }}>
                    {hasVal && (
                      <div
                        style={{
                          width: `${Math.max(4, norm)}%`,
                          height: '100%',
                          background: isPos ? GREEN : TERRACOTTA,
                          borderRadius: 4,
                        }}
                      />
                    )}
                  </div>
                  <span style={{ textAlign: 'right', fontFamily: 'var(--font-mono)', fontWeight: 600, color: hasVal ? (isPos ? GREEN : TERRACOTTA) : '#64748b' }}>
                    {hasVal ? `${formatSigned(item.mean, 3)}${item.unit}` : 'Excluded'}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        <div style={{ display: 'grid', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 12.5 }}>
            <PieChartIcon size={14} style={{ color: FOREST }} />
            Change Distribution ({fromYear}–{toYear})
          </div>
          <DonutChart title="Vegetation Greenness (ΔNDVI)" dist={ndviLayer?.distribution || ndviLayer} />
          <DonutChart title="Surface Water Signal (ΔNDWI)" dist={ndwiLayer?.distribution || ndwiLayer} />
        </div>
      </div>
    </div>
  );
}

export default MultiYearChartsPanel;
