import React from 'react';
import { AlertTriangle, CheckCircle2, Eye, EyeOff, Info, Layers, ShieldAlert } from 'lucide-react';

const LAYER_LABELS = {
  delta_ndvi: { label: 'ΔNDVI', unit: 'index', sensor: 'Sentinel-2' },
  delta_ndwi: { label: 'ΔNDWI', unit: 'index', sensor: 'Sentinel-2' },
  delta_vv_db: { label: 'ΔVV', unit: 'dB', sensor: 'Sentinel-1' },
  delta_vh_db: { label: 'ΔVH', unit: 'dB', sensor: 'Sentinel-1' },
  delta_cr_db: { label: 'ΔCR', unit: 'dB', sensor: 'Sentinel-1' },
  delta_rvi: { label: 'ΔRVI', unit: 'index', sensor: 'Sentinel-1' },
};

function getClassificationBadgeClass(cls) {
  return cls === 'CREDIBLE_PATTERN' ? 'badge-blue' : 'badge-amber';
}

function getReviewBadge(humanReview) {
  const status = humanReview?.review_status;
  if (status === 'AGREE_VISUALLY_INSPECTED') {
    return { cls: 'badge-green', label: 'AGREE (Visually Inspected)', Icon: Eye };
  }
  if (status === 'AGREE_NOT_VISUALLY_INSPECTED') {
    return { cls: 'badge-amber', label: 'AGREE_NOT_VISUALLY_INSPECTED', Icon: EyeOff };
  }
  return { cls: 'badge-gray', label: 'UNREVIEWED (Automated Audit Only)', Icon: Info };
}

