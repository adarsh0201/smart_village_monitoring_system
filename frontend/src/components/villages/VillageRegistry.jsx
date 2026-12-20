import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Building2,
  CheckCircle2,
  FileText,
  GitCompare,
  Info,
  Layers,
  MapPin,
  RotateCcw,
  Satellite,
  Search,
  ShieldAlert,
  X,
} from 'lucide-react';
import { getStateDashboardSummary } from '../../services/api';
import { getVillageAreaPresentation } from '../../utils/areaSemantics';
import {
  getGeometryValidityDisplay,
  getMonitoringStatusDisplay,
  getProvenanceDetails,
  getRegistryStatusDisplay,
} from '../../utils/registryStatus';
import {
  filterAndSortRegistryVillages,
  getVillageSensorAvailability,
  summarizeRegistryCounts,
} from '../../utils/villageRegistryHelpers';
import StatCard from '../dashboard/StatCard';
import VillageTable from './VillageTable';

function VillageRegistry({
  villages = [],
  scenes = [],
  selectedVillage = null,
  onSelectVillage = () => {},
  onNavigate = () => {},
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [stateFilter, setStateFilter] = useState('ALL');
  const [districtFilter, setDistrictFilter] = useState('ALL');
  const [sensorFilter, setSensorFilter] = useState('ALL');
  const [monitoringFilter, setMonitoringFilter] = useState('ALL');
  const [registryFilter, setRegistryFilter] = useState('ALL');
  const [sortKey, setSortKey] = useState('id');
  const [sortDirection, setSortDirection] = useState('asc');
  const [stateSummary, setStateSummary] = useState({ status: 'idle', data: null });
  const [isMobileDrawerOpen, setIsMobileDrawerOpen] = useState(false);

  const handleSelectVillageRow = (village) => {
    onSelectVillage(village);
    if (typeof window !== 'undefined' && window.innerWidth < 1100) {
      setIsMobileDrawerOpen(true);
    }
  };

  useEffect(() => {
    if (!isMobileDrawerOpen) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setIsMobileDrawerOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isMobileDrawerOpen]);

  useEffect(() => {
    let mounted = true;
    getStateDashboardSummary()
      .then((res) => {
        if (mounted) setStateSummary({ status: 'success', data: res });
      })
      .catch(() => {
        if (mounted) setStateSummary({ status: 'error', data: null });
      });
    return () => {
      mounted = false;
    };
  }, [villages.length]);

  const counts = useMemo(() => summarizeRegistryCounts(villages), [villages]);

  const states = useMemo(() => {
    const set = new Set(villages.map((v) => v.state).filter(Boolean));
    return ['ALL', ...Array.from(set).sort()];
  }, [villages]);

  const districts = useMemo(() => {
    const scoped = stateFilter === 'ALL' ? villages : villages.filter((v) => v.state === stateFilter);
    const set = new Set(scoped.map((v) => v.district).filter(Boolean));
    return ['ALL', ...Array.from(set).sort()];
  }, [villages, stateFilter]);

  const effectiveDistrictFilter = districts.includes(districtFilter) ? districtFilter : 'ALL';

  const filteredAndSortedVillages = useMemo(
    () =>
      filterAndSortRegistryVillages(villages, scenes, {
        searchQuery,
        stateFilter,
        districtFilter: effectiveDistrictFilter,
        sensorFilter,
        monitoringFilter,
        registryFilter,
        sortKey,
        sortDirection,
      }),
    [
      villages,
      scenes,
      searchQuery,
      stateFilter,
      effectiveDistrictFilter,
      sensorFilter,
      monitoringFilter,
      registryFilter,
      sortKey,
      sortDirection,
    ]
  );

  const handleSort = (key) => {
    if (sortKey === key) {
      setSortDirection((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDirection('asc');
    }
  };

  const hasActiveFilters =
    searchQuery.trim() !== '' ||
    stateFilter !== 'ALL' ||
    effectiveDistrictFilter !== 'ALL' ||
    sensorFilter !== 'ALL' ||
    monitoringFilter !== 'ALL' ||
    registryFilter !== 'ALL';

  const handleClearFilters = () => {
    setSearchQuery('');
    setStateFilter('ALL');
    setDistrictFilter('ALL');
    setSensorFilter('ALL');
    setMonitoringFilter('ALL');
    setRegistryFilter('ALL');
  };

  const activeDetailVillage =
    villages.find((v) => String(v.id) === String(selectedVillage?.id)) ||
    filteredAndSortedVillages[0] ||
    villages[0] ||
    null;

  const detailArea = activeDetailVillage ? getVillageAreaPresentation(activeDetailVillage) : null;
  const detailReg = activeDetailVillage ? getRegistryStatusDisplay(activeDetailVillage) : null;
  const detailGeom = activeDetailVillage ? getGeometryValidityDisplay(activeDetailVillage) : null;
  const detailMon = activeDetailVillage ? getMonitoringStatusDisplay(activeDetailVillage) : null;
  const detailProv = activeDetailVillage ? getProvenanceDetails(activeDetailVillage) : null;
  const detailSensors = activeDetailVillage ? getVillageSensorAvailability(activeDetailVillage, scenes) : null;
  const detailScenes = useMemo(() => {
    if (!activeDetailVillage) return [];
    return scenes
      .filter((s) => String(s.village) === String(activeDetailVillage.id))
      .sort((a, b) => new Date(b.acquisition_date || 0) - new Date(a.acquisition_date || 0));
  }, [activeDetailVillage, scenes]);

  return (
    <div className="village-registry-page" style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* A. Page Heading */}
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div className="page-header-title-block">
          <h1 className="page-title">Village Registry</h1>
          <p className="page-subtitle">
            Monitoring directory across {counts.stateCount || 10} states &bull; Registered village identity, mapped analysis area, and official boundary provenance are tracked separately
          </p>
        </div>
        <div className="page-header-actions" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => onNavigate('gis', activeDetailVillage)}
          >
            <MapPin size={14} /> Open in GIS Explorer
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => onNavigate('change', activeDetailVillage)}
          >
            <Layers size={14} /> Open in Change Detection
          </button>
        </div>
      </div>

      {/* B. Registry Summary */}
      <section aria-label="Registry Summary">
        <div className="kpi-grid" style={{ marginBottom: '14px' }}>
          <StatCard
            label="Monitoring Locations"
            value={counts.total}
            subtext={`${counts.adminVillages} Admin Villages • ${counts.specialAreas} Special Areas • ${counts.stateCount || 10} States`}
            icon={Building2}
            colorClass="green"
          />
          <StatCard
            label="Monitoring Completed"
            value={`${counts.monitoring.completed} / ${counts.total}`}
            subtext={`Processing/Scheduled: ${counts.monitoring.processing + counts.monitoring.scheduled} • Pending/Failed: ${counts.monitoring.idle + counts.monitoring.failed}`}
            icon={CheckCircle2}
            colorClass="emerald"
          />
          <StatCard
            label="Official Registry Verification"
            value={`${counts.registry.verified} / ${counts.total}`}
            subtext={`${counts.registry.verified} verified • ${counts.registry.unverified} unverified / special areas`}
            icon={ShieldAlert}
            colorClass="amber"
          />
          <StatCard
            label="Satellite Sensor Eligibility"
            value={`S2: ${villages.filter((v) => getVillageSensorAvailability(v, scenes).s2Available).length} / S1: ${villages.filter((v) => getVillageSensorAvailability(v, scenes).s1Available).length}`}
            subtext="Mandawa (ID 3) & Sodvadar (ID 84) excluded from temporal S1; Sipur (ID 87) excluded from temporal S2"
            icon={Satellite}
            colorClass="blue"
          />
        </div>

        {stateSummary.data?.states?.length > 0 && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
              gap: '12px',
            }}
          >
            {stateSummary.data.states.map((st) => (
              <div key={st.state} className="card" style={{ padding: '14px 16px', marginBottom: 0 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                  <strong style={{ fontSize: '14px' }}>{st.state}</strong>
                  <span className="badge badge-green">{st.total_villages} Locations</span>
                </div>
                <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)', display: 'flex', flexWrap: 'wrap', gap: '10px' }}>
                  <span>Mapped Geometries: <strong>{st.with_boundary}/{st.total_villages}</strong></span>
                  <span>Verified Official: <strong>{st.with_verified_official_boundary ?? 0}/{st.total_villages}</strong></span>
                  <span>S2 Optical: <strong>{st.sentinel2_covered}/{st.total_villages}</strong></span>
                  <span>S1 SAR: <strong>{st.sentinel1_covered}/{st.total_villages}</strong></span>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Boundary & Area Provenance Notice */}
      <div className="alert-banner alert-warning" style={{ marginBottom: 0, alignItems: 'flex-start' }}>
        <Info size={18} style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ fontSize: '12.5px', lineHeight: 1.55 }}>
          <strong>Boundary &amp; Area Provenance Distinction:</strong>{' '}
          Authoritative administrative villages carry Survey of India / NWDP boundary provenance where verified; legacy pilot records and the {counts.specialAreas || 2} retained special monitoring areas (<strong>Kuldhara (ID 5)</strong> and <strong>Bhadla (ID 4)</strong>) remain explicitly distinguished via <code>registry_status</code> and <code>monitoring_area_category</code>. <strong>Mandawa (ID 3)</strong> and <strong>Sodvadar (ID 84)</strong> are excluded from temporal Sentinel-1 SAR comparisons due to orbit boundary gaps, and <strong>Sipur (ID 87)</strong> is excluded from temporal Sentinel-2 comparisons due to 2026 cloud cover.
        </div>
      </div>

      {/* C & D. Master-Detail Split Layout: Directory Table (Left) + Sticky Village Inspector (Right) */}
      <div className="registry-master-detail">
        <section className="card registry-master-pane" style={{ marginBottom: 0 }} aria-label="Village Directory">
          <div className="card-header">
            <div className="card-title-group">
              <h2 className="card-title">
                <Layers size={17} style={{ color: 'var(--color-primary)' }} />
                Monitoring Location Directory
              </h2>
              <p className="card-subtitle">
                Showing <strong>{filteredAndSortedVillages.length}</strong> of <strong>{villages.length}</strong> monitoring locations &bull; Click any row to inspect details on the right
              </p>
            </div>
            {hasActiveFilters && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleClearFilters}>
                <RotateCcw size={13} /> Clear Filters
              </button>
            )}
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(155px, 1fr))',
              gap: '10px',
              marginBottom: '14px',
              alignItems: 'end',
            }}
          >
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="registry-search-input">Search Village</label>
              <div className="search-input-wrapper" style={{ minWidth: 0 }}>
                <Search size={15} className="search-icon" aria-hidden="true" />
                <input
                  id="registry-search-input"
                  type="search"
                  className="search-input"
                  placeholder="Name, ID, district..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                />
              </div>
            </div>

            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="registry-state-filter">State</label>
              <select
                id="registry-state-filter"
                className="form-select"
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value)}
              >
                {states.map((s) => (
                  <option key={s} value={s}>
                    {s === 'ALL' ? `All States (${states.length - 1})` : s}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="registry-district-filter">District</label>
              <select
                id="registry-district-filter"
                className="form-select"
                value={effectiveDistrictFilter}
                onChange={(e) => setDistrictFilter(e.target.value)}
              >
                {districts.map((d) => (
                  <option key={d} value={d}>
                    {d === 'ALL' ? 'All Districts' : d}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="registry-sensor-filter">Data Availability</label>
              <select
                id="registry-sensor-filter"
                className="form-select"
                value={sensorFilter}
                onChange={(e) => setSensorFilter(e.target.value)}
              >
                <option value="ALL">All Sensor Coverage</option>
                <option value="BOTH">Sentinel-2 + Sentinel-1</option>
                <option value="S2_ONLY">Sentinel-2 Only</option>
                <option value="S1_EXCLUDED">Sentinel-1 Excluded (Mandawa)</option>
              </select>
            </div>

            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="registry-monitoring-filter">Monitoring</label>
              <select
                id="registry-monitoring-filter"
                className="form-select"
                value={monitoringFilter}
                onChange={(e) => setMonitoringFilter(e.target.value)}
              >
                <option value="ALL">All Statuses</option>
                <option value="completed">Completed</option>
                <option value="processing">Processing</option>
                <option value="scheduled">Scheduled</option>
                <option value="idle">Pending</option>
                <option value="failed">Failed</option>
              </select>
            </div>

            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="registry-verification-filter">Registry Status</label>
              <select
                id="registry-verification-filter"
                className="form-select"
                value={registryFilter}
                onChange={(e) => setRegistryFilter(e.target.value)}
              >
                <option value="ALL">All Registry Statuses</option>
                <option value="unverified">Registry Unverified</option>
                <option value="verified">Registry Verified</option>
                <option value="pending_review">Pending Review</option>
                <option value="duplicate_flagged">Duplicate Flagged</option>
              </select>
            </div>
          </div>

          <VillageTable
            villages={filteredAndSortedVillages}
            scenes={scenes}
            selectedVillage={activeDetailVillage}
            onSelectVillage={handleSelectVillageRow}
            onNavigateToGis={(village) => onNavigate('gis', village)}
            sortKey={sortKey}
            sortDirection={sortDirection}
            onSort={handleSort}
          />
        </section>

        {/* Mobile backdrop for slide-over inspector */}
        {isMobileDrawerOpen && (
          <div
            className="registry-drawer-backdrop"
            onClick={() => setIsMobileDrawerOpen(false)}
            aria-hidden="true"
          />
        )}

        {/* Sticky Side Inspector (Desktop) / Slide-over Drawer (Tablet & Mobile) */}
        {activeDetailVillage && (
          <aside
            className={`card registry-detail-pane ${isMobileDrawerOpen ? 'is-drawer-open' : ''}`}
            aria-label="Selected Village Details"
          >
            <div className="registry-detail-header">
              <div>
                <div className="registry-detail-eyebrow">
                  {activeDetailVillage.monitoring_area_category === 'special_monitoring_area' ? 'Special Area' : 'Village'} #{activeDetailVillage.id} &bull; {activeDetailVillage.state}
                </div>
                <h2 className="registry-detail-title">{activeDetailVillage.name}</h2>
                <p className="registry-detail-sub">
                  {activeDetailVillage.district} &bull; {detailReg?.label}
                </p>
              </div>
              <button
                type="button"
                className="registry-drawer-close"
                aria-label="Close village details"
                onClick={() => setIsMobileDrawerOpen(false)}
              >
                <X size={16} />
              </button>
            </div>

            {/* Quick Workflow Actions */}
            <div className="registry-detail-actions">
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => {
                  onSelectVillage(activeDetailVillage);
                  onNavigate('gis', activeDetailVillage);
                }}
              >
                <MapPin size={14} /> GIS Explorer
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  onSelectVillage(activeDetailVillage);
                  onNavigate('analytics', activeDetailVillage);
                }}
              >
                <Activity size={14} /> Environment
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  onSelectVillage(activeDetailVillage);
                  onNavigate('change', activeDetailVillage);
                }}
              >
                <GitCompare size={14} /> Change
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  onSelectVillage(activeDetailVillage);
                  onNavigate('reports', activeDetailVillage);
                }}
              >
                <FileText size={14} /> Reports
              </button>
            </div>

            <div className="registry-detail-sections">
              <div className="registry-detail-block">
                <strong className="registry-detail-block-title">Identification &amp; Coordinates</strong>
                <div><strong>LGD Code:</strong> {detailProv?.lgdCode}</div>
                <div><strong>Subdistrict:</strong> {detailProv?.subdistrict}</div>
                <div>
                  <strong>Centroid (EPSG:4326):</strong>{' '}
                  <code>
                    {activeDetailVillage.latitude != null && activeDetailVillage.longitude != null
                      ? `${Number(activeDetailVillage.latitude).toFixed(4)}° N, ${Number(activeDetailVillage.longitude).toFixed(4)}° E`
                      : 'Unavailable'}
                  </code>
                </div>
              </div>

              <div className="registry-detail-block">
                <strong className="registry-detail-block-title">Analysis Area &amp; Boundary Caveats</strong>
                <div><strong>Area:</strong> {detailArea?.primaryFormatted || 'Unavailable'} ({detailArea?.shortLabel})</div>
                <div><strong>Geometry:</strong> {detailGeom?.label}</div>
                <div><strong>Registry Status:</strong> {detailReg?.label}</div>
                <div><strong>Source:</strong> {detailProv?.boundarySource} (v: {detailProv?.boundaryVersion})</div>
                {detailArea?.limitationNote && (
                  <div className="registry-detail-note">{detailArea.limitationNote}</div>
                )}
              </div>

              <div className="registry-detail-block">
                <strong className="registry-detail-block-title">Monitoring &amp; Satellite Coverage</strong>
                <div><strong>Monitoring:</strong> {detailMon?.label}</div>
                <div><strong>Sentinel-2 Optical:</strong> {detailSensors?.s2Label}</div>
                <div><strong>Sentinel-1 SAR:</strong> {detailSensors?.s1Label}</div>
                <div><strong>Scene Records:</strong> {detailScenes.length}</div>
                {detailScenes[0]?.acquisition_date && (
                  <div>
                    <strong>Latest Scene:</strong> {new Date(detailScenes[0].acquisition_date).toLocaleDateString()}
                  </div>
                )}
                {detailSensors?.s1Note && (
                  <div className="registry-detail-warning">
                    <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                    <span>{detailSensors.s1Note}</span>
                  </div>
                )}
              </div>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}

export default VillageRegistry;
