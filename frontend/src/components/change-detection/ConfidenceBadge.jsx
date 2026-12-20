import React from 'react';

export default function ConfidenceBadge({ status, label }) {
  const text = label || status || 'UNKNOWN';
  const tone =
    text.includes('CREDIBLE') || text.includes('AGREE_VISUALLY')
      ? 'badge-success'
      : text.includes('CONDITIONAL')
      ? 'badge-warning'
      : 'badge-neutral';
  return <span className={`gd-badge ${tone}`}>{text}</span>;
}
