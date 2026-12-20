import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Calendar,
  Download,
  GitCompare,
  Info,
  Maximize2,
  Minimize2,
  RotateCcw,
} from 'lucide-react';
import {
  GeoJSON,
  ImageOverlay,
  LayersControl,
  MapContainer,
  TileLayer,
  useMap,
  useMapEvents,
} from 'react-leaflet';
import L from 'leaflet';
import {
  compareVillageObservations,
  fetchComparisonMapOverlay,
  getComparisonExportUrl,
  getVillageObservations,
  probeComparisonPixel,
} from '../../services/observationComparisonApi';

function FitBoundsHelper({ geojson, bounds, resetTick }) {
  const map = useMap();
  useEffect(() => {
    if (geojson) {
      try {
        const layer = L.geoJSON(geojson);
        const b = layer.getBounds();
        if (b.isValid()) {
          map.fitBounds(b, { padding: [20, 20] });
          return;
        }
      } catch {
        // fallback to overlay bounds
      }
    }
    if (bounds && bounds.length === 2) {
      map.fitBounds(bounds, { padding: [20, 20] });
    }
  }, [map, geojson, bounds, resetTick]);
  return null;
}

function MapClickProbeHandler({ enabled, onPick }) {
  useMapEvents({
    click(e) {
      if (enabled && e?.latlng) {
        onPick(e.latlng.lat, e.latlng.lng);
      }
    },
  });
  return null;
}

function DonutDistributionChart({
  title,
  distribution,
  excludedAreaHa,
  increaseColor,
  activeHighlight,
  onSelectCategory,
}) {
  const [hovered, setHovered] = useState(null);
  if (!distribution) return null;

  const segments = [
    {
      key: 'increased',
      label: 'Increased',
      pct: distribution.increased?.pct || 0,
      areaHa: distribution.increased?.area_ha || 0,
      color: increaseColor,
      def: `Delta > +${distribution.tolerance}`,
    },
    {
      key: 'relatively_stable',
      label: 'Relatively stable',
      pct: distribution.relatively_stable?.pct || 0,
      areaHa: distribution.relatively_stable?.area_ha || 0,
      color: '#9ca3af',
      def: `|Delta| <= ${distribution.tolerance}`,
    },
    {
      key: 'decreased',
      label: 'Decreased',
      pct: distribution.decreased?.pct || 0,
      areaHa: distribution.decreased?.area_ha || 0,
      color: '#d97706',
      def: `Delta < -${distribution.tolerance}`,
    },
  ];

  const radius = 56;
  const circumference = 2 * Math.PI * radius;
  let offsetAcc = 0;

  return (
    <div className="card" style={{ marginBottom: 0 }}>
      <div className="card-header">
        <div className="card-title-group">
          <h3 className="card-title">{title}</h3>
          <p className="card-subtitle">Click a slice to highlight on the difference map</p>
        </div>
        {activeHighlight && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => onSelectCategory('')}
          >
            Clear Highlight
          </button>
        )}
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '20px' }}>
        <div style={{ position: 'relative', width: 150, height: 150, flexShrink: 0 }}>
          <svg viewBox="0 0 150 150" width="150" height="150" role="img" aria-label={title}>
            <g transform="rotate(-90 75 75)">
              {segments.map((seg) => {
                const dash = (seg.pct / 100) * circumference;
                const el = (
                  <circle
                    key={seg.key}
                    cx="75"
                    cy="75"
                    r={radius}
                    fill="transparent"
                    stroke={seg.color}
                    strokeWidth={activeHighlight === seg.key ? 26 : 22}
                    strokeDasharray={`${dash} ${circumference}`}
                    strokeDashoffset={-offsetAcc}
                    style={{
                      cursor: 'pointer',
                      opacity: activeHighlight && activeHighlight !== seg.key ? 0.4 : 1,
                      transition: 'opacity 0.2s, stroke-width 0.2s',
                    }}
                    onMouseEnter={() => setHovered(seg)}
                    onMouseLeave={() => setHovered(null)}
                    onClick={() => onSelectCategory(activeHighlight === seg.key ? '' : seg.key)}
                  />
                );
                offsetAcc += dash;
                return el;
              })}
            </g>
            <text x="75" y="72" textAnchor="middle" fontSize="14" fontWeight="700" fill="#1b4d3e">
              {hovered ? `${hovered.pct.toFixed(1)}%` : '100%'}
            </text>
            <text x="75" y="90" textAnchor="middle" fontSize="10" fill="#6b7280">
              {hovered ? hovered.label : 'Comparable'}
            </text>
          </svg>
        </div>

        <div style={{ flex: 1, minWidth: 180, display: 'grid', gap: '8px', fontSize: '12.5px' }}>
          {segments.map((seg) => (
            <button
              key={seg.key}
              type="button"
              onClick={() => onSelectCategory(activeHighlight === seg.key ? '' : seg.key)}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: '6px 8px',
                borderRadius: '6px',
                border: activeHighlight === seg.key ? `1px solid ${seg.color}` : '1px solid var(--color-border-light)',
                background: activeHighlight === seg.key ? 'var(--color-surface-muted)' : 'transparent',
                cursor: 'pointer',
                textAlign: 'left',
              }}
              title={`${seg.label}: ${seg.pct.toFixed(2)}% (${seg.areaHa} ha) — ${seg.def}`}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                <span style={{ width: 10, height: 10, borderRadius: 2, background: seg.color }} />
                <strong>{seg.label}</strong>
              </span>
              <span>
                <strong>{seg.pct.toFixed(1)}%</strong> ({seg.areaHa} ha)
              </span>
            </button>
          ))}
          <div style={{ fontSize: '11.5px', color: 'var(--color-text-muted)', paddingTop: 2 }}>
            Excluded / invalid area (not in denominator): <strong>{excludedAreaHa ?? 0} ha</strong>
          </div>
        </div>
      </div>
    </div>
  );
}

