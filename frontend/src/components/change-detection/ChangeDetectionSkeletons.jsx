import React from 'react';

export function ChangeDetectionWorkspaceSkeleton({ villageName }) {
  return (
    <div aria-busy="true" aria-label={`Loading comparison data for ${villageName || 'selected village'}`}>
      <div className="gd-cd-map-grid">
        {/* Left Column Skeleton: Map + Grouped Bar + Diverging Chart */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div className="gd-skeleton-box" style={{ height: 'clamp(440px, 56vh, 540px)' }} />
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="gd-skeleton-line" style={{ width: '55%', height: 16, marginBottom: 10 }} />
            <div className="gd-skeleton-box" style={{ height: 160 }} />
          </div>
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="gd-skeleton-line" style={{ width: '48%', height: 16, marginBottom: 6 }} />
            <div className="gd-skeleton-line" style={{ width: '25%', height: 12, marginBottom: 14 }} />
            <div style={{ display: 'grid', gap: 10 }}>
              <div className="gd-skeleton-box" style={{ height: 74 }} />
              <div className="gd-skeleton-box" style={{ height: 98 }} />
              <div className="gd-skeleton-box" style={{ height: 54 }} />
            </div>
          </div>
        </div>

        {/* Right Column Skeleton: Scientific Assessment + Donuts */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="gd-skeleton-line" style={{ width: '62%', height: 16, marginBottom: 10 }} />
            <div className="gd-skeleton-box" style={{ height: 110, marginBottom: 10 }} />
            <div className="gd-skeleton-box" style={{ height: 90 }} />
          </div>
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="gd-skeleton-line" style={{ width: '52%', height: 16, marginBottom: 10 }} />
            <div className="gd-skeleton-box" style={{ height: 112, marginBottom: 10 }} />
            <div className="gd-skeleton-box" style={{ height: 112 }} />
          </div>
        </div>
      </div>
    </div>
  );
}

export default ChangeDetectionWorkspaceSkeleton;
