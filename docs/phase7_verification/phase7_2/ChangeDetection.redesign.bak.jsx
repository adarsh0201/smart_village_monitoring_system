import React, { useEffect, useMemo, useRef, useState } from 'react';
import { GeoJSON, ImageOverlay, MapContainer, ScaleControl, TileLayer } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import { ArrowRight, ChevronDown, Compass, RefreshCw, RotateCcw } from 'lucide-react';
import { fetchVillageEnvironmentRaster } from '../../services/api';
import {
  downloadPhase4VillagesCsv,
  getPhase4RegionalReport,
  getPhase4ReportMetadata,
  getVillagePhase4Report,
  getVillagePhase4Summary,
  normalizePhase4ApiError,
  parsePhase4VillageCsv,
} from '../../services/phase4Api';
import {
  buildAvailableDatesForVillage,
  pickPresetDates,
  summarizePlainLanguageChange,
} from '../../utils/changeDetectionUiHelpers';
import { getGeoJsonBounds } from '../../utils/environmentAnalyticsHelpers';
import { normalizeComparisonRow } from '../../utils/phase4ComparisonHelpers';
import { selectCurrentVillageReport } from '../../utils/phase4ReportPresentation';
import ConfidenceBadge from './ConfidenceBadge';
import DateRangePicker from './DateRangePicker';
import DetailsAccordion from './DetailsAccordion';
import MapLayerSwitcher from './MapLayerSwitcher';
import Phase4DeltaMap from './Phase4DeltaMap';
import Phase4DownloadsPanel from './Phase4DownloadsPanel';
import Phase4VillageComparisonTable from './Phase4VillageComparisonTable';
import StatTile from './StatTile';