function TemporalTrendChart({ series }) {
  const [showMedian, setShowMedian] = useState(false);
  const [hoveredIdx, setHoveredIdx] = useState(null);

  if (!Array.isArray(series) || series.length === 0) return null;

  const width = 680;
  const height = 230;
  const padL = 48;
  const padR = 24;
  const padT = 20;
  const padB = 42;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const yMin = -0.6;
  const yMax = 0.9;
  const toX = (i) => (series.length === 1 ? padL + plotW / 2 : padL + (i / (series.length - 1)) * plotW);
  const toY = (v) => padT + ((yMax - Math.max(yMin, Math.min(yMax, v))) / (yMax - yMin)) * plotH;

  const buildPath = (field) => {
    let d = '';
    let penDown = false;
    series.forEach((pt, idx) => {
      const val = pt[field];
      if (pt.analysis_ready && val !== null && val !== undefined) {
        const x = toX(idx).toFixed(1);
        const y = toY(val).toFixed(1);
        d += penDown ? ` L ${x} ${y}` : `M ${x} ${y}`;
        penDown = true;
      } else {
        penDown = false; // gap for unavailable observation
      }
    });
    return d;
  };

  const ndviField = showMedian ? 'median_ndvi' : 'mean_ndvi';
  const ndwiField = showMedian ? 'median_ndwi' : 'mean_ndwi';
  const readyCount = series.filter((s) => s.analysis_ready).length;

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title-group">
          <h3 className="card-title">Environmental Indices Over Time</h3>
          <p className="card-subtitle">
            Measured observations only (gaps represent unavailable dates; no interpolation)
          </p>
        </div>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '12.5px', cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={showMedian}
            onChange={(e) => setShowMedian(e.target.checked)}
          />
          Show Median instead of Mean
        </label>
      </div>

      {readyCount <= 2 && (
        <div className="alert-banner alert-info" style={{ marginBottom: 12, fontSize: '12px' }}>
          <Info size={16} style={{ flexShrink: 0 }} />
          <span>
            Only {readyCount} measured observations are available in this range. Two points show the measured difference between dates and do not establish a continuous long-term trend.
          </span>
        </div>
      )}

      <div style={{ overflowX: 'auto' }}>
        <svg viewBox={`0 0 ${width} ${height}`} style={{ width: '100%', maxWidth: width, height: 'auto' }}>
          {[-0.4, 0.0, 0.4, 0.8].map((tick) => {
            const y = toY(tick);
            return (
              <g key={tick}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#e5e7eb" strokeDasharray={tick === 0 ? '' : '3 3'} />
                <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="10" fill="#6b7280">
                  {tick.toFixed(1)}
                </text>
              </g>
            );
          })}

          <path d={buildPath(ndviField)} fill="none" stroke="#1b4d3e" strokeWidth="2.5" />
          <path d={buildPath(ndwiField)} fill="none" stroke="#0369a1" strokeWidth="2.5" />

          {series.map((pt, idx) => {
            const x = toX(idx);
            const yNdvi = pt[ndviField] != null ? toY(pt[ndviField]) : null;
            const yNdwi = pt[ndwiField] != null ? toY(pt[ndwiField]) : null;
            const isHighlighted = pt.is_from || pt.is_to;
            return (
              <g
                key={pt.observation_id}
                onMouseEnter={() => setHoveredIdx(idx)}
                onMouseLeave={() => setHoveredIdx(null)}
                style={{ cursor: 'pointer' }}
              >
                <text x={x} y={height - 14} textAnchor="middle" fontSize="10" fontWeight={isHighlighted ? '700' : '400'} fill={isHighlighted ? '#1b4d3e' : '#6b7280'}>
                  {pt.display_date}
                </text>
                {yNdvi !== null && (
                  <circle cx={x} cy={yNdvi} r={isHighlighted ? 5.5 : 4} fill="#1b4d3e" stroke="#fff" strokeWidth="1.5" />
                )}
                {yNdwi !== null && (
                  <circle cx={x} cy={yNdwi} r={isHighlighted ? 5.5 : 4} fill="#0369a1" stroke="#fff" strokeWidth="1.5" />
                )}
              </g>
            );
          })}
        </svg>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginTop: 8, fontSize: '12px' }}>
        <div style={{ display: 'flex', gap: 16 }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span style={{ width: 12, height: 3, background: '#1b4d3e' }} /> {showMedian ? 'Median' : 'Mean'} NDVI
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span style={{ width: 12, height: 3, background: '#0369a1' }} /> {showMedian ? 'Median' : 'Mean'} NDWI
          </span>
        </div>
        {hoveredIdx !== null && series[hoveredIdx] && (
          <div style={{ color: 'var(--color-text-secondary)' }}>
            <strong>{series[hoveredIdx].display_date}</strong> ({series[hoveredIdx].scene_id}) &bull;{' '}
            NDVI: <strong>{series[hoveredIdx][ndviField] ?? 'Unavailable'}</strong> &bull;{' '}
            NDWI: <strong>{series[hoveredIdx][ndwiField] ?? 'Unavailable'}</strong> &bull;{' '}
            Valid Coverage: <strong>{series[hoveredIdx].valid_coverage_pct}%</strong>
          </div>
        )}
      </div>
    </div>
  );
}

