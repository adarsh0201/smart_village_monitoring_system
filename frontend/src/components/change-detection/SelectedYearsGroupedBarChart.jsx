import React, { useEffect, useState } from 'react';
import { BarChart3 } from 'lucide-react';
import { buildSelectedYearsPairData } from '../../utils/multiYearChartHelpers';

const FROM_COLOR = '#1B4D3E';
const TO_COLOR = '#0f766e';

export function SelectedYearsGroupedBarChart({
  threeYearTrend = null,
  fromYear = 2024,
  toYear = 2026,
}) {
  const [entered, setEntered] = useState(false);
  const [hoveredBar, setHoveredBar] = useState(null);

  useEffect(() => {
    const raf = requestAnimationFrame(() => {
      setEntered(true);
    });
    return () => cancelAnimationFrame(raf);
  }, []);

  const pairData = buildSelectedYearsPairData(threeYearTrend, fromYear, toYear);
  const allVals = pairData.indicators
    .flatMap((ind) => [ind.fromVal, ind.toVal])
    .filter((v) => typeof v === 'number' && Number.isFinite(v));

  if (allVals.length === 0) {
    return (
      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-header" style={{ marginBottom: 6 }}>
          <div className="card-title-group">
            <h3 className="card-title" style={{ fontSize: '14.5px', display: 'flex', alignItems: 'center', gap: 6 }}>
              <BarChart3 size={15} style={{ color: FROM_COLOR }} />
              Selected-Year Mean Indices ({fromYear} vs {toYear})
            </h3>
          </div>
        </div>
        <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
          Common-mask optical baseline values are unavailable for {fromYear} vs {toYear}.
        </div>
      </div>
    );
  }

  const maxAbs = Math.max(0.25, ...allVals.map((v) => Math.abs(v)));
  const axisMax = Math.ceil(maxAbs * 10) / 10;
  const zeroY = 82;
  const halfHeight = 58;
  const scale = halfHeight / axisMax;

  const yTicks = [axisMax, axisMax / 2, 0, -axisMax / 2, -axisMax];

  return (
    <div className="card gd-fade-in" style={{ marginBottom: 0 }}>
      <div
        className="card-header"
        style={{
          marginBottom: 8,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 8,
        }}
      >
        <div className="card-title-group">
          <h3 className="card-title" style={{ fontSize: '14.5px', display: 'flex', alignItems: 'center', gap: 6 }}>
            <BarChart3 size={15} style={{ color: FROM_COLOR }} />
            Selected-Year Mean Indices ({fromYear} vs {toYear})
          </h3>
          <p className="card-subtitle" style={{ fontSize: '11.5px' }}>
            Oct–Nov {fromYear} and Oct–Nov {toYear} on common valid optical mask
            {threeYearTrend?.s2_common_3yr_pct != null
              ? ` (${Number(threeYearTrend.s2_common_3yr_pct).toFixed(1)}% overlap)`
              : ''}
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: '11px' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <span style={{ width: 9, height: 9, borderRadius: 2, background: FROM_COLOR, display: 'inline-block' }} />
            {fromYear}
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <span style={{ width: 9, height: 9, borderRadius: 2, background: TO_COLOR, display: 'inline-block' }} />
            {toYear}
          </span>
        </div>
      </div>

      <div style={{ position: 'relative' }}>
        <svg
          width="100%"
          viewBox="0 0 360 166"
          role="img"
          aria-label={`Grouped bar chart comparing ${fromYear} and ${toYear} mean NDVI and NDWI`}
        >
          {/* Y-axis gridlines & labels */}
          {yTicks.map((tick, idx) => {
            const y = zeroY - tick * scale;
            const isZero = tick === 0;
            return (
              <g key={idx}>
                <line
                  x1="44"
                  y1={y}
                  x2="344"
                  y2={y}
                  stroke={isZero ? '#64748b' : '#e2e8f0'}
                  strokeWidth={isZero ? '1.3' : '1'}
                />
                <text
                  x="38"
                  y={y + 3}
                  textAnchor="end"
                  fontSize="9"
                  fontWeight={isZero ? '700' : '500'}
                  fill={isZero ? '#1e293b' : '#64748b'}
                >
                  {tick === 0 ? '0' : `${tick > 0 ? '+' : ''}${tick.toFixed(2)}`}
                </text>
              </g>
            );
          })}

          {pairData.indicators.map((ind, idx) => {
            const groupCenterX = 122 + idx * 142;
            const bars = [
              { key: `${ind.id}-from`, year: fromYear, val: ind.fromVal, x: groupCenterX - 36, color: FROM_COLOR },
              { key: `${ind.id}-to`, year: toYear, val: ind.toVal, x: groupCenterX + 6, color: TO_COLOR },
            ];

            return (
              <g key={ind.id}>
                {bars.map((b) => {
                  if (typeof b.val !== 'number' || !Number.isFinite(b.val)) {
                    return (
                      <text
                        key={b.key}
                        x={b.x + 15}
                        y={zeroY - 4}
                        textAnchor="middle"
                        fontSize="8.5"
                        fill="#94a3b8"
                      >
                        N/A
                      </text>
                    );
                  }

                  const targetH = Math.max(2, Math.abs(b.val) * scale);
                  const h = entered ? targetH : 0;
                  const y = b.val >= 0 ? zeroY - h : zeroY;
                  const labelY = b.val >= 0 ? zeroY - targetH - 5 : zeroY + targetH + 11;

                  return (
                    <g
                      key={b.key}
                      onMouseEnter={() =>
                        setHoveredBar({
                          label: `${ind.label} (${b.year})`,
                          value: b.val.toFixed(4),
                        })
                      }
                      onMouseLeave={() => setHoveredBar(null)}
                      style={{ cursor: 'default' }}
                    >
                      <rect
                        className="gd-grouped-bar-rect"
                        x={b.x}
                        y={y}
                        width="30"
                        height={h}
                        rx="4"
                        fill={b.color}
                      >
                        <title>{`${ind.label} (${b.year}): ${b.val.toFixed(4)}`}</title>
                      </rect>
                      <text
                        x={b.x + 15}
                        y={labelY}
                        textAnchor="middle"
                        fontSize="9.5"
                        fontWeight="700"
                        fill="#0f172a"
                        style={{ opacity: entered ? 1 : 0, transition: 'opacity 300ms ease 250ms' }}
                      >
                        {b.val.toFixed(3)}
                      </text>
                    </g>
                  );
                })}
                <text
                  x={groupCenterX}
                  y="156"
                  textAnchor="middle"
                  fontSize="11"
                  fontWeight="700"
                  fill="#0f172a"
                >
                  {ind.label}
                </text>
              </g>
            );
          })}
        </svg>

        {hoveredBar && (
          <div
            style={{
              position: 'absolute',
              top: 4,
              right: 8,
              background: '#0f172a',
              color: '#f8fafc',
              fontSize: '11px',
              padding: '4px 8px',
              borderRadius: '4px',
              pointerEvents: 'none',
            }}
          >
            {hoveredBar.label}: <strong>{hoveredBar.value}</strong>
          </div>
        )}
      </div>
    </div>
  );
}

export default SelectedYearsGroupedBarChart;
