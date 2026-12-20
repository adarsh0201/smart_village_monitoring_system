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

function getClassificationSummary(cls) {
  if (cls === 'CREDIBLE_PATTERN') {
    return {
      badgeClass: 'badge-blue',
      headline: 'Credible observed pattern',
      subtitle: 'Automated spatial coherence & comparability audit',
    };
  }
  if (cls === 'CONDITIONAL_PATTERN') {
    return {
      badgeClass: 'badge-amber',
      headline: 'Interpret with caution',
      subtitle: 'Automated spatial coherence & comparability audit',
    };
  }
  return {
    badgeClass: 'badge-gray',
    headline: cls || 'Assessment unavailable',
    subtitle: 'Automated spatial coherence & comparability audit',
  };
}

function getReviewBadge(humanReview) {
  const status = humanReview?.review_status;
  if (status === 'AGREE_VISUALLY_INSPECTED') {
    return { cls: 'badge-green', label: 'Visually inspected and reviewed', Icon: Eye };
  }
  if (status === 'AGREE_NOT_VISUALLY_INSPECTED') {
    return { cls: 'badge-amber', label: 'Reviewed without visual inspection', Icon: EyeOff };
  }
  return { cls: 'badge-gray', label: 'Not yet reviewed', Icon: Info };
}

const INDICATOR_GLOSSARY = [
  {
    code: 'NDVI',
    name: 'Normalized Difference Vegetation Index',
    unit: 'dimensionless',
    meaning: 'Sensitive to live green vegetation canopy density. Positive changes indicate stronger greenness signals between periods; negative changes indicate weaker greenness signals.',
  },
  {
    code: 'NDWI',
    name: 'Normalized Difference Water Index',
    unit: 'dimensionless',
    meaning: 'Sensitive to open surface water and surface moisture signals. It does not directly measure water volume or groundwater storage.',
  },
  {
    code: 'VV',
    name: 'Vertical-Vertical Radar Backscatter',
    unit: 'dB',
    meaning: 'Sentinel-1 radar signal sensitive to surface roughness, soil moisture, and built-up or bare ground structure, including under cloud cover.',
  },
  {
    code: 'VH',
    name: 'Vertical-Horizontal Radar Backscatter',
    unit: 'dB',
    meaning: 'Cross-polarized Sentinel-1 radar signal sensitive to volume scattering from vegetation canopy structure and crops.',
  },
  {
    code: 'CR',
    name: 'Cross-Polarization Ratio (VH/VV)',
    unit: 'dB',
    meaning: 'Ratio comparing volume scattering (VH) to surface scattering (VV), useful for tracking structural vegetation changes.',
  },
  {
    code: 'RVI',
    name: 'Radar Vegetation Index',
    unit: 'dimensionless',
    meaning: 'Radar-based structural index derived from VV and VH backscatter that responds to vegetation volume without relying on cloud-free optical imagery.',
  },
];

