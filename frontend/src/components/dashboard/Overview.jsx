import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  GitCompare,
  Layers,
  MapPin,
  RefreshCw,
  Satellite,
  ShieldAlert,
} from 'lucide-react';
import {
  getPhase4RegionalReport,
  getPhase4ReportMetadata,
  normalizePhase4ApiError,
} from '../../services/phase4Api';
import StatCard from './StatCard';

function formatSigned(val, decimals = 4) {
  if (typeof val !== 'number' || !Number.isFinite(val)) return 'Not available';
  const fixed = val.toFixed(decimals);
  return val > 0 ? `+${fixed}` : fixed;
}

function Overview({
  villages = [],
  scenes = [],
  isConnected = false,
  onNavigate = () => {},
  onSelectVillage = () => {},
}) {
  const [metaState, setMetaState] = useState({ status: 'idle', data: null, error: null, retryTick: 0 });
  const [regState, setRegState] = useState({ status: 'idle', data: null, error: null, retryTick: 0 });
  const metaSeqRef = useRef(0);
  const regSeqRef = useRef(0);

  useEffect(() => {
    if (metaState.status !== 'idle') return undefined;
    const controller = new AbortController();
    const seq = ++metaSeqRef.current;
    getPhase4ReportMetadata({ signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted || seq !== metaSeqRef.current) return;
        setMetaState((prev) => ({ ...prev, status: 'success', data: res, error: null }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED' || controller.signal.aborted || seq !== metaSeqRef.current) return;
        setMetaState((prev) => ({ ...prev, status: 'error', data: null, error: normalized }));
      });
    return () => controller.abort();
  }, [metaState.status, metaState.retryTick]);

  useEffect(() => {
    if (regState.status !== 'idle') return undefined;
    const controller = new AbortController();
    const seq = ++regSeqRef.current;
    getPhase4RegionalReport({ signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted || seq !== regSeqRef.current) return;
        setRegState((prev) => ({ ...prev, status: 'success', data: res, error: null }));
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED' || controller.signal.aborted || seq !== regSeqRef.current) return;
        setRegState((prev) => ({ ...prev, status: 'error', data: null, error: normalized }));
      });
    return () => controller.abort();
  }, [regState.status, regState.retryTick]);

  const handleRetryPhase4 = () => {
    setMetaState((prev) => ({ status: 'idle', data: null, error: null, retryTick: prev.retryTick + 1 }));
    setRegState((prev) => ({ status: 'idle', data: null, error: null, retryTick: prev.retryTick + 1 }));
  };

  const totalVillages = villages.length;
  const totalScenes = scenes.length;

  const stateCounts = useMemo(() => {
    const rj = villages.filter((v) => v.state === 'Rajasthan').length;
    const up = villages.filter((v) => v.state === 'Uttar Pradesh').length;
    return { rj, up };
  }, [villages]);

  const villagesWithSatellite = useMemo(() => {
    const ids = new Set(scenes.map((s) => s.village));
    return villages.filter((v) => ids.has(v.id)).length;
  }, [villages, scenes]);

  const latestScenes = useMemo(() => {
    return [...scenes]
      .sort((a, b) => new Date(b.acquisition_date || 0) - new Date(a.acquisition_date || 0))
      .slice(0, 6);
  }, [scenes]);

  const meta = metaState.data;
  const allPilot = regState.data?.regions?.all_pilot_villages || null;
  const phase4Loading = metaState.status === 'idle' || regState.status === 'idle';
  const phase4HasError = metaState.status === 'error' || regState.status === 'error';

  return (
    <div className="overview-page" style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* 1. Gram Darpan Hero Section */}
      <section
        aria-label="Gram Darpan Pilot Monitoring Overview"
        style={{
          background: 'linear-gradient(135deg, var(--color-nav-dark) 0%, var(--color-primary) 100%)',
          color: '#ffffff',
          borderRadius: 'var(--radius-xl)',
          padding: '28px',
          boxShadow: 'var(--shadow-md)',
          border: '1px solid var(--color-primary-dark)',
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
          gap: '24px',
          alignItems: 'center',
        }}
      >
        <div>
          <span
            style={{
              display: 'inline-block',
              fontSize: '11.5px',
              fontWeight: 700,
              letterSpacing: '0.06em',
              textTransform: 'uppercase',
              padding: '4px 10px',
              borderRadius: 'var(--radius-full)',
              background: 'rgba(232, 243, 236, 0.16)',
              color: '#D1FAE5',
              border: '1px solid rgba(167, 243, 208, 0.3)',
              marginBottom: '12px',
            }}
          >
            20-Village Pilot &bull; Rajasthan &amp; Uttar Pradesh
          </span>
          <h1
            style={{
              fontSize: '26px',
              fontWeight: 800,
              lineHeight: 1.2,
              margin: '0 0 10px',
              color: '#ffffff',
            }}
          >
            Gram Darpan — Satellite Evidence for Pilot Village Monitoring
          </h1>
          <p
            style={{
              fontSize: '14.5px',
              lineHeight: 1.6,
              color: '#DCEBE3',
              margin: '0 0 18px',
            }}
          >
            Integrates PostGIS village analysis boundaries with Sentinel-2 optical and Sentinel-1 SAR observations across 20 selected pilot villages for exploratory spatial inspection and two-period spectral-index comparison.
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px' }}>
            <button
              type="button"
              className="btn btn-sm"
              style={{
                background: '#ffffff',
                color: 'var(--color-primary-dark)',
                borderColor: '#ffffff',
                fontWeight: 700,
              }}
              onClick={() => onNavigate('gis')}
            >
              Open GIS Explorer <ArrowRight size={14} />
            </button>
            <button
              type="button"
              className="btn btn-sm"
              style={{
                background: 'rgba(255, 255, 255, 0.14)',
                color: '#ffffff',
                borderColor: 'rgba(255, 255, 255, 0.32)',
              }}
              onClick={() => onNavigate('villages')}
            >
              Village Registry
            </button>
            <button
              type="button"
              className="btn btn-sm"
              style={{
                background: 'rgba(255, 255, 255, 0.14)',
                color: '#ffffff',
                borderColor: 'rgba(255, 255, 255, 0.32)',
              }}
              onClick={() => onNavigate('change')}
            >
              Change Detection
            </button>
          </div>
        </div>

        <div
          style={{
            borderRadius: 'var(--radius-lg)',
            overflow: 'hidden',
            border: '1px solid rgba(255, 255, 255, 0.22)',
            background: 'var(--color-nav-darker)',
            boxShadow: 'var(--shadow-sm)',
          }}
        >
          <img
            src="/images/slider-1.jpg"
            alt="Sentinel-2 true-color satellite terrain mosaic across pilot agricultural parcels"
            style={{ width: '100%', height: '210px', objectFit: 'cover', display: 'block' }}
          />
          <div
            style={{
              padding: '8px 12px',
              fontSize: '12px',
              color: '#CFE3D9',
              display: 'flex',
              justifyContent: 'space-between',
              gap: 8,
              flexWrap: 'wrap',
            }}
          >
            <span>Sentinel-2 10m Reference Mosaic</span>
            <span>{isConnected ? 'Live API Connected' : 'API Offline'}</span>
          </div>
        </div>
      </section>

      {/* 2. Pilot Coverage KPIs */}
      <section aria-label="Pilot Coverage Summary">
        <div className="kpi-grid" style={{ marginBottom: 0 }}>
          <StatCard
            label="Pilot Villages"
            value={totalVillages > 0 ? totalVillages : 'Not available'}
            subtext={`Rajasthan: ${stateCounts.rj} • Uttar Pradesh: ${stateCounts.up}`}
            icon={Building2}
            colorClass="green"
          />

          <StatCard
            label="Temporal Sensor Eligibility"
            value={
              meta
                ? `S2: ${meta.s2_eligible_count} / S1: ${meta.s1_eligible_count}`
                : 'Not available'
            }
            subtext="Mandawa (ID 3) excluded from S1 SAR"
            icon={Satellite}
            colorClass="emerald"
          />

          <StatCard
            label="Ingested Scenes"
            value={totalScenes > 0 ? totalScenes : 'Not available'}
            subtext={`${villagesWithSatellite} of ${totalVillages} villages with scene records`}
            icon={Layers}
            colorClass="blue"
          />

          <StatCard
            label="Visual Human Review"
            value={
              meta?.human_review_counts
                ? `${meta.human_review_counts.AGREE_VISUALLY_INSPECTED ?? 0} Visually Inspected`
                : 'Not available'
            }
            subtext={
              meta?.human_review_counts
                ? `${meta.human_review_counts.AGREE_NOT_VISUALLY_INSPECTED ?? 0} non-visual agree • ${meta.human_review_counts.UNREVIEWED ?? 0} unreviewed`
                : 'Awaiting comparison metadata'
            }
            icon={GitCompare}
            colorClass="amber"
          />
        </div>
      </section>

      {/* 3. Monitoring Overview (Recent Scenes + Pilot Villages) */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))',
          gap: '20px',
          alignItems: 'start',
        }}
      >
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <div className="card-title-group">
              <h2 className="card-title">
                <Satellite size={17} style={{ color: 'var(--color-primary)' }} />
                Latest Satellite Acquisitions
              </h2>
              <p className="card-subtitle">Most recent ingested scenes clipped to pilot village AOIs</p>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onNavigate('satellite')}
            >
              Satellite Pipeline
            </button>
          </div>

          {latestScenes.length === 0 ? (
            <div className="empty-state">
              No satellite scenes available from backend.
            </div>
          ) : (
            <div className="table-container">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Scene ID</th>
                    <th>Village</th>
                    <th>Date</th>
                    <th>Cloud Cover</th>
                  </tr>
                </thead>
                <tbody>
                  {latestScenes.map((scene) => (
                    <tr key={scene.id}>
                      <td style={{ fontFamily: 'var(--font-mono)', fontSize: '11.5px', fontWeight: 600 }}>
                        {scene.scene_id}
                      </td>
                      <td>{scene.village_name || `Village #${scene.village}`}</td>
                      <td style={{ fontSize: '12px' }}>
                        {scene.acquisition_date
                          ? new Date(scene.acquisition_date).toLocaleDateString()
                          : 'Not available'}
                      </td>
                      <td>
                        <span className="badge badge-green">
                          {scene.aoi_cloud_cover != null
                            ? `${scene.aoi_cloud_cover}%`
                            : scene.cloud_cover != null
                              ? `${scene.cloud_cover}%`
                              : 'Not available'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <div className="card-title-group">
              <h2 className="card-title">
                <Building2 size={17} style={{ color: 'var(--color-primary)' }} />
                Pilot Village Quick Access
              </h2>
              <p className="card-subtitle">All 20 boundaries carry registry_status = unverified</p>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onNavigate('villages')}
            >
              Open Registry
            </button>
          </div>

          {villages.length === 0 ? (
            <div className="empty-state">No pilot villages available.</div>
          ) : (
            <div style={{ display: 'grid', gap: '8px', maxHeight: '320px', overflowY: 'auto' }}>
              {villages.map((v) => (
                <div
                  key={v.id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '10px',
                    padding: '9px 12px',
                    background: 'var(--color-surface-muted)',
                    borderRadius: 'var(--radius-md)',
                    border: '1px solid var(--color-border-light)',
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: '13px', color: 'var(--color-primary)' }}>{v.name}</strong>
                      <span className="badge badge-gray">{v.state || v.district}</span>
                    </div>
                    <div style={{ fontSize: '11.5px', color: 'var(--color-text-secondary)' }}>
                      {v.district} &bull;{' '}
                      {v.area_hectares != null ? `${v.area_hectares} ha` : 'Area unavailable'}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => {
                      onSelectVillage(v);
                      onNavigate('gis');
                    }}
                  >
                    <MapPin size={12} /> GIS
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* 4. Temporal Change Detection Preview */}
      <section className="card" style={{ marginBottom: 0 }} aria-label="Temporal Change Detection Preview">
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">
              <GitCompare size={17} style={{ color: 'var(--color-primary)' }} />
              Temporal Change Detection Preview (Oct–Nov 2024 vs Oct–Nov 2026)
            </h2>
            <p className="card-subtitle">
              Two-period spectral-index comparison (Delta = 2026 &minus; 2024) — equal-village and pooled-pixel estimands kept separate
            </p>
          </div>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            {phase4HasError && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleRetryPhase4}>
                <RefreshCw size={13} /> Retry Preview
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onNavigate('change')}
            >
              Open Change Detection <ArrowRight size={13} />
            </button>
          </div>
        </div>

        {phase4Loading && (
          <div className="loading-state" role="status">
            Loading live regional comparison summary...
          </div>
        )}

        {!phase4Loading && phase4HasError && (
          <div className="error-state" role="alert">
            <AlertTriangle size={16} />
            <span>
              {metaState.error?.message || regState.error?.message || 'Regional comparison summary is currently unavailable.'}
            </span>
          </div>
        )}

        {!phase4Loading && !phase4HasError && allPilot && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
              gap: '14px',
            }}
          >
            <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '14px', background: 'var(--color-surface-muted)' }}>
              <strong style={{ fontSize: '13px', display: 'block', marginBottom: 6 }}>
                Equal-Village Mean (1/N per village, N = {allPilot.village_count})
              </strong>
              <div style={{ fontSize: '12.5px', fontFamily: 'var(--font-mono)' }}>
                <div>&Delta;NDVI Mean: <strong>{formatSigned(allPilot.equal_village?.s2?.ndvi?.delta?.mean_of_village_means)}</strong></div>
                <div>&Delta;NDWI Mean: <strong>{formatSigned(allPilot.equal_village?.s2?.ndwi?.delta?.mean_of_village_means)}</strong></div>
              </div>
            </div>

            <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '14px', background: 'var(--color-surface-muted)' }}>
              <strong style={{ fontSize: '13px', display: 'block', marginBottom: 6 }}>
                Pooled-Pixel Mean (Area-Weighted Across Pilot)
              </strong>
              <div style={{ fontSize: '12.5px', fontFamily: 'var(--font-mono)' }}>
                <div>&Delta;NDVI Mean: <strong>{formatSigned(allPilot.pooled_pixel?.s2?.ndvi?.delta?.mean)}</strong></div>
                <div>&Delta;NDWI Mean: <strong>{formatSigned(allPilot.pooled_pixel?.s2?.ndwi?.delta?.mean)}</strong></div>
              </div>
            </div>

            <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '14px', background: 'var(--color-surface-muted)' }}>
              <strong style={{ fontSize: '13px', display: 'block', marginBottom: 6 }}>
                Automated Audit vs Human Review
              </strong>
              <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                <div>Automated (4.6): {meta?.automated_status_counts?.CREDIBLE_PATTERN ?? 0} CREDIBLE, {meta?.automated_status_counts?.CONDITIONAL_PATTERN ?? 0} CONDITIONAL</div>
                <div>Human Review (4.6.2): {meta?.human_review_counts?.AGREE_VISUALLY_INSPECTED ?? 0} visually inspected, {meta?.human_review_counts?.AGREE_NOT_VISUALLY_INSPECTED ?? 0} non-visual agree, {meta?.human_review_counts?.UNREVIEWED ?? 0} unreviewed</div>
              </div>
            </div>
          </div>
        )}
      </section>

      {/* 5. Scientific Limitations */}
      <section className="card" style={{ marginBottom: 0 }} aria-label="Scientific Limitations">
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">
              <ShieldAlert size={17} style={{ color: 'var(--color-warning)' }} />
              Scientific Scope &amp; Methodological Limitations
            </h2>
            <p className="card-subtitle">Mandatory disclosures for interpreting all pilot outputs</p>
          </div>
        </div>
        <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '12.5px', color: 'var(--color-text-secondary)', lineHeight: 1.6 }}>
          <li>This system monitors a <strong>20-village pilot</strong> in Rajasthan (5) and Uttar Pradesh (15); it is not nationwide or state-representative validation.</li>
          <li>Temporal comparisons cover two periods only (October–November 2024 vs October–November 2026) and do not establish continuous trends or environmental causation.</li>
          <li>Positive or negative NDVI differences are spectral-index shifts, not confirmed ecological improvement, crop yield, deforestation, or land degradation.</li>
          <li>NDWI differences reflect water-sensitive spectral reflectance, not physical water volume or groundwater storage.</li>
          <li>Mandawa (ID 3) is excluded from Sentinel-1 SAR comparisons (1.27% orbit-136 gap); all 20 village boundaries carry <code>registry_status = unverified</code> (Kuldhara project-defined; Bhadla synthetic), and LULC model probabilities remain uncalibrated.</li>
        </ul>
      </section>
    </div>
  );
}

export default Overview;
