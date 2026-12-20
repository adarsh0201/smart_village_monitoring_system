import React, { useEffect, useMemo, useRef, useState } from 'react';
import ChangeDetectionErrorBoundary from './ChangeDetectionErrorBoundary';
import VillageSearchCombobox from './VillageSearchCombobox';
import {
  AlertTriangle,
  ArrowRight,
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
import { resolveNormalizedLayers } from '../../utils/multiYearChartHelpers';
import Phase4DeltaMap from './Phase4DeltaMap';
import DivergingDifferenceChart from './DivergingDifferenceChart';
import SelectedYearsGroupedBarChart from './SelectedYearsGroupedBarChart';
import ChangeDistributionDonuts from './ChangeDistributionDonuts';
import ChangeDetectionWorkspaceSkeleton from './ChangeDetectionSkeletons';
import Phase4DownloadsPanel from './Phase4DownloadsPanel';
import Phase4EpochStatsPanel from './Phase4EpochStatsPanel';
import Phase4RegionalDashboard from './Phase4RegionalDashboard';
import Phase4ScientificPanel from './Phase4ScientificPanel';
import Phase4VillageComparisonTable from './Phase4VillageComparisonTable';
import SatelliteObservationComparison from './SatelliteObservationComparison';

export function ChangeDetection({
  villages = [],
  selectedVillage = null,
  onSelectVillage = () => { },
  scenes: _scenes = [],
  onNavigateToSatellite = () => { },
  onNavigateToReports = null,
}) {
  const targetVillageId = selectedVillage?.id ?? (villages[0]?.id ?? '');
  const activeVillageObj = villages.find((v) => String(v.id) === String(targetVillageId)) || villages[0];
  const [primaryMode, setPrimaryMode] = useState('historical'); // 'historical' | 'custom'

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
  const [fromYear, setFromYear] = useState(2024);
  const [toYear, setToYear] = useState(2026);

  const handleFromYearChange = (nextFrom) => {
    const fy = Number(nextFrom);
    setFromYear(fy);
    if (fy >= toYear) {
      setToYear(fy === 2024 ? 2025 : 2026);
    }
  };

  const handleToYearChange = (nextTo) => {
    const ty = Number(nextTo);
    if (ty > fromYear) {
      setToYear(ty);
    }
  };

  const handleQuickYearPair = (fy, ty) => {
    setFromYear(fy);
    setToYear(ty);
  };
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
  const reportCacheKey = targetVillageId ? `${targetVillageId}::${fromYear}_${toYear}` : '';
  const currentVillageReportState = selectCurrentVillageReport(
    villageReportsById,
    reportCacheKey,
    activeTab === 'village'
  );

  useEffect(() => {
    if (activeTab !== 'village' || !targetVillageId || !reportCacheKey) return undefined;
    if (villageReportsById[reportCacheKey]) return undefined;

    const controller = new AbortController();
    const seq = ++villageReportSeqRef.current;

    getVillagePhase4Report(targetVillageId, { fromYear, toYear, signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted || seq !== villageReportSeqRef.current) return;
        setVillageReportsById((prev) => ({
          ...prev,
          [reportCacheKey]: { status: 'success', data: res, error: null },
        }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED' || controller.signal.aborted || seq !== villageReportSeqRef.current) {
          return;
        }
        setVillageReportsById((prev) => ({
          ...prev,
          [reportCacheKey]: { status: 'error', data: null, error: normalized },
        }));
      });

    return () => controller.abort();
  }, [activeTab, targetVillageId, fromYear, toYear, reportCacheKey, villageReportsById]);

  const handleRetryVillageReport = () => {
    if (!reportCacheKey) return;
    setVillageReportsById((prev) => {
      if (!prev[reportCacheKey]) return prev;
      const next = { ...prev };
      delete next[reportCacheKey];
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
    setPhase4Summary(null);
    setPhase4Error(null);
    getVillagePhase4Summary(targetVillageId, { fromYear, toYear, signal: controller.signal })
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
  }, [targetVillageId, fromYear, toYear]);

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

  return (
    <ChangeDetectionErrorBoundary>
    <div className="change-detection-workspace">
      {/* Page Header */}
      <div className="page-header">
        <div className="page-header-title-block">
          <h1 className="page-title">Environmental Change Detection</h1>
          <p className="page-subtitle">
            Explore how vegetation, water and land conditions vary over time using satellite observations.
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

      {/* Primary Analytical Mode Switcher (Never displayed simultaneously) */}
      <div className="gd-cd-mode-switcher" role="tablist" aria-label="Analytical comparison mode">
        <button
          type="button"
          role="tab"
          aria-selected={primaryMode === 'historical'}
          className={`gd-cd-mode-btn ${primaryMode === 'historical' ? 'is-active' : ''}`}
          onClick={() => setPrimaryMode('historical')}
        >
          <div style={{ fontWeight: 700, fontSize: '14.5px', color: '#1b4d3e', marginBottom: 4 }}>
            Yearly Change Detection (2024 · 2025 · 2026)
          </div>
          <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
            Compare validated October–November satellite observations across 2024–2025, 2025–2026, or 2024–2026 with 3-year trend analytics.
          </div>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={primaryMode === 'custom'}
          className={`gd-cd-mode-btn ${primaryMode === 'custom' ? 'is-active' : ''}`}
          onClick={() => setPrimaryMode('custom')}
        >
          <div style={{ fontWeight: 700, fontSize: '14.5px', color: '#1b4d3e', marginBottom: 4 }}>
            Custom Comparison (Any Two Dates)
          </div>
          <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
            Choose two available satellite observations to explore seasonal and short-term environmental differences.
          </div>
        </button>
      </div>

      {primaryMode === 'custom' && (
        <SatelliteObservationComparison
          village={activeVillageObj}
          onNavigateToSatellite={onNavigateToSatellite}
        />
      )}

      {primaryMode === 'historical' && (
      <>
      {/* Comparison Period, Dynamic Year Selectors & Active Village Context Bar */}
      <div className="card" style={{ padding: '12px 16px', marginBottom: '14px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
        <div style={{ fontSize: '13px', color: 'var(--color-text-primary)' }}>
          <strong>{activeVillageObj?.name || `Village ${targetVillageId}`}</strong>
          {activeVillageObj?.district ? ` · ${activeVillageObj.district}, ${activeVillageObj.state}` : ''}
          {' · '}
          <span style={{ color: 'var(--color-text-secondary)' }}>
            Optical: {phase4Summary?.optical_layers?.layers?.delta_ndvi?.available ? 'Available' : 'Unavailable'} · Radar: {Object.values(phase4Summary?.sar_layers?.layers || {}).some((l) => l?.available) ? 'Available' : 'Unavailable'}
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
          <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--color-text-secondary)', display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            From Year:
            <select
              aria-label="From Year"
              value={fromYear}
              onChange={(e) => handleFromYearChange(e.target.value)}
              className="form-select"
              style={{ padding: '4px 8px', fontSize: '12px', minWidth: 74 }}
            >
              <option value={2024}>2024</option>
              <option value={2025}>2025</option>
            </select>
          </label>

          <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--color-text-secondary)', display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            To Year:
            <select
              aria-label="To Year"
              value={toYear}
              onChange={(e) => handleToYearChange(e.target.value)}
              className="form-select"
              style={{ padding: '4px 8px', fontSize: '12px', minWidth: 74 }}
            >
              <option value={2025} disabled={2025 <= fromYear}>2025</option>
              <option value={2026} disabled={2026 <= fromYear}>2026</option>
            </select>
          </label>

          <div style={{ display: 'inline-flex', gap: 4 }}>
            {[
              [2024, 2025],
              [2025, 2026],
              [2024, 2026],
            ].map(([fy, ty]) => {
              const activePair = fromYear === fy && toYear === ty;
              return (
                <button
                  key={`${fy}-${ty}`}
                  type="button"
                  onClick={() => handleQuickYearPair(fy, ty)}
                  className={`btn btn-sm ${activePair ? 'btn-primary' : 'btn-outline'}`}
                  style={{ padding: '3px 8px', fontSize: '11.5px' }}
                >
                  {fy}–{ty}
                </button>
              );
            })}
          </div>
        </div>

        <div style={{ fontSize: '12.5px', color: 'var(--color-text-secondary)' }}>
          <strong>Baseline:</strong> October–November {fromYear} &nbsp;|&nbsp; <strong>Comparison:</strong> October–November {toYear} &nbsp;|&nbsp; <strong>Difference:</strong> {toYear} minus {fromYear}
        </div>
      </div>

      {/* Explicit Partial Optical Coverage Disclosure */}
      {!phase4Loading &&
        !phase4Error &&
        currentVillageReportState?.data?.optical?.optical_coverage_pct != null &&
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
              <ChangeDetectionWorkspaceSkeleton
                villageName={activeVillageObj?.name || `Village ${targetVillageId}`}
              />
            )}

            {!phase4Loading && phase4Error && (
              <div className="alert-banner alert-info" style={{ marginBottom: 0 }}>
                <AlertTriangle size={18} />
                <div style={{ fontSize: '12.5px', lineHeight: 1.5 }}>
                  <strong>Historical comparison pending for {activeVillageObj?.name || `Village ${targetVillageId}`}:</strong>{' '}
                  Current satellite imagery and land-cover analytics may be available on the Environment Analytics page, while validated two-period ({fromYear} vs {toYear}) difference rasters are not yet available for this location.
                </div>
              </div>
            )}

            {!phase4Loading && !phase4Error && phase4Summary && (
              <>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: '12px' }}>
                  {[
                    { id: 'delta_ndvi', label: 'Vegetation (NDVI)', group: 'optical_layers', tip: `Normalized Difference Vegetation Index shift (${toYear} minus ${fromYear})` },
                    { id: 'delta_ndwi', label: 'Water Index (NDWI)', group: 'optical_layers', tip: `Normalized Difference Water Index shift (${toYear} minus ${fromYear})` },
                    { id: 'delta_vv_db', label: 'Radar Surface Response (VV)', group: 'sar_layers', tip: 'Sentinel-1 VV backscatter difference in dB' },
                    { id: 'delta_vh_db', label: 'Radar Cross-Polarized Response (VH)', group: 'sar_layers', tip: 'Sentinel-1 VH backscatter difference in dB' },
                    { id: 'delta_cr_db', label: 'Radar Polarization Ratio (CR)', group: 'sar_layers', tip: 'Sentinel-1 VH - VV cross-ratio difference in dB' },
                    { id: 'delta_rvi', label: 'Radar Vegetation Index (RVI)', group: 'sar_layers', tip: 'Sentinel-1 Radar Vegetation Index difference' },
                  ].filter((item) => item.group === 'optical_layers' || Boolean(phase4Summary?.[item.group]?.layers?.[item.id]?.available)).map((item) => {
                    const meta = phase4Summary?.[item.group]?.layers?.[item.id];
                    const avail = Boolean(meta?.available);
                    const isActive = activeLayer === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        disabled={!avail}
                        title={avail ? item.tip : (meta?.exclusion_reason || 'Unavailable for this village')}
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
                  {/* Left Column (65%): Interactive Map + Selected-Year Grouped Bar + Diverging Differences */}
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 14, minWidth: 0 }}>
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
                      fromYear={fromYear}
                      toYear={toYear}
                    />
                    <SelectedYearsGroupedBarChart
                      threeYearTrend={phase4Summary?.three_year_trend || currentVillageReportState?.data?.three_year_trend}
                      fromYear={fromYear}
                      toYear={toYear}
                    />
                    <DivergingDifferenceChart
                      layers={resolveNormalizedLayers(phase4Summary, currentVillageReportState?.data)}
                      fromYear={fromYear}
                      toYear={toYear}
                    />
                  </div>

                  {/* Right Column (35%): Scientific Assessment + NDVI/NDWI Donut Charts */}
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 14, minWidth: 0 }}>
                    <Phase4ScientificPanel
                      summary={phase4Summary}
                      activeLayer={activeLayer}
                      onSelectLayer={setActiveLayer}
                      opacity={opacity}
                      onChangeOpacity={setOpacity}
                      hideLayerSelector
                    />
                    <ChangeDistributionDonuts
                      summary={phase4Summary}
                      reportData={currentVillageReportState?.data}
                      fromYear={fromYear}
                      toYear={toYear}
                    />
                  </div>
                </div>
              </>
            )}
          </div>

          {/* Per-Village Statistical Report (hidden when loading or historical comparison is unavailable) */}
          {!phase4Loading && !phase4Error && (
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

            <details className="card" style={{ marginBottom: 0 }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600, fontSize: '13.5px', color: 'var(--color-primary)' }}>
                Additional Technical Diagnostics &amp; Reference Classification Disagreement
              </summary>
              <div style={{ marginTop: 14, display: 'grid', gap: 14 }}>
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
              </div>
            </details>
          </div>
      )}
      </>
      )}
        </div>
    </ChangeDetectionErrorBoundary>
      );
}

      export default ChangeDetection;
