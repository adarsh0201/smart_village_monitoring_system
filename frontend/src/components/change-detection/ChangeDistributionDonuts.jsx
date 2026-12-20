import React, { useEffect, useState } from 'react';
import { PieChart as PieChartIcon } from 'lucide-react';
import { extractDonutDistribution, resolveNormalizedLayers } from '../../utils/multiYearChartHelpers';

const GREEN = '#15803d';
const NEUTRAL = '#94a3b8';
const TERRACOTTA = '#b91c1c';

function SingleAnimatedDonut({ title, dist, defaultThreshold }) {
  const [entered, setEntered] = useState(false);

  useEffect(() => {
    const raf = requestAnimationFrame(() => {
      setEntered(true);
    });
    return () => cancelAnimationFrame(raf);
  }, []);

  if (!dist) {
    return (
      <div
        style={{
          border: '1px solid var(--color-border)',
          borderRadius: 'var(--radius-sm)',
          padding: '10px 12px',
          background: 'var(--color-surface-muted)',
          fontSize: '12px',
          color: 'var(--color-text-secondary)',
        }}
      >
        <strong style={{ color: 'var(--color-text-primary)', display: 'block', marginBottom: 4 }}>
          {title}
        </strong>
        Distribution unavailable for this year pair.
      </div>
    );
  }

  const r = 34;
  const c = 2 * Math.PI * r;
  const total = dist.increasePct + dist.nearZeroPct + dist.decreasePct || 1;
  const segments = [
    { key: 'increase', label: 'Increase', pct: dist.increasePct, ha: dist.increaseHa, color: GREEN },
    { key: 'near_zero', label: 'Near-zero', pct: dist.nearZeroPct, ha: dist.nearZeroHa, color: NEUTRAL },
    { key: 'decrease', label: 'Decrease', pct: dist.decreasePct, ha: dist.decreaseHa, color: TERRACOTTA },
  ];

  let offset = 0;
  const threshold = dist.threshold ?? defaultThreshold;

  return (
    <div
      style={{
        border: '1px solid var(--color-border)',
        borderRadius: 'var(--radius-sm)',
        padding: '10px 12px',
        background: '#fcfdfb',
        display: 'flex',
        flexDirection: 'column',
        gap: 8,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <svg
          width="88"
          height="88"
          viewBox="0 0 88 88"
          style={{ flexShrink: 0 }}
          role="img"
          aria-label={`${title}: ${dist.increasePct.toFixed(1)}% increase, ${dist.nearZeroPct.toFixed(1)}% near zero, ${dist.decreasePct.toFixed(1)}% decrease`}
        >
          <circle cx="44" cy="44" r={r} fill="none" stroke="#e2e8f0" strokeWidth="13" />
          {segments.map((seg) => {
            const targetLen = (seg.pct / total) * c;
            const len = entered ? targetLen : 0;
            const segOffset = offset;
            offset += targetLen;
            return (
              <circle
                key={seg.key}
                className="gd-donut-segment"
                cx="44"
                cy="44"
                r={r}
                fill="none"
                stroke={seg.color}
                strokeWidth="13"
                strokeDasharray={`${len} ${c}`}
                strokeDashoffset={-segOffset}
                transform="rotate(-90 44 44)"
              />
            );
          })}
          <text
            x="44"
            y="43"
            textAnchor="middle"
            fontSize="12"
            fontWeight="800"
            fill="#0f172a"
          >
            {dist.dominantPct.toFixed(1)}%
          </text>
          <text
            x="44"
            y="54"
            textAnchor="middle"
            fontSize="7.5"
            fontWeight="600"
            fill="#475569"
          >
            {dist.dominantLabel}
          </text>
        </svg>

        <div style={{ flex: 1, minWidth: 0, fontSize: '11.5px' }}>
          <div style={{ fontWeight: 700, color: 'var(--color-text-primary)', marginBottom: 5 }}>
            {title}
          </div>
          <div style={{ display: 'grid', gap: 3 }}>
            {segments.map((seg) => (
              <div
                key={seg.key}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: 6,
                }}
              >
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                  <span style={{ width: 8, height: 8, borderRadius: 2, background: seg.color, display: 'inline-block' }} />
                  {seg.label}
                </span>
                <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 600 }}>
                  {seg.pct.toFixed(1)}%
                  {typeof seg.ha === 'number' ? ` (${seg.ha.toFixed(1)} ha)` : ''}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div
        style={{
          fontSize: '10.5px',
          color: 'var(--color-text-secondary)',
          borderTop: '1px solid var(--color-border)',
          paddingTop: 5,
          display: 'flex',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 6,
        }}
      >
        <span>
          Valid denominator:{' '}
          <strong>
            {typeof dist.validPx === 'number' ? `${dist.validPx.toLocaleString()} px` : 'N/A'}
          </strong>
          {typeof dist.validAreaHa === 'number' ? ` (${dist.validAreaHa.toFixed(1)} ha)` : ''}
        </span>
        {threshold != null && <span>Near-zero: &plusmn;{threshold}</span>}
      </div>
    </div>
  );
}

export function ChangeDistributionDonuts({
  summary = null,
  reportData = null,
  fromYear = 2024,
  toYear = 2026,
}) {
  const layers = resolveNormalizedLayers(summary, reportData);

  const ndviDist = extractDonutDistribution(layers.delta_ndvi, 0.05);
  const ndwiDist = extractDonutDistribution(layers.delta_ndwi, 0.05);

  return (
    <div className="card gd-fade-in" style={{ marginBottom: 0 }}>
      <div className="card-header" style={{ marginBottom: 8 }}>
        <div className="card-title-group">
          <h3 className="card-title" style={{ fontSize: '14px', display: 'flex', alignItems: 'center', gap: 6 }}>
            <PieChartIcon size={15} style={{ color: GREEN }} />
            Change Distribution ({fromYear}–{toYear})
          </h3>
          <p className="card-subtitle" style={{ fontSize: '11.5px' }}>
            Pixel-level directional shares over valid common-grid area
          </p>
        </div>
      </div>

      <div style={{ display: 'grid', gap: 10 }}>
        <SingleAnimatedDonut
          title="Vegetation Greenness (ΔNDVI)"
          dist={ndviDist}
          defaultThreshold={0.05}
        />
        <SingleAnimatedDonut
          title="Surface Water Signal (ΔNDWI)"
          dist={ndwiDist}
          defaultThreshold={0.05}
        />
      </div>
    </div>
  );
}

export default ChangeDistributionDonuts;