export function Phase4ScientificPanel({
  summary,
  activeLayer,
  onSelectLayer,
  opacity,
  onChangeOpacity,
  hideLayerSelector = false,
}) {
  if (!summary) return null;

  const opticalLayers = summary.optical_layers?.layers || {};
  const sarLayers = summary.sar_layers?.layers || {};
  const sarExcluded = summary.sar_layers?.status === 'EXCLUDED_WITH_REASON';
  const autoAudit = summary.automated_scientific_interpretation || {};
  const classificationSummary = getClassificationSummary(
    autoAudit.phase4_6_classification || autoAudit.classification
  );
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
              <Layers size={16} /> Map Settings
            </h3>
            <p className="card-subtitle">Overlay opacity and sensor availability</p>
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
          {!hideLayerSelector && (
            <div>
              <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--color-text-secondary)', marginBottom: 6 }}>
                Optical Layers (Sentinel-2)
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                {['delta_ndvi', 'delta_ndwi'].map((lid) => renderLayerButton(lid, opticalLayers[lid]))}
              </div>
            </div>
          )}

          <div>
            {!hideLayerSelector && (
              <>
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
              </>
            )}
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
              <h4 className="card-title" style={{ fontSize: '14px' }}>Scientific Assessment</h4>
              <p className="card-subtitle">{classificationSummary.subtitle}</p>
            </div>
            <span className={`badge ${classificationSummary.badgeClass}`}>
              {classificationSummary.headline}
            </span>
          </div>
          <div style={{ fontSize: '12px', display: 'grid', gap: '8px', color: 'var(--color-text-secondary)' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
              <span className="badge badge-gray">
                Optical (S2): {autoAudit.technical_s2_status || 'Unavailable'}
              </span>
              <span className="badge badge-gray">
                Radar (S1): {autoAudit.technical_s1_status || 'Unavailable'}
              </span>
            </div>
            {autoAudit.explanation && (
              <div style={{ lineHeight: 1.5, color: 'var(--color-text-primary)' }}>
                {autoAudit.explanation}
              </div>
            )}
            {autoAudit.causal_limitation && (
              <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', lineHeight: 1.45 }}>
                <strong>Scope &amp; Limitation:</strong> {autoAudit.causal_limitation}
              </div>
            )}
            <details style={{ marginTop: 2, borderTop: '1px solid var(--color-border)', paddingTop: 8 }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600, fontSize: '11px', color: 'var(--color-text-primary)' }}>
                Technical Assessment Details
              </summary>
              <div style={{ marginTop: 6, display: 'grid', gap: 4, fontSize: '11px', color: 'var(--color-text-secondary)' }}>
                <div>
                  <strong>Audit Classification Code:</strong>{' '}
                  <code>{autoAudit.phase4_6_classification || 'Unavailable'}</code>
                </div>
                <div>
                  <strong>Technical S2 Status:</strong> {autoAudit.technical_s2_status || 'Unavailable'} &bull;{' '}
                  <strong>Technical S1 Status:</strong> {autoAudit.technical_s1_status || 'Unavailable'}
                </div>
                {typeof autoAudit.ndvi_neighbor_corr === 'number' && (
                  <div>
                    <strong>Spatial Coherence (NDVI Neighbor Corr):</strong> {autoAudit.ndvi_neighbor_corr.toFixed(4)}
                  </div>
                )}
                {typeof autoAudit.edge_to_interior_ratio === 'number' && (
                  <div>
                    <strong>Edge-to-Interior Ratio:</strong> {autoAudit.edge_to_interior_ratio.toFixed(4)}
                  </div>
                )}
                {autoAudit.comparability_note && (
                  <div>
                    <strong>Comparability:</strong> {autoAudit.comparability_note}
                  </div>
                )}
              </div>
            </details>
          </div>
        </div>

        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <div className="card-title-group">
              <h4 className="card-title" style={{ fontSize: '14px' }}>Human Review</h4>
              <p className="card-subtitle">
                Independent visual check ({cohort.reviewed_villages ?? 0} of {cohort.total_villages ?? 20} villages reviewed)
              </p>
            </div>
            <span className={`badge ${reviewBadge.cls}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
              <ReviewIcon size={12} />
              {reviewBadge.label}
            </span>
          </div>
          <div style={{ fontSize: '12px', display: 'grid', gap: '6px', color: 'var(--color-text-secondary)' }}>
            <div>
              <strong>Visual Inspection:</strong>{' '}
              {humanReview.visual_inspection_completed
                ? 'Completed by human reviewer'
                : 'Not completed (automated audit only)'}
            </div>
            {Array.isArray(humanReview.reviewer_observations) && humanReview.reviewer_observations.length > 0 && (
              <div>
                <strong style={{ display: 'block', marginBottom: 2 }}>Reviewer Observations:</strong>
                <ul style={{ margin: 0, paddingLeft: '16px', lineHeight: 1.45 }}>
                  {humanReview.reviewer_observations.map((obs, idx) => (
                    <li key={idx}>{obs}</li>
                  ))}
                </ul>
              </div>
            )}
            {humanReview.contextual_evidence?.source && (
              <div style={{ background: 'var(--color-surface-muted)', padding: '6px 8px', borderRadius: 'var(--radius-sm)' }}>
                <strong>Historical Context ({humanReview.contextual_evidence.source}):</strong>{' '}
                Net sown {humanReview.contextual_evidence.net_sown_area_ha} ha, irrigated {humanReview.contextual_evidence.irrigated_land_ha} ha
              </div>
            )}
            {humanReview.limitations && (
              <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                <strong>Review Limitation:</strong> {humanReview.limitations}
              </div>
            )}
            {humanReview.review_status && (
              <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                Status code: <code>{humanReview.review_status}</code>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Indicator Explanations Guide */}
      <div className="card" style={{ marginBottom: 0 }}>
        <details>
          <summary style={{ cursor: 'pointer', fontWeight: 700, fontSize: '13px', color: 'var(--color-text-primary)', display: 'flex', alignItems: 'center', gap: 6 }}>
            <Info size={14} /> Satellite Indicator Guide (NDVI, NDWI, VV, VH, CR, RVI)
          </summary>
          <div style={{ marginTop: 10, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '10px' }}>
            {INDICATOR_GLOSSARY.map((item) => (
              <div
                key={item.code}
                style={{
                  border: '1px solid var(--color-border)',
                  borderRadius: 'var(--radius-sm)',
                  padding: '8px 10px',
                  background: 'var(--color-surface-muted)',
                  fontSize: '11px',
                  lineHeight: 1.45,
                }}
              >
                <div style={{ fontWeight: 700, color: 'var(--color-text-primary)', marginBottom: 2 }}>
                  {item.code} &mdash; {item.name} <span style={{ fontWeight: 400, color: 'var(--color-text-muted)' }}>({item.unit})</span>
                </div>
                <div style={{ color: 'var(--color-text-secondary)' }}>{item.meaning}</div>
              </div>
            ))}
          </div>
        </details>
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
