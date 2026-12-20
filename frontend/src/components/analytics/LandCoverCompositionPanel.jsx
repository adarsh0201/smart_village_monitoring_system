import React, { useMemo, useState } from 'react';
import { AlertTriangle, ChevronDown, RefreshCw, RotateCcw } from 'lucide-react';
import { UNAVAILABLE_LABEL } from '../../utils/environmentAnalyticsHelpers';
import {
  DEFAULT_MODEL_ID,
  UNET_MODEL_ID,
  UNET_SCIENTIFIC_LIMITATION,
  getLulcClassColor,
  getLulcClassName,
  resolveModelOptionMeta,
} from '../../utils/lulcClassPalette';

const VEGETATION_CLASS_IDS = new Set([10, 20, 30, 40, 90]); // Tree Cover, Shrubland, Grassland, Cropland, Herbaceous Wetland
const WATER_CLASS_IDS = new Set([80]); // Permanent Water Bodies
const BUILTUP_CLASS_IDS = new Set([50]); // Built-up

export function LandCoverCompositionPanel({
  lulcData = null,
  lulcLoading = false,
  lulcError = null,
  onRetryLulc = null,
  selectedClassId = null,
  onSelectClassId = () => {},
  selectedModelId = DEFAULT_MODEL_ID,
  onSelectModel = () => {},
  availableModels = [],
  modelsLoadError = null,
  boundaryNotice = null,
}) {
  const [hoveredClassId, setHoveredClassId] = useState(null);

  const activeModelMeta = useMemo(
    () => resolveModelOptionMeta(selectedModelId, availableModels),
    [selectedModelId, availableModels]
  );
  const hgbMeta = useMemo(
    () => resolveModelOptionMeta(DEFAULT_MODEL_ID, availableModels),
    [availableModels]
  );
  const unetMeta = useMemo(
    () => resolveModelOptionMeta(UNET_MODEL_ID, availableModels),
    [availableModels]
  );

  const classes = useMemo(() => {
    if (!Array.isArray(lulcData?.breakdown)) return [];
    return [...lulcData.breakdown]
      .map((item) => ({
        classId: Number(item.class_id),
        name: getLulcClassName(item.class_id, item.name),
        hectares: Number(item.area_hectares_exact ?? item.hectares ?? 0),
        percentage: Number(item.percentage ?? 0),
        color: getLulcClassColor(item.class_id, item.color),
        description: item.description || '',
      }))
      .sort((a, b) => b.hectares - a.hectares);
  }, [lulcData]);

  const classifiedHa =
    lulcData?.classified_in_boundary_ha != null
      ? Number(lulcData.classified_in_boundary_ha)
      : classes.reduce((acc, c) => acc + c.hectares, 0);

  const boundaryHa =
    lulcData?.boundary_area_hectares != null ? Number(lulcData.boundary_area_hectares) : null;
  const nodataHa =
    lulcData?.nodata_in_boundary_ha != null ? Number(lulcData.nodata_in_boundary_ha) : null;
  const coveragePct =
    lulcData?.spatial_coverage?.predicted_coverage_pct != null
      ? Number(lulcData.spatial_coverage.predicted_coverage_pct)
      : null;

  const vegSummary = useMemo(() => {
    const matched = classes.filter((c) => VEGETATION_CLASS_IDS.has(c.classId));
    const ha = matched.reduce((acc, c) => acc + c.hectares, 0);
    const pct = classifiedHa > 0 ? (ha / classifiedHa) * 100 : 0;
    return { ha, pct, names: matched.map((c) => c.name) };
  }, [classes, classifiedHa]);

  const waterSummary = useMemo(() => {
    const matched = classes.filter((c) => WATER_CLASS_IDS.has(c.classId));
    const ha = matched.reduce((acc, c) => acc + c.hectares, 0);
    const pct = classifiedHa > 0 ? (ha / classifiedHa) * 100 : 0;
    return { ha, pct };
  }, [classes, classifiedHa]);

  const builtupSummary = useMemo(() => {
    const matched = classes.filter((c) => BUILTUP_CLASS_IDS.has(c.classId));
    const ha = matched.reduce((acc, c) => acc + c.hectares, 0);
    const pct = classifiedHa > 0 ? (ha / classifiedHa) * 100 : 0;
    return { ha, pct };
  }, [classes, classifiedHa]);

  const dominantClass = classes[0] || null;

  const activeFocusId = hoveredClassId ?? selectedClassId;
  const focusedClass = classes.find((c) => c.classId === activeFocusId) || null;
  const selectedClass = classes.find((c) => c.classId === selectedClassId) || null;

  // SVG Donut geometry
  const radius = 56;
  const circumference = 2 * Math.PI * radius;
  const segments = useMemo(() => {
    return classes
      .filter((c) => c.percentage > 0)
      .reduce((acc, c) => {
        const prev = acc.length > 0 ? acc[acc.length - 1] : null;
        const startOffset = prev ? prev.endOffset : 0;
        const len = (c.percentage / 100) * circumference;
        acc.push({ ...c, dashLength: len, dashOffset: -startOffset, endOffset: startOffset + len });
        return acc;
      }, []);
  }, [classes, circumference]);

  const handleToggleClass = (classId) => {
    onSelectClassId(selectedClassId === classId ? null : classId);
  };

  return (
    <aside className="card env-understand-panel lulc-comp-panel" aria-label="Land Cover Composition">
      <div className="lulc-comp-header">
        <div>
          <div className="env-understand-panel__eyebrow">Land Cover Composition</div>
          <h2 className="env-understand-panel__title">Land Cover Composition</h2>
          <p className="lulc-comp-subtitle">
            Explore how the mapped village area is distributed across different land cover types.
          </p>
        </div>
        {selectedClassId !== null && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => onSelectClassId(null)}
          >
            <RotateCcw size={13} aria-hidden="true" /> Show all categories
          </button>
        )}
      </div>

      {/* Classification Model Selector */}
      <div
        role="group"
        aria-label="Land cover classification model"
        style={{
          border: '1px solid var(--color-border)',
          borderRadius: 'var(--radius-md)',
          padding: '10px 12px',
          background: 'var(--color-surface-muted)',
          marginBottom: '12px',
          display: 'grid',
          gap: '8px',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <strong style={{ fontSize: '12px', color: 'var(--color-text-primary)' }}>
            Classification Model
          </strong>
          <span className={`badge ${selectedModelId === UNET_MODEL_ID ? 'badge-amber' : 'badge-green'}`}>
            {selectedModelId === UNET_MODEL_ID ? 'Experimental' : 'Default'}
          </span>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(155px, 1fr))', gap: '8px' }}>
          {[hgbMeta, unetMeta].map((m) => {
            const isSelected = selectedModelId === m.model_id;
            return (
              <button
                key={m.model_id}
                type="button"
                aria-pressed={isSelected}
                onClick={() => onSelectModel(m.model_id)}
                style={{
                  textAlign: 'left',
                  padding: '8px 10px',
                  borderRadius: 'var(--radius-sm)',
                  border: isSelected ? '2px solid #1B4D3E' : '1px solid var(--color-border)',
                  background: isSelected ? '#ffffff' : 'var(--color-surface)',
                  cursor: 'pointer',
                  display: 'grid',
                  gap: '2px',
                }}
              >
                <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--color-text-primary)' }}>
                  {m.shortLabel}
                </span>
                <span style={{ fontSize: '11px', color: 'var(--color-text-secondary)', lineHeight: 1.35 }}>
                  {m.subtitle}
                </span>
              </button>
            );
          })}
        </div>

        {modelsLoadError && (
          <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>{modelsLoadError}</div>
        )}

        {selectedModelId === UNET_MODEL_ID && (
          <div
            role="note"
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              gap: '6px',
              padding: '8px 10px',
              borderRadius: 'var(--radius-sm)',
              background: '#fef3c7',
              border: '1px solid #f59e0b',
              fontSize: '11px',
              color: '#78350f',
              lineHeight: 1.4,
            }}
          >
            <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
            <span>{UNET_SCIENTIFIC_LIMITATION}</span>
          </div>
        )}
      </div>

      <div className="lulc-comp-disclaimer">
        Land cover estimates are generated from satellite data using machine learning. They are
        exploratory predictions, not official land-use records.
      </div>

      {lulcLoading ? (
        <div role="status" className="env-technical-details__body" style={{ padding: '14px 0' }}>
          Loading {activeModelMeta.shortLabel} land cover statistics...
        </div>
      ) : lulcError ? (
        <div role="alert" className="alert-banner alert-warning" style={{ marginBottom: '12px' }}>
          <AlertTriangle size={15} style={{ flexShrink: 0 }} aria-hidden="true" />
          <div style={{ fontSize: '12px', flex: 1 }}>{lulcError}</div>
          {onRetryLulc && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetryLulc}>
              <RefreshCw size={12} /> Retry
            </button>
          )}
        </div>
      ) : classes.length === 0 ? (
        <div className="env-technical-details__body">
          Land cover composition statistics for <strong>{activeModelMeta.shortLabel}</strong> are{' '}
          {UNAVAILABLE_LABEL} for this village.
        </div>
      ) : (
        <>
          {/* Interactive Donut Chart */}
          <div className="lulc-donut-wrap">
            <svg
              className="lulc-donut-svg"
              viewBox="0 0 160 160"
              role="img"
              aria-label="Land cover composition donut chart"
            >
              <circle cx="80" cy="80" r={radius} fill="none" stroke="#e6eee9" strokeWidth="22" />
              <g transform="rotate(-90 80 80)">
                {segments.map((seg) => {
                  const isDimmed = activeFocusId !== null && activeFocusId !== seg.classId;
                  const isSelected = selectedClassId === seg.classId;
                  return (
                    <circle
                      key={seg.classId}
                      cx="80"
                      cy="80"
                      r={radius}
                      fill="none"
                      stroke={seg.color}
                      strokeWidth={isSelected ? 26 : 22}
                      strokeDasharray={`${seg.dashLength} ${circumference}`}
                      strokeDashoffset={seg.dashOffset}
                      opacity={isDimmed ? 0.25 : 1}
                      style={{ cursor: 'pointer', transition: 'opacity 150ms ease, stroke-width 150ms ease' }}
                      onMouseEnter={() => setHoveredClassId(seg.classId)}
                      onMouseLeave={() => setHoveredClassId(null)}
                      onClick={() => handleToggleClass(seg.classId)}
                      tabIndex={0}
                      role="button"
                      aria-label={`${seg.name}: ${seg.hectares.toFixed(2)} ha (${seg.percentage.toFixed(1)}%)`}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          handleToggleClass(seg.classId);
                        }
                      }}
                    >
                      <title>{`${seg.name}: ${seg.hectares.toFixed(2)} ha (${seg.percentage.toFixed(1)}%)`}</title>
                    </circle>
                  );
                })}
              </g>
            </svg>

            <div className="lulc-donut-center">
              <strong className="lulc-donut-center__val">
                {focusedClass ? `${focusedClass.hectares.toFixed(1)} ha` : `${classifiedHa.toFixed(1)} ha`}
              </strong>
              <span className="lulc-donut-center__lbl">
                {focusedClass
                  ? `${focusedClass.name} (${focusedClass.percentage.toFixed(1)}%)`
                  : 'Classified Area'}
              </span>
            </div>
          </div>

          {selectedClass && (
            <div className="lulc-selected-banner" role="status">
              <strong>Filtered: {selectedClass.name}</strong> &mdash;{' '}
              <code>
                {selectedClass.hectares.toFixed(2)} ha ({selectedClass.percentage.toFixed(1)}%)
              </code>
            </div>
          )}

          {/* Compact Summary Indicators */}
          <div className="lulc-summary-grid">
            <div className="lulc-summary-item">
              <span className="lulc-summary-item__lbl">Combined Vegetation Cover</span>
              <strong className="lulc-summary-item__val">
                {vegSummary.ha.toFixed(1)} ha ({vegSummary.pct.toFixed(1)}%)
              </strong>
              <span className="lulc-summary-item__note">
                Includes {vegSummary.names.join(', ') || 'none'}; predicted cover, not NDVI or
                canopy health.
              </span>
            </div>

            <div className="lulc-summary-item">
              <span className="lulc-summary-item__lbl">Surface Water Cover</span>
              <strong className="lulc-summary-item__val">
                {waterSummary.ha.toFixed(1)} ha ({waterSummary.pct.toFixed(1)}%)
              </strong>
              <span className="lulc-summary-item__note">
                Predicted surface class; not groundwater or water storage capacity.
              </span>
            </div>

            <div className="lulc-summary-item">
              <span className="lulc-summary-item__lbl">Built-up Area</span>
              <strong className="lulc-summary-item__val">
                {builtupSummary.ha.toFixed(1)} ha ({builtupSummary.pct.toFixed(1)}%)
              </strong>
              <span className="lulc-summary-item__note">
                Not an official settlement boundary or population estimate.
              </span>
            </div>

            <div className="lulc-summary-item">
              <span className="lulc-summary-item__lbl">Dominant Land Cover</span>
              <strong className="lulc-summary-item__val">
                {dominantClass ? `${dominantClass.name} (${dominantClass.percentage.toFixed(1)}%)` : UNAVAILABLE_LABEL}
              </strong>
              <span className="lulc-summary-item__note">
                Classified: {classifiedHa.toFixed(2)} ha &bull; Analysis area:{' '}
                {boundaryHa !== null ? `${boundaryHa.toFixed(2)} ha` : UNAVAILABLE_LABEL}
              </span>
              <span className="lulc-summary-item__note">
                Valid coverage:{' '}
                {coveragePct !== null ? `${coveragePct.toFixed(2)}%` : UNAVAILABLE_LABEL}
                {nodataHa !== null ? ` • NoData/unclassified: ${nodataHa.toFixed(2)} ha` : ''}
              </span>
            </div>
          </div>

          {/* Interactive Category Statistics List */}
          <div className="lulc-class-list" role="list" aria-label="Land cover categories">
            {classes.map((cls) => {
              const isSelected = selectedClassId === cls.classId;
              const isDimmed = selectedClassId !== null && !isSelected;
              return (
                <button
                  key={cls.classId}
                  type="button"
                  role="listitem"
                  className={`lulc-class-row ${isSelected ? 'is-selected' : ''} ${
                    isDimmed ? 'is-dimmed' : ''
                  }`}
                  onClick={() => handleToggleClass(cls.classId)}
                  onMouseEnter={() => setHoveredClassId(cls.classId)}
                  onMouseLeave={() => setHoveredClassId(null)}
                >
                  <div className="lulc-class-row__top">
                    <span className="lulc-class-row__name">
                      <span
                        className="lulc-class-row__dot"
                        style={{ backgroundColor: cls.color }}
                        aria-hidden="true"
                      />
                      {cls.name}
                    </span>
                    <code className="lulc-class-row__vals">
                      {cls.hectares.toFixed(2)} ha ({cls.percentage.toFixed(1)}%)
                    </code>
                  </div>
                  <div className="lulc-class-row__track">
                    <div
                      className="lulc-class-row__fill"
                      style={{ width: `${Math.min(100, cls.percentage)}%`, backgroundColor: cls.color }}
                    />
                  </div>
                </button>
              );
            })}
          </div>
        </>
      )}

      {/* Expandable Scientific & Provenance Sections */}
      <details className="env-technical-details">
        <summary>
          <span>Understanding Land Cover &amp; calculation methodology</span>
          <ChevronDown size={15} aria-hidden="true" />
        </summary>
        <div className="env-technical-details__body">
          <p>
            <strong>Understanding Land Cover:</strong> Groups 10 m satellite pixels into broad
            surface categories. Click any chart slice or row to isolate that category on the map.
          </p>
          <p>
            <strong>How statistics are calculated:</strong> Areas are computed in{' '}
            <code>{lulcData?.area_crs || 'EPSG:6933'}</code> equal-area projection strictly inside
            the village polygon, excluding NoData/masked pixels. Class percentage equals{' '}
            <code>Class area / Total valid classified area &times; 100</code>.
          </p>
        </div>
      </details>

      <details className="env-technical-details">
        <summary>
          <span>Model information &amp; limitations</span>
          <ChevronDown size={15} aria-hidden="true" />
        </summary>
        <div className="env-technical-details__body">
          <div>
            <strong>Selected Model:</strong> {activeModelMeta.shortLabel} (<code>{activeModelMeta.model_id}</code>)
          </div>
          <div>
            <strong>Architecture:</strong> {activeModelMeta.architecture} &bull;{' '}
            <strong>Inputs:</strong> {activeModelMeta.features}{' '}
            {activeModelMeta.model_id === UNET_MODEL_ID ? 'input channels' : 'input features'}
          </div>
          <div>
            <strong>Training Reference:</strong> {activeModelMeta.training_reference}
          </div>
          {activeModelMeta.model_id === UNET_MODEL_ID ? (
            <>
              <div>
                <strong>Independent Evaluation (10 sites, Phase 6.4):</strong>{' '}
                Reference agreement accuracy <code>75.96%</code> &bull; Supported Macro F1{' '}
                <code>0.5133</code> &bull; Supported Mean IoU <code>0.3936</code>
              </div>
              <div>
                <strong>Monitoring Coverage:</strong> Inference completed across all 100 administrative villages (plus 18 legacy pilot sites with available inputs).
              </div>
              <div>
                <strong>Scientific Caveat:</strong> Metrics represent agreement with ESA WorldCover 2021 reference labels, not independently verified human ground truth.
              </div>
            </>
          ) : (
            <div>
              <strong>Validation Note:</strong> {activeModelMeta.limitations}
            </div>
          )}
          <div>
            <strong>Valid Prediction Coverage:</strong>{' '}
            {coveragePct !== null ? `${coveragePct.toFixed(2)}%` : UNAVAILABLE_LABEL} &bull;{' '}
            <strong>Area CRS:</strong> <code>{lulcData?.area_crs || 'EPSG:6933'}</code>
          </div>
          {boundaryNotice && <p>{boundaryNotice}</p>}
        </div>
      </details>
    </aside>
  );
}

export default LandCoverCompositionPanel;
