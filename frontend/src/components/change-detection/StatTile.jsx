import React from 'react';

export default function StatTile({ label, value, subtitle, tone = 'neutral' }) {
  return (
    <div className={`gd-stat-tile gd-stat-${tone}`}>
      <div className="gd-stat-label">{label}</div>
      <div className="gd-stat-value">{value ?? 'Unavailable'}</div>
      {subtitle && <div className="gd-stat-sub">{subtitle}</div>}
    </div>
  );
}
