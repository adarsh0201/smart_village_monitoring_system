import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  CircleMarker,
  GeoJSON,
  ImageOverlay,
  LayersControl,
  MapContainer,
  TileLayer,
  useMap,
  useMapEvents,
} from 'react-leaflet';
import { AlertCircle, Crosshair, Loader2, Map as MapIcon } from 'lucide-react';
import {
  fetchPhase4DeltaMap,
  normalizePhase4ApiError,
  probePhase4DeltaPixel,
} from '../../services/phase4Api';

function FitBoundsToOverlay({ bounds }) {
  const map = useMap();
  useEffect(() => {
    if (bounds && bounds.length === 2) {
      map.fitBounds(bounds, { padding: [24, 24], animate: false });
    }
  }, [map, bounds]);
  return null;
}

function MapClickProbeHandler({ enabled, onMapClick }) {
  useMapEvents({
    click(event) {
      if (!enabled || !event?.latlng) return;
      onMapClick(event.latlng);
    },
  });
  return null;
}

export function Phase4DeltaMap({
  villageId,
  villageName,
  boundaryGeoJson = null,
  activeLayer,
  layerConfig = null,
  layerAvailability = null,
  opacity = 0.85,
  fromYear = 2024,
  toYear = 2026,
}) {
  const [overlayState, setOverlayState] = useState({
    objectUrl: null,
    bounds: null,
    renderingCrs: null,
    width: null,
    height: null,
  });
  const [overlayVisible, setOverlayVisible] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorInfo, setErrorInfo] = useState(null);
  const activeUrlRef = useRef(null);

  const probeContextKey = `${villageId ?? ''}::${activeLayer ?? ''}::${fromYear}_${toYear}::${Boolean(layerAvailability?.available)}`;
  const [probeState, setProbeState] = useState({
    contextKey: probeContextKey,
    loading: false,
    result: null,
    error: null,
    clickedLatLng: null,
  });
  const probeControllerRef = useRef(null);
  const probeSeqRef = useRef(0);

  const currentProbeState =
    probeState.contextKey === probeContextKey
      ? probeState
      : {
          contextKey: probeContextKey,
          loading: false,
          result: null,
          error: null,
          clickedLatLng: null,
        };

  const revokeUrl = (url) => {
    if (url && typeof URL.revokeObjectURL === 'function') {
      URL.revokeObjectURL(url);
    }
  };

  useEffect(() => {
    return () => {
      revokeUrl(activeUrlRef.current);
      activeUrlRef.current = null;
      if (probeControllerRef.current) {
        probeControllerRef.current.abort();
        probeControllerRef.current = null;
      }
    };
  }, []);

  const isAvailable = Boolean(layerAvailability?.available);
  const exclusionReason = layerAvailability?.exclusion_reason;

  useEffect(() => {
    probeSeqRef.current += 1;
    if (probeControllerRef.current) {
      probeControllerRef.current.abort();
      probeControllerRef.current = null;
    }
  }, [villageId, activeLayer, fromYear, toYear, isAvailable]);

  const handleMapClick = useCallback(
    (latlng) => {
      if (!villageId || !activeLayer || !isAvailable) {
        return;
      }
      const lat = Number(latlng?.lat);
      const lon = Number(latlng?.lng);
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
        return;
      }

      if (probeControllerRef.current) {
        probeControllerRef.current.abort();
      }
      const controller = new AbortController();
      probeControllerRef.current = controller;
      const requestSeq = ++probeSeqRef.current;
      const requestContextKey = `${villageId ?? ''}::${activeLayer ?? ''}::${fromYear}_${toYear}::${Boolean(isAvailable)}`;

      setProbeState({
        contextKey: requestContextKey,
        loading: true,
        result: null,
        error: null,
        clickedLatLng: { lat, lng: lon },
      });

      probePhase4DeltaPixel(villageId, activeLayer, lat, lon, {
        fromYear,
        toYear,
        signal: controller.signal,
      })
        .then((res) => {
          if (controller.signal.aborted || requestSeq !== probeSeqRef.current) {
            return;
          }
          setProbeState({
            contextKey: requestContextKey,
            loading: false,
            result: res,
            error: null,
            clickedLatLng: { lat, lng: lon },
          });
        })
        .catch(async (err) => {
          const normalized = await normalizePhase4ApiError(err);
          if (
            normalized.code === 'CANCELED' ||
            controller.signal.aborted ||
            requestSeq !== probeSeqRef.current
          ) {
            return;
          }
          setProbeState({
            contextKey: requestContextKey,
            loading: false,
            result: null,
            error: normalized,
            clickedLatLng: { lat, lng: lon },
          });
        })
        .finally(() => {
          if (probeControllerRef.current === controller) {
            probeControllerRef.current = null;
          }
        });
    },
    [villageId, activeLayer, fromYear, toYear, isAvailable]
  );

  useEffect(() => {
    if (!villageId || !activeLayer || !isAvailable) {
      revokeUrl(activeUrlRef.current);
      activeUrlRef.current = null;
      setOverlayState({ objectUrl: null, bounds: null, renderingCrs: null, width: null, height: null });
      setLoading(false);
      setErrorInfo(
        exclusionReason
          ? { code: 'EXCLUDED_WITH_REASON', message: exclusionReason }
          : null
      );
      return undefined;
    }

    const controller = new AbortController();
    setLoading(true);
    setOverlayVisible(false);
    setErrorInfo(null);

    fetchPhase4DeltaMap(villageId, activeLayer, { opacity, fromYear, toYear, signal: controller.signal })
      .then((res) => {
        if (controller.signal.aborted) {
          revokeUrl(res.objectUrl);
          return;
        }
        const prevUrl = activeUrlRef.current;
        activeUrlRef.current = res.objectUrl;
        setOverlayState({
          objectUrl: res.objectUrl,
          bounds: res.boundsWgs84Leaflet,
          renderingCrs: res.renderingCrs,
          width: res.width,
          height: res.height,
        });
        requestAnimationFrame(() => {
          setOverlayVisible(true);
        });
        if (prevUrl && prevUrl !== res.objectUrl) {
          revokeUrl(prevUrl);
        }
      })
      .catch(async (err) => {
        const normalized = await normalizePhase4ApiError(err);
        if (normalized.code === 'CANCELED') return;
        setErrorInfo(normalized);
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [villageId, activeLayer, fromYear, toYear, isAvailable, exclusionReason, opacity]);

  const fallbackCenter = [26.8, 80.5];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
      <div
        style={{
          position: 'relative',
          height: 'clamp(440px, 56vh, 540px)',
          width: '100%',
          borderRadius: 'var(--radius-md)',
          overflow: 'hidden',
          border: '1px solid var(--color-border)',
          background: 'var(--color-surface-muted)',
        }}
      >
        <MapContainer
          center={fallbackCenter}
          zoom={13}
          style={{ height: '100%', width: '100%' }}
          scrollWheelZoom={true}
        >
          <LayersControl position="topright">
            <LayersControl.BaseLayer name="CartoDB Positron (Light)">
              <TileLayer
                attribution='&copy; <a href="https://carto.com/attributions" target="_blank" rel="noreferrer">CARTO</a>'
                url="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png"
                maxNativeZoom={19}
                maxZoom={22}
              />
            </LayersControl.BaseLayer>
            <LayersControl.BaseLayer name="OpenStreetMap">
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                maxZoom={19}
              />
            </LayersControl.BaseLayer>
            <LayersControl.BaseLayer checked name="Esri World Imagery">
              <TileLayer
                attribution="Tiles &copy; Esri"
                url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
                maxNativeZoom={18}
                maxZoom={22}
              />
            </LayersControl.BaseLayer>
          </LayersControl>

          {overlayState.objectUrl && overlayState.bounds && (
            <>
              <ImageOverlay
                key={`${villageId}-${activeLayer}-${overlayState.objectUrl}`}
                url={overlayState.objectUrl}
                bounds={overlayState.bounds}
                opacity={overlayVisible ? 1 : 0}
                className="gd-raster-overlay"
                eventHandlers={{
                  load: () => setOverlayVisible(true),
                }}
                zIndex={450}
              />
              <FitBoundsToOverlay bounds={overlayState.bounds} />
            </>
          )}

          {boundaryGeoJson && (
            <GeoJSON
              key={`phase4-boundary-${villageId}`}
              data={boundaryGeoJson}
              style={{
                color: '#1e293b',
                weight: 2,
                fillOpacity: 0,
                dashArray: '4, 4',
              }}
            />
          )}

          <MapClickProbeHandler
            enabled={Boolean(villageId && activeLayer && isAvailable)}
            onMapClick={handleMapClick}
          />

          {currentProbeState.clickedLatLng && (
            <CircleMarker
              center={[currentProbeState.clickedLatLng.lat, currentProbeState.clickedLatLng.lng]}
              radius={6}
              interactive={false}
              pathOptions={{
                color: '#0f172a',
                weight: 2,
                fillColor: '#f8fafc',
                fillOpacity: 0.9,
              }}
            />
          )}
        </MapContainer>

        {loading && (
          <div
            role="status"
            style={{
              position: 'absolute',
              inset: 0,
              zIndex: 1000,
              background: 'rgba(248, 250, 252, 0.78)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              fontSize: '13px',
              fontWeight: 600,
              color: 'var(--color-text-primary)',
            }}
          >
            <Loader2 size={18} className="spin" />
            Loading {activeLayer} PNG overlay for {villageName || `Village ${villageId}`}...
          </div>
        )}

        {!loading && errorInfo && (
          <div
            role="alert"
            style={{
              position: 'absolute',
              inset: 0,
              zIndex: 1000,
              background: 'rgba(255, 251, 235, 0.92)',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              padding: '20px',
              textAlign: 'center',
              gap: '8px',
            }}
          >
            <AlertCircle size={22} style={{ color: 'var(--color-warning)' }} />
            <strong style={{ fontSize: '13px' }}>{errorInfo.code}</strong>
            <span style={{ fontSize: '12px', color: 'var(--color-text-secondary)', maxWidth: '420px' }}>
              {errorInfo.message}
            </span>
          </div>
        )}
      </div>

      {/* Scientific Diverging Legend */}
      {layerConfig && (
        <div
          style={{
            padding: '12px 14px',
            borderRadius: 'var(--radius-md)',
            border: '1px solid var(--color-border)',
            background: 'var(--color-surface-muted)',
            fontSize: '12px',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
            <strong>
              <MapIcon size={14} style={{ verticalAlign: 'text-bottom', marginRight: 6 }} />
              {layerConfig.display_name} ({layerConfig.unit})
            </strong>
            <span style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
              {overlayState.renderingCrs || 'EPSG:3857'}
              {overlayState.width && overlayState.height ? ` • ${overlayState.width}×${overlayState.height} px` : ''}
            </span>
          </div>

          <div
            style={{
              height: '12px',
              borderRadius: '6px',
              border: '1px solid var(--color-border)',
              background: `linear-gradient(to right, ${layerConfig.negative_color}, ${layerConfig.neutral_color} 50%, ${layerConfig.positive_color})`,
            }}
          />

          <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 4, fontFamily: 'var(--font-mono)', fontSize: '11px' }}>
            <span>&le; {layerConfig.min_val}</span>
            <span>0 (No Change)</span>
            <span>&ge; +{layerConfig.max_val}</span>
          </div>

          <div style={{ marginTop: 6, fontSize: '11px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
            <div>{layerConfig.nodata_behavior}</div>
            <div>{layerConfig.pole_clamping_disclosure}</div>
          </div>
        </div>
      )}

      {/* Native GeoTIFF Pixel Probe Readout */}
      <div
        style={{
          padding: '12px 14px',
          borderRadius: 'var(--radius-md)',
          border: '1px solid var(--color-border)',
          background: 'var(--color-surface)',
          fontSize: '12px',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6, flexWrap: 'wrap', gap: 8 }}>
          <strong>
            <Crosshair size={14} style={{ verticalAlign: 'text-bottom', marginRight: 6 }} />
            Inspect a Location ({layerConfig?.display_name || activeLayer})
          </strong>
          <span style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
            Unit: {currentProbeState.result?.interpretation?.unit || layerConfig?.unit || 'native'}
          </span>
        </div>

        {!isAvailable && (
          <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
            Pixel probing is disabled while {activeLayer || 'this layer'} is unavailable or excluded.
          </div>
        )}

        {isAvailable && !currentProbeState.loading && !currentProbeState.result && !currentProbeState.error && (
          <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
            Click anywhere on the map to sample the underlying float32 GeoTIFF pixel at that coordinate.
          </div>
        )}

        {currentProbeState.loading && (
          <div role="status" style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '12px', color: 'var(--color-text-primary)' }}>
            <Loader2 size={14} className="spin" />
            <span>
              Sampling {activeLayer} at{' '}
              {currentProbeState.clickedLatLng
                ? `${currentProbeState.clickedLatLng.lat.toFixed(5)}, ${currentProbeState.clickedLatLng.lng.toFixed(5)}`
                : 'selected coordinate'}
              ...
            </span>
          </div>
        )}

        {!currentProbeState.loading && currentProbeState.error && (
          <div role="alert" style={{ color: 'var(--color-danger, #b91c1c)', fontSize: '12px', lineHeight: 1.45 }}>
            <strong>{currentProbeState.error.code}:</strong> {currentProbeState.error.message}
            {currentProbeState.clickedLatLng && (
              <div style={{ marginTop: 4, fontSize: '11px', color: 'var(--color-text-secondary)', fontFamily: 'var(--font-mono)' }}>
                Clicked WGS84: {currentProbeState.clickedLatLng.lat.toFixed(6)}, {currentProbeState.clickedLatLng.lng.toFixed(6)}
              </div>
            )}
          </div>
        )}

        {!currentProbeState.loading && currentProbeState.result && (
          <div style={{ display: 'grid', gap: '6px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: 8 }}>
              <span style={{ color: 'var(--color-text-secondary)' }}>Sampled Value:</span>
              {currentProbeState.result.source_pixel?.valid === true &&
              typeof currentProbeState.result.source_pixel?.value === 'number' &&
              Number.isFinite(currentProbeState.result.source_pixel.value) ? (
                <strong style={{ fontFamily: 'var(--font-mono)', fontSize: '14px' }}>
                  {currentProbeState.result.source_pixel.value.toFixed(4)}{' '}
                  <span style={{ fontWeight: 400, fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                    ({currentProbeState.result.interpretation?.unit || layerConfig?.unit || 'dimensionless'})
                  </span>
                </strong>
              ) : (
                <span className="badge badge-gray" style={{ fontFamily: 'var(--font-mono)' }}>
                  {currentProbeState.result.source_pixel?.status === 'outside_raster'
                    ? 'Outside Raster Extent (null)'
                    : 'NoData / Masked (null)'}
                </span>
              )}
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', fontSize: '11px', fontFamily: 'var(--font-mono)', color: 'var(--color-text-secondary)' }}>
              <span>
                WGS84: {Number(currentProbeState.result.coordinates?.latitude).toFixed(6)},{' '}
                {Number(currentProbeState.result.coordinates?.longitude).toFixed(6)}
              </span>
              {currentProbeState.result.source_pixel?.row !== undefined &&
                currentProbeState.result.source_pixel?.col !== undefined && (
                  <span>
                    Row {currentProbeState.result.source_pixel.row}, Col {currentProbeState.result.source_pixel.col}
                  </span>
                )}
              {currentProbeState.result.source_pixel?.crs && (
                <span>CRS: {currentProbeState.result.source_pixel.crs}</span>
              )}
              {currentProbeState.result.source_pixel?.dtype && (
                <span>dtype: {currentProbeState.result.source_pixel.dtype}</span>
              )}
              {currentProbeState.result.source_pixel?.nodata !== undefined && (
                <span>NoData: {currentProbeState.result.source_pixel.nodata}</span>
              )}
            </div>

            <div style={{ fontSize: '11px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
              {currentProbeState.result.interpretation?.comparison
                ? `${currentProbeState.result.interpretation.comparison} • `
                : ''}
              {currentProbeState.result.interpretation?.note ||
                'Single-pixel spectral or backscatter difference; does not establish village-wide change or environmental causation.'}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default Phase4DeltaMap;
