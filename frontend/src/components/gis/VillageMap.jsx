import React, { useState, useMemo, useRef, useEffect } from 'react';
import {
  MapContainer,
  TileLayer,
  Marker,
  Popup,
  GeoJSON,
  useMap,
  LayersControl,
  ImageOverlay,
  ScaleControl,
  useMapEvents,
} from 'react-leaflet';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { RotateCcw, MapPin, Layers, Sparkles, Search, LocateFixed, Activity, GitCompare } from 'lucide-react';
import { getVillageSensorAvailability } from '../../utils/villageRegistryHelpers';

import SpatialInspector from './SpatialInspector';
import { getVillagePredictedMapUrl, getVillageLulcAnalytics } from '../../services/api';
import {
  getGeometryValidityDisplay,
  getMonitoringStatusDisplay,
  getRegistryStatusDisplay,
} from '../../utils/registryStatus';
import { formatAreaWithSqKm, getVillageAreaPresentation } from '../../utils/areaSemantics';

// Fix Vite asset URL resolution for default Leaflet icons
import markerIcon2x from 'leaflet/dist/images/marker-icon-2x.png';
import markerIcon from 'leaflet/dist/images/marker-icon.png';
import markerShadow from 'leaflet/dist/images/marker-shadow.png';

delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: markerIcon2x,
  iconUrl: markerIcon,
  shadowUrl: markerShadow,
});

const PILOT_CENTER = [26.8, 77.5];
const DEFAULT_ZOOM = 6;

function createVillagePinIcon(isSelected = false) {
  const pinColor = isSelected ? '#ffb300' : '#2e7d32';
  const strokeColor = isSelected ? '#d97706' : '#1b5e20';
  const size = isSelected ? 38 : 30;
  const dotColor = isSelected ? '#b45309' : '#a5d6a7';

  const svgHtml = `
    <div style="position: relative; width: ${size}px; height: ${size + 8}px; display: flex; align-items: center; justify-content: center;">
      <svg width="${size}" height="${size + 8}" viewBox="0 0 32 40" fill="none" xmlns="http://www.w3.org/2000/svg" style="filter: drop-shadow(0 3px 5px rgba(0,0,0,0.35)); transition: transform 0.2s ease;">
        <path d="M16 0C7.16344 0 0 7.16344 0 16C0 26.5 16 40 16 40C16 40 32 26.5 32 16C32 7.16344 24.8366 0 16 0Z" fill="${pinColor}" stroke="${strokeColor}" stroke-width="2"/>
        <circle cx="16" cy="15" r="6" fill="#ffffff"/>
        <circle cx="16" cy="15" r="3.5" fill="${dotColor}"/>
      </svg>
      ${isSelected ? '<span style="position: absolute; bottom: -2px; width: 10px; height: 10px; border-radius: 50%; background: #ffb300; opacity: 0.6; animation: ping 1.5s cubic-bezier(0, 0, 0.2, 1) infinite;"></span>' : ''}
    </div>
  `;

  return L.divIcon({
    className: 'custom-gis-pin',
    html: svgHtml,
    iconSize: [size, size + 8],
    iconAnchor: [size / 2, size + 8],
    popupAnchor: [0, -(size + 4)],
  });
}

function MapClickCoordinateListener({ onPickCoords }) {
  useMapEvents({
    click(e) {
      if (e?.latlng) {
        onPickCoords({ lat: e.latlng.lat, lng: e.latlng.lng });
      }
    },
  });
  return null;
}

function MapController({ targetCoords, recenterTick, resetTrigger, layoutTrigger }) {
  const map = useMap();

  // Invalidate map dimensions on mount and layout shifts
  useEffect(() => {
    map.invalidateSize();
    const timer = setTimeout(() => {
      map.invalidateSize();
    }, 200);
    return () => clearTimeout(timer);
  }, [map, layoutTrigger]);

  useEffect(() => {
    if (targetCoords && targetCoords.length === 2) {
      map.flyTo(targetCoords, 13, { duration: 1.0, easeLinearity: 0.25 });
    }
  }, [targetCoords, recenterTick, map]);

  useEffect(() => {
    if (resetTrigger > 0) {
      map.flyTo(PILOT_CENTER, DEFAULT_ZOOM, { duration: 1.0 });
    }
  }, [resetTrigger, map]);

  return null;
}

