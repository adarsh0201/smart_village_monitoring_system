import React, { useEffect, useState } from 'react';
import {
  buildDivergingIndicatorGroups,
  formatAxisTick,
} from '../../utils/multiYearChartHelpers';

const BAR_COLOR_MAP = {
  positive: '#15803d',
  'positive-near-zero': '#4d7c5d',
  negative: '#b91c1c',
  'negative-near-zero': '#c26b5e',
  zero: '#94a3b8',
};

export function DivergingDifferenceChart({
  layers = {},
  fromYear = 2024,
  toYear = 2026,
}) {
  const [entered, setEntered] = useState(false);

  useEffect(() => {
    const raf = requestAnimationFrame(() => {
      setEntered(true);
    });
    return () => cancelAnimationFrame(raf);
  }, []);

  const groups = buildDivergingIndicatorGroups(layers);

  return (
    <div className="card gd-fade-in" style={{ marginBottom: 0 }}>
      <div
        className="card-header"
        style={{
          marginBottom: 10,
          paddingBottom: 8,
          borderBottom: '1px solid var(--color-border)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-end',
          flexWrap: 'wrap',
          gap: 8,
        }}
      >
        <div className="card-title-group">
          <h3 className="card-title" style={{ fontSize: '15px', marginBottom: 2 }}>
            Environmental Index Differences
          </h3>
          <p className="card-subtitle" style={{ fontSize: '12px', fontWeight: 600, color: '#1B4D3E' }}>
            {toYear} minus {fromYear}
          </p>
        </div>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            fontSize: '11px',
            color: 'var(--color-text-secondary)',
          }}
        >
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <span style={{ width: 8, height: 8, borderRadius: 2, background: '#b91c1c', display: 'inline-block' }} />
            Negative (&lt; 0)
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <span style={{ width: 8, height: 8, borderRadius: 2, background: '#15803d', display: 'inline-block' }} />
            Positive (&gt; 0)
          </span>
        </div>
      </div>

      <div style={{ display: 'grid', gap: 14 }}>
        {groups.map((group, groupIdx) => (
          <div
            key={group.id}
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: 'var(--radius-sm)',
              padding: '10px 12px',
              background: '#fcfdfb',
            }}
          >
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                marginBottom: 8,
                gap: 8,
                flexWrap: 'wrap',
              }}
            >
              <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--color-text-primary)' }}>
                {group.title}
              </span>
              <span style={{ fontSize: '10.5px', color: 'var(--color-text-secondary)' }}>
                Symmetric scale: &plusmn;{group.scaleMax.toFixed(group.tickDecimals)}
                {group.unitLabel === 'dB' ? ' dB' : ''}
              </span>
            </div>

            <div style={{ display: 'grid', gap: 8 }}>
              {group.rows.map((row, rowIdx) => {
                const delayMs = (groupIdx * 3 + rowIdx) * 75;

                const isNeg = row.available && row.value < 0;
                const isPos = row.available && row.value > 0;
                const targetLeft = !entered || !row.available || row.value === 0
                  ? '50%'
                  : isNeg
                    ? `${50 - row.halfWidthPct}%`
                    : '50%';
                const targetWidth = !entered || !row.available || row.value === 0
                  ? '0%'
                  : `${row.halfWidthPct}%`;
                const barColor = BAR_COLOR_MAP[row.direction] || '#94a3b8';

                return (
                  <div
                    key={row.key}
                    className="gd-diverging-row"
                    title={`${row.name}: ${row.formattedValue}`}
                  >
                    <div className="gd-diverging-label">
                      <span style={{ fontWeight: 700, color: 'var(--color-text-primary)' }}>
                        {row.code}
                      </span>
                    </div>

                    <div
                      className="gd-diverging-track"
                      role="img"
                      aria-label={`${row.name}: ${row.formattedValue}`}
                    >
                      <div className="gd-diverging-zero-line" aria-hidden="true" />
                      {row.available ? (
                        <div
                          className="gd-diverging-bar"
                          style={{
                            left: targetLeft,
                            width: targetWidth,
                            backgroundColor: barColor,
                            borderRadius: isNeg
                              ? '6px 0 0 6px'
                              : isPos
                                ? '0 6px 6px 0'
                                : '6px',
                            transitionDelay: `${delayMs}ms`,
                          }}
                        />
                      ) : (
                        <span className="gd-diverging-unavailable">
                          Unavailable
                        </span>
                      )}
                    </div>

                    <div
                      className="gd-diverging-value"
                      style={{
                        color: !row.available
                          ? '#64748b'
                          : isPos
                            ? '#15803d'
                            : isNeg
                              ? '#b91c1c'
                              : '#475569',
                      }}
                    >
                      {row.formattedValue}
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Symmetric Horizontal Axis Ticks */}
            <div className="gd-diverging-axis-row" aria-hidden="true">
              <div />
              <div className="gd-diverging-axis-ticks">
                {group.ticks.map((tick, idx) => (
                  <span
                    key={idx}
                    style={{
                      fontWeight: tick === 0 ? 700 : 500,
                      color: tick === 0 ? '#334155' : '#64748b',
                    }}
                  >
                    {formatAxisTick(tick, group.tickDecimals)}
                  </span>
                ))}
              </div>
              <div />
            </div>
          </div>
        ))}
      </div>

      <p
        style={{
          margin: '8px 0 0',
          fontSize: '11px',
          color: 'var(--color-text-secondary)',
          lineHeight: 1.45,
        }}
      >
        Colors indicate numerical direction ({toYear} minus {fromYear}), not environmental improvement or degradation.
      </p>
    </div>
  );
}

export default DivergingDifferenceChart;
