import React from 'react';
import {
  MapPin,
  ChevronRight,
  ChevronLeft,
  Satellite,
  Focus,
  Info,
} from 'lucide-react';
import {
  getGeometryValidityDisplay,
  getMonitoringStatusDisplay,
  getProvenanceDetails,
  getRegistryStatusDisplay,
} from '../../utils/registryStatus';
import { getVillageAreaPresentation } from '../../utils/areaSemantics';

function SpatialInspector({
  selectedVillage,
  lulcData = null,
  onClearSelection,
  onNavigateToSatellite,
  onCenterOnVillage,
  isCollapsed,
  onToggleCollapse,
  validVillages = [],
  onSelectVillage = () => {},
}) {
  if (isCollapsed) {
    return (
      <div style={{ position: 'absolute', top: '16px', right: '16px', zIndex: 850 }}>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          style={{ background: '#ffffff', boxShadow: 'var(--shadow-md)' }}
          onClick={onToggleCollapse}
          title="Open Village Spatial Inspector"
        >
          <ChevronLeft size={15} />
          <span>Inspector</span>
          {selectedVillage && <span className="badge badge-green" style={{ marginLeft: '4px' }}>#{selectedVillage.id}</span>}
        </button>
      </div>
    );
  }

  return (
    <div className="village-inspector-panel" style={{ height: '100%', overflowY: 'auto' }}>
      <div className="inspector-header">
        <div className="inspector-title-row">
          <MapPin size={17} />
          <h3>Spatial Inspector</h3>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          {selectedVillage && (
            <button
              type="button"
              className="btn-clear-selection"
              onClick={onClearSelection}
              title="Clear selection"
            >
              Clear
            </button>
          )}
          <button
            type="button"
            className="btn-clear-selection"
            onClick={onToggleCollapse}
            title="Minimize inspector panel"
          >
            <ChevronRight size={14} aria-hidden="true" />
            <span>Hide</span>
          </button>
        </div>
      </div>

      {selectedVillage ? (() => {
        const areaInfo = getVillageAreaPresentation(selectedVillage);
        return (
        <div className="inspector-body">
          <div className="inspector-hero-card">
            <div className="inspector-chip-row">
              <span className="chip-state">{selectedVillage.state || 'Rajasthan'}</span>
              <span className="chip-active">Monitoring Unit #{selectedVillage.id}</span>
            </div>
            <h4 className="inspector-name">{selectedVillage.name}</h4>
            <p className="inspector-sub">
              District: <strong>{selectedVillage.district}</strong>
            </p>
          </div>

          <div className="inspector-specs-table">
            <div className="spec-row">
              <span className="spec-label">Latitude</span>
              <span className="spec-value">
                {(selectedVillage.latitude ?? selectedVillage.location?.coordinates?.[1])?.toFixed(6)}° N
              </span>
            </div>
            <div className="spec-row">
              <span className="spec-label">Longitude</span>
              <span className="spec-value">
                {(selectedVillage.longitude ?? selectedVillage.location?.coordinates?.[0])?.toFixed(6)}° E
              </span>
            </div>
            <div className="spec-row">
              <span className="spec-label">Coordinate SRID</span>
              <span className="spec-value code-pill">EPSG:4326 (WGS 84)</span>
            </div>
            <div className="spec-row">
              <span className="spec-label">{areaInfo.primaryLabel}</span>
              <span className="spec-value" title={areaInfo.limitationNote}>
                {areaInfo.primaryFormatted}
              </span>
            </div>
            <div className="spec-row">
              <span className="spec-label">{areaInfo.officialAreaLabel}</span>
              <span
                className={`spec-value ${areaInfo.hasOfficialArea ? 'status-text-green' : 'status-text-amber'}`}
                style={{ fontSize: '11.5px' }}
              >
                {areaInfo.officialAreaText}
              </span>
            </div>
            {areaInfo.storedFormatted && (areaInfo.hasStoredMismatch || areaInfo.primaryHa == null) && (
              <div className="spec-row">
                <span className="spec-label">{areaInfo.storedLabel}</span>
                <span className="spec-value" style={{ fontSize: '11.5px', color: 'var(--color-text-secondary)' }}>
                  {areaInfo.storedFormatted}
                </span>
              </div>
            )}
            <div className="spec-row">
              <span className="spec-label">Census Population</span>
              <span className="spec-value">
                {selectedVillage.population != null
                  ? selectedVillage.population.toLocaleString()
                  : 'Uninhabited / N/A'}
              </span>
            </div>
            <div className="spec-row">
              <span className="spec-label">Boundary Geometry</span>
              <span
                className={`spec-value ${
                  getGeometryValidityDisplay(selectedVillage).hasBoundary ? 'status-text-green' : 'status-text-amber'
                }`}
              >
                {getGeometryValidityDisplay(selectedVillage).label}
              </span>
            </div>
            <div className="spec-row">
              <span className="spec-label">Registry Verification</span>
              <span className={`badge badge-${getRegistryStatusDisplay(selectedVillage).tone}`} style={{ fontSize: '11px' }}>
                {getRegistryStatusDisplay(selectedVillage).label}
              </span>
            </div>
            <div className="spec-row">
              <span className="spec-label">Boundary Source</span>
              <span className="spec-value" style={{ fontSize: '11.5px' }}>
                {getProvenanceDetails(selectedVillage).boundarySource}
              </span>
            </div>
            <div className="spec-row">
              <span className="spec-label">Boundary Version</span>
              <span className="spec-value" style={{ fontSize: '11.5px' }}>
                {getProvenanceDetails(selectedVillage).boundaryVersion}
              </span>
            </div>
            <div className="spec-row">
              <span className="spec-label">LGD / Subdistrict</span>
              <span className="spec-value" style={{ fontSize: '11.5px' }}>
                {getProvenanceDetails(selectedVillage).lgdCode} / {getProvenanceDetails(selectedVillage).subdistrict}
              </span>
            </div>
            <div className="spec-row">
              <span className="spec-label">Monitoring Status</span>
              <span className={`badge badge-${getMonitoringStatusDisplay(selectedVillage).tone}`} style={{ fontSize: '11px' }}>
                {getMonitoringStatusDisplay(selectedVillage).label}
              </span>
            </div>
          </div>

          {/* AI LULC Classification Card (Phase 8 Multi-Modal) */}
          {lulcData && lulcData.breakdown && lulcData.breakdown.length > 0 && (
            <div style={{ marginTop: '12px', padding: '12px 14px', background: 'var(--color-surface-muted)', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border)' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
                <span style={{ fontSize: '12.5px', fontWeight: 700, color: 'var(--color-primary-dark)' }}>
                  AI LULC Breakdown (10m)
                </span>
                <span className="badge badge-amber" style={{ fontSize: '11px' }}>Exploratory</span>
              </div>
              <div style={{ display: 'flex', height: '8px', borderRadius: '4px', overflow: 'hidden', marginBottom: '8px' }}>
                {lulcData.breakdown.map((item) => (
                  <div
                    key={`bar-${item.class_id}`}
                    style={{
                      width: `${item.percentage}%`,
                      backgroundColor: item.color,
                    }}
                    title={`${item.name}: ${item.hectares} ha (${item.percentage}%)`}
                  />
                ))}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
                {lulcData.breakdown.slice(0, 4).map((item) => (
                  <div key={`insp-lulc-${item.class_id}`} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px' }}>
                    <span style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                      <span style={{ width: '8px', height: '8px', borderRadius: '2px', backgroundColor: item.color }} />
                      {item.name}
                    </span>
                    <strong>{item.hectares} ha ({item.percentage}%)</strong>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="inspector-actions" style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '12px' }}>
            <button
              type="button"
              className="btn-zoom-target"
              onClick={onCenterOnVillage}
            >
              <Focus size={14} />
              Center Camera on Village
            </button>

            {onNavigateToSatellite && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                style={{ width: '100%', justifyContent: 'center' }}
                onClick={() => onNavigateToSatellite(selectedVillage)}
              >
                <Satellite size={14} />
                Acquire Satellite Imagery
              </button>
            )}
          </div>
          {!areaInfo.isOfficialVerified && (
            <div style={{ marginTop: '10px', padding: '8px 10px', borderRadius: 'var(--radius-sm)', background: 'rgba(251, 191, 36, 0.12)', border: '1px solid rgba(217, 119, 6, 0.25)', fontSize: '11px', color: '#92400e', lineHeight: 1.4 }}>
              <strong>Area Scope Notice:</strong> {areaInfo.limitationNote}
            </div>
          )}
        </div>
        );
      })() : (
        <div className="inspector-empty-state">
          <Info size={32} style={{ color: 'var(--color-text-muted)' }} />
          <p>
            Click any village marker or boundary on the map to inspect geographic coordinates and spatial properties.
          </p>
        </div>
      )}

      {/* Quick Village Directory */}
      <div className="village-quick-list" style={{ marginTop: 'auto' }}>
        <span className="quick-list-title">Plotted Villages Directory ({validVillages.length})</span>
        <div className="quick-list-items">
          {validVillages.map((v) => (
            <button
              key={`quick-${v.id}`}
              type="button"
              className={`btn-quick-village ${selectedVillage?.id === v.id ? 'active' : ''}`}
              onClick={() => onSelectVillage(v)}
            >
              <span className="quick-village-name">{v.name}</span>
              <span className="quick-village-dist">{v.district}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

export default SpatialInspector;