export function Phase4ScientificPanel({
  summary,
  activeLayer,
  onSelectLayer,
  opacity,
  onChangeOpacity,
}) {
  if (!summary) return null;

  const opticalLayers = summary.optical_layers?.layers || {};
  const sarLayers = summary.sar_layers?.layers || {};
  const sarExcluded = summary.sar_layers?.status === 'EXCLUDED_WITH_REASON';
  const autoAudit = summary.automated_scientific_interpretation || {};
  const humanReview = summary.human_review || {};
  const caveats = summary.coverage_and_quality_caveats || {};
  const reviewBadge = getReviewBadge(humanReview);
  const ReviewIcon = reviewBadge.Icon;
  const cohort = humanReview.cohort_accounting || {};

  const renderLayerButton = (layerId, entry) => {
    const meta = LAYER_LABELS[layerId] || { label: layerId, unit: '' };
    const available = Boolean(entry?.available);
    const isActive = activeLayer === layerId;
    return (
      <button
        key={layerId}
        type="button"
        disabled={!available}
        onClick={() => available && onSelectLayer(layerId)}
        title={available ? `${meta.label} (${meta.unit})` : (entry?.exclusion_reason || 'Layer unavailable')}
        className={`btn btn-sm ${isActive ? 'btn-primary' : 'btn-secondary'}`}
        style={{
          opacity: available ? 1 : 0.48,
          cursor: available ? 'pointer' : 'not-allowed',
          display: 'inline-flex',
          alignItems: 'center',
          gap: '6px',
        }}
      >
        <span>{meta.label}</span>
        <span style={{ fontSize: '10px', opacity: 0.85 }}>({meta.unit})</span>
      </button>
    );
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
      {/* Temporal Comparison Warning */}
      <div className="alert-banner alert-info" style={{ alignItems: 'flex-start', marginBottom: 0 }}>
        <Info size={18} style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ fontSize: '12px', lineHeight: 1.5 }}>
          <strong style={{ display: 'block', marginBottom: 2 }}>
            October–November 2024 versus October–November 2026 &bull; Difference = 2026 minus 2024
          </strong>
          <span>
            This is a comparison between two observation periods, not a continuous time series. Observed differences do not independently establish environmental causes.
          </span>
        </div>
      </div>

      {/* Layer Selector */}
      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-header">
          <div className="card-title-group">
            <h3 className="card-title">
              <Layers size={16} /> Phase 4.5 Difference Layer Selector
            </h3>
            <p className="card-subtitle">Availability determined strictly by village summary API</p>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '12px' }}>
            <label htmlFor="phase4-opacity-range">Opacity:</label>
            <input
              id="phase4-opacity-range"
              type="range"
              min="0.2"
              max="1"
              step="0.05"
              value={opacity}
              onChange={(e) => onChangeOpacity(Number(e.target.value))}
            />
            <span style={{ fontFamily: 'var(--font-mono)', minWidth: 34 }}>{Math.round(opacity * 100)}%</span>
          </div>
        </div>

        <div style={{ display: 'grid', gap: '10px' }}>
          <div>
            <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--color-text-secondary)', marginBottom: 6 }}>
              Optical Layers (Sentinel-2)
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
              {['delta_ndvi', 'delta_ndwi'].map((lid) => renderLayerButton(lid, opticalLayers[lid]))}
            </div>
          </div>

          <div>
            <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--color-text-secondary)', marginBottom: 6 }}>
              SAR Layers (Sentinel-1)
              {sarExcluded && (
                <span className="badge badge-amber" style={{ marginLeft: 8 }}>
                  EXCLUDED_WITH_REASON
                </span>
              )}
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
              {['delta_vv_db', 'delta_vh_db', 'delta_cr_db', 'delta_rvi'].map((lid) =>
                renderLayerButton(lid, sarLayers[lid])
              )}
            </div>
            {sarExcluded && summary.sar_layers?.exclusion_reason && (
              <div style={{ marginTop: 8, fontSize: '12px', color: 'var(--color-warning)', display: 'flex', gap: 6, alignItems: 'flex-start' }}>
                <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{summary.sar_layers.exclusion_reason}</span>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Separated Automated Interpretation vs Human Review */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '12px' }}>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <div className="card-title-group">
              <h4 className="card-title" style={{ fontSize: '14px' }}>Automated Interpretation (Phase 4.6)</h4>
              <p className="card-subtitle">Spatial coherence &amp; comparability audit</p>
            </div>
            <span className={`badge ${getClassificationBadgeClass(autoAudit.phase4_6_classification)}`}>
              {autoAudit.phase4_6_classification}
            </span>
          </div>
          <div style={{ fontSize: '12px', display: 'grid', gap: '6px', color: 'var(--color-text-secondary)' }}>
            <div>
              <strong>S2 Status:</strong> {autoAudit.technical_s2_status} &bull; <strong>S1 Status:</strong> {autoAudit.technical_s1_status}
            </div>
            {autoAudit.explanation && <div>{autoAudit.explanation}</div>}
            <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
              {autoAudit.causal_limitation}
            </div>
          </div>
        </div>

        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <div className="card-title-group">
              <h4 className="card-title" style={{ fontSize: '14px' }}>Human Review (Phase 4.6.2)</h4>
              <p className="card-subtitle">
                {cohort.reviewed_villages ?? 8} of {cohort.total_villages ?? 20} reviewed ({cohort.unreviewed_villages ?? 12} unreviewed)
              </p>
            </div>
            <span className={`badge ${reviewBadge.cls}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
              <ReviewIcon size={12} />
              {reviewBadge.label}
            </span>
          </div>
          <div style={{ fontSize: '12px', display: 'grid', gap: '6px', color: 'var(--color-text-secondary)' }}>
            <div>
              <strong>Visually Inspected:</strong> {humanReview.visual_inspection_completed ? 'Yes' : 'No'}
            </div>
            {Array.isArray(humanReview.reviewer_observations) && humanReview.reviewer_observations.length > 0 && (
              <ul style={{ margin: 0, paddingLeft: '16px' }}>
                {humanReview.reviewer_observations.map((obs, idx) => (
                  <li key={idx}>{obs}</li>
                ))}
              </ul>
            )}
            {humanReview.contextual_evidence?.source && (
              <div style={{ background: 'var(--color-surface-muted)', padding: '6px 8px', borderRadius: 'var(--radius-sm)' }}>
                <strong>Historical Context ({humanReview.contextual_evidence.source}):</strong>{' '}
                Net sown {humanReview.contextual_evidence.net_sown_area_ha} ha, irrigated {humanReview.contextual_evidence.irrigated_land_ha} ha
              </div>
            )}
            {humanReview.limitations && (
              <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>{humanReview.limitations}</div>
            )}
          </div>
        </div>
      </div>

      {/* Coverage & Quality Caveats */}
      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-header">
          <div className="card-title-group">
            <h4 className="card-title" style={{ fontSize: '14px' }}>
              <ShieldAlert size={15} /> Coverage &amp; Quality Caveats
            </h4>
          </div>
          <span className="badge badge-gray">
            <CheckCircle2 size={11} /> S2: {caveats.s2_coverage_pct ?? 'N/A'}%
            {caveats.s1_included ? ` | S1: ${caveats.s1_coverage_pct}%` : ' | S1: Excluded'}
          </span>
        </div>
        {Array.isArray(caveats.caveats) && caveats.caveats.length > 0 && (
          <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.5 }}>
            {caveats.caveats.map((c, idx) => (
              <li key={idx}>{c}</li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

export default Phase4ScientificPanel;