function VillageMap({
  villages = [],
  scenes = [],
  isLoading = false,
  error = null,
  selectedVillage = null,
  onSelectVillage = () => { },
  onNavigateToSatellite = null,
  onNavigateToAnalytics = null,
  onNavigateToChange = null,
  onRefresh = () => { },
}) {
  const [resetCount, setResetCount] = useState(0);
  const [recenterTick, setRecenterTick] = useState(0);
  const [villageSearch, setVillageSearch] = useState('');
  const [showBoundary, setShowBoundary] = useState(true);
  const [clickedCoords, setClickedCoords] = useState(null);
  const [isInspectorCollapsed, setIsInspectorCollapsed] = useState(false);
  const [overlayOpacity, setOverlayOpacity] = useState(0.85);
  const [lulcState, setLulcState] = useState({ villageId: null, data: null, settled: false });
  const markerRefs = useRef({});

  const activeVillage = selectedVillage;
  const activeVillageId = activeVillage?.id ?? null;
  const isCurrentLulc = Boolean(activeVillageId) && String(lulcState.villageId) === String(activeVillageId);
  const lulcData = isCurrentLulc ? lulcState.data : null;
  const loadingLulc = Boolean(activeVillageId) && (!isCurrentLulc || !lulcState.settled);

  // Fetch LULC AI classification raster & analytics bounds whenever activeVillage changes
  useEffect(() => {
    if (!activeVillageId) return undefined;
    let isCurrent = true;
    getVillageLulcAnalytics(activeVillageId)
      .then((data) => {
        if (!isCurrent) return;
        const validData = data && data.available && data.bounds ? data : null;
        setLulcState({ villageId: activeVillageId, data: validData, settled: true });
      })
      .catch(() => {
        if (!isCurrent) return;
        setLulcState({ villageId: activeVillageId, data: null, settled: true });
      });

    return () => {
      isCurrent = false;
    };
  }, [activeVillageId]);

  const targetCoordinates = useMemo(() => {
    if (!activeVillage) return null;
    if (activeVillage.latitude && activeVillage.longitude) {
      return [activeVillage.latitude, activeVillage.longitude];
    }
    if (activeVillage.location?.coordinates?.length === 2) {
      return [activeVillage.location.coordinates[1], activeVillage.location.coordinates[0]];
    }
    return null;
  }, [activeVillage]);

  const validVillages = useMemo(() => {
    return villages.filter((v) => {
      const lat = v.latitude ?? v.location?.coordinates?.[1];
      const lng = v.longitude ?? v.location?.coordinates?.[0];
      return (
        typeof lat === 'number' &&
        typeof lng === 'number' &&
        !isNaN(lat) &&
        !isNaN(lng) &&
        lat >= -90 &&
        lat <= 90 &&
        lng >= -180 &&
        lng <= 180
      );
    });
  }, [villages]);

  const filteredVillages = useMemo(() => {
    const q = villageSearch.trim().toLowerCase();
    if (!q) return validVillages;
    return validVillages.filter(
      (v) =>
        String(v.name || '').toLowerCase().includes(q) ||
        String(v.district || '').toLowerCase().includes(q) ||
        String(v.state || '').toLowerCase().includes(q) ||
        String(v.id || '').includes(q)
    );
  }, [validVillages, villageSearch]);

  const activeSensors = useMemo(
    () => (activeVillage ? getVillageSensorAvailability(activeVillage, scenes) : null),
    [activeVillage, scenes]
  );

  const handleResetView = () => {
    setResetCount((prev) => prev + 1);
    onSelectVillage(null);
  };

  return (
    <div className="gis-explorer-workspace">
      {/* Workspace Header */}
      <div className="page-header">
        <div className="page-header-title-block">
          <h1 className="page-title">GIS Spatial Explorer</h1>
          <p className="page-subtitle">
            Satellite-first PostGIS vector boundaries &amp; exploratory 10m LULC overlays across 20 pilot villages (EPSG:4326 WGS 84)
          </p>
        </div>

        <div className="page-header-actions" style={{ flexWrap: 'wrap' }}>
          <span className="badge badge-green" style={{ padding: '6px 12px', fontSize: '12px' }}>
            <MapPin size={13} />
            {validVillages.length} Pilot Villages
          </span>

          {loadingLulc && (
            <span className="badge badge-gray" style={{ padding: '6px 10px', fontSize: '12px' }}>
              Loading LULC...
            </span>
          )}

          {activeVillage && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setRecenterTick((t) => t + 1)}
              title="Recenter map on selected village"
            >
              <LocateFixed size={13} />
              Recenter
            </button>
          )}

          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleResetView}
            title="Reset map camera to 20-village pilot overview"
          >
            <RotateCcw size={13} />
            Reset Camera
          </button>

          {onNavigateToAnalytics && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onNavigateToAnalytics(activeVillage)}
            >
              <Activity size={13} />
              Environment Analytics
            </button>
          )}

          {onNavigateToChange && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onNavigateToChange(activeVillage)}
            >
              <GitCompare size={13} />
              Change Detection
            </button>
          )}
        </div>
      </div>

      {/* Compact Spatial Control Bar */}
      <div
        className="card"
        style={{
          padding: '12px 16px',
          marginBottom: '14px',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <div className="search-input-wrapper" style={{ minWidth: '175px' }}>
            <Search size={14} className="search-icon" aria-hidden="true" />
            <input
              id="gis-village-search"
              type="search"
              className="search-input"
              aria-label="Search pilot villages"
              placeholder="Search village or ID..."
              value={villageSearch}
              onChange={(e) => setVillageSearch(e.target.value)}
              style={{ paddingTop: '6px', paddingBottom: '6px', fontSize: '12.5px' }}
            />
          </div>

          <label htmlFor="gis-village-select" style={{ fontSize: '12px', fontWeight: 700, color: 'var(--color-text-secondary)' }}>
            Target Village:
          </label>
          <select
            id="gis-village-select"
            className="form-select"
            style={{ width: 'auto', minWidth: '210px', padding: '6px 12px', fontSize: '13px' }}
            value={activeVillage?.id || ''}
            onChange={(e) => {
              const found = validVillages.find((v) => String(v.id) === String(e.target.value));
              onSelectVillage(found || null);
            }}
          >
            <option value="">-- All {validVillages.length} Pilot Villages --</option>
            {filteredVillages.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} (#{v.id} &bull; {v.district})
              </option>
            ))}
          </select>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', fontWeight: 600, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={showBoundary}
              onChange={(e) => setShowBoundary(e.target.checked)}
            />
            Boundary Overlay
          </label>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap', fontSize: '12px', color: 'var(--color-text-secondary)' }}>
          <label htmlFor="gis-lulc-opacity" style={{ fontWeight: 600 }}>LULC Overlay Opacity:</label>
          <input
            id="gis-lulc-opacity"
            type="range"
            min="0.2"
            max="1"
            step="0.05"
            value={overlayOpacity}
            onChange={(e) => setOverlayOpacity(Number(e.target.value))}
          />
          <span style={{ fontFamily: 'var(--font-mono)', minWidth: '36px' }}>
            {Math.round(overlayOpacity * 100)}%
          </span>
        </div>

        {activeSensors && (
          <div style={{ width: '100%', display: 'flex', flexWrap: 'wrap', gap: '12px', alignItems: 'center', fontSize: '12px', paddingTop: '8px', borderTop: '1px solid var(--color-border-light)' }}>
            <span>
              <strong>Sentinel-2:</strong> {activeSensors.s2Label}
            </span>
            <span>
              <strong>Sentinel-1 SAR:</strong> {activeSensors.s1Label}
            </span>
            {clickedCoords && (
              <span style={{ fontFamily: 'var(--font-mono)' }}>
                <strong>Inspected Point:</strong> {clickedCoords.lat.toFixed(5)}° N, {clickedCoords.lng.toFixed(5)}° E (Use Change Detection pixel probe for float32 delta values)
              </span>
            )}
            <span style={{ color: 'var(--color-text-muted)' }}>
              GIS Explorer displays spatial layers and mapped perimeters; it does not independently prove environmental improvement or degradation.
            </span>
          </div>
        )}
      </div>

      {/* Main Map + Inspector Layout */}
      <div className={`map-layout-grid ${isInspectorCollapsed ? 'inspector-collapsed' : ''}`}>
        {/* Map Canvas Wrapper */}
        <div className="map-canvas-wrapper">
          {isLoading && (
            <div className="map-loading-overlay">
              <div className="spinner"></div>
              <span>Connecting and fetching spatial geometries from PostGIS...</span>
            </div>
          )}

          {error && !isLoading && (
            <div className="map-error-overlay">
              <h4>GIS Connection Error</h4>
              <p>{error}</p>
              <button type="button" className="btn btn-primary btn-sm" onClick={onRefresh}>
                Retry Loading
              </button>
            </div>
          )}

          <MapContainer
            center={PILOT_CENTER}
            zoom={DEFAULT_ZOOM}
            maxZoom={22}
            scrollWheelZoom={true}
            className="leaflet-map-container"
          >
            <ScaleControl position="bottomleft" imperial={false} />
            <MapClickCoordinateListener onPickCoords={setClickedCoords} />
            <MapController
              targetCoords={targetCoordinates}
              recenterTick={recenterTick}
              resetTrigger={resetCount}
              layoutTrigger={isInspectorCollapsed}
            />

            <LayersControl position="topright">
              <LayersControl.BaseLayer checked name="Esri World Imagery (Satellite)">
                <TileLayer
                  attribution='Tiles &copy; Esri &mdash; Source: Esri, i-cubed, USDA, USGS, AEX, GeoEye, Getmapping, Aerogrid, IGN, IGP, UPR-EGP, and the GIS User Community'
                  url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
                  maxNativeZoom={18}
                  maxZoom={22}
                />
              </LayersControl.BaseLayer>

              <LayersControl.BaseLayer name="OpenStreetMap Standard">
                <TileLayer
                  attribution='&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors'
                  url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                  maxNativeZoom={19}
                  maxZoom={22}
                />
              </LayersControl.BaseLayer>

              <LayersControl.BaseLayer name="CartoDB Positron (Clean Light)">
                <TileLayer
                  attribution='&copy; <a href="https://carto.com/attributions" target="_blank" rel="noreferrer">CARTO</a>'
                  url="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png"
                  maxNativeZoom={19}
                  maxZoom={22}
                />
              </LayersControl.BaseLayer>

              {/* AI LULC Classification Prediction Layer (Phase 8 Multi-Modal Fusion) */}
              {lulcData && lulcData.bounds && activeVillage && (
                <LayersControl.Overlay checked name="AI Land Cover Prediction (Phase 8 Multi-Modal)">
                  <ImageOverlay
                    url={getVillagePredictedMapUrl(activeVillage.id)}
                    bounds={lulcData.bounds}
                    opacity={overlayOpacity}
                    zIndex={450}
                  />
                </LayersControl.Overlay>
              )}
            </LayersControl>

            {/* PostGIS Village Boundaries (when available) */}
            {showBoundary &&
              validVillages.map((village) => {
                if (!village.boundary) return null;
                const isSelected = activeVillage?.id === village.id;
                return (
                  <GeoJSON
                    key={`boundary-${village.id}-${village.updated_at || ''}-${isSelected ? 'sel' : 'norm'}`}
                    data={village.boundary}
                    style={{
                      color: isSelected ? '#BEF264' : '#4ADE80',
                      weight: isSelected ? 3.5 : 2,
                      fillColor: isSelected ? '#4ADE80' : '#2e7d32',
                      fillOpacity: isSelected ? 0.24 : 0.14,
                      dashArray: isSelected ? '' : '4, 4',
                    }}
                    eventHandlers={{
                      click: () => onSelectVillage(village),
                    }}
                  />
                );
              })}

            {/* Point Markers */}
            {validVillages.map((village) => {
              const lat = village.latitude ?? village.location?.coordinates?.[1];
              const lng = village.longitude ?? village.location?.coordinates?.[0];
              const isSelected = activeVillage?.id === village.id;
              const areaInfo = getVillageAreaPresentation(village);

              return (
                <Marker
                  key={`marker-${village.id}`}
                  position={[lat, lng]}
                  icon={createVillagePinIcon(isSelected)}
                  eventHandlers={{
                    click: () => onSelectVillage(village),
                  }}
                  ref={(ref) => {
                    if (ref) {
                      markerRefs.current[village.id] = ref;
                    }
                  }}
                >
                  <Popup className="village-popup">
                    <div className="popup-card">
                      <div className="popup-badge-row">
                        <span className="popup-state-badge">{village.state || 'Unrecorded'}</span>
                        <span className="popup-id-badge">#{village.id}</span>
                      </div>
                      <h3 className="popup-title">{village.name}</h3>
                      <p className="popup-district">
                        <strong>District:</strong> {village.district}
                      </p>

                      <div className="popup-meta-grid">
                        <div className="popup-meta-item">
                          <span className="popup-meta-label">Latitude</span>
                          <span className="popup-meta-value">{lat.toFixed(4)}° N</span>
                        </div>
                        <div className="popup-meta-item">
                          <span className="popup-meta-label">Longitude</span>
                          <span className="popup-meta-value">{lng.toFixed(4)}° E</span>
                        </div>
                        <div className="popup-meta-item">
                          <span className="popup-meta-label">{areaInfo.shortLabel}</span>
                          <span className="popup-meta-value" title={areaInfo.limitationNote}>
                            {areaInfo.primaryFormatted}
                          </span>
                        </div>
                        <div className="popup-meta-item">
                          <span className="popup-meta-label">Official Admin Area</span>
                          <span className="popup-meta-value" style={{ fontSize: '11px' }}>
                            {areaInfo.hasOfficialArea ? areaInfo.officialAreaText : 'Unavailable'}
                          </span>
                        </div>
                        {areaInfo.hasStoredMismatch && areaInfo.storedFormatted && (
                          <div className="popup-meta-item" style={{ gridColumn: 'span 2' }}>
                            <span className="popup-meta-label">{areaInfo.storedLabel}</span>
                            <span className="popup-meta-value" style={{ fontSize: '11px' }}>
                              {areaInfo.storedFormatted}
                            </span>
                          </div>
                        )}
                        <div className="popup-meta-item">
                          <span className="popup-meta-label">Population</span>
                          <span className="popup-meta-value">
                            {village.population != null ? village.population.toLocaleString() : 'N/A'}
                          </span>
                        </div>
                      </div>

                      <div className="popup-status-note">
                        <span
                          className={`boundary-indicator-dot ${village.boundary ? 'has-boundary' : 'no-boundary'
                            }`}
                        ></span>
                        <span>
                          {getGeometryValidityDisplay(village).shortLabel} &bull;{' '}
                          {getRegistryStatusDisplay(village).label} &bull;{' '}
                          {getMonitoringStatusDisplay(village).label}
                        </span>
                      </div>

                      <button
                        type="button"
                        className="btn-popup-select"
                        onClick={() => onSelectVillage(village)}
                      >
                        Inspect Spatial Unit
                      </button>
                    </div>
                  </Popup>
                </Marker>
              );
            })}
          </MapContainer>

          {/* Floating Map Legend */}
          <div className="map-legend">
            <span className="legend-title">
              <Layers size={12} style={{ display: 'inline', marginRight: 4, verticalAlign: 'middle' }} />
              Symbology Legend
            </span>
            <div className="legend-items">
              <div className="legend-item">
                <span className="legend-pin green"></span>
                <span>Monitored Village Centroid</span>
              </div>
              <div className="legend-item">
                <span className="legend-pin amber"></span>
                <span>Active Selected Unit</span>
              </div>
              <div className="legend-item">
                <span className="legend-polygon"></span>
                <span>PostGIS MultiPolygon Boundary</span>
              </div>
            </div>
          </div>

          {/* AI LULC Classification Legend (Floating Top-Right when active) */}
          {lulcData && lulcData.breakdown && lulcData.breakdown.length > 0 && (
            <div
              className="map-legend"
              style={{
                position: 'absolute',
                top: '16px',
                right: isInspectorCollapsed ? '16px' : '360px',
                bottom: 'auto',
                maxWidth: '340px',
                background: '#FFFFFF',
                border: '1px solid var(--color-border)',
                boxShadow: 'var(--shadow-md)',
                zIndex: 800,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
                <span className="legend-title" style={{ display: 'flex', alignItems: 'center', gap: '5px', color: 'var(--color-primary-dark)', fontWeight: 700, marginBottom: 0 }}>
                  <Sparkles size={13} style={{ color: 'var(--color-primary)' }} aria-hidden="true" />
                  <span>AI Land Cover ({activeVillage?.name})</span>
                </span>
                <span className="badge badge-green" style={{ fontSize: '11.5px', padding: '2px 7px' }}>
                  {formatAreaWithSqKm(lulcData.total_area_hectares) || `${lulcData.total_area_hectares} ha`}
                </span>
              </div>
              <div className="legend-items" style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '4px 8px' }}>
                {lulcData.breakdown.map((item) => (
                  <div key={`legend-${item.class_id}`} className="legend-item" style={{ alignItems: 'center', fontSize: '11px' }}>
                    <span
                      style={{
                        width: '11px',
                        height: '11px',
                        borderRadius: '2px',
                        backgroundColor: item.color,
                        display: 'inline-block',
                        marginRight: '6px',
                        border: '1px solid rgba(0,0,0,0.15)',
                        flexShrink: 0,
                      }}
                    ></span>
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {item.name}: <strong>{item.hectares} ha</strong>
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Spatial Inspector Panel */}
        <SpatialInspector
          selectedVillage={activeVillage}
          lulcData={lulcData}
          onClearSelection={() => onSelectVillage(null)}
          onNavigateToSatellite={onNavigateToSatellite}
          onCenterOnVillage={() => {
            if (activeVillage) {
              onSelectVillage({ ...activeVillage });
            }
          }}
          isCollapsed={isInspectorCollapsed}
          onToggleCollapse={() => setIsInspectorCollapsed(!isInspectorCollapsed)}
          validVillages={validVillages}
          onSelectVillage={onSelectVillage}
        />
      </div>
    </div>
  );
}

export default VillageMap;