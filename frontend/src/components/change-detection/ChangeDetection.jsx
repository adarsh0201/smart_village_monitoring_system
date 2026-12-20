import React, { useEffect, useMemo, useRef, useState } from 'react';
import ChangeDetectionErrorBoundary from './ChangeDetectionErrorBoundary';
import VillageSearchCombobox from './VillageSearchCombobox';
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  Clock,
  Download,
  GitCompare,
  Info,
  LayoutGrid,
  Map as MapIcon,
} from 'lucide-react';
import { getVillageChangeDetection } from '../../services/api';
import {
  downloadPhase4VillagesCsv,
  getPhase4RegionalReport,
  getPhase4ReportMetadata,
  getVillagePhase4Report,
  getVillagePhase4Summary,
  normalizePhase4ApiError,
  parsePhase4VillageCsv,
} from '../../services/phase4Api';
import { normalizeComparisonRow } from '../../utils/phase4ComparisonHelpers';
import { selectCurrentVillageReport } from '../../utils/phase4ReportPresentation';
import Phase4DeltaMap from './Phase4DeltaMap';
import Phase4DownloadsPanel from './Phase4DownloadsPanel';
import Phase4EpochStatsPanel from './Phase4EpochStatsPanel';
import Phase4RegionalDashboard from './Phase4RegionalDashboard';
import Phase4ScientificPanel from './Phase4ScientificPanel';
import Phase4VillageComparisonTable from './Phase4VillageComparisonTable';

const isOpticalSentinel2Scene = (scene) => {
  if (!scene) return false;
  const sceneId = (scene.scene_id || '').toUpperCase();
  const collection = (scene.collection || '').toLowerCase();
  const isS2 = sceneId.includes('S2A') || sceneId.includes('S2B') || collection.includes('sentinel-2') || collection.includes('s2');
  const isS1 = sceneId.includes('S1A') || sceneId.includes('S1B') || sceneId.includes('S1D') || collection.includes('sentinel-1') || collection.includes('sar');
  return isS2 && !isS1;
};