export function ChangeDetection({
  villages = [],
  selectedVillage = null,
  onSelectVillage = () => { },
  scenes = [],
  onNavigateToReports = null,
}) {
  const targetVillageId = selectedVillage?.id ?? (villages[0]?.id ?? '');
  const activeVillageObj =
    villages.find((v) => String(v.id) === String(targetVillageId)) || villages[0] || null;

  const [activeTab, setActiveTab] = useState('explore'); // 'explore' | 'comparison' | 'reports'
  const [activeLayer, setActiveLayer] = useState('delta_ndvi');
  const [viewMode, setViewMode] = useState('difference'); // 'before' | 'after' | 'difference'
  const [opacity, setOpacity] = useState(0.85);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [compareTick, setCompareTick] = useState(0);

  const isRadarLayer =
    activeLayer.startsWith('delta_v') || activeLayer === 'delta_rvi' || activeLayer === 'delta_cr_db';

  const allVillageDates = useMemo(
    () => buildAvailableDatesForVillage(scenes, targetVillageId),
    [scenes, targetVillageId]
  );

  const sensorDates = useMemo(() => {
    const targetSensor = isRadarLayer ? 'Sentinel-1' : 'Sentinel-2';
    const matched = allVillageDates.filter((d) => d.sensor === targetSensor);
    return matched.length >= 2 ? matched : allVillageDates;
  }, [allVillageDates, isRadarLayer]);

  const defaultPair = useMemo(
    () => pickPresetDates(sensorDates, 'last_2_years'),
    [sensorDates]
  );

  const [dateSelection, setDateSelection] = useState({ villageId: '', from: '', to: '' });
  const fromDate =
    String(dateSelection.villageId) === String(targetVillageId) && dateSelection.from
      ? dateSelection.from
      : defaultPair.from || '';
  const toDate =
    String(dateSelection.villageId) === String(targetVillageId) && dateSelection.to
      ? dateSelection.to
      : defaultPair.to || '';

  const isDefaultValidatedPair =
    (!fromDate || fromDate === defaultPair.from) && (!toDate || toDate === defaultPair.to);

  const [summaryState, setSummaryState] = useState({
    villageId: '',
    status: 'idle',
    data: null,
    error: null,
  });
  const [villageReportsById, setVillageReportsById] = useState({});
  const [metaState, setMetaState] = useState({ status: 'idle', data: null, error: null });
  const [regionalState, setRegionalState] = useState({ status: 'idle', data: null, error: null });
  const [comparisonState, setComparisonState] = useState({ status: 'idle', rows: [], error: null });
  const [singleEpochOverlay, setSingleEpochOverlay] = useState({
    key: '',
    status: 'idle',
    url: null,
    bounds: null,
  });

  const seqRef = useRef(0);
  const singleUrlRef = useRef(null);

  useEffect(() => {
    if (!targetVillageId) return undefined;
    const controller = new AbortController();
    const seq = ++seqRef.current;

    Promise.all([
      getVillagePhase4Summary(targetVillageId, { signal: controller.signal }),
      getVillagePhase4Report(targetVillageId, { signal: controller.signal }),
    ])
      .then(([sumRes, repRes]) => {
        if (controller.signal.aborted || seq !== seqRef.current) return;
        setSummaryState({
          villageId: String(targetVillageId),
          status: 'ready',
          data: sumRes,
          error: null,
        });
        setVillageReportsById((prev) => ({
          ...prev,
          [String(targetVillageId)]: { status: 'success', data: repRes, error: null },
        }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED' || controller.signal.aborted || seq !== seqRef.current) {
          return;
        }
        setSummaryState({
          villageId: String(targetVillageId),
          status: 'error',
          data: null,
          error: normalized,
        });
      });

    return () => controller.abort();
  }, [targetVillageId, compareTick]);

  // Lazy-load Village Comparison CSV & Reports metadata when those tabs are opened
  useEffect(() => {
    if (activeTab !== 'comparison' || comparisonState.status !== 'idle') return undefined;
    const controller = new AbortController();
    downloadPhase4VillagesCsv({ signal: controller.signal })
      .then(({ blob }) => blob.text())
      .then((csvText) => {
        if (controller.signal.aborted) return;
        const parsed = parsePhase4VillageCsv(csvText);
        setComparisonState({
          status: 'success',
          rows: parsed.rows.map(normalizeComparisonRow),
          error: null,
        });
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (!controller.signal.aborted && normalized.code !== 'CANCELED') {
          setComparisonState({ status: 'error', rows: [], error: normalized });
        }
      });
    return () => controller.abort();
  }, [activeTab, comparisonState.status]);

  useEffect(() => {
    if (activeTab !== 'reports' || metaState.status !== 'idle') return undefined;
    const controller = new AbortController();
    Promise.all([
      getPhase4ReportMetadata({ signal: controller.signal }),
      getPhase4RegionalReport({ signal: controller.signal }),
    ])
      .then(([meta, reg]) => {
        if (controller.signal.aborted) return;
        setMetaState({ status: 'success', data: meta, error: null });
        setRegionalState({ status: 'success', data: reg, error: null });
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (!controller.signal.aborted && normalized.code !== 'CANCELED') {
          setMetaState({ status: 'error', data: null, error: normalized });
          setRegionalState({ status: 'error', data: null, error: normalized });
        }
      });
    return () => controller.abort();
  }, [activeTab, metaState.status]);

  // Load Before / After single-period raster when viewMode !== 'difference'
  const singleEnvLayer =
    activeLayer === 'delta_ndvi'
      ? 'ndvi'
      : activeLayer === 'delta_ndwi'
        ? 'ndwi'
        : activeLayer === 'delta_vv_db'
          ? 'sar_vv'
          : activeLayer === 'delta_vh_db'
            ? 'sar_vh'
            : null;

  const singleKey =
    viewMode !== 'difference' && targetVillageId && singleEnvLayer
      ? `${targetVillageId}:${viewMode}:${singleEnvLayer}`
      : '';

  useEffect(() => {
    if (!singleKey || !targetVillageId || !singleEnvLayer) return undefined;
    const controller = new AbortController();
    fetchVillageEnvironmentRaster(targetVillageId, singleEnvLayer, {
      opacity: 1.0,
      signal: controller.signal,
    })
      .then((res) => {
        if (controller.signal.aborted) {
          if (res?.objectUrl) URL.revokeObjectURL(res.objectUrl);
          return;
        }
        if (singleUrlRef.current && singleUrlRef.current !== res.objectUrl) {
          URL.revokeObjectURL(singleUrlRef.current);
        }
        singleUrlRef.current = res.objectUrl;
        setSingleEpochOverlay({
          key: singleKey,
          status: 'ready',
          url: res.objectUrl,
          bounds: res.bounds,
        });
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setSingleEpochOverlay({ key: singleKey, status: 'error', url: null, bounds: null });
        }
      });
    return () => controller.abort();
  }, [singleKey, targetVillageId, singleEnvLayer]);

  const isLoading =
    Boolean(targetVillageId) &&
    (String(summaryState.villageId) !== String(targetVillageId) || summaryState.status === 'idle');
  const apiError =
    String(summaryState.villageId) === String(targetVillageId) ? summaryState.error : null;
  const phase4Summary =
    String(summaryState.villageId) === String(targetVillageId) ? summaryState.data : null;

  const currentReportState = selectCurrentVillageReport(
    villageReportsById,
    targetVillageId,
    true
  );
  const reportData = currentReportState?.data || null;

  const plainSummary = useMemo(
    () => summarizePlainLanguageChange(reportData, activeVillageObj),
    [reportData, activeVillageObj]
  );

  const sarAvailable = Boolean(
    (phase4Summary?.sar_layers && Object.values(phase4Summary.sar_layers).some((l) => l?.available)) ??
    reportData?.s1?.available
  );
  const selectedLayerConfig = phase4Metadata?.layer_configs?.[activeLayer] || null;
  const selectedLayerAvailability =
    phase4Summary?.optical_layers?.[activeLayer] ||
    phase4Summary?.sar_layers?.[activeLayer] ||
    null;
  const geoBounds = useMemo(
    () => getGeoJsonBounds(activeVillageObj?.boundary_geojson || activeVillageObj?.geometry || activeVillageObj?.boundary),
    [activeVillageObj]
  );

  const fromSceneId = sensorDates.find((d) => d.date === fromDate)?.scene_id || '';
  const toSceneId = sensorDates.find((d) => d.date === toDate)?.scene_id || '';

  // Before / After averages & distribution for the active indicator
  const activeS2Layer =
    activeLayer === 'delta_ndvi'
      ? reportData?.s2?.ndvi
      : activeLayer === 'delta_ndwi'
        ? reportData?.s2?.ndwi
        : null;
  const beforeMean = activeS2Layer?.epoch_2024?.mean ?? null;
  const afterMean = activeS2Layer?.epoch_2026?.mean ?? null;
  const dist = activeS2Layer?.distribution || null;

  const auditRaw = reportData?.scientific_audit?.classification || '';
  const auditFriendly =
    auditRaw === 'CREDIBLE_PATTERN'
      ? 'Consistent observed pattern.'
      : auditRaw === 'CONDITIONAL_PATTERN'
        ? 'Interpret with caution.'
        : 'Pending assessment.';

  const humanReviewStatus = isDefaultValidatedPair
    ? reportData?.human_review?.status_label ||
    reportData?.human_review?.decision ||
    'Not yet reviewed.'
    : 'Not yet reviewed.';

  const handleDownloadCsv = async () => {
    try {
      const { blob, filename } = await downloadPhase4VillagesCsv();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      // Handled gracefully
    }
  };

  return (
    <div className="cd-page">
      {/* A. Header */}
      <header className="cd-header">
        <div>
          <h1 className="page-title">Environmental Change Detection</h1>
          <p className="page-subtitle">
            Compare satellite observations from different dates to understand how your village&apos;s
            environment has changed.
          </p>
        </div>

        <div className="cd-header__right">
          <label htmlFor="change-village-select" className="sr-only">
            Select Village
          </label>
          <select
            id="change-village-select"
            className="form-select"
            value={targetVillageId}
            onChange={(e) => {
              const found = villages.find((v) => String(v.id) === String(e.target.value));
              if (found) onSelectVillage(found);
            }}
          >
            {villages.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} ({v.district}, {v.state})
              </option>
            ))}
          </select>
          {onNavigateToReports && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onNavigateToReports(activeVillageObj)}
            >
              Open Reports <ArrowRight size={14} aria-hidden="true" />
            </button>
          )}
        </div>
      </header>

      {/* 3 Simplified Tabs */}
      <nav className="tab-navigation" role="tablist" aria-label="Change Detection Views">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'explore'}
          className={`tab-btn ${activeTab === 'explore' ? 'active' : ''}`}
          onClick={() => setActiveTab('explore')}
        >
          Explore Changes
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'comparison'}
          className={`tab-btn ${activeTab === 'comparison' ? 'active' : ''}`}
          onClick={() => setActiveTab('comparison')}
        >
          Village Comparison
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'reports'}
          className={`tab-btn ${activeTab === 'reports' ? 'active' : ''}`}
          onClick={() => setActiveTab('reports')}
        >
          Reports &amp; Data
        </button>
      </nav>

      {activeTab === 'comparison' && (
        <Phase4VillageComparisonTable
          comparisonState={comparisonState}
          selectedVillageId={targetVillageId}
          onSelectVillageForReport={(vid) => {
            const found = villages.find((v) => String(v.id) === String(vid));
            if (found) onSelectVillage(found);
            setActiveTab('explore');
          }}
          onRetry={() => setComparisonState({ status: 'idle', rows: [], error: null })}
        />
      )}

      {activeTab === 'reports' && (
        <Phase4DownloadsPanel
          metadataState={metaState}
          regionalState={regionalState}
          onRetryMetadata={() => setMetaState({ status: 'idle', data: null, error: null })}
          onRetryRegional={() => setRegionalState({ status: 'idle', data: null, error: null })}
        />
      )}

      {activeTab === 'explore' && (
        <>
          {/* B. Sticky Date Range Bar */}
          <div className="cd-date-wrap">
            <DateRangePicker
              availableDates={sensorDates}
              fromDate={fromDate}
              toDate={toDate}
              onChangeFrom={(d) =>
                setDateSelection({ villageId: String(targetVillageId), from: d, to: toDate })
              }
              onChangeTo={(d) =>
                setDateSelection({ villageId: String(targetVillageId), from: fromDate, to: d })
              }
              onCompare={() => setCompareTick((t) => t + 1)}
              isLoading={isLoading}
            />
            {!isDefaultValidatedPair && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() =>
                  setDateSelection({
                    villageId: String(targetVillageId),
                    from: defaultPair.from || '',
                    to: defaultPair.to || '',
                  })
                }
              >
                <RotateCcw size={13} /> Reset to Default Comparison
              </button>
            )}
          </div>

          {sensorDates.length < 2 && !isLoading && (
            <div className="card cd-state-card">
              <strong>
                Fewer than 2 satellite dates available for {activeVillageObj?.name || 'this village'}.
              </strong>
            </div>
          )}

          {isLoading && (
            <div className="card cd-loading-card" role="status">
              <RefreshCw size={18} className="animate-spin" aria-hidden="true" />
              <span>Fetching satellite images for {activeVillageObj?.name || 'village'}&hellip;</span>
            </div>
          )}

          {apiError && !isLoading && (
            <div className="card cd-error-card" role="alert">
              <span>{apiError.message || 'Could not load comparison results.'}</span>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setCompareTick((t) => t + 1)}
              >
                Retry
              </button>
            </div>
          )}

          {!isLoading && !apiError && (
            <div className="cd-main-stack">
              {/* C. Result Summary Card */}
              <section className="card cd-summary-card" aria-label="What has changed">
                <div className="cd-summary-top">
                  <h2 className="cd-summary-headline">{plainSummary.headline}</h2>
                  <ConfidenceBadge
                    confidence={plainSummary.confidence}
                    isHighConfidence={plainSummary.isHighConfidence}
                    onWhyClick={() => setDetailsOpen(true)}
                  />
                </div>
                <div className="cd-tiles-grid">
                  {plainSummary.tiles.map((tile) => (
                    <StatTile key={tile.id} {...tile} />
                  ))}
                </div>
              </section>

              {/* D. 65% Map + 35% "Understanding the Changes" Panel */}
              <div className="cd-explore-grid">
                <section className="card cd-map-card" aria-label="Change Map">
                  <div className="cd-map-toolbar">
                    <MapLayerSwitcher
                      activeLayer={activeLayer}
                      onSelectLayer={setActiveLayer}
                      sarAvailable={sarAvailable}
                    />

                    <div className="cd-view-modes" role="group" aria-label="Viewing mode">
                      {['before', 'after', 'difference'].map((m) => (
                        <button
                          key={m}
                          type="button"
                          className={`cd-seg-btn ${viewMode === m ? 'is-active' : ''}`}
                          onClick={() => setViewMode(m)}
                        >
                          {m.charAt(0).toUpperCase() + m.slice(1)}
                        </button>
                      ))}
                    </div>

                    <div className="cd-opacity-wrap">
                      <label htmlFor="cd-opacity-slider">Opacity</label>
                      <input
                        id="cd-opacity-slider"
                        type="range"
                        min="0.2"
                        max="1"
                        step="0.05"
                        value={opacity}
                        onChange={(e) => setOpacity(Number(e.target.value))}
                      />
                      <span>{Math.round(opacity * 100)}%</span>
                    </div>
                  </div>

                  {viewMode === 'difference' ? (
                    <Phase4DeltaMap
                      villageId={targetVillageId}
                      villageName={activeVillageObj?.name}
                      boundaryGeoJson={activeVillageObj?.boundary_geojson || activeVillageObj?.geometry || activeVillageObj?.boundary || null}
                      activeLayer={activeLayer}
                      layerConfig={selectedLayerConfig}
                      layerAvailability={selectedLayerAvailability}
                      opacity={opacity}
                    />
                  ) : (
                    <div className="cd-single-map-wrap">
                      {geoBounds && (
                        <MapContainer
                          bounds={geoBounds}
                          zoom={13}
                          style={{ width: '100%', height: '480px', borderRadius: '8px' }}
                        >
                          <ScaleControl position="bottomleft" imperial={false} />
                          <TileLayer
                            attribution="Tiles &copy; Esri"
                            url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
                          />
                          {singleEpochOverlay.key === singleKey && singleEpochOverlay.url && (
                            <ImageOverlay
                              url={singleEpochOverlay.url}
                              bounds={singleEpochOverlay.bounds || geoBounds}
                              opacity={opacity}
                            />
                          )}
                          {activeVillageObj?.boundary && (
                            <GeoJSON
                              data={activeVillageObj.boundary}
                              style={{ color: '#BEF264', weight: 2.5, fillOpacity: 0 }}
                            />
                          )}
                        </MapContainer>
                      )}
                    </div>
                  )}

                  <div className="cd-simple-legend" aria-label="Map Legend">
                    <span className="cd-legend-word">Decrease</span>
                    <div className="cd-legend-bar" aria-hidden="true" />
                    <span className="cd-legend-word">No change</span>
                    <div className="cd-legend-bar cd-legend-bar--pos" aria-hidden="true" />
                    <span className="cd-legend-word">Increase</span>
                    <span className="cd-legend-scale">
                      ({selectedLayerMeta?.display_min ?? '-0.50'} to +
                      {selectedLayerMeta?.display_max ?? '0.50'})
                    </span>
                  </div>
                </section>

                {/* Right-Hand Contextual Panel: Understanding the Changes */}
                <aside className="card cd-understand-panel" aria-label="Understanding the Changes">
                  <h2 className="cd-understand-title">Understanding the Changes</h2>
                  <p className="cd-understand-text">{plainSummary.meaningText}</p>

                  {beforeMean !== null && afterMean !== null && (
                    <div className="cd-ba-chart">
                      <strong>Before &amp; After Average</strong>
                      <div className="cd-ba-row">
                        <span>Earlier</span>
                        <div className="cd-ba-track">
                          <div
                            className="cd-ba-fill"
                            style={{ width: `${Math.min(100, Math.abs(beforeMean) * 100)}%` }}
                          />
                        </div>
                        <code>{Number(beforeMean).toFixed(2)}</code>
                      </div>
                      <div className="cd-ba-row">
                        <span>Later</span>
                        <div className="cd-ba-track">
                          <div
                            className="cd-ba-fill cd-ba-fill--after"
                            style={{ width: `${Math.min(100, Math.abs(afterMean) * 100)}%` }}
                          />
                        </div>
                        <code>{Number(afterMean).toFixed(2)}</code>
                      </div>
                    </div>
                  )}

                  {dist && (
                    <div className="cd-dist-chart">
                      <strong>Change Distribution</strong>
                      <div className="cd-dist-bar">
                        <div style={{ width: `${dist.negative_pct}%`, background: '#b91c1c' }} />
                        <div style={{ width: `${dist.near_zero_pct}%`, background: '#d1d5db' }} />
                        <div style={{ width: `${dist.positive_pct}%`, background: '#15803d' }} />
                      </div>
                      <div className="cd-dist-labels">
                        <span>Lower: {dist.negative_pct}%</span>
                        <span>No change: {dist.near_zero_pct}%</span>
                        <span>Higher: {dist.positive_pct}%</span>
                      </div>
                    </div>
                  )}

                  <div className="cd-reliability-box">
                    <strong>How reliable are these observations?</strong>
                    <div>
                      <span>Pattern assessment:</span> {auditFriendly}
                    </div>
                    <div>
                      <span>Human review:</span> {humanReviewStatus}
                    </div>
                  </div>
                </aside>
              </div>

              {/* E. What this means */}
              <section className="card cd-meaning-card" aria-label="What this means">
                <div className="cd-meaning-head">
                  <Compass size={18} aria-hidden="true" />
                  <h2>What this means</h2>
                </div>
                <p className="cd-meaning-text">{plainSummary.meaningText}</p>
                <div className="cd-next-step">
                  <strong>Suggested next step:</strong> {plainSummary.suggestedStep}
                </div>
              </section>

              {/* Reference Land Cover Comparison (Collapsed) */}
              <details className="card cd-details-accordion">
                <summary className="cd-details-summary">
                  <span>Reference Land Cover Comparison (2021 vs ML prediction)</span>
                  <ChevronDown size={16} aria-hidden="true" />
                </summary>
                <div className="cd-details-body">
                  <p>
                    This compares a historical 2021 reference classification with a machine-learning
                    prediction. Differences do not necessarily represent actual changes in land cover.
                    Land cover change analysis is not available for this comparison because
                    comparable land cover classifications are required for both dates.
                  </p>
                </div>
              </details>

              {/* F. Collapsed Technical Details Accordion */}
              <DetailsAccordion
                isOpen={detailsOpen}
                onToggle={setDetailsOpen}
                reportState={currentReportState}
                villageName={activeVillageObj?.name || ''}
                fromSceneId={fromSceneId}
                toSceneId={toSceneId}
                onDownloadCsv={handleDownloadCsv}
              />
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default ChangeDetection;
