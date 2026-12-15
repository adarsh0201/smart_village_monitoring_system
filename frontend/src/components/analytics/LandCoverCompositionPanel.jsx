import React, { useMemo, useState } from 'react';
import { ChevronDown, RotateCcw } from 'lucide-react';
import { UNAVAILABLE_LABEL } from '../../utils/environmentAnalyticsHelpers';

const VEGETATION_CLASS_IDS = new Set([10, 20, 30, 40, 90]); // Tree Cover, Shrubland, Grassland, Cropland, Herbaceous Wetland
const WATER_CLASS_IDS = new Set([80]); // Permanent Water Bodies
const BUILTUP_CLASS_IDS = new Set([50]); // Built-up

export function LandCoverCompositionPanel({
  lulcData = null,
  selectedClassId = null,
  onSelectClassId = () => {},
  boundaryNotice = null,
}) {
  const [hoveredClassId, setHoveredClassId] = useState(null);

  const classes = useMemo(() => {
    if (!Array.isArray(lulcData?.breakdown)) return [];
    return [...lulcData.breakdown]
      .map((item) => ({
        classId: Number(item.class_id),
        name: item.name || `Class ${item.class_id}`,
        hectares: Number(item.area_hectares_exact ?? item.hectares ?? 0),
        percentage: Number(item.percentage ?? 0),
        color: item.color || '#2f6b4f',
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

      <div className="lulc-comp-disclaimer">
        Land cover estimates are generated from satellite data using machine learning. They are
        exploratory predictions, not official land-use records.
      </div>

      {classes.length === 0 ? (
        <div className="env-technical-details__body">
          Land cover composition statistics are {UNAVAILABLE_LABEL} for this village.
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
                Classification coverage:{' '}
                {coveragePct !== null ? `${coveragePct.toFixed(2)}%` : UNAVAILABLE_LABEL}
                {boundaryHa !== null ? ` of ${boundaryHa.toFixed(1)} ha mapped` : ''}
                {nodataHa !== null && nodataHa > 0 ? ` (${nodataHa.toFixed(2)} ha masked)` : ''}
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
          <span>About the prediction model &amp; limitations</span>
          <ChevronDown size={15} aria-hidden="true" />
        </summary>
        <div className="env-technical-details__body">
          <div>
            <strong>Model:</strong> <code>{lulcData?.model_type || 'hist_gb_9feat_v2'}</code>{' '}
            (HistGradientBoosting, 9-feature Sentinel-2 + Sentinel-1 + DEM/Slope stack, 10 m)
          </div>
          <div>
            <strong>Reference dataset:</strong> ESA WorldCover 2021 (2021 training reference, not
            confirmed 2026 ground truth)
          </div>
          <div>
            <strong>Classification coverage:</strong>{' '}
            {coveragePct !== null ? `${coveragePct.toFixed(2)}%` : UNAVAILABLE_LABEL}
          </div>
          {boundaryNotice && <p>{boundaryNotice}</p>}
        </div>
      </details>
    </aside>
  );
}

export default LandCoverCompositionPanel;