export function ChangeDetection({
  villages = [],
  selectedVillage = null,
  onSelectVillage = () => { },
  scenes = [],
  onNavigateToSatellite = () => { },
  onNavigateToReports = null,
}) {
  const targetVillageId = selectedVillage?.id ?? (villages[0]?.id ?? '');
  const activeVillageObj = villages.find((v) => String(v.id) === String(targetVillageId)) || villages[0];
  const villageScenes = scenes.filter((s) => String(s.village) === String(targetVillageId) && isOpticalSentinel2Scene(s));

  const [t1SceneId, setT1SceneId] = useState(villageScenes[0]?.id || '');
  const [t2SceneId, setT2SceneId] = useState(villageScenes[1]?.id || villageScenes[0]?.id || '');
  const [changeState, setChangeState] = useState({
    villageId: '',
    data: null,
    settled: false,
  });

  const isCurrentChange =
    Boolean(targetVillageId) && String(changeState.villageId) === String(targetVillageId);
  const changeData = isCurrentChange ? changeState.data : null;
  const loadingChange = Boolean(targetVillageId) && (!isCurrentChange || !changeState.settled);

  const [phase4Summary, setPhase4Summary] = useState(null);
  const [phase4Loading, setPhase4Loading] = useState(false);
  const [phase4Error, setPhase4Error] = useState(null);
  const [activeLayer, setActiveLayer] = useState('delta_ndvi');
  const [opacity, setOpacity] = useState(0.85);
  const [activeTab, setActiveTab] = useState('village');

  const [overviewMeta, setOverviewMeta] = useState({ status: 'idle', data: null, error: null, retryTick: 0 });
  const [overviewRegions, setOverviewRegions] = useState({ status: 'idle', data: null, error: null, retryTick: 0 });
  const metaSeqRef = useRef(0);
  const regSeqRef = useRef(0);

  const isMetadataTabActive = activeTab === 'overview' || activeTab === 'downloads';

  useEffect(() => {
    if (!isMetadataTabActive || overviewMeta.status !== 'idle') return undefined;
    const controller = new AbortController();
    const seq = ++metaSeqRef.current;
    getPhase4ReportMetadata({ signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted || seq !== metaSeqRef.current) return;
        setOverviewMeta((prev) => ({ ...prev, status: 'success', data: res, error: null }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED' || controller.signal.aborted || seq !== metaSeqRef.current) return;
        setOverviewMeta((prev) => ({ ...prev, status: 'error', data: null, error: normalized }));
      });
    return () => controller.abort();
  }, [isMetadataTabActive, overviewMeta.status, overviewMeta.retryTick]);

  useEffect(() => {
    if (!isMetadataTabActive || overviewRegions.status !== 'idle') return undefined;
    const controller = new AbortController();
    const seq = ++regSeqRef.current;
    getPhase4RegionalReport({ signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted || seq !== regSeqRef.current) return;
        setOverviewRegions((prev) => ({ ...prev, status: 'success', data: res, error: null }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED' || controller.signal.aborted || seq !== regSeqRef.current) return;
        setOverviewRegions((prev) => ({ ...prev, status: 'error', data: null, error: normalized }));
      });
    return () => controller.abort();
  }, [isMetadataTabActive, overviewRegions.status, overviewRegions.retryTick]);

  const handleRetryMetadata = () => {
    setOverviewMeta((prev) => ({ status: 'idle', data: null, error: null, retryTick: prev.retryTick + 1 }));
  };

  const handleRetryRegional = () => {
    setOverviewRegions((prev) => ({ status: 'idle', data: null, error: null, retryTick: prev.retryTick + 1 }));
  };

  const [villageReportsById, setVillageReportsById] = useState({});
  const villageReportSeqRef = useRef(0);
  const currentVillageReportState = selectCurrentVillageReport(
    villageReportsById,
    targetVillageId,
    activeTab === 'village'
  );

  useEffect(() => {
    if (activeTab !== 'village' || !targetVillageId) return undefined;
    const key = String(targetVillageId);
    if (villageReportsById[key]) return undefined;

    const controller = new AbortController();
    const seq = ++villageReportSeqRef.current;

    getVillagePhase4Report(targetVillageId, { signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted || seq !== villageReportSeqRef.current) return;
        setVillageReportsById((prev) => ({
          ...prev,
          [key]: { status: 'success', data: res, error: null },
        }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED' || controller.signal.aborted || seq !== villageReportSeqRef.current) {
          return;
        }
        setVillageReportsById((prev) => ({
          ...prev,
          [key]: { status: 'error', data: null, error: normalized },
        }));
      });

    return () => controller.abort();
  }, [activeTab, targetVillageId, villageReportsById]);

  const handleRetryVillageReport = () => {
    if (!targetVillageId) return;
    const key = String(targetVillageId);
    setVillageReportsById((prev) => {
      if (!prev[key]) return prev;
      const next = { ...prev };
      delete next[key];
      return next;
    });
  };

  const [stateFilter, setStateFilter] = useState('ALL');

  const availableStates = useMemo(
    () => Array.from(new Set((villages || []).map((v) => v.state).filter(Boolean))).sort(),
    [villages]
  );

  const reportingTabs = [
    { id: 'overview', label: 'Regional Overview', icon: LayoutGrid },
    { id: 'village', label: 'Explore Changes', icon: MapIcon },
    { id: 'comparison', label: 'Village Comparison', icon: GitCompare },
    { id: 'downloads', label: 'Reports & Data', icon: Download },
  ];

  const [comparisonCsvState, setComparisonCsvState] = useState({
    status: 'idle',
    rows: [],
    error: null,
    retryTick: 0,
  });
  const csvSeqRef = useRef(0);

  useEffect(() => {
    if (activeTab !== 'comparison' || comparisonCsvState.status !== 'idle') return undefined;
    const controller = new AbortController();
    const seq = ++csvSeqRef.current;

    downloadPhase4VillagesCsv({ signal: controller.signal })
      .then(async (res) => {
        const csvText = await res.blob.text();
        if (controller.signal.aborted || seq !== csvSeqRef.current) return;
        const parsedRows = parsePhase4VillageCsv(csvText).map(normalizeComparisonRow);
        setComparisonCsvState((prev) => ({
          ...prev,
          status: 'success',
          rows: parsedRows,
          error: null,
        }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED' || controller.signal.aborted || seq !== csvSeqRef.current) {
          return;
        }
        setComparisonCsvState((prev) => ({
          ...prev,
          status: 'error',
          rows: [],
          error: normalized,
        }));
      });

    return () => controller.abort();
  }, [activeTab, comparisonCsvState.status, comparisonCsvState.retryTick]);

  const handleRetryComparisonCsv = () => {
    setComparisonCsvState((prev) => ({
      status: 'idle',
      rows: [],
      error: null,
      retryTick: prev.retryTick + 1,
    }));
  };

  const handleSelectVillageFromComparison = (villageId) => {
    const found = villages.find((v) => String(v.id) === String(villageId));
    if (found) {
      onSelectVillage(found);
    } else if (villageId !== null && villageId !== undefined) {
      onSelectVillage({ id: villageId });
    }
    setActiveTab('village');
  };

  const handleTabKeyDown = (event, index) => {
    let nextIndex = null;
    if (event.key === 'ArrowRight') {
      nextIndex = (index + 1) % reportingTabs.length;
    } else if (event.key === 'ArrowLeft') {
      nextIndex = (index - 1 + reportingTabs.length) % reportingTabs.length;
    } else if (event.key === 'Home') {
      nextIndex = 0;
    } else if (event.key === 'End') {
      nextIndex = reportingTabs.length - 1;
    }
    if (nextIndex === null) return;
    event.preventDefault();
    const nextTab = reportingTabs[nextIndex];
    setActiveTab(nextTab.id);
    const nextEl = document.getElementById(`phase4-tab-${nextTab.id}`);
    if (nextEl) nextEl.focus();
  };

  useEffect(() => {
    if (!targetVillageId) return undefined;
    const controller = new AbortController();
    setPhase4Loading(true);
    setPhase4Error(null);
    getVillagePhase4Summary(targetVillageId, { signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted) return;
        setPhase4Summary(res);
        const allLayers = {
          ...(res?.optical_layers?.layers || {}),
          ...(res?.sar_layers?.layers || {}),
        };
        setActiveLayer((prev) => {
          if (allLayers[prev]?.available) return prev;
          const firstAvail = Object.keys(allLayers).find((k) => allLayers[k]?.available);
          return firstAvail || 'delta_ndvi';
        });
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED') return;
        setPhase4Summary(null);
        setPhase4Error(normalized);
      })
      .finally(() => {
        if (!controller.signal.aborted) setPhase4Loading(false);
      });
    return () => controller.abort();
  }, [targetVillageId]);

  useEffect(() => {
    if (!targetVillageId) return undefined;
    let cancelled = false;
    getVillageChangeDetection(targetVillageId)
      .then((res) => {
        if (!cancelled) {
          setChangeState({ villageId: targetVillageId, data: res, settled: true });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setChangeState({ villageId: targetVillageId, data: null, settled: true });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [targetVillageId]);

  const observedChange = changeData?.observed_temporal_change;
  const lulcTransitions = changeData?.lulc_transition_analysis;
  const refDisagreement = changeData?.reference_classification_disagreement;
  const changeWarnings = changeData?.warnings || [];

  const t1SceneObj = villageScenes.find((s) => String(s.id) === String(t1SceneId)) || villageScenes[0];
  const t2SceneObj = villageScenes.find((s) => String(s.id) === String(t2SceneId)) || villageScenes[1] || villageScenes[0];

  return (
    <ChangeDetectionErrorBoundary>
    <div className="change-detection-workspace">
      {/* Page Header */}
      <div className="page-header">
        <div className="page-header-title-block">
          <h1 className="page-title">Environmental Change Detection</h1>
          <p className="page-subtitle">
            Explore how vegetation, surface water signals and land surface characteristics have changed between satellite observation periods.
          </p>
        </div>

        {/* Village Selection Controls & Report Action */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <select
            aria-label="Filter by state"
            className="form-select"
            value={stateFilter}
            onChange={(e) => setStateFilter(e.target.value)}
            style={{ minWidth: '130px' }}
          >
            <option value="ALL">All States</option>
            {availableStates.map((st) => (
              <option key={st} value={st}>{st}</option>
            ))}
          </select>
          <VillageSearchCombobox
            villages={villages}
            stateFilter={stateFilter}
            selectedVillageId={targetVillageId}
            onSelectVillage={onSelectVillage}
          />
          {onNavigateToReports && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onNavigateToReports(activeVillageObj)}
            >
              Open Reports <ArrowRight size={14} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {/* Comparison Period & Active Village Context Bar */}
      <div className="card" style={{ padding: '12px 16px', marginBottom: '14px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
        <div style={{ fontSize: '13px', color: 'var(--color-text-primary)' }}>
          <strong>{activeVillageObj?.name || `Village ${targetVillageId}`}</strong>
          {activeVillageObj?.district ? ` · ${activeVillageObj.district}, ${activeVillageObj.state}` : ''}
          {' · '}
          <span style={{ color: 'var(--color-text-secondary)' }}>
            Optical: {phase4Summary?.optical_layers?.layers?.delta_ndvi?.available ? 'Available' : 'Unavailable'} · Radar: {Object.values(phase4Summary?.sar_layers?.layers || {}).some((l) => l?.available) ? 'Available' : 'Unavailable'}
          </span>
        </div>
        <div style={{ fontSize: '12.5px', color: 'var(--color-text-secondary)' }}>
          <strong>Baseline:</strong> October–November 2024 &nbsp;|&nbsp; <strong>Comparison:</strong> October–November 2026 &nbsp;|&nbsp; <strong>Difference:</strong> 2026 minus 2024
        </div>
      </div>

      {/* Explicit Partial Optical Coverage Disclosure (e.g. Sonbarsa 92.53%) */}
      {currentVillageReportState?.data?.optical?.optical_coverage_pct != null &&
        Number(currentVillageReportState.data.optical.optical_coverage_pct) < 99.5 && (
          <div className="alert-banner alert-warning" style={{ marginBottom: '14px' }}>
            <AlertTriangle size={17} style={{ flexShrink: 0 }} aria-hidden="true" />
            <div style={{ fontSize: '12.5px', lineHeight: 1.5 }}>
              <strong>Partial Optical Coverage Disclosure ({activeVillageObj?.name}):</strong>{' '}
              Valid common-grid optical overlap is{' '}
              <strong>{Number(currentVillageReportState.data.optical.optical_coverage_pct).toFixed(2)}%</strong>{' '}
              ({(100 - Number(currentVillageReportState.data.optical.optical_coverage_pct)).toFixed(2)}% of the mapped analysis area is uncovered/masked and excluded from ΔNDVI and ΔNDWI statistics).
            </div>
          </div>
        )}

      {/* Phase 4 Reporting Sub-Tabs */}
      <div className="tab-navigation" role="tablist" aria-label="Change detection reporting views">
        {reportingTabs.map((tab, idx) => {
          const IconComponent = tab.icon;
          const isSelected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              id={`phase4-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={isSelected}
              aria-controls={`phase4-tabpanel-${tab.id}`}
              tabIndex={isSelected ? 0 : -1}
              className={`tab-btn ${isSelected ? 'active' : ''}`}
              onClick={() => setActiveTab(tab.id)}
              onKeyDown={(e) => handleTabKeyDown(e, idx)}
            >
              <IconComponent size={15} />
              {tab.label}
            </button>
          );
        })}
      </div>

      {activeTab === 'overview' && (
        <div
          id="phase4-tabpanel-overview"
          role="tabpanel"
          aria-labelledby="phase4-tab-overview"
        >
          <Phase4RegionalDashboard
            metadataState={overviewMeta}
            regionalState={overviewRegions}
            onRetryMetadata={handleRetryMetadata}
            onRetryRegional={handleRetryRegional}
          />
        </div>
      )}

      {activeTab === 'comparison' && (
        <div
          id="phase4-tabpanel-comparison"
          role="tabpanel"
          aria-labelledby="phase4-tab-comparison"
        >
          <Phase4VillageComparisonTable
            comparisonState={comparisonCsvState}
            selectedVillageId={targetVillageId}
            onSelectVillageForReport={handleSelectVillageFromComparison}
            onRetry={handleRetryComparisonCsv}
          />
        </div>
      )}

      {activeTab === 'downloads' && (
        <div
          id="phase4-tabpanel-downloads"
          role="tabpanel"
          aria-labelledby="phase4-tab-downloads"
        >
          <Phase4DownloadsPanel
            metadataState={overviewMeta}
            regionalState={overviewRegions}
            onRetryMetadata={handleRetryMetadata}
            onRetryRegional={handleRetryRegional}
          />
        </div>
      )}

      {activeTab === 'village' && (
        <div
          id="phase4-tabpanel-village"
          role="tabpanel"
          aria-labelledby="phase4-tab-village"
        >
          {/* Phase 4 Temporal Difference Explorer (Stage E) */}
          <div className="card" style={{ marginBottom: '16px' }}>
            <div className="card-header">
              <div className="card-title-group">
                <h2 className="card-title">Environmental Change Explorer</h2>
                <p className="card-subtitle">
                  Validated satellite difference maps, scientific assessment, and visual review status
                </p>
              </div>
              {phase4Summary?.metadata_provenance?.schema_version && (
                <span className="badge badge-gray">
                  Schema v{phase4Summary.metadata_provenance.schema_version}
                </span>
              )}
            </div>

            {phase4Loading && (
              <div style={{ padding: '18px', fontSize: '13px', color: 'var(--color-text-secondary)' }}>
                Loading temporal comparison summary for {activeVillageObj?.name || `Village ${targetVillageId}`}...
              </div>
            )}

            {!phase4Loading && phase4Error && (
              <div className="alert-banner alert-info" style={{ marginBottom: 0 }}>
                <AlertTriangle size={18} />
                <div style={{ fontSize: '12.5px', lineHeight: 1.5 }}>
                  <strong>Historical comparison pending for {activeVillageObj?.name || `Village ${targetVillageId}`}:</strong>{' '}
                  Current satellite imagery and land-cover analytics may be available on the Environment Analytics page, while validated two-period (2024 vs 2026) difference rasters are not yet available for this location.
                </div>
              </div>
            )}

            {!phase4Loading && !phase4Error && phase4Summary && (
              <>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: '12px' }}>
                  {[
                    { id: 'delta_ndvi', label: 'Vegetation Change (NDVI)', group: 'optical_layers' },
                    { id: 'delta_ndwi', label: 'Surface Water Signal Change (NDWI)', group: 'optical_layers' },
                    { id: 'delta_vv_db', label: 'Radar — VV', group: 'sar_layers' },
                    { id: 'delta_vh_db', label: 'Radar — VH', group: 'sar_layers' },
                    { id: 'delta_cr_db', label: 'Radar — CR', group: 'sar_layers' },
                    { id: 'delta_rvi', label: 'Radar Vegetation Change (RVI)', group: 'sar_layers' },
                  ].map((item) => {
                    const meta = phase4Summary?.[item.group]?.layers?.[item.id];
                    const avail = Boolean(meta?.available);
                    const isActive = activeLayer === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        disabled={!avail}
                        title={avail ? item.label : (meta?.exclusion_reason || 'Unavailable for this village')}
                        onClick={() => setActiveLayer(item.id)}
                        className={`btn btn-sm ${isActive ? 'btn-primary' : 'btn-outline'}`}
                        style={{ opacity: avail ? 1 : 0.45 }}
                      >
                        {item.label}
                      </button>
                    );
                  })}
                </div>
                <div className="gd-cd-map-grid">
                <Phase4DeltaMap
                  villageId={Number(targetVillageId)}
                  villageName={activeVillageObj?.name || phase4Summary.village_identity?.village_name}
                  boundaryGeoJson={activeVillageObj?.boundary || null}
                  activeLayer={activeLayer}
                  layerConfig={phase4Summary.display_configuration?.layers?.[activeLayer] || null}
                  layerAvailability={
                    phase4Summary.optical_layers?.layers?.[activeLayer] ||
                    phase4Summary.sar_layers?.layers?.[activeLayer] ||
                    null
                  }
                  opacity={opacity}
                />
                <Phase4ScientificPanel
                  summary={phase4Summary}
                  activeLayer={activeLayer}
                  onSelectLayer={setActiveLayer}
                  opacity={opacity}
                  onChangeOpacity={setOpacity}
                  hideLayerSelector
                />
              </div>
              </>
            )}
          </div>

          {/* Per-Village Statistical Report (hidden when historical comparison is unavailable) */}
          {!phase4Error && (
            <Phase4EpochStatsPanel
              villageName={activeVillageObj?.name || phase4Summary?.village_identity?.village_name}
              reportState={currentVillageReportState}
              onRetry={handleRetryVillageReport}
            />
          )}

          {/* Separated Analytical Outputs from /api/change-detection/villages/<id>/ */}
            {changeWarnings.length > 0 && (
              <div className="alert-banner alert-warning" style={{ alignItems: 'flex-start' }}>
                <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2, color: 'var(--color-warning)' }} />
                <div>
                  {changeWarnings.map((w, idx) => (
                    <div key={idx} style={{ fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.5 }}>{w}</div>
                  ))}
                </div>
              </div>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '14px' }}>
              {/* 1. Observed Temporal Change */}
              <div className="card" style={{ marginBottom: 0 }}>
                <div className="card-header">
                  <div className="card-title-group">
                    <h3 className="card-title">Observed Temporal Change</h3>
                    <p className="card-subtitle">Bi-temporal Sentinel-2 NDVI / NDWI comparison</p>
                  </div>
                  <span className={`badge ${observedChange?.reliable_long_term_change ? 'badge-blue' : (observedChange?.available ? 'badge-amber' : 'badge-gray')}`}>
                    {loadingChange
                      ? 'Loading...'
                      : observedChange?.reliable_long_term_change
                        ? 'Reliable Long-Term Change'
                        : observedChange?.available
                          ? `Flagged (${observedChange.reliability_status || 'not_reliable'})`
                          : (observedChange?.reliability_status || 'Insufficient Epochs')}
                  </span>
                </div>
                {observedChange?.available ? (
                  <div style={{ fontSize: '12px', display: 'grid', gap: '6px' }}>
                    <div>
                      <strong>Period A:</strong> {observedChange.t1?.date} ({observedChange.t1?.seasonal_window}) &rarr;{' '}
                      <strong>Period B:</strong> {observedChange.t2?.date} ({observedChange.t2?.seasonal_window})
                    </div>
                    <div>
                      <strong>NDVI Delta:</strong> {observedChange.ndvi_abs_delta} | <strong>NDWI Delta:</strong> {observedChange.ndwi_abs_delta ?? 'N/A'}
                    </div>
                    <div>
                      <strong>Veg Gain / Loss:</strong> +{observedChange.vegetation_gain_hectares} ha / -{observedChange.vegetation_loss_hectares} ha
                      {observedChange.water_gain_hectares != null && (
                        <>
                          {' '}&bull; <strong>Water Gain / Loss:</strong> +{observedChange.water_gain_hectares} ha / -{(observedChange.water_loss_hectares ?? observedChange.water_loss_ha ?? 0)} ha
                        </>
                      )}
                    </div>
                    <div>
                      <strong>Valid Overlap:</strong> {observedChange.valid_overlap_pixels?.toLocaleString()} px ({observedChange.valid_overlap_pct}%) &bull;{' '}
                      <strong>Aligned:</strong> {observedChange.alignment_verified ? 'Yes' : 'No'} &bull;{' '}
                      <strong>Mask/Comp Match:</strong> {observedChange.masking_and_compositing_equivalent ? 'Yes' : 'No'}
                    </div>
                  </div>
                ) : (
                  <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                    <p style={{ margin: 0 }}>
                      {observedChange?.reason || 'Fewer than 2 completed Sentinel-2 scenes available for bi-temporal comparison.'}
                    </p>
                    {observedChange?.t1 && observedChange?.t2 && (
                      <p style={{ margin: '6px 0 0' }}>
                        <strong>Period A:</strong> {observedChange.t1.date} ({observedChange.t1.seasonal_window}) vs{' '}
                        <strong>Period B:</strong> {observedChange.t2.date} ({observedChange.t2.seasonal_window})
                      </p>
                    )}
                  </div>
                )}
              </div>

              {/* 2. LULC Transition Analysis */}
              <div className="card" style={{ marginBottom: 0 }}>
                <div className="card-header">
                  <div className="card-title-group">
                    <h3 className="card-title">LULC Transition Analysis</h3>
                    <p className="card-subtitle">Two independent model-predicted LULC periods</p>
                  </div>
                  <span className={`badge ${lulcTransitions?.available ? 'badge-blue' : 'badge-gray'}`}>
                    {lulcTransitions?.available ? 'Bi-Temporal Model Maps' : 'Single-Period Imagery Only'}
                  </span>
                </div>
                {lulcTransitions?.available ? (
                  <div style={{ fontSize: '12px', display: 'grid', gap: '6px' }}>
                    <div><strong>Changed Area:</strong> {lulcTransitions.changed_area_hectares} ha ({lulcTransitions.transition_pixels?.toLocaleString()} px)</div>
                    <div><strong>Unchanged Area:</strong> {lulcTransitions.unchanged_area_hectares} ha ({lulcTransitions.agreement_pct}%)</div>
                  </div>
                ) : (
                  <p style={{ margin: 0, fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                    {lulcTransitions?.reason || 'Two independently classified project LULC rasters from separate observation periods are not yet stored.'}
                  </p>
                )}
              </div>
            </div>

            {/* 3. Reference Classification Disagreement (Strictly separated from temporal change) */}
            <div className="card">
              <div className="card-header">
                <div className="card-title-group">
                  <h3 className="card-title">
                    <Info size={17} style={{ color: 'var(--color-warning)' }} />
                    Reference Classification Disagreement (ESA WorldCover 2021 vs. Model Prediction)
                  </h3>
                  <p className="card-subtitle">
                    <code>reference_classification_disagreement</code> &mdash; Static comparison between 2021 reference map and current ML prediction (NOT confirmed temporal land-cover change)
                  </p>
                </div>
                <span className="badge badge-amber">Reference Disagreement Only &bull; Not Temporal Change</span>
              </div>

              {refDisagreement?.available ? (
                <>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '16px', fontSize: '13px', marginBottom: '12px' }}>
                    <div><strong>Reference Source:</strong> {refDisagreement.reference_source}</div>
                    <div><strong>Model:</strong> {refDisagreement.model_version} ({refDisagreement.prediction_mode})</div>
                    <div><strong>Agreement:</strong> {refDisagreement.agreement_pct}% ({refDisagreement.agreement_area_hectares} ha)</div>
                    <div><strong>Disagreement Area:</strong> {refDisagreement.disagreement_area_hectares} ha</div>
                    <div><strong>Excluded NoData:</strong> {refDisagreement.excluded_nodata_pixels?.toLocaleString()} px ({refDisagreement.excluded_nodata_area_hectares} ha)</div>
                  </div>
                  <div className="alert-banner alert-warning" style={{ marginBottom: '12px', padding: '10px 12px', fontSize: '12px' }}>
                    {refDisagreement.limitation}
                  </div>
                  {refDisagreement.class_disagreements?.length > 0 && (
                    <div className="table-container">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Reference Class (ESA WorldCover 2021)</th>
                            <th>Model-Predicted Class (Current)</th>
                            <th>Pixels</th>
                            <th>Area (ha)</th>
                          </tr>
                        </thead>
                        <tbody>
                          {refDisagreement.class_disagreements.slice(0, 10).map((row, idx) => (
                            <tr key={idx}>
                              <td>{row.reference_name} ({row.reference_class})</td>
                              <td>{row.predicted_name} ({row.predicted_class})</td>
                              <td>{row.pixels?.toLocaleString()}</td>
                              <td>{row.area_hectares}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              ) : (
                <p style={{ margin: 0, fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                  Reference WorldCover or ML prediction raster unavailable for this village.
                </p>
              )}
            </div>

            {/* Notice Banner: Transparent Bi-Temporal Engine Status */}
            <div className="alert-banner alert-warning" style={{ alignItems: 'flex-start' }}>
              <Clock size={20} style={{ flexShrink: 0, marginTop: 2, color: 'var(--color-warning)' }} />
              <div>
                <strong style={{ display: 'block', marginBottom: 2 }}>
                  Bi-Temporal Sentinel-2 Scene Inspector
                </strong>
                <span style={{ fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.5 }}>
                  Only multi-date Sentinel-2 composites or independently classified multi-period model maps are reported as temporal change. WorldCover 2021 comparisons remain isolated above as reference classification disagreement.
                </span>
              </div>
            </div>

            {/* Bi-Temporal Pair Configuration (Two Distinct Panels) */}
            <div className="card">
              <div className="card-header">
                <div className="card-title-group">
                  <h3 className="card-title">
                    <GitCompare size={17} style={{ color: 'var(--color-primary)' }} />
                    Bi-Temporal Observation Granule Selection
                  </h3>
                  <p className="card-subtitle">
                    Select baseline (T₁) and comparative (T₂) Sentinel-2 Level-2A surface reflectance granules for <strong>{activeVillageObj?.name}</strong>
                  </p>
                </div>
                <span className="badge badge-blue">Differential Protocol</span>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr auto 1fr', gap: '20px', alignItems: 'stretch' }}>
                {/* Panel 1: T1 Baseline Epoch */}
                <div
                  style={{
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--radius-md)',
                    padding: '16px',
                    background: 'var(--color-surface-muted)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '12px',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <span className="badge badge-gray" style={{ fontWeight: 700 }}>
                      Baseline Epoch (T₁)
                    </span>
                    <span style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Historical Reference State</span>
                  </div>

                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label className="form-label" htmlFor="t1-scene-select">Reference Sentinel-2 Scene</label>
                    {villageScenes.length > 0 ? (
                      <select
                        id="t1-scene-select"
                        className="form-select"
                        value={t1SceneId}
                        onChange={(e) => setT1SceneId(e.target.value)}
                      >
                        {villageScenes.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.scene_id} ({new Date(s.acquisition_date).toLocaleDateString()})
                          </option>
                        ))}
                      </select>
                    ) : (
                      <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', fontStyle: 'italic', padding: '8px 0' }}>
                        No scenes ingested for {activeVillageObj?.name}.
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 4 }}
                          onClick={onNavigateToSatellite}
                        >
                          Acquire Imagery <ArrowRight size={12} />
                        </button>
                      </div>
                    )}
                  </div>

                  {t1SceneObj && (
                    <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)', background: 'var(--color-surface)', padding: '10px 12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--color-border-light)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                        <span>Acquisition Date:</span>
                        <strong>{new Date(t1SceneObj.acquisition_date).toLocaleDateString()}</strong>
                      </div>
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                        <span>Cloud Cover:</span>
                        <strong>{t1SceneObj.cloud_cover}%</strong>
                      </div>
                      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                        <span>Granule Provider:</span>
                        <span>{t1SceneObj.provider}</span>
                      </div>
                    </div>
                  )}
                </div>

                {/* Comparison Operator */}
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '0 8px' }}>
                  <div
                    style={{
                      width: 44,
                      height: 44,
                      borderRadius: '50%',
                      background: 'var(--color-success-bg)',
                      border: '1px solid var(--color-success-border)',
                      color: 'var(--color-primary-dark)',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      boxShadow: 'var(--shadow-sm)',
                    }}
                  >
                    <ArrowLeftRight size={20} />
                  </div>
                  <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--color-primary)', marginTop: 8, fontFamily: 'var(--font-mono)' }}>
                    Δ = T₂ - T₁
                  </span>
                </div>

                {/* Panel 2: T2 Comparative Epoch */}
                <div
                  style={{
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--radius-md)',
                    padding: '16px',
                    background: 'var(--color-surface-muted)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '12px',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <span className="badge badge-blue" style={{ fontWeight: 700 }}>
                      Comparative Epoch (T₂)
                    </span>
                    <span style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Target / Recent State</span>
                  </div>

                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label className="form-label" htmlFor="t2-scene-select">Target Sentinel-2 Scene</label>
                    {villageScenes.length > 0 ? (
                      <select
                        id="t2-scene-select"
                        className="form-select"
                        value={t2SceneId}
                        onChange={(e) => setT2SceneId(e.target.value)}
                      >
                        {villageScenes.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.scene_id} ({new Date(s.acquisition_date).toLocaleDateString()})
                          </option>
                        ))}
                      </select>
                    ) : (
                      <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', fontStyle: 'italic', padding: '8px 0' }}>
                        No scenes ingested for {activeVillageObj?.name}.
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 4 }}
                          onClick={onNavigateToSatellite}
                        >
                          Acquire Imagery <ArrowRight size={12} />
                        </button>
                      </div>
                    )}
                  </div>

                  {t2SceneObj && (
                    <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)', background: 'var(--color-surface)', padding: '10px 12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--color-border-light)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                        <span>Acquisition Date:</span>
                        <strong>{new Date(t2SceneObj.acquisition_date).toLocaleDateString()}</strong>
                      </div>
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                        <span>Cloud Cover:</span>
                        <strong>{t2SceneObj.cloud_cover}%</strong>
                      </div>
                      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                        <span>Granule Provider:</span>
                        <span>{t2SceneObj.provider}</span>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Difference Calculation Specification */}
            <div className="card">
              <div className="card-header">
                <div className="card-title-group">
                  <h3 className="card-title">
                    Bi-Temporal Spatial Differencing Formulas
                  </h3>
                  <p className="card-subtitle">Pixel-by-pixel mathematical differential equations</p>
                </div>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '14px', marginBottom: '8px' }}>
                <div style={{ background: 'var(--color-surface-muted)', padding: '14px', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border)' }}>
                  <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--color-text-secondary)', textTransform: 'uppercase', display: 'block', marginBottom: 4 }}>
                    Vegetation Difference (Δ NDVI):
                  </span>
                  <code style={{ fontSize: '14px', fontWeight: 700, color: 'var(--color-primary)', fontFamily: 'var(--font-mono)' }}>
                    Δ NDVI = NDVI(T₂) - NDVI(T₁)
                  </code>
                  <p style={{ margin: '6px 0 0', fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                    Reflects positive vs. negative two-period NDVI differences (vegetation-sensitive spectral index shifts; does not establish drought or clearing causation).
                  </p>
                </div>

                <div style={{ background: 'var(--color-surface-muted)', padding: '14px', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border)' }}>
                  <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--color-text-secondary)', textTransform: 'uppercase', display: 'block', marginBottom: 4 }}>
                    Water Body Difference (Δ NDWI):
                  </span>
                  <code style={{ fontSize: '14px', fontWeight: 700, color: 'var(--color-info)', fontFamily: 'var(--font-mono)' }}>
                    Δ NDWI = NDWI(T₂) - NDWI(T₁)
                  </code>
                  <p style={{ margin: '6px 0 0', fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                    Reflects two-period NDWI differences in water-sensitive spectral reflectance; does not measure water volume, storage, or evaporation.
                  </p>
                </div>
              </div>
            </div>

            {/* Environmental Change Typology Table */}
            <div className="card">
              <div className="card-header">
                <div className="card-title-group">
                  <h3 className="card-title">Village Environmental Change Typology</h3>
                  <p className="card-subtitle">
                    Illustrative two-period spectral-index difference thresholds (requires field verification; does not establish causation)
                  </p>
                </div>
              </div>

              <div className="table-container">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Spectral Shift Category</th>
                      <th>Mathematical Threshold</th>
                      <th>Possible Interpretation (Two-Period Limitation)</th>
                      <th>Verification Protocol</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>
                        <span className="badge badge-green" style={{ fontWeight: 700 }}>
                          Positive NDVI Shift (Greenness Increase)
                        </span>
                      </td>
                      <td>
                        <code className="cell-code">Δ NDVI &gt; +0.15</code>
                      </td>
                      <td>Higher vegetation-sensitive reflectance (possible crop phenology, seasonal greening, or foliage growth; two-period ΔNDVI alone does not confirm permanent land-cover gain).</td>
                      <td>Compare scene dates and seasonal window; requires field verification before attributing afforestation or biomass gain.</td>
                    </tr>
                    <tr>
                      <td>
                        <span className="badge badge-danger" style={{ fontWeight: 700 }}>
                          Negative NDVI Shift (Greenness Decrease)
                        </span>
                      </td>
                      <td>
                        <code className="cell-code">Δ NDVI &lt; -0.15</code>
                      </td>
                      <td>Lower vegetation-sensitive reflectance (possible crop harvest, phenological senescence, clearing, or moisture stress; two-period ΔNDVI cannot establish drought, deforestation, or land-degradation causation).</td>
                      <td>Inspect seasonal timing and human-review status; requires field verification before attributing causes.</td>
                    </tr>
                    <tr>
                      <td>
                        <span className="badge badge-blue" style={{ fontWeight: 700 }}>
                          Positive NDWI Shift (Water-Index Increase)
                        </span>
                      </td>
                      <td>
                        <code className="cell-code">Δ NDWI &gt; +0.20</code>
                      </td>
                      <td>Increased surface-water or moisture-sensitive reflectance (does not measure water volume, reservoir storage, or groundwater recharge).</td>
                      <td>Potential surface-water reflectance shift (requires hydrological and field confirmation).</td>
                    </tr>
                    <tr>
                      <td>
                        <span className="badge badge-amber" style={{ fontWeight: 700 }}>
                          Negative NDWI Shift (Water-Index Decrease)
                        </span>
                      </td>
                      <td>
                        <code className="cell-code">Δ NDWI &lt; -0.20</code>
                      </td>
                      <td>Reduced surface-water or moisture-sensitive reflectance (does not measure evaporation rates, water volume loss, or water-table depth).</td>
                      <td>Cross-check acquisition dates and cloud/shadow masking; requires hydrological and field confirmation.</td>
                    </tr>
                    <tr>
                      <td>
                        <span className="badge badge-gray" style={{ fontWeight: 700 }}>
                          Minimal NDVI Shift (Within ±0.15)
                        </span>
                      </td>
                      <td>
                        <code className="cell-code">|Δ NDVI| &le; 0.15</code>
                      </td>
                      <td>Low net spectral-index difference between the two periods (does not rule out intra-period or non-spectral changes).</td>
                      <td>Baseline spectral variation within &plusmn;0.15 tolerance.</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
      )}
        </div>
    </ChangeDetectionErrorBoundary>
      );
}

      export default ChangeDetection;