export function SatelliteObservationComparison({ village, onNavigateToSatellite }) {
  const villageId = village?.id;
  const [inventoryState, setInventoryState] = useState({ status: 'idle', data: null, error: null });
  const [fromObsId, setFromObsId] = useState('');
  const [toObsId, setToObsId] = useState('');
  const [comparisonState, setComparisonState] = useState({ status: 'idle', data: null, error: null });

  const [mapIndex, setMapIndex] = useState('ndvi');
  const [mapMode, setMapMode] = useState('difference');
  const [opacity, setOpacity] = useState(0.85);
  const [highlightCat, setHighlightCat] = useState('');
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [resetTick, setResetTick] = useState(0);
  const [overlay, setOverlay] = useState({ url: null, bounds: null });
  const overlayRef = useRef(null);
  const [probeResult, setProbeResult] = useState(null);

  // Reset safely when village changes and fetch observation inventory
  useEffect(() => {
    if (!villageId) return undefined;
    const controller = new AbortController();
    setInventoryState({ status: 'loading', data: null, error: null });
    setComparisonState({ status: 'idle', data: null, error: null });
    setFromObsId('');
    setToObsId('');
    setProbeResult(null);
    setHighlightCat('');

    getVillageObservations(villageId, { signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted) return;
        setInventoryState({ status: 'success', data: res, error: null });
        const ready = (res.observations || []).filter((o) => o.analysis_ready);
        if (ready.length >= 2) {
          setFromObsId(ready[0].observation_id);
          setToObsId(ready[ready.length - 1].observation_id);
        } else if (ready.length === 1) {
          setFromObsId(ready[0].observation_id);
        }
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setInventoryState({
          status: 'error',
          data: null,
          error: err?.response?.data?.error || 'Unable to load satellite observations.',
        });
      });

    return () => controller.abort();
  }, [villageId]);

  const observations = useMemo(() => inventoryState.data?.observations || [], [inventoryState.data]);
  const fromObs = useMemo(() => observations.find((o) => o.observation_id === fromObsId) || null, [observations, fromObsId]);
  const toObs = useMemo(() => observations.find((o) => o.observation_id === toObsId) || null, [observations, toObsId]);

  const selectionError = useMemo(() => {
    if (!fromObs || !toObs) return null;
    if (fromObs.observation_id === toObs.observation_id) return 'From Date and To Date must be different observations.';
    if (fromObs.acquisition_date >= toObs.acquisition_date) return 'From Date must precede To Date.';
    if (!fromObs.analysis_ready || !toObs.analysis_ready) return 'Both selected observations must have locally available rasters.';
    return null;
  }, [fromObs, toObs]);

  const selectedDaysBetween = useMemo(() => {
    if (!fromObs || !toObs || selectionError) return null;
    const ms = new Date(toObs.acquisition_date) - new Date(fromObs.acquisition_date);
    return Math.round(ms / (1000 * 60 * 60 * 24));
  }, [fromObs, toObs, selectionError]);

  const handleRunComparison = (fId = fromObsId, tId = toObsId) => {
    if (!villageId || !fId || !tId || selectionError) return;
    setComparisonState({ status: 'loading', data: null, error: null });
    setProbeResult(null);
    compareVillageObservations(villageId, fId, tId)
      .then((res) => {
        setComparisonState({ status: 'success', data: res, error: null });
      })
      .catch((err) => {
        setComparisonState({
          status: 'error',
          data: null,
          error: err?.response?.data?.error || 'Unable to compute observation comparison.',
        });
      });
  };

  // Auto-run comparison when valid default pair is ready
  useEffect(() => {
    if (villageId && fromObsId && toObsId && !selectionError && comparisonState.status === 'idle') {
      handleRunComparison(fromObsId, toObsId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [villageId, fromObsId, toObsId, selectionError]);

  // Fetch map PNG overlay when comparison succeeds or map controls change
  useEffect(() => {
    if (comparisonState.status !== 'success' || !comparisonState.data) {
      if (overlayRef.current) {
        URL.revokeObjectURL(overlayRef.current);
        overlayRef.current = null;
      }
      setOverlay({ url: null, bounds: null });
      return undefined;
    }
    const controller = new AbortController();
    fetchComparisonMapOverlay(
      villageId,
      {
        fromObs: comparisonState.data.from_observation.observation_id,
        toObs: comparisonState.data.to_observation.observation_id,
        index: mapIndex,
        mode: mapMode,
        opacity,
        highlight: mapMode === 'difference' ? highlightCat : '',
      },
      { signal: controller.signal }
    )
      .then((res) => {
        if (controller.signal.aborted) {
          URL.revokeObjectURL(res.objectUrl);
          return;
        }
        if (overlayRef.current) URL.revokeObjectURL(overlayRef.current);
        overlayRef.current = res.objectUrl;
        setOverlay({ url: res.objectUrl, bounds: res.bounds });
      })
      .catch(() => {
        if (!controller.signal.aborted) setOverlay({ url: null, bounds: null });
      });
    return () => controller.abort();
  }, [comparisonState.status, comparisonState.data, villageId, mapIndex, mapMode, opacity, highlightCat]);

  const handleMapClick = (lat, lon) => {
    if (comparisonState.status !== 'success' || !comparisonState.data) return;
    probeComparisonPixel(villageId, {
      fromObs: comparisonState.data.from_observation.observation_id,
      toObs: comparisonState.data.to_observation.observation_id,
      index: mapIndex,
      lat,
      lon,
    })
      .then(setProbeResult)
      .catch(() => setProbeResult(null));
  };

  const comp = comparisonState.data;
  const ndviData = comp?.indices?.ndvi;
  const ndwiData = comp?.indices?.ndwi;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', marginTop: '8px' }}>
      {/* 1. Heading & 2. Village Info */}
      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">
              <GitCompare size={18} style={{ color: 'var(--color-primary)' }} />
              Satellite Observation Comparison
            </h2>
            <p className="card-subtitle">
              Compare available satellite observations to understand how vegetation and water-sensitive environmental indicators vary over time.
            </p>
          </div>
          {village && (
            <span className="badge badge-green">
              {village.name} &bull; {village.district}, {village.state}
            </span>
          )}
        </div>

        {/* 3. From & To Date Selectors + 4. Compare Observations Action */}
        {inventoryState.status === 'loading' && (
          <div style={{ fontSize: '13px', color: 'var(--color-text-secondary)' }}>
            Loading available Sentinel-2 observations for {village?.name || 'selected village'}...
          </div>
        )}

        {inventoryState.status === 'error' && (
          <div className="alert-banner alert-warning" style={{ marginBottom: 0 }}>
            <AlertTriangle size={16} />
            <span style={{ fontSize: '12.5px' }}>{inventoryState.error}</span>
          </div>
        )}

        {inventoryState.status === 'success' && (
          <>
            {!inventoryState.data?.comparable ? (
              <div className="alert-banner alert-info" style={{ marginBottom: 0 }}>
                <Info size={16} />
                <div style={{ fontSize: '12.5px' }}>
                  At least two locally available Sentinel-2 observations are required for {village?.name}. Currently {inventoryState.data?.analysis_ready_count || 0} analysis-ready observation(s) found.
                  {onNavigateToSatellite && (
                    <button type="button" className="btn btn-secondary btn-sm" style={{ marginLeft: 10 }} onClick={onNavigateToSatellite}>
                      View Satellite Imagery <ArrowRight size={12} />
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', alignItems: 'end' }}>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label" htmlFor="obs-from-select">From Date (Baseline Observation)</label>
                  <select
                    id="obs-from-select"
                    className="form-select"
                    value={fromObsId}
                    onChange={(e) => {
                      setFromObsId(e.target.value);
                      setComparisonState({ status: 'idle', data: null, error: null });
                    }}
                  >
                    {observations.map((o) => (
                      <option key={o.observation_id} value={o.observation_id} disabled={!o.analysis_ready}>
                        {o.display_date} — {o.source_label} {o.analysis_ready ? '' : '(Metadata only — unavailable)'}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label" htmlFor="obs-to-select">To Date (Comparative Observation)</label>
                  <select
                    id="obs-to-select"
                    className="form-select"
                    value={toObsId}
                    onChange={(e) => {
                      setToObsId(e.target.value);
                      setComparisonState({ status: 'idle', data: null, error: null });
                    }}
                  >
                    {observations.map((o) => (
                      <option key={o.observation_id} value={o.observation_id} disabled={!o.analysis_ready}>
                        {o.display_date} — {o.source_label} {o.analysis_ready ? '' : '(Metadata only — unavailable)'}
                      </option>
                    ))}
                  </select>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={Boolean(selectionError) || comparisonState.status === 'loading'}
                    onClick={() => handleRunComparison(fromObsId, toObsId)}
                  >
                    <GitCompare size={15} />
                    {comparisonState.status === 'loading' ? 'Comparing...' : 'Compare Observations'}
                  </button>
                  {selectedDaysBetween !== null && (
                    <span className="badge badge-gray">
                      <Calendar size={12} /> {selectedDaysBetween} days apart
                    </span>
                  )}
                </div>
              </div>
            )}

            {selectionError && (
              <div className="alert-banner alert-warning" style={{ marginTop: 12, marginBottom: 0, fontSize: '12.5px' }}>
                <AlertTriangle size={16} />
                <span>{selectionError}</span>
              </div>
            )}

            {fromObs && toObs && !selectionError && (
              <details style={{ marginTop: '12px', fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                <summary style={{ cursor: 'pointer', fontWeight: 600, color: 'var(--color-primary)' }}>
                  Satellite observation details
                </summary>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '16px', marginTop: '8px' }}>
                  <span>
                    <strong>From Observation:</strong> {fromObs.scene_id} ({fromObs.season_label})
                    {fromObs.cloud_cover_pct !== null ? ` • Scene Cloud Coverage: ${fromObs.cloud_cover_pct}%` : ''}
                  </span>
                  <span>
                    <strong>To Observation:</strong> {toObs.scene_id} ({toObs.season_label})
                    {toObs.cloud_cover_pct !== null ? ` • Scene Cloud Coverage: ${toObs.cloud_cover_pct}%` : ''}
                  </span>
                </div>
              </details>
            )}
          </>
        )}
      </div>

      {comparisonState.status === 'error' && (
        <div className="alert-banner alert-warning" style={{ marginBottom: 0 }}>
          <AlertTriangle size={16} />
          <span style={{ fontSize: '12.5px' }}>{comparisonState.error}</span>
        </div>
      )}

      {comp && (
        <>
          {/* 5. Coverage & Seasonal Warnings */}
          {(comp.different_seasons || comp.insufficient_coverage) && (
            <div className="alert-banner alert-warning" style={{ marginBottom: 0, alignItems: 'flex-start' }}>
              <AlertTriangle size={17} style={{ flexShrink: 0, marginTop: 2 }} />
              <div style={{ fontSize: '12.5px', lineHeight: 1.5 }}>
                {comp.different_seasons && (
                  <div>
                    <strong>Different Seasons Compared:</strong> {comp.from_observation.season_label} vs {comp.to_observation.season_label}. Differences may reflect normal seasonal crop growth or harvest cycles.
                  </div>
                )}
                {comp.insufficient_coverage && (
                  <div>
                    <strong>Incomplete Spatial Coverage:</strong> Comparable valid pixels cover {ndviData?.statistics?.common_valid_pct}% of the boundary (below 90%). Clouded or masked areas are excluded.
                  </div>
                )}
              </div>
            </div>
          )}

          {/* 6. Four Numerical Summary Cards */}
          <div className="kpi-grid" style={{ marginBottom: 0 }}>
            <div className="card" style={{ padding: '14px 16px', marginBottom: 0 }}>
              <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>Vegetation Change (Mean ΔNDVI)</div>
              <div style={{ fontSize: '22px', fontWeight: 700, color: '#1b4d3e', marginTop: 4 }}>
                {ndviData?.statistics?.mean_difference != null ? `${ndviData.statistics.mean_difference > 0 ? '+' : ''}${ndviData.statistics.mean_difference.toFixed(3)}` : 'N/A'}
              </div>
              <div style={{ fontSize: '11.5px', color: 'var(--color-text-muted)', marginTop: 2 }}>
                {ndviData?.statistics?.baseline_mean?.toFixed(3)} &rarr; {ndviData?.statistics?.comparative_mean?.toFixed(3)}
              </div>
            </div>

            <div className="card" style={{ padding: '14px 16px', marginBottom: 0 }}>
              <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>Water Index Change (Mean ΔNDWI)</div>
              <div style={{ fontSize: '22px', fontWeight: 700, color: '#0369a1', marginTop: 4 }}>
                {ndwiData?.statistics?.mean_difference != null ? `${ndwiData.statistics.mean_difference > 0 ? '+' : ''}${ndwiData.statistics.mean_difference.toFixed(3)}` : 'N/A'}
              </div>
              <div style={{ fontSize: '11.5px', color: 'var(--color-text-muted)', marginTop: 2 }}>
                {ndwiData?.statistics?.baseline_mean?.toFixed(3)} &rarr; {ndwiData?.statistics?.comparative_mean?.toFixed(3)}
              </div>
            </div>

            <div className="card" style={{ padding: '14px 16px', marginBottom: 0 }}>
              <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>Comparable Valid Area</div>
              <div style={{ fontSize: '22px', fontWeight: 700, color: 'var(--color-text-primary)', marginTop: 4 }}>
                {ndviData?.statistics?.common_valid_area_ha} ha
              </div>
              <div style={{ fontSize: '11.5px', color: 'var(--color-text-muted)', marginTop: 2 }}>
                {ndviData?.statistics?.common_valid_pct}% of {ndviData?.statistics?.aoi_area_ha} ha boundary
              </div>
            </div>

            <div className="card" style={{ padding: '14px 16px', marginBottom: 0 }}>
              <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>Observation Span</div>
              <div style={{ fontSize: '22px', fontWeight: 700, color: 'var(--color-text-primary)', marginTop: 4 }}>
                {comp.days_between} days
              </div>
              <div style={{ fontSize: '11.5px', color: 'var(--color-text-muted)', marginTop: 2 }}>
                {comp.from_observation.display_date} &rarr; {comp.to_observation.display_date}
              </div>
            </div>
          </div>

          {/* 7. 65:35 Map-First Analytical Workspace */}
          <div className="gd-cd-map-grid">
            {/* Left (65%): Interactive Spatial Comparison Map */}
            <div
              className="card"
              style={{
                marginBottom: 0,
                ...(isFullscreen ? { position: 'fixed', inset: 16, zIndex: 1200, overflowY: 'auto' } : {}),
              }}
            >
              <div className="card-header">
                <div className="card-title-group">
                  <h3 className="card-title">
                    {mapIndex === 'ndvi' ? 'Vegetation (NDVI)' : 'Water Index (NDWI)'} &mdash; {mapMode.charAt(0).toUpperCase() + mapMode.slice(1)}
                  </h3>
                  <p className="card-subtitle">Click anywhere inside the boundary to inspect pixel values</p>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
                  <div style={{ display: 'inline-flex', gap: 4 }}>
                    {[
                      { id: 'ndvi', label: 'Vegetation (NDVI)' },
                      { id: 'ndwi', label: 'Water Index (NDWI)' },
                    ].map((idx) => (
                      <button
                        key={idx.id}
                        type="button"
                        className={`btn btn-sm ${mapIndex === idx.id ? 'btn-primary' : 'btn-outline'}`}
                        onClick={() => setMapIndex(idx.id)}
                      >
                        {idx.label}
                      </button>
                    ))}
                  </div>
                  <div style={{ display: 'inline-flex', gap: 4 }}>
                    {[
                      { id: 'before', label: 'Before' },
                      { id: 'after', label: 'After' },
                      { id: 'difference', label: 'Difference' },
                    ].map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        className={`btn btn-sm ${mapMode === m.id ? 'btn-primary' : 'btn-outline'}`}
                        onClick={() => setMapMode(m.id)}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>
                  <label style={{ fontSize: '12px', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                    Opacity
                    <input type="range" min="0.2" max="1" step="0.05" value={opacity} onChange={(e) => setOpacity(Number(e.target.value))} />
                  </label>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => setResetTick((t) => t + 1)} title="Recenter map" aria-label="Recenter map">
                    <RotateCcw size={13} />
                  </button>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => setIsFullscreen((f) => !f)} title="Toggle fullscreen" aria-label="Toggle fullscreen">
                    {isFullscreen ? <Minimize2 size={13} /> : <Maximize2 size={13} />}
                  </button>
                </div>
              </div>

              <div style={{ height: isFullscreen ? '560px' : '480px', borderRadius: '8px', overflow: 'hidden', border: '1px solid var(--color-border)' }}>
                <MapContainer center={[25.5, 78.0]} zoom={12} style={{ width: '100%', height: '100%' }}>
                  <LayersControl position="topright">
                    <LayersControl.BaseLayer checked name="Esri World Imagery">
                      <TileLayer
                        url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
                        attribution="Tiles &copy; Esri"
                      />
                    </LayersControl.BaseLayer>
                    <LayersControl.BaseLayer name="OpenStreetMap">
                      <TileLayer
                        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                        attribution="&copy; OpenStreetMap contributors"
                      />
                    </LayersControl.BaseLayer>
                  </LayersControl>
                  <FitBoundsHelper geojson={village?.boundary || null} bounds={overlay.bounds} resetTick={resetTick} />
                  <MapClickProbeHandler enabled={true} onPick={handleMapClick} />
                  {village?.boundary && (
                    <GeoJSON
                      key={`bnd-${village.id}`}
                      data={village.boundary}
                      style={{ color: '#bef264', weight: 2, fillOpacity: 0 }}
                    />
                  )}
                  {overlay.url && overlay.bounds && (
                    <ImageOverlay url={overlay.url} bounds={overlay.bounds} opacity={1} />
                  )}
                </MapContainer>
              </div>

              {/* Map Legend & Pixel Probe */}
              <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginTop: 10, fontSize: '12px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span>{mapMode === 'difference' ? (mapIndex === 'ndvi' ? '-0.70' : '-0.50') : (mapIndex === 'ndvi' ? '-0.20' : '-0.60')}</span>
                  <div
                    style={{
                      width: 160,
                      height: 10,
                      borderRadius: 4,
                      background:
                        mapMode === 'difference'
                          ? `linear-gradient(90deg, ${mapIndex === 'ndvi' ? '#b45309' : '#c2410c'}, #f5f5f4, ${mapIndex === 'ndvi' ? '#15803d' : '#0369a1'})`
                          : `linear-gradient(90deg, #d97706, #f5f5f4, ${mapIndex === 'ndvi' ? '#15803d' : '#0369a1'})`,
                    }}
                  />
                  <span>{mapMode === 'difference' ? (mapIndex === 'ndvi' ? '+0.70' : '+0.50') : (mapIndex === 'ndvi' ? '+0.85' : '+0.60')}</span>
                </div>

                {probeResult ? (
                  <div style={{ background: 'var(--color-surface-muted)', padding: '6px 10px', borderRadius: 6, border: '1px solid var(--color-border-light)' }}>
                    <strong>Pixel ({probeResult.latitude}, {probeResult.longitude}):</strong>{' '}
                    From: <strong>{probeResult.baseline_value ?? 'N/A'}</strong> &rarr; To: <strong>{probeResult.comparative_value ?? 'N/A'}</strong> &bull;{' '}
                    Diff: <strong>{probeResult.difference ?? 'N/A'}</strong> ({probeResult.change_category})
                  </div>
                ) : (
                  <span style={{ color: 'var(--color-text-muted)' }}>Click on the map to inspect a pixel.</span>
                )}
              </div>
            </div>

            {/* Right (35%): Insights, Active Distribution Donut & Understanding the Changes */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
              <DonutDistributionChart
                title={mapIndex === 'ndvi' ? 'Vegetation Index Change (NDVI)' : 'Water Index Change (NDWI)'}
                distribution={mapIndex === 'ndvi' ? ndviData?.distribution : ndwiData?.distribution}
                excludedAreaHa={mapIndex === 'ndvi' ? ndviData?.statistics?.excluded_area_ha : ndwiData?.statistics?.excluded_area_ha}
                increaseColor={mapIndex === 'ndvi' ? '#1b4d3e' : '#0369a1'}
                activeHighlight={highlightCat}
                onSelectCategory={(cat) => {
                  setMapMode('difference');
                  setHighlightCat(cat);
                }}
              />

              <div className="card" style={{ marginBottom: 0 }}>
                <div className="card-header">
                  <div className="card-title-group">
                    <h3 className="card-title">Understanding the Changes</h3>
                  </div>
                </div>
                <p style={{ margin: '0 0 10px', fontSize: '13px', lineHeight: 1.6, color: 'var(--color-text-primary)' }}>
                  {comp.summary?.summary_text}
                </p>
                <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.5 }}>
                  {(comp.summary?.caveats || []).map((c, idx) => (
                    <li key={idx}>{c}</li>
                  ))}
                </ul>
              </div>
            </div>
          </div>

          {/* Secondary Indicator Distribution */}
          <DonutDistributionChart
            title={mapIndex === 'ndvi' ? 'Water Index Change (NDWI)' : 'Vegetation Index Change (NDVI)'}
            distribution={mapIndex === 'ndvi' ? ndwiData?.distribution : ndviData?.distribution}
            excludedAreaHa={mapIndex === 'ndvi' ? ndwiData?.statistics?.excluded_area_ha : ndviData?.statistics?.excluded_area_ha}
            increaseColor={mapIndex === 'ndvi' ? '#0369a1' : '#1b4d3e'}
            activeHighlight=""
            onSelectCategory={(cat) => {
              setMapIndex(mapIndex === 'ndvi' ? 'ndwi' : 'ndvi');
              setMapMode('difference');
              setHighlightCat(cat);
            }}
          />

          {/* 9. Environmental Indices Over Time Graph */}
          <TemporalTrendChart series={comp.temporal_trend} />

          {/* 10. Detailed Numerical Comparison Table */}
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="card-header">
              <div className="card-title-group">
                <h3 className="card-title">Detailed Numerical Comparison</h3>
                <p className="card-subtitle">Computed strictly over the same common valid pixel intersection ({ndviData?.statistics?.common_valid_pixels?.toLocaleString()} pixels)</p>
              </div>
            </div>
            <div className="table-responsive">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Index</th>
                    <th>From Mean / Median</th>
                    <th>To Mean / Median</th>
                    <th>Mean Diff</th>
                    <th>Median Pixel Diff</th>
                    <th>Std Dev</th>
                    <th>Min / Max</th>
                    <th>P25 / P75</th>
                  </tr>
                </thead>
                <tbody>
                  {['ndvi', 'ndwi'].map((k) => {
                    const s = comp.indices[k].statistics;
                    return (
                      <tr key={k}>
                        <td><strong>{k.toUpperCase()}</strong></td>
                        <td>{s.baseline_mean ?? '—'} / {s.baseline_median ?? '—'}</td>
                        <td>{s.comparative_mean ?? '—'} / {s.comparative_median ?? '—'}</td>
                        <td><strong>{s.mean_difference ?? '—'}</strong></td>
                        <td>{s.median_difference ?? '—'}</td>
                        <td>{s.std_dev ?? '—'}</td>
                        <td>{s.min ?? '—'} / {s.max ?? '—'}</td>
                        <td>{s.p25 ?? '—'} / {s.p75 ?? '—'}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* 12. Expandable Methodology & Formulas + 13. Download Comparison Report */}
          <div className="card" style={{ marginBottom: 0 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
              <details style={{ flex: 1, minWidth: 260 }}>
                <summary style={{ cursor: 'pointer', fontWeight: 600, fontSize: '13.5px', color: 'var(--color-primary)' }}>
                  How is this calculated?
                </summary>
                <div style={{ marginTop: 10, fontSize: '12.5px', color: 'var(--color-text-secondary)', lineHeight: 1.6, display: 'grid', gap: 4 }}>
                  <div><strong>NDVI:</strong> <code>{comp.methodology.ndvi_formula}</code></div>
                  <div><strong>NDWI:</strong> <code>{comp.methodology.ndwi_formula}</code></div>
                  <div><strong>Difference:</strong> <code>{comp.methodology.difference_formula}</code></div>
                  <div><strong>Area Projection:</strong> <code>{comp.methodology.area_projection}</code> (equal-area)</div>
                  <div><strong>Descriptive Change Tolerance:</strong> &plusmn;{comp.methodology.change_tolerance} (descriptive category only, not a significance test)</div>
                  <div><strong>Pixel Masking:</strong> {comp.methodology.common_pixel_mask}</div>
                </div>
              </details>

              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <a
                  className="btn btn-secondary btn-sm"
                  href={getComparisonExportUrl(villageId, comp.from_observation.observation_id, comp.to_observation.observation_id, 'csv')}
                  download
                >
                  <Download size={14} /> Download CSV Report
                </a>
                <a
                  className="btn btn-outline btn-sm"
                  href={getComparisonExportUrl(villageId, comp.from_observation.observation_id, comp.to_observation.observation_id, 'json')}
                  download
                >
                  <Download size={14} /> Download JSON
                </a>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export default SatelliteObservationComparison;
