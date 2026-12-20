import React, { useState, useEffect } from 'react';
import { FileText, Printer, CheckCircle, Database, ShieldCheck, Layers, Download, RefreshCw } from 'lucide-react';
import { getVillageMonitoringReport, getVillageReportCsvUrl } from '../../services/api';
import {
  getPhase4RegionalReport,
  getPhase4ReportMetadata,
  getVillagePhase4Report,
  normalizePhase4ApiError,
} from '../../services/phase4Api';
import Phase4DownloadsPanel from '../change-detection/Phase4DownloadsPanel';
import Phase4EpochStatsPanel from '../change-detection/Phase4EpochStatsPanel';
import {
  getGeometryValidityDisplay,
  getMonitoringStatusDisplay,
  getProvenanceDetails,
  getRegistryStatusDisplay,
} from '../../utils/registryStatus';
import { formatAreaWithSqKm, getVillageAreaPresentation } from '../../utils/areaSemantics';

export function Reports({
  villages = [],
  selectedVillage = null,
  onSelectVillage = () => {},
  scenes = [],
}) {
  const targetVillageId = selectedVillage?.id ?? (villages[0]?.id ?? '');
  const activeVillageObj = villages.find((v) => String(v.id) === String(targetVillageId)) || villages[0];
  const villageScenes = scenes.filter((s) => String(s.village) === String(targetVillageId));
  const regInfo = getRegistryStatusDisplay(activeVillageObj);
  const geomInfo = getGeometryValidityDisplay(activeVillageObj);
  const monInfo = getMonitoringStatusDisplay(activeVillageObj);
  const prov = getProvenanceDetails(activeVillageObj);
  const areaInfo = getVillageAreaPresentation(activeVillageObj);

  const [activeReportTab, setActiveReportTab] = useState('phase4'); // 'phase4' | 'dossier' | 'audit' | 'infra' | 'analytics-export'
  const [liveReportState, setLiveReportState] = useState({ villageId: null, data: null });
  const [phase4Meta, setPhase4Meta] = useState({ status: 'idle', data: null, error: null, retryTick: 0 });
  const [phase4Regions, setPhase4Regions] = useState({ status: 'idle', data: null, error: null, retryTick: 0 });
  const [phase4VillageState, setPhase4VillageState] = useState({ villageId: '', status: 'idle', data: null, error: null });
  const loadingReport = activeReportTab === 'analytics-export' && Boolean(targetVillageId) && String(liveReportState.villageId) !== String(targetVillageId);
  const liveReport = String(liveReportState.villageId) === String(targetVillageId) ? liveReportState.data : null;

  useEffect(() => {
    if (activeReportTab !== 'phase4' || phase4Meta.status !== 'idle') return undefined;
    const controller = new AbortController();
    getPhase4ReportMetadata({ signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) setPhase4Meta((p) => ({ ...p, status: 'success', data: res, error: null }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (!controller.signal.aborted && normalized.code !== 'CANCELED') {
          setPhase4Meta((p) => ({ ...p, status: 'error', data: null, error: normalized }));
        }
      });
    return () => controller.abort();
  }, [activeReportTab, phase4Meta.status, phase4Meta.retryTick]);

  useEffect(() => {
    if (activeReportTab !== 'phase4' || phase4Regions.status !== 'idle') return undefined;
    const controller = new AbortController();
    getPhase4RegionalReport({ signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) setPhase4Regions((p) => ({ ...p, status: 'success', data: res, error: null }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (!controller.signal.aborted && normalized.code !== 'CANCELED') {
          setPhase4Regions((p) => ({ ...p, status: 'error', data: null, error: normalized }));
        }
      });
    return () => controller.abort();
  }, [activeReportTab, phase4Regions.status, phase4Regions.retryTick]);

  useEffect(() => {
    if (activeReportTab !== 'phase4' || !targetVillageId) return undefined;
    const controller = new AbortController();
    getVillagePhase4Report(targetVillageId, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted) {
          setPhase4VillageState({ villageId: String(targetVillageId), status: 'success', data: res, error: null });
        }
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (!controller.signal.aborted && normalized.code !== 'CANCELED') {
          setPhase4VillageState({ villageId: String(targetVillageId), status: 'error', data: null, error: normalized });
        }
      });
    return () => controller.abort();
  }, [activeReportTab, targetVillageId]);

  const currentPhase4VillageReport =
    String(phase4VillageState.villageId) === String(targetVillageId)
      ? phase4VillageState
      : { status: 'loading', data: null, error: null };

  useEffect(() => {
    if (activeReportTab !== 'analytics-export' || !targetVillageId) return;
    let cancelled = false;
    getVillageMonitoringReport(targetVillageId)
      .then((res) => {
        if (!cancelled) setLiveReportState({ villageId: targetVillageId, data: res });
      })
      .catch(() => {
        if (!cancelled) setLiveReportState({ villageId: targetVillageId, data: null });
      });
    return () => {
      cancelled = true;
    };
  }, [activeReportTab, targetVillageId]);

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="reports-workspace">
      {/* Page Header */}
      <div className="page-header">
        <div className="page-header-title-block">
          <h1 className="page-title">Executive Reports & Audits</h1>
          <p className="page-subtitle">
            Village spatial dossiers, satellite acquisition audit logs, and infrastructure compliance records
          </p>
        </div>

        <div className="page-header-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handlePrint}
            title="Print or export PDF report"
          >
            <Printer size={14} />
            Print Dossier / Export PDF
          </button>
        </div>
      </div>

      {/* Report Tabs */}
      <div className="tab-navigation">
        <button
          type="button"
          className={`tab-btn ${activeReportTab === 'phase4' ? 'active' : ''}`}
          onClick={() => setActiveReportTab('phase4')}
        >
          <Download size={15} />
          Change &amp; Regional Reports
        </button>
        <button
          type="button"
          className={`tab-btn ${activeReportTab === 'dossier' ? 'active' : ''}`}
          onClick={() => setActiveReportTab('dossier')}
        >
          <FileText size={15} />
          Village Spatial Dossier
        </button>
        <button
          type="button"
          className={`tab-btn ${activeReportTab === 'audit' ? 'active' : ''}`}
          onClick={() => setActiveReportTab('audit')}
        >
          <Database size={15} />
          Satellite Acquisition Audit Log
          <span className="badge badge-gray" style={{ marginLeft: 6, fontSize: '10px' }}>
            {scenes.length}
          </span>
        </button>
        <button
          type="button"
          className={`tab-btn ${activeReportTab === 'infra' ? 'active' : ''}`}
          onClick={() => setActiveReportTab('infra')}
        >
          <ShieldCheck size={15} />
          GIS & Database Infrastructure Specs
        </button>
        <button
          type="button"
          className={`tab-btn ${activeReportTab === 'analytics-export' ? 'active' : ''}`}
          onClick={() => setActiveReportTab('analytics-export')}
        >
          <Download size={15} />
          Bio-Physical Analytics Export
        </button>
      </div>

      {/* Tab 0: Phase 4 Change & Regional Reports */}
      {activeReportTab === 'phase4' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="card-header" style={{ marginBottom: 0, paddingBottom: 0, borderBottom: 'none' }}>
              <div className="card-title-group">
                <h2 className="card-title">Selected Location Report — {activeVillageObj?.name || 'Monitoring Location'}</h2>
                <p className="card-subtitle">
                  Comparison Period: Oct–Nov 2024 vs Oct–Nov 2026 (2026 − 2024) &bull; Preserves global village selection &amp; scientific provenance
                </p>
              </div>
              <select
                aria-label="Select Village for Environmental Change Report"
                className="form-select"
                value={targetVillageId}
                onChange={(e) => {
                  const found = villages.find((v) => String(v.id) === String(e.target.value));
                  if (found) onSelectVillage(found);
                }}
                style={{ minWidth: '220px' }}
              >
                {villages.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name} ({v.district})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <Phase4EpochStatsPanel
            reportState={currentPhase4VillageReport}
            villageName={activeVillageObj?.name || ''}
          />

          <Phase4DownloadsPanel
            metadataState={phase4Meta}
            regionalState={phase4Regions}
            onRetryMetadata={() => setPhase4Meta((p) => ({ status: 'idle', data: null, error: null, retryTick: p.retryTick + 1 }))}
            onRetryRegional={() => setPhase4Regions((p) => ({ status: 'idle', data: null, error: null, retryTick: p.retryTick + 1 }))}
          />
        </div>
      )}

      {/* Tab 1: Village Spatial Dossier */}
      {activeReportTab === 'dossier' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {/* Village Selector Card */}
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="card-header" style={{ marginBottom: 0, paddingBottom: 0, borderBottom: 'none' }}>
              <div className="card-title-group">
                <h3 className="card-title">Select Village Spatial Dossier</h3>
                <p className="card-subtitle">Inspect recorded spatial provenance and satellite observation summary</p>
              </div>
              <select
                className="form-select"
                value={targetVillageId}
                onChange={(e) => {
                  const found = villages.find((v) => String(v.id) === String(e.target.value));
                  if (found) onSelectVillage(found);
                }}
                style={{ minWidth: '220px' }}
              >
                {villages.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name} ({v.district})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Dossier Sheet */}
          {activeVillageObj && (
            <div
              className="card"
              style={{
                border: '2px solid var(--color-border)',
                padding: '28px',
                background: 'var(--color-surface)',
              }}
            >
              {/* Dossier Header */}
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  borderBottom: '2px solid var(--color-primary)',
                  paddingBottom: '16px',
                  marginBottom: '20px',
                  flexWrap: 'wrap',
                  gap: '12px',
                }}
              >
                <div>
                  <span style={{ fontSize: '11px', fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--color-primary)' }}>
                    {activeVillageObj.state ? `${activeVillageObj.state} Jurisdiction` : 'Monitoring Jurisdiction'} &bull; Smart Village Monitoring System
                  </span>
                  <h2 style={{ margin: '4px 0 0 0', fontSize: '22px', color: 'var(--color-text-primary)' }}>
                    Spatial Dossier: Village {activeVillageObj.name}
                  </h2>
                </div>
                <div style={{ textAlign: 'right', display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '4px' }}>
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                    <span className={`badge badge-${monInfo.tone}`}>
                      {monInfo.label}
                    </span>
                    <span className={`badge badge-${regInfo.tone}`}>
                      {regInfo.label}
                    </span>
                  </div>
                  <span style={{ display: 'block', fontSize: '11px', color: 'var(--color-text-muted)', marginTop: 2 }}>
                    Entity ID: #{activeVillageObj.id}
                  </span>
                </div>
              </div>

              {/* Spatial Coordinates & Attributes */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '14px', marginBottom: '24px' }}>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>Administrative District</span>
                  <strong style={{ fontSize: '14px', color: 'var(--color-text-primary)' }}>{activeVillageObj.district}</strong>
                </div>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>Subdistrict / Block</span>
                  <strong style={{ fontSize: '14px', color: 'var(--color-text-primary)' }}>{prov.subdistrict}</strong>
                </div>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>State Jurisdiction</span>
                  <strong style={{ fontSize: '14px', color: 'var(--color-text-primary)' }}>{activeVillageObj.state || 'Unrecorded'}</strong>
                </div>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>LGD Code</span>
                  <strong style={{ fontSize: '14px', color: 'var(--color-text-primary)' }}>{prov.lgdCode}</strong>
                </div>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>Centroid (EPSG:4326)</span>
                  <strong style={{ fontSize: '13px', fontFamily: 'var(--font-mono)', color: 'var(--color-text-primary)' }}>
                    {activeVillageObj.latitude?.toFixed(6)}°N, {activeVillageObj.longitude?.toFixed(6)}°E
                  </strong>
                </div>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>
                    {areaInfo.primaryLabel}
                  </span>
                  <strong style={{ fontSize: '14px', color: 'var(--color-text-primary)' }}>
                    {areaInfo.primaryFormatted}
                  </strong>
                  <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', marginTop: '3px' }}>
                    Official Area: {areaInfo.officialAreaText}
                    {areaInfo.hasStoredMismatch && areaInfo.storedFormatted
                      ? ` • ${areaInfo.storedLabel}: ${areaInfo.storedFormatted}`
                      : ''}
                  </div>
                </div>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>Census Population</span>
                  <strong style={{ fontSize: '14px', color: 'var(--color-text-primary)' }}>
                    {activeVillageObj.population != null ? activeVillageObj.population.toLocaleString() : 'N/A'}
                  </strong>
                </div>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>Boundary Geometry Validity</span>
                  <strong style={{ fontSize: '13px', color: geomInfo.hasBoundary ? 'var(--color-success)' : 'var(--color-text-secondary)' }}>
                    {geomInfo.label}
                  </strong>
                </div>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>Registry Verification Status</span>
                  <strong style={{ fontSize: '13px', color: regInfo.isVerified ? 'var(--color-success)' : 'var(--color-warning)' }}>
                    {regInfo.label}
                  </strong>
                </div>
                <div style={{ padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border-light)' }}>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', display: 'block', textTransform: 'uppercase', fontWeight: 600 }}>Boundary Source &amp; Version</span>
                  <strong style={{ fontSize: '13px', color: 'var(--color-text-primary)' }}>
                    {prov.boundarySource} ({prov.boundaryVersion})
                  </strong>
                </div>
              </div>

              {/* Ingested Satellite Scenes for this Village */}
              <div>
                <h4 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--color-text-primary)', marginBottom: '12px' }}>
                  Associated Satellite Observations ({villageScenes.length})
                </h4>

                {villageScenes.length === 0 ? (
                  <p style={{ fontSize: '13px', color: 'var(--color-text-muted)', fontStyle: 'italic', margin: 0 }}>
                    No satellite observations have been ingested for this village yet.
                  </p>
                ) : (
                  <div className="table-container">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Scene Identifier</th>
                          <th>Acquisition Date</th>
                          <th>Cloud Cover</th>
                          <th>AOI Cloud</th>
                          <th>Bands Ingested</th>
                          <th>Local Storage Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {villageScenes.map((s) => (
                          <tr key={s.id}>
                            <td style={{ fontFamily: 'var(--font-mono)', fontWeight: 600 }}>{s.scene_id}</td>
                            <td>{new Date(s.acquisition_date).toLocaleDateString()}</td>
                            <td>{s.cloud_cover}%</td>
                            <td>{s.aoi_cloud_cover != null ? `${s.aoi_cloud_cover}%` : 'N/A'}</td>
                            <td>{s.bands_count || 7} GeoTIFFs</td>
                            <td>
                              <span className="badge badge-green">
                                <CheckCircle size={11} /> Stored in PostGIS & Media
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Tab 2: Satellite Acquisition Audit Log */}
      {activeReportTab === 'audit' && (
        <div className="card">
          <div className="card-header">
            <div className="card-title-group">
              <h3 className="card-title">
                <Database size={16} style={{ color: 'var(--color-primary)' }} />
                Comprehensive Satellite Data Acquisition Audit Log
              </h3>
              <p className="card-subtitle">
                System-wide register of all ingested Sentinel-2 Level-2A granules, STAC assets, and cloud coverage verifications
              </p>
            </div>
            <span className="badge badge-blue">{scenes.length} Granules Recorded</span>
          </div>

          <div className="card-body">
            {scenes.length === 0 ? (
              <div style={{ textAlign: 'center', padding: '32px 16px', color: 'var(--color-text-muted)' }}>
                <p style={{ margin: 0 }}>No satellite records found in PostGIS database.</p>
              </div>
            ) : (
              <div className="table-container">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Record ID</th>
                      <th>Target Village</th>
                      <th>Sentinel-2 Granule ID</th>
                      <th>Acquisition Time (UTC)</th>
                      <th>Scene Cloud</th>
                      <th>AOI Cloud (SCL)</th>
                      <th>Provider</th>
                      <th>Bands</th>
                    </tr>
                  </thead>
                  <tbody>
                    {scenes.map((s) => {
                      const vObj = villages.find((v) => String(v.id) === String(s.village));
                      return (
                        <tr key={s.id}>
                          <td>#{s.id}</td>
                          <td>
                            <strong>{vObj ? vObj.name : `Village #${s.village}`}</strong>
                            {vObj && <span style={{ display: 'block', fontSize: '11px', color: 'var(--color-text-muted)' }}>{vObj.district}</span>}
                          </td>
                          <td style={{ fontFamily: 'var(--font-mono)', fontWeight: 600, fontSize: '12px' }}>
                            {s.scene_id}
                          </td>
                          <td>{new Date(s.acquisition_date).toUTCString()}</td>
                          <td>
                            <span className="badge badge-gray">{s.cloud_cover}%</span>
                          </td>
                          <td>
                            {s.aoi_cloud_cover != null ? (
                              <span className="badge badge-green">{s.aoi_cloud_cover}%</span>
                            ) : (
                              <span style={{ color: 'var(--color-text-muted)' }}>N/A</span>
                            )}
                          </td>
                          <td>{s.provider}</td>
                          <td>
                            <span className="badge badge-blue">{s.bands_count || s.bands?.length || 7} Bands</span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 3: Infrastructure Specs */}
      {activeReportTab === 'infra' && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '20px' }}>
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="card-header">
              <h3 className="card-title">
                <Database size={16} style={{ color: 'var(--color-primary)' }} />
                Database & Spatial Engines
              </h3>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--color-border-light)' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>Relational Database:</span>
                <strong style={{ fontSize: '13px' }}>PostgreSQL 18</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--color-border-light)' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>Spatial Extension:</span>
                <strong style={{ fontSize: '13px' }}>PostGIS 3.6.2</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--color-border-light)' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>GIS Geospatial Abstraction:</span>
                <strong style={{ fontSize: '13px' }}>GDAL 3.9.2 & GEOS 3.14.1</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--color-border-light)' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>Spatial Reference System:</span>
                <code style={{ fontSize: '12px' }}>EPSG:4326 (WGS 84)</code>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>Database Name:</span>
                <code style={{ fontSize: '12px' }}>smart_village_db</code>
              </div>
            </div>
          </div>

          <div className="card" style={{ marginBottom: 0 }}>
            <div className="card-header">
              <h3 className="card-title">
                <Layers size={16} style={{ color: 'var(--color-primary)' }} />
                Earth Observation & Remote Sensing
              </h3>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--color-border-light)' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>Satellite Constellation:</span>
                <strong style={{ fontSize: '13px' }}>Copernicus Sentinel-2A / Sentinel-2B</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--color-border-light)' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>Processing Level:</span>
                <strong style={{ fontSize: '13px' }}>Level-2A (Surface Reflectance BOA)</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--color-border-light)' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>STAC Providers:</span>
                <strong style={{ fontSize: '13px' }}>AWS Earth Search / Microsoft PC</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--color-border-light)' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>Raster Extraction Engine:</span>
                <strong style={{ fontSize: '13px' }}>Rasterio 1.4 & NumPy 2.x</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0' }}>
                <span style={{ color: 'var(--color-text-secondary)', fontSize: '13px' }}>Spatial Ground Resolution:</span>
                <strong style={{ fontSize: '13px' }}>10m (VNIR), 20m (SWIR/SCL)</strong>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Tab 4: Bio-Physical Analytics Export */}
      {activeReportTab === 'analytics-export' && (
        <div className="card">
          <div className="card-header">
            <div className="card-title-group">
              <h3 className="card-title">
                <Download size={16} style={{ color: 'var(--color-primary)' }} />
                Bio-Physical &amp; Area Analytics Export &mdash; {activeVillageObj?.name || 'Village'}
              </h3>
              <p className="card-subtitle">
                Reproducible JSON &amp; CSV reports with EPSG:6933 in-boundary areas, satellite provenance, and uncertainty flags
              </p>
            </div>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              {targetVillageId && (
                <a href={getVillageReportCsvUrl(targetVillageId)} className="btn btn-primary btn-sm" download>
                  <Download size={14} />
                  Download CSV Report
                </a>
              )}
              {liveReport && (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    const blob = new Blob([JSON.stringify(liveReport, null, 2)], { type: 'application/json' });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement('a');
                    a.href = url;
                    a.download = `village_${targetVillageId}_report.json`;
                    a.click();
                    URL.revokeObjectURL(url);
                  }}
                >
                  <FileText size={14} />
                  Download JSON
                </button>
              )}
            </div>
          </div>

          {loadingReport ? (
            <div style={{ padding: '24px', textAlign: 'center', color: 'var(--color-text-secondary)', fontSize: '13px' }}>
              <RefreshCw size={18} /> Loading live bio-physical report from Django REST API...
            </div>
          ) : liveReport ? (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
              <div style={{ padding: '12px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)' }}>
                <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', textTransform: 'uppercase', fontWeight: 600 }}>
                  {liveReport.village_profile?.area_scope === 'mapped_analysis_area' ? 'Mapped Analysis Area (EPSG:6933)' : 'Classified LULC Area (EPSG:6933)'}
                </div>
                <strong style={{ fontSize: '16px', fontFamily: 'var(--font-mono)' }}>
                  {liveReport.domains?.lulc?.total_area_hectares != null
                    ? formatAreaWithSqKm(liveReport.domains.lulc.total_area_hectares)
                    : 'N/A'}
                </strong>
                {liveReport.domains?.lulc?.boundary_area_hectares != null && (
                  <div style={{ fontSize: '11.5px', color: 'var(--color-text-secondary)' }}>
                    Boundary: {formatAreaWithSqKm(liveReport.domains.lulc.boundary_area_hectares)} &bull; NoData: {liveReport.domains.lulc.nodata_in_boundary_ha} ha
                  </div>
                )}
              </div>
              <div style={{ padding: '12px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)' }}>
                <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', textTransform: 'uppercase', fontWeight: 600 }}>Vegetation &amp; Water Means</div>
                <strong style={{ fontSize: '14px', fontFamily: 'var(--font-mono)' }}>
                  NDVI: {liveReport.domains?.vegetation_agriculture?.metrics?.mean ?? 'N/A'} &bull; NDWI: {liveReport.domains?.water_resources?.metrics?.mean ?? 'N/A'}
                </strong>
              </div>
              <div style={{ padding: '12px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)' }}>
                <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', textTransform: 'uppercase', fontWeight: 600 }}>Spatial Coverage Class</div>
                <strong style={{ fontSize: '14px' }}>
                  {liveReport.spatial_coverage?.coverage_class || 'Unavailable'}
                </strong>
                <div style={{ fontSize: '11.5px', color: 'var(--color-text-secondary)' }}>
                  {liveReport.spatial_coverage?.continuous_intersection_coverage_pct != null
                    ? `${liveReport.spatial_coverage.continuous_intersection_coverage_pct}% continuous intersection`
                    : ''}
                </div>
              </div>
            </div>
          ) : (
            <div style={{ padding: '20px', textAlign: 'center', color: 'var(--color-text-secondary)', fontSize: '13px' }}>
              Connect to the Django API to preview live analytics or export CSV/JSON reports.
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default Reports;