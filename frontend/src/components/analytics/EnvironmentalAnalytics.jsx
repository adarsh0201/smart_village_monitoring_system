import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  GeoJSON,
  ImageOverlay,
  MapContainer,
  ScaleControl,
  TileLayer,
  useMap,
  useMapEvents,
} from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  Download,
  Droplet,
  Info,
  Layers,
  Leaf,
  LocateFixed,
  Maximize2,
  Minimize2,
  Radar,
  RefreshCw,
  Search,
  Sliders,
} from 'lucide-react';
import {
  computeSceneIndices,
  fetchVillageEnvironmentRaster,
  getSceneIndices,
  getVillageEnvironmentLayers,
  getVillageLulcAnalytics,
} from '../../services/api';
import {
  ENV_LAYERS,
  NODATA_EXPLANATION,
  UNAVAILABLE_LABEL,
  computeObservationCoveragePct,
  formatEnvValue,
  getGeoJsonBounds,
  getVillageBoundaryNotice,
} from '../../utils/environmentAnalyticsHelpers';
import { getVillageSensorAvailability } from '../../utils/villageRegistryHelpers';
import {
  DEFAULT_MODEL_ID,
  isLulcAnalyticsMatchingModel,
  resolveModelOptionMeta,
} from '../../utils/lulcClassPalette';
import LandCoverCompositionPanel from './LandCoverCompositionPanel';

const DEFAULT_CENTER = [26.8, 77.5];

const isOpticalSentinel2Scene = (scene) => {
  if (!scene) return false;
  const sceneId = String(scene.scene_id || '').toUpperCase();
  const collection = String(scene.collection || '').toLowerCase();
  const isS1 =
    sceneId.includes('S1A') ||
    sceneId.includes('S1B') ||
    sceneId.includes('S1D') ||
    collection.includes('sentinel-1') ||
    collection.includes('sar');
  const isS2 =
    sceneId.includes('S2A') ||
    sceneId.includes('S2B') ||
    collection.includes('sentinel-2') ||
    collection.includes('s2');
  return isS2 && !isS1;
};

function EnvMapController({ bounds, center, recenterTick }) {
  const map = useMap();

  useEffect(() => {
    map.invalidateSize();
    const timer = setTimeout(() => map.invalidateSize(), 180);
    return () => clearTimeout(timer);
  }, [map]);

  useEffect(() => {
    if (bounds) {
      map.fitBounds(bounds, { padding: [24, 24], maxZoom: 15, animate: true });
    } else if (center) {
      map.setView(center, 13, { animate: true });
    }
  }, [map, bounds, center, recenterTick]);

  return null;
}

function EnvMapClickHandler({ onPickPoint }) {
  useMapEvents({
    click(e) {
      if (e?.latlng) {
        onPickPoint({ lat: e.latlng.lat, lng: e.latlng.lng });
      }
    },
  });
  return null;
}

export function EnvironmentalAnalytics({
  villages = [],
  selectedVillage = null,
  onSelectVillage = () => {},
  scenes = [],
  selectedModelId = DEFAULT_MODEL_ID,
  onSelectModel = () => {},
  availableModels = [],
  modelsLoadError = null,
  onNavigateToSatellite = () => {},
  onNavigateToChange = null,
  initialIndex = 'ndvi',
}) {
  const normalizedInitial =
    initialIndex && ENV_LAYERS[initialIndex] ? initialIndex : 'ndvi';

  const [activeLayer, setActiveLayer] = useState(normalizedInitial);
  const [villageSearch, setVillageSearch] = useState('');
  const [stateFilter, setStateFilter] = useState('ALL');
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [selectedSceneId, setSelectedSceneId] = useState('');
  const [showBoundary, setShowBoundary] = useState(true);
  const [overlayOpacity, setOverlayOpacity] = useState(0.82);
  const [recenterTick, setRecenterTick] = useState(0);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [pickedPoint, setPickedPoint] = useState(null);
  const [selectedLulcClassId, setSelectedLulcClassId] = useState(null);
  const [lulcRetryTick, setLulcRetryTick] = useState(0);
  const [isComputing, setIsComputing] = useState(false);
  const [computeNotice, setComputeNotice] = useState(null);

  const [indicesState, setIndicesState] = useState({ sceneId: '', data: [], settled: false });
  const [lulcState, setLulcState] = useState({
    key: '',
    villageId: '',
    modelId: '',
    data: null,
    error: null,
    settled: false,
  });
  const [envLayersState, setEnvLayersState] = useState({ key: '', data: null, settled: false });
  const [rasterOverlayState, setRasterOverlayState] = useState({
    key: '',
    status: 'idle',
    objectUrl: null,
    bounds: null,
    modelId: null,
    error: null,
  });

  const mapWrapperRef = useRef(null);
  const activeObjectUrlRef = useRef(null);
  const rasterReqSeqRef = useRef(0);

  const targetVillageId = selectedVillage?.id ?? (villages[0]?.id ?? '');
  const activeVillageObj = useMemo(
    () => villages.find((v) => String(v.id) === String(targetVillageId)) || villages[0] || null,
    [villages, targetVillageId]
  );

  const statesList = useMemo(() => {
    const set = new Set(villages.map((v) => v.state).filter(Boolean));
    return ['ALL', ...Array.from(set).sort()];
  }, [villages]);

  const filteredVillages = useMemo(() => {
    const q = villageSearch.trim().toLowerCase();
    return villages.filter((v) => {
      if (stateFilter !== 'ALL' && v.state !== stateFilter) return false;
      if (!q) return true;
      return (
        String(v.name || '').toLowerCase().includes(q) ||
        String(v.district || '').toLowerCase().includes(q) ||
        String(v.state || '').toLowerCase().includes(q) ||
        String(v.id || '').includes(q)
      );
    });
  }, [villages, stateFilter, villageSearch]);

  const villageScenes = useMemo(
    () =>
      scenes
        .filter((s) => String(s.village) === String(targetVillageId) && isOpticalSentinel2Scene(s))
        .sort((a, b) => new Date(b.acquisition_date || 0) - new Date(a.acquisition_date || 0)),
    [scenes, targetVillageId]
  );

  const activeSceneId = useMemo(() => {
    if (villageScenes.length === 0) return '';
    const exists = villageScenes.some((s) => String(s.id) === String(selectedSceneId));
    return exists ? selectedSceneId : String(villageScenes[0].id);
  }, [villageScenes, selectedSceneId]);

  const activeSceneObj = useMemo(
    () => villageScenes.find((s) => String(s.id) === String(activeSceneId)) || null,
    [villageScenes, activeSceneId]
  );

  // Fetch per-scene optical indices (NDVI, NDWI, SAVI, MNDWI)
  useEffect(() => {
    if (!activeSceneId) return undefined;
    let isCurrent = true;
    getSceneIndices(activeSceneId)
      .then((data) => {
        if (isCurrent) {
          setIndicesState({
            sceneId: String(activeSceneId),
            data: Array.isArray(data) ? data : [],
            settled: true,
          });
        }
      })
      .catch(() => {
        if (isCurrent) {
          setIndicesState({ sceneId: String(activeSceneId), data: [], settled: true });
        }
      });
    return () => {
      isCurrent = false;
    };
  }, [activeSceneId]);

  const lulcKey = targetVillageId ? `${targetVillageId}:${selectedModelId}` : '';

  // Fetch model-specific LULC analytics & raster bounds with cancellation
  useEffect(() => {
    if (!targetVillageId || !lulcKey) return undefined;
    const controller = new AbortController();
    getVillageLulcAnalytics(targetVillageId, {
      modelId: selectedModelId,
      signal: controller.signal,
    })
      .then((res) => {
        if (controller.signal.aborted) return;
        if (res && res.available && isLulcAnalyticsMatchingModel(res, targetVillageId, selectedModelId)) {
          setLulcState({
            key: lulcKey,
            villageId: String(targetVillageId),
            modelId: selectedModelId,
            data: res,
            error: null,
            settled: true,
          });
        } else {
          setLulcState({
            key: lulcKey,
            villageId: String(targetVillageId),
            modelId: selectedModelId,
            data: null,
            error: res?.message || `Land cover statistics for ${selectedModelId} are unavailable for this village.`,
            settled: true,
          });
        }
      })
      .catch((err) => {
        if (controller.signal.aborted || err?.name === 'CanceledError') return;
        setLulcState({
          key: lulcKey,
          villageId: String(targetVillageId),
          modelId: selectedModelId,
          data: null,
          error:
            err?.response?.data?.error ||
            `Unable to load land cover statistics for ${selectedModelId}.`,
          settled: true,
        });
      });
    return () => controller.abort();
  }, [targetVillageId, selectedModelId, lulcKey, lulcRetryTick]);

  const envLayersKey = targetVillageId
    ? `${targetVillageId}:${activeSceneId || 'latest'}:${selectedModelId}`
    : '';

  // Fetch single-period boundary-clipped layer availability & polygon-masked stats
  useEffect(() => {
    if (!targetVillageId || !envLayersKey) return undefined;
    const controller = new AbortController();
    getVillageEnvironmentLayers(targetVillageId, {
      sceneId: activeSceneId || null,
      modelId: selectedModelId,
      signal: controller.signal,
    })
      .then((res) => {
        if (!controller.signal.aborted) {
          setEnvLayersState({ key: envLayersKey, data: res, settled: true });
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setEnvLayersState({ key: envLayersKey, data: null, settled: true });
        }
      });
    return () => controller.abort();
  }, [targetVillageId, activeSceneId, selectedModelId, envLayersKey, lulcRetryTick]);

  const envLayers =
    envLayersState.key === envLayersKey && envLayersState.data?.layers
      ? envLayersState.data.layers
      : null;

  const lulcLoading = Boolean(lulcKey) && lulcState.key !== lulcKey;
  const lulcData =
    lulcState.key === lulcKey && isLulcAnalyticsMatchingModel(lulcState.data, targetVillageId, selectedModelId)
      ? lulcState.data
      : null;
  const lulcError = lulcState.key === lulcKey ? lulcState.error : null;

  const activeModelMeta = useMemo(
    () => resolveModelOptionMeta(selectedModelId, availableModels),
    [selectedModelId, availableModels]
  );

  const supportedLayers = useMemo(() => {
    return [
      ENV_LAYERS.satellite,
      ENV_LAYERS.ndvi,
      ENV_LAYERS.ndwi,
      ENV_LAYERS.sar_vv,
      ENV_LAYERS.sar_vh,
      ENV_LAYERS.lulc,
    ];
  }, []);

  const effectiveLayerId = activeLayer;
  const currentLayerInfo = ENV_LAYERS[effectiveLayerId] || ENV_LAYERS.ndvi;

  const rasterContextKey =
    targetVillageId && effectiveLayerId !== 'satellite'
      ? `${targetVillageId}:${effectiveLayerId}:${
          effectiveLayerId === 'ndvi' || effectiveLayerId === 'ndwi'
            ? activeSceneId || 'latest'
            : effectiveLayerId === 'lulc'
              ? selectedModelId
              : 'latest'
        }:${effectiveLayerId === 'lulc' && selectedLulcClassId !== null ? selectedLulcClassId : 'all'}:${lulcRetryTick}`
      : '';

  // Fetch boundary-clipped EPSG:3857 RGBA PNG overlay with stale-response protection
  useEffect(() => {
    if (!rasterContextKey || !targetVillageId || effectiveLayerId === 'satellite') {
      return undefined;
    }
    const controller = new AbortController();
    const seq = ++rasterReqSeqRef.current;

    fetchVillageEnvironmentRaster(targetVillageId, effectiveLayerId, {
      sceneId: effectiveLayerId === 'ndvi' || effectiveLayerId === 'ndwi' ? activeSceneId || null : null,
      opacity: 1.0,
      classId: effectiveLayerId === 'lulc' ? selectedLulcClassId : null,
      modelId: effectiveLayerId === 'lulc' ? selectedModelId : null,
      signal: controller.signal,
    })
      .then((res) => {
        if (controller.signal.aborted || seq !== rasterReqSeqRef.current) {
          if (res?.objectUrl) URL.revokeObjectURL(res.objectUrl);
          return;
        }
        if (effectiveLayerId === 'lulc' && res.modelId && res.modelId !== selectedModelId) {
          if (res?.objectUrl) URL.revokeObjectURL(res.objectUrl);
          setRasterOverlayState({
            key: rasterContextKey,
            status: 'error',
            objectUrl: null,
            bounds: null,
            modelId: null,
            error: `Model identity mismatch (expected ${selectedModelId}, received ${res.modelId}).`,
          });
          return;
        }
        if (activeObjectUrlRef.current && activeObjectUrlRef.current !== res.objectUrl) {
          URL.revokeObjectURL(activeObjectUrlRef.current);
        }
        activeObjectUrlRef.current = res.objectUrl;
        setRasterOverlayState({
          key: rasterContextKey,
          status: 'ready',
          objectUrl: res.objectUrl,
          bounds: res.bounds,
          modelId: res.modelId || (effectiveLayerId === 'lulc' ? selectedModelId : null),
          error: null,
        });
      })
      .catch((err) => {
        if (controller.signal.aborted || seq !== rasterReqSeqRef.current) return;
        const msg =
          err?.response?.status === 404
            ? effectiveLayerId === 'lulc'
              ? `No ${activeModelMeta.shortLabel} land cover prediction is available for this village.`
              : `No ${currentLayerInfo.shortLabel} raster is available for this village.`
            : 'Unable to render this environmental raster overlay.';
        setRasterOverlayState({
          key: rasterContextKey,
          status: 'error',
          objectUrl: null,
          bounds: null,
          modelId: null,
          error: msg,
        });
      });

    return () => controller.abort();
  }, [
    rasterContextKey,
    targetVillageId,
    effectiveLayerId,
    activeSceneId,
    selectedModelId,
    selectedLulcClassId,
    currentLayerInfo.shortLabel,
    activeModelMeta.shortLabel,
  ]);

  // Revoke final object URL on unmount
  useEffect(() => {
    return () => {
      if (activeObjectUrlRef.current) {
        URL.revokeObjectURL(activeObjectUrlRef.current);
        activeObjectUrlRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    const handleFsChange = () => {
      setIsFullscreen(Boolean(document.fullscreenElement));
    };
    document.addEventListener('fullscreenchange', handleFsChange);
    return () => document.removeEventListener('fullscreenchange', handleFsChange);
  }, []);

  const indicesData =
    activeSceneId && indicesState.sceneId === String(activeSceneId) ? indicesState.data : [];
  const loadingIndices =
    Boolean(activeSceneId) && (indicesState.sceneId !== String(activeSceneId) || !indicesState.settled);

  const currentRasterOverlay =
    rasterContextKey && rasterOverlayState.key === rasterContextKey ? rasterOverlayState : null;
  const loadingRaster =
    Boolean(rasterContextKey) && (!currentRasterOverlay || currentRasterOverlay.status === 'idle');

  const findIndexRecord = (code) =>
    indicesData.find((item) => String(item.index_type || '').toLowerCase() === code) || null;

  const ndviRecord = findIndexRecord('ndvi');
  const ndwiRecord = findIndexRecord('ndwi');
  const activeIndexRecord =
    activeLayer === 'ndvi' ? ndviRecord : activeLayer === 'ndwi' ? ndwiRecord : null;

  const sensorAvail = useMemo(
    () => (activeVillageObj ? getVillageSensorAvailability(activeVillageObj, scenes) : null),
    [activeVillageObj, scenes]
  );

  const boundaryNotice = useMemo(
    () => getVillageBoundaryNotice(activeVillageObj),
    [activeVillageObj]
  );

  const geoBounds = useMemo(
    () => getGeoJsonBounds(activeVillageObj?.boundary),
    [activeVillageObj]
  );
  const overlayBounds = currentRasterOverlay?.bounds || envLayers?.[effectiveLayerId]?.bounds_wgs84_leaflet || lulcData?.bounds || geoBounds || null;

  const villageCenter = useMemo(() => {
    if (!activeVillageObj) return DEFAULT_CENTER;
    const lat = activeVillageObj.latitude ?? activeVillageObj.location?.coordinates?.[1];
    const lng = activeVillageObj.longitude ?? activeVillageObj.location?.coordinates?.[0];
    if (Number.isFinite(Number(lat)) && Number.isFinite(Number(lng))) {
      return [Number(lat), Number(lng)];
    }
    return DEFAULT_CENTER;
  }, [activeVillageObj]);

  const activeLayerMeta = envLayers?.[effectiveLayerId] || null;

  const observationPeriodLabel = useMemo(() => {
    if (activeLayerMeta?.observation_date) {
      return activeLayerMeta.observation_date;
    }
    if (activeSceneObj?.acquisition_date) {
      return new Date(activeSceneObj.acquisition_date).toLocaleDateString(undefined, {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
      });
    }
    return UNAVAILABLE_LABEL;
  }, [activeLayerMeta, activeSceneObj]);

  const ndviEnvStats = envLayers?.ndvi?.stats || null;
  const ndwiEnvStats = envLayers?.ndwi?.stats || null;
  const sarVvEnv = envLayers?.sar_vv || null;
  const sarVhEnv = envLayers?.sar_vh || null;

  const coveragePct =
    ndviEnvStats?.coverage_pct ??
    ndwiEnvStats?.coverage_pct ??
    computeObservationCoveragePct(ndviRecord || ndwiRecord, null);

  const ndviOverviewMean = ndviEnvStats?.mean ?? ndviRecord?.mean ?? null;
  const ndwiOverviewMean = ndwiEnvStats?.mean ?? ndwiRecord?.mean ?? null;

  const sarAvailable = Boolean(sarVvEnv?.available || sarVhEnv?.available);
  const activeRasterUrl =
    effectiveLayerId !== 'satellite' && currentRasterOverlay?.status === 'ready'
      ? currentRasterOverlay.objectUrl
      : null;

  const handleComputeIndices = async () => {
    if (!activeSceneId) return;
    setIsComputing(true);
    setComputeNotice(null);
    try {
      const res = await computeSceneIndices(activeSceneId, {
        mask_clouds: true,
        overwrite: indicesData.length > 0,
      });
      if (Array.isArray(res?.indices)) {
        setIndicesState({ sceneId: String(activeSceneId), data: res.indices, settled: true });
        setComputeNotice({ type: 'success', text: 'Vegetation and surface-water layers updated.' });
      }
    } catch (err) {
      setComputeNotice({
        type: 'error',
        text: err?.response?.data?.error || err.message || 'Unable to generate index rasters.',
      });
    } finally {
      setIsComputing(false);
    }
  };

  const toggleFullscreen = () => {
    const el = mapWrapperRef.current;
    if (!el) return;
    if (!document.fullscreenElement) {
      el.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen?.().catch(() => {});
    }
  };

  // Derive plain-language polygon-masked stats for the currently selected indicator
  const activeStats = useMemo(() => {
    if (effectiveLayerId === 'ndvi' || effectiveLayerId === 'ndwi') {
      const rec = effectiveLayerId === 'ndvi' ? ndviRecord : ndwiRecord;
      const masked = envLayers?.[effectiveLayerId]?.stats || null;
      return {
        average: masked?.mean ?? rec?.mean ?? null,
        lowest: masked?.min ?? rec?.min_value ?? null,
        highest: masked?.max ?? rec?.max_value ?? null,
        variation: masked?.std ?? rec?.std_dev ?? null,
        median: masked?.median ?? rec?.median ?? null,
        validPixels: masked?.valid_pixel_count ?? rec?.valid_pixel_count ?? null,
        cloudPixels: rec?.cloud_pixel_count ?? null,
        coverage: masked?.coverage_pct ?? computeObservationCoveragePct(rec, null),
        unit: '',
        digits: 3,
      };
    }
    if (effectiveLayerId === 'sar_vv' || effectiveLayerId === 'sar_vh') {
      const masked = envLayers?.[effectiveLayerId]?.stats || null;
      return {
        average: masked?.mean ?? null,
        lowest: masked?.min ?? null,
        highest: masked?.max ?? null,
        variation: masked?.std ?? null,
        median: masked?.median ?? null,
        validPixels: masked?.valid_pixel_count ?? null,
        cloudPixels: null,
        coverage: masked?.coverage_pct ?? null,
        unit: ' dB',
        digits: 2,
      };
    }
    return {
      average: null,
      lowest: null,
      highest: null,
      variation: null,
      median: null,
      validPixels: envLayers?.lulc?.stats?.valid_pixel_count ?? null,
      cloudPixels: null,
      coverage: envLayers?.lulc?.stats?.coverage_pct ?? coveragePct,
      unit: '',
      digits: 3,
    };
  }, [effectiveLayerId, ndviRecord, ndwiRecord, envLayers, coveragePct]);

  const lulcClasses = useMemo(() => {
    if (!lulcData?.classes || typeof lulcData.classes !== 'object') return [];
    return Object.entries(lulcData.classes)
      .map(([name, info]) => ({
        name,
        hectares: Number(info?.hectares ?? info?.area_ha ?? 0),
        pct: Number(info?.percentage ?? info?.pct ?? 0),
        color: info?.color || '#2f6b4f',
      }))
      .filter((c) => Number.isFinite(c.pct) && c.pct > 0)
      .sort((a, b) => b.pct - a.pct);
  }, [lulcData]);

  return (
    <div className="env-analytics-page">
      {/* 1. Page Header & Searchable Village Selector */}
      <header className="env-header card">
        <div className="env-header__top">
          <div>
            <h1 className="page-title">Environment Analytics</h1>
            <p className="page-subtitle">
              Explore vegetation, surface water signals, and land characteristics using satellite
              observations.
            </p>
          </div>

          <div className="env-header__selector">
            <label htmlFor="env-state-filter" className="sr-only">
              Filter by State
            </label>
            <select
              id="env-state-filter"
              className="form-select env-state-select"
              value={stateFilter}
              onChange={(e) => setStateFilter(e.target.value)}
            >
              {statesList.map((st) => (
                <option key={st} value={st}>
                  {st === 'ALL' ? 'All States' : st}
                </option>
              ))}
            </select>

            <div className="env-search-wrap">
              <div className="search-input-wrapper env-search-box">
                <Search size={14} className="search-icon" aria-hidden="true" />
                <input
                  id="env-village-search"
                  type="search"
                  className="search-input"
                  aria-label="Search pilot villages"
                  aria-expanded={isSearchOpen && villageSearch.trim().length > 0}
                  aria-controls="env-village-suggestions"
                  placeholder="Search village or ID..."
                  value={villageSearch}
                  onFocus={() => setIsSearchOpen(true)}
                  onBlur={() => setTimeout(() => setIsSearchOpen(false), 160)}
                  onChange={(e) => {
                    setVillageSearch(e.target.value);
                    setIsSearchOpen(true);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Escape') {
                      setIsSearchOpen(false);
                    } else if (e.key === 'Enter' && filteredVillages.length > 0) {
                      e.preventDefault();
                      const first = filteredVillages[0];
                      setPickedPoint(null);
                      setSelectedLulcClassId(null);
                      setVillageSearch('');
                      setIsSearchOpen(false);
                      onSelectVillage(first);
                    }
                  }}
                />
              </div>

              {isSearchOpen && villageSearch.trim().length > 0 && (
                <div
                  id="env-village-suggestions"
                  className="env-search-dropdown"
                  role="listbox"
                  aria-label="Matching villages"
                >
                  {filteredVillages.length === 0 ? (
                    <div className="env-search-empty">No matching villages found.</div>
                  ) : (
                    filteredVillages.map((v) => (
                      <button
                        key={v.id}
                        type="button"
                        role="option"
                        aria-selected={String(v.id) === String(targetVillageId)}
                        className={`env-search-option ${
                          String(v.id) === String(targetVillageId) ? 'is-selected' : ''
                        }`}
                        onMouseDown={(e) => {
                          e.preventDefault();
                          setPickedPoint(null);
                          setSelectedLulcClassId(null);
                          setVillageSearch('');
                          setIsSearchOpen(false);
                          onSelectVillage(v);
                        }}
                      >
                        <strong>{v.name}</strong>
                        <span>
                          #{v.id} &bull; {v.district}, {v.state}
                        </span>
                      </button>
                    ))
                  )}
                </div>
              )}
            </div>

            <label htmlFor="analytics-village-select" className="sr-only">
              Select Village
            </label>
            <select
              id="analytics-village-select"
              className="form-select env-village-select"
              value={targetVillageId}
              onChange={(e) => {
                const found = villages.find((v) => String(v.id) === String(e.target.value));
                if (found) {
                  setPickedPoint(null);
                  setSelectedLulcClassId(null);
                  onSelectVillage(found);
                }
              }}
            >
              {filteredVillages.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} (#{v.id} &bull; {v.district}, {v.state})
                </option>
              ))}
            </select>
          </div>
        </div>

        {activeVillageObj && (
          <div className="env-header__meta">
            <span>
              <strong>Selected Village:</strong> {activeVillageObj.name} (#{activeVillageObj.id})
            </span>
            <span>
              <strong>Location:</strong> {activeVillageObj.district}, {activeVillageObj.state}
            </span>
            <span>
              <strong>Observation Period:</strong> {observationPeriodLabel}
            </span>
            <span>
              <strong>Data Availability:</strong> Optical: {sensorAvail?.s2Label || UNAVAILABLE_LABEL}{' '}
              &bull; Radar: {sensorAvail?.s1Label || UNAVAILABLE_LABEL}
            </span>
          </div>
        )}
      </header>

      {/* 2. Environmental Overview — Understanding your village */}
      <section className="env-overview" aria-labelledby="env-overview-heading">
        <div className="env-section-head">
          <h2 id="env-overview-heading" className="env-section-title">
            Understanding your village
          </h2>
          <p className="env-section-sub">
            Key satellite measurements for <strong>{activeVillageObj?.name || 'the selected village'}</strong>.
            Unavailable observations are marked as Unavailable, never zero.
          </p>
        </div>

        <div className="env-overview-grid">
          <article className={`env-kpi-card ${effectiveLayerId === 'ndvi' ? 'is-selected' : ''}`}>
            <div className="env-kpi-card__head">
              <div>
                <h3 className="env-kpi-card__title">Vegetation</h3>
                <span className="env-kpi-card__sub">NDVI &mdash; Vegetation Index</span>
              </div>
              <span className="env-kpi-card__icon env-kpi-card__icon--green" aria-hidden="true">
                <Leaf size={18} />
              </span>
            </div>
            <p className="env-kpi-card__desc">
              Understand how green the land appears in satellite imagery.
            </p>
            <div className="env-kpi-card__metric">
              <span className="env-kpi-card__value">{formatEnvValue(ndviOverviewMean, 3)}</span>
              <span className="env-kpi-card__meta">Average &bull; {observationPeriodLabel}</span>
            </div>
            <button
              type="button"
              className="env-kpi-card__action"
              onClick={() => setActiveLayer('ndvi')}
            >
              Explore vegetation map <ArrowRight size={13} aria-hidden="true" />
            </button>
          </article>

          <article className={`env-kpi-card ${effectiveLayerId === 'ndwi' ? 'is-selected' : ''}`}>
            <div className="env-kpi-card__head">
              <div>
                <h3 className="env-kpi-card__title">Surface Water Signal</h3>
                <span className="env-kpi-card__sub">NDWI &mdash; Water Index</span>
              </div>
              <span className="env-kpi-card__icon env-kpi-card__icon--teal" aria-hidden="true">
                <Droplet size={18} />
              </span>
            </div>
            <p className="env-kpi-card__desc">
              Explore areas that may contain surface water.
            </p>
            <div className="env-kpi-card__metric">
              <span className="env-kpi-card__value">{formatEnvValue(ndwiOverviewMean, 3)}</span>
              <span className="env-kpi-card__meta">Average (McFeeters Green &minus; NIR)</span>
            </div>
            <button
              type="button"
              className="env-kpi-card__action"
              onClick={() => setActiveLayer('ndwi')}
            >
              Explore water index map <ArrowRight size={13} aria-hidden="true" />
            </button>
          </article>

          <article
            className={`env-kpi-card ${
              effectiveLayerId === 'sar_vv' || effectiveLayerId === 'sar_vh' ? 'is-selected' : ''
            }`}
          >
            <div className="env-kpi-card__head">
              <div>
                <h3 className="env-kpi-card__title">Land Surface Characteristics</h3>
                <span className="env-kpi-card__sub">Sentinel-1 Radar</span>
              </div>
              <span className="env-kpi-card__icon env-kpi-card__icon--slate" aria-hidden="true">
                <Radar size={18} />
              </span>
            </div>
            <p className="env-kpi-card__desc">
              Explore how the land surface reflects radar signals, which can provide information
              about vegetation, surface structure, and moisture-related conditions.
            </p>
            <div className="env-kpi-card__metric">
              <span className="env-kpi-card__value">
                {sarAvailable
                  ? `VV ${formatEnvValue(sarVvEnv?.stats?.mean, 2, ' dB')}`
                  : UNAVAILABLE_LABEL}
              </span>
              <span className="env-kpi-card__meta">
                {sarAvailable
                  ? `VH ${formatEnvValue(sarVhEnv?.stats?.mean, 2, ' dB')} • ${sarVvEnv?.observation_date || 'Sentinel-1 RTC'}`
                  : 'No single-period radar raster available'}
              </span>
            </div>
            <button
              type="button"
              className="env-kpi-card__action"
              onClick={() => setActiveLayer('sar_vv')}
            >
              Explore radar map <ArrowRight size={13} aria-hidden="true" />
            </button>
          </article>

          <article className="env-kpi-card">
            <div className="env-kpi-card__head">
              <div>
                <h3 className="env-kpi-card__title">Observation Coverage</h3>
                <span className="env-kpi-card__sub">Usable Satellite Pixels</span>
              </div>
              <span className="env-kpi-card__icon env-kpi-card__icon--forest" aria-hidden="true">
                <Activity size={18} />
              </span>
            </div>
            <p className="env-kpi-card__desc">
              How much of the mapped village area contains usable satellite observations.
            </p>
            <div className="env-kpi-card__metric">
              <span className="env-kpi-card__value">
                {coveragePct !== null ? `${coveragePct.toFixed(2)}%` : UNAVAILABLE_LABEL}
              </span>
              <span className="env-kpi-card__meta">
                {coveragePct !== null && coveragePct < 99.5
                  ? `${(100 - coveragePct).toFixed(2)}% masked / uncovered`
                  : 'Cloud & shadow pixels excluded'}
              </span>
            </div>
            <button
              type="button"
              className="env-kpi-card__action"
              onClick={() => setActiveLayer('satellite')}
            >
              View satellite basemap <ArrowRight size={13} aria-hidden="true" />
            </button>
          </article>
        </div>
      </section>

      {/* 3 & 4. Interactive Environmental Map (68%) + Dynamic "Understand This Map" Panel (32%) */}
      <section className="env-map-section" aria-label="Interactive Environmental Map and Explanation">
        {/* Layer Switcher & Compact Controls */}
        <div className="card env-toolbar">
          <div className="env-layer-pills" role="tablist" aria-label="Environmental map layers">
            {supportedLayers.map((layer) => {
              const isSelected = effectiveLayerId === layer.id;
              return (
                <button
                  key={layer.id}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  className={`env-layer-pill ${isSelected ? 'is-active' : ''}`}
                  onClick={() => setActiveLayer(layer.id)}
                >
                  {layer.shortLabel}
                </button>
              );
            })}
          </div>

          <div className="env-toolbar__controls">
            {(effectiveLayerId === 'ndvi' || effectiveLayerId === 'ndwi') && villageScenes.length > 0 && (
              <select
                aria-label="Select Sentinel-2 observation date"
                className="form-select env-scene-select"
                value={activeSceneId}
                onChange={(e) => setSelectedSceneId(e.target.value)}
              >
                {villageScenes.map((s) => (
                  <option key={s.id} value={s.id}>
                    {new Date(s.acquisition_date).toLocaleDateString()} &mdash; {s.scene_id.slice(0, 18)}
                  </option>
                ))}
              </select>
            )}

            <label className="env-toggle-chip">
              <input
                type="checkbox"
                checked={showBoundary}
                onChange={(e) => setShowBoundary(e.target.checked)}
              />
              <span>Village boundary</span>
            </label>

            {effectiveLayerId !== 'satellite' && (
              <div className="env-opacity-control">
                <Sliders size={13} aria-hidden="true" />
                <label htmlFor="env-opacity-range">Opacity</label>
                <input
                  id="env-opacity-range"
                  type="range"
                  min="0.2"
                  max="1"
                  step="0.05"
                  value={overlayOpacity}
                  onChange={(e) => setOverlayOpacity(Number(e.target.value))}
                />
                <span>{Math.round(overlayOpacity * 100)}%</span>
              </div>
            )}

            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setRecenterTick((t) => t + 1)}
              title="Recenter map on selected village"
            >
              <LocateFixed size={14} aria-hidden="true" /> Recenter
            </button>

            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={toggleFullscreen}
              title={isFullscreen ? 'Exit fullscreen map' : 'Open fullscreen map'}
            >
              {isFullscreen ? <Minimize2 size={14} aria-hidden="true" /> : <Maximize2 size={14} aria-hidden="true" />}
              <span>{isFullscreen ? 'Exit' : 'Fullscreen'}</span>
            </button>
          </div>
        </div>

        <div className="env-map-layout">
          {/* Primary Interactive Map Column */}
          <div ref={mapWrapperRef} className="card env-map-card">
            <div className="env-map-canvas">
              <MapContainer
                center={villageCenter}
                zoom={13}
                minZoom={5}
                maxZoom={18}
                scrollWheelZoom={true}
                className="env-leaflet-container"
              >
                <ScaleControl position="bottomleft" imperial={false} />
                <EnvMapController
                  bounds={overlayBounds}
                  center={villageCenter}
                  recenterTick={recenterTick}
                />
                <EnvMapClickHandler onPickPoint={setPickedPoint} />

                <TileLayer
                  attribution="Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics"
                  url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
                  maxNativeZoom={18}
                  maxZoom={18}
                />

                {activeRasterUrl && overlayBounds && (
                  <ImageOverlay
                    key={`${effectiveLayerId}-${activeRasterUrl}`}
                    url={activeRasterUrl}
                    bounds={overlayBounds}
                    opacity={overlayOpacity}
                    zIndex={400}
                  />
                )}

                {showBoundary && activeVillageObj?.boundary && (
                  <GeoJSON
                    key={`env-boundary-${activeVillageObj.id}`}
                    data={activeVillageObj.boundary}
                    style={{
                      color: '#BEF264',
                      weight: 3,
                      fillColor: '#4ADE80',
                      fillOpacity: effectiveLayerId === 'satellite' ? 0.14 : 0.04,
                    }}
                  />
                )}
              </MapContainer>

              {/* Loading / Unavailable Overlay Notices */}
              {(loadingRaster || loadingIndices || isComputing) &&
                effectiveLayerId !== 'satellite' && (
                  <div className="env-map-status-pill" role="status">
                    <RefreshCw size={14} className="animate-spin" aria-hidden="true" />
                    <span>
                      {isComputing
                        ? 'Generating index raster...'
                        : `Loading clipped ${currentLayerInfo.shortLabel} layer...`}
                    </span>
                  </div>
                )}

              {!loadingRaster &&
                !loadingIndices &&
                !isComputing &&
                effectiveLayerId !== 'satellite' &&
                !activeRasterUrl && (
                  <div className="env-map-empty-overlay">
                    <p>
                      {currentRasterOverlay?.error ||
                        (villageScenes.length === 0 && (effectiveLayerId === 'ndvi' || effectiveLayerId === 'ndwi')
                          ? 'No Sentinel-2 optical scene is ingested for this village yet.'
                          : `The ${currentLayerInfo.shortLabel} raster is unavailable for this village.`)}
                    </p>
                    {(effectiveLayerId === 'ndvi' || effectiveLayerId === 'ndwi') && villageScenes.length > 0 ? (
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={handleComputeIndices}
                      >
                        <RefreshCw size={14} aria-hidden="true" /> Compute {currentLayerInfo.shortLabel}
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={onNavigateToSatellite}
                      >
                        Open Satellite Imagery
                      </button>
                    )}
                  </div>
                )}

              {(effectiveLayerId === 'sar_vv' || effectiveLayerId === 'sar_vh') &&
                sensorAvail?.s1Excluded &&
                activeRasterUrl && (
                  <div className="env-map-info-banner" role="status">
                    <Info size={15} style={{ flexShrink: 0 }} aria-hidden="true" />
                    <span>
                      Showing single-period Sentinel-1 RTC observation ({sarVvEnv?.observation_date || '2026'}). Note: Mandawa (ID 3) remains excluded from 2024 vs 2026 temporal radar comparisons due to a 1.27% orbit-136 gap in 2024.
                    </span>
                  </div>
                )}
            </div>

            {computeNotice && (
              <div
                className={`alert-banner ${
                  computeNotice.type === 'error' ? 'alert-warning' : 'alert-success'
                }`}
                style={{ margin: '10px 0 0', padding: '8px 12px', fontSize: '12.5px' }}
              >
                {computeNotice.text}
              </div>
            )}

            {/* Readable Legend Bar + NoData Explanation */}
            <div className="env-legend-bar" aria-label="Map Legend">
              <div className="env-legend-bar__header">
                <strong>{currentLayerInfo.label} Legend</strong>
                <span className="env-legend-bar__unit">{currentLayerInfo.legend.unit}</span>
              </div>

              {currentLayerInfo.legend.type === 'gradient' ? (
                <div>
                  <div
                    className="env-legend-gradient"
                    style={{ background: currentLayerInfo.legend.gradient }}
                    aria-hidden="true"
                  />
                  <div className="env-legend-stops">
                    {currentLayerInfo.legend.stops.map((s) => (
                      <div key={s.value} className="env-legend-stop">
                        <code>{s.value}</code>
                        <span>{s.label}</span>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="env-legend-swatches">
                  {currentLayerInfo.legend.items.map((item) => (
                    <div key={item.label} className="env-legend-swatch">
                      <span
                        className="env-legend-swatch__dot"
                        style={{ backgroundColor: item.color }}
                        aria-hidden="true"
                      />
                      <span>{item.label}</span>
                    </div>
                  ))}
                </div>
              )}

              <div className="env-legend-nodata">
                <span className="env-nodata-chip" aria-hidden="true" />
                <span>
                  <strong>NoData / Masked:</strong> {NODATA_EXPLANATION}
                </span>
              </div>
            </div>

            {/* Interactive Map Click Inspection Strip */}
            {pickedPoint && (
              <div className="env-inspect-strip" role="status">
                <div>
                  <strong>Selected Map Location ({currentLayerInfo.shortLabel}):</strong>{' '}
                  <code>
                    {pickedPoint.lat.toFixed(5)}° N, {pickedPoint.lng.toFixed(5)}° E
                  </code>
                </div>
                <div className="env-inspect-strip__note">
                  Single-period pixel sampling is not yet exposed for this layer; this coordinate is
                  distinct from the village-wide average. For exact float32 coordinate probing of
                  temporal differences, use Change Detection.
                </div>
              </div>
            )}
          </div>

          {/* Dynamic Right-Hand Panel: Land Cover Composition Dashboard OR Understand This Map */}
          {effectiveLayerId === 'lulc' ? (
            <LandCoverCompositionPanel
              lulcData={lulcData}
              lulcLoading={lulcLoading}
              lulcError={lulcError}
              onRetryLulc={() => setLulcRetryTick((t) => t + 1)}
              selectedClassId={selectedLulcClassId}
              onSelectClassId={setSelectedLulcClassId}
              selectedModelId={selectedModelId}
              onSelectModel={(nextModelId) => {
                setSelectedLulcClassId(null);
                onSelectModel(nextModelId);
              }}
              availableModels={availableModels}
              modelsLoadError={modelsLoadError}
              boundaryNotice={boundaryNotice}
            />
          ) : (
            <aside className="card env-understand-panel" aria-label="Understand This Map">
            <div className="env-understand-panel__eyebrow">Understand This Map</div>
            <h2 className="env-understand-panel__title">{currentLayerInfo.panelTitle}</h2>
            <p className="env-understand-panel__lead">{currentLayerInfo.simpleExplanation}</p>

            <div className="env-understand-block">
              <h3>What the colours mean</h3>
              <p>{currentLayerInfo.colourMeaning}</p>
            </div>

            <div className="env-understand-block">
              <h3>How to read the values</h3>
              <ul>
                {currentLayerInfo.interpretationBullets.map((b) => (
                  <li key={b}>{b}</li>
                ))}
              </ul>
            </div>

            <div className="env-understand-limitation">
              <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
              <span>
                <strong>Important limitation:</strong> {currentLayerInfo.limitation}
              </span>
            </div>

            <details className="env-technical-details">
              <summary>
                <span>Technical details &amp; formula</span>
                <ChevronDown size={15} aria-hidden="true" />
              </summary>
              <div className="env-technical-details__body">
                <div>
                  <strong>Full name:</strong> {currentLayerInfo.technicalDetails.fullName}
                </div>
                <div>
                  <strong>Formula:</strong> <code>{currentLayerInfo.technicalDetails.formula}</code>
                </div>
                <div>
                  <strong>Satellite bands:</strong> {currentLayerInfo.technicalDetails.bands}
                </div>
                <div>
                  <strong>Expected range:</strong> {currentLayerInfo.technicalDetails.range}
                </div>
                <div>
                  <strong>Units:</strong> {currentLayerInfo.technicalDetails.unit}
                </div>
                <p>{currentLayerInfo.technicalDetails.notes}</p>
              </div>
            </details>
          </aside>
          )}
        </div>
      </section>

      {/* 5. Environmental Statistics — Explore the numbers */}
      <section className="card env-stats-section" aria-labelledby="env-stats-heading">
        <div className="env-section-head">
          <h2 id="env-stats-heading" className="env-section-title">
            Explore the numbers &mdash; {currentLayerInfo.shortLabel}
          </h2>
          <p className="env-section-sub">
            Plain-language summary of available measurements across{' '}
            <strong>{activeVillageObj?.name || 'the selected village'}</strong>.
          </p>
        </div>

        <div className="env-stats-grid">
          <div className="env-stat-box">
            <span className="env-stat-box__label" title="Statistical mean across valid pixels">
              Average
            </span>
            <strong className="env-stat-box__value">
              {formatEnvValue(activeStats.average, activeStats.digits, activeStats.unit)}
            </strong>
          </div>

          <div className="env-stat-box">
            <span className="env-stat-box__label" title="Lowest valid pixel value observed">
              Lowest observed value
            </span>
            <strong className="env-stat-box__value">
              {formatEnvValue(activeStats.lowest, activeStats.digits, activeStats.unit)}
            </strong>
          </div>

          <div className="env-stat-box">
            <span className="env-stat-box__label" title="Highest valid pixel value observed">
              Highest observed value
            </span>
            <strong className="env-stat-box__value">
              {formatEnvValue(activeStats.highest, activeStats.digits, activeStats.unit)}
            </strong>
          </div>

          <div className="env-stat-box">
            <span className="env-stat-box__label" title="Percentage of mapped area with usable pixels">
              Observation coverage
            </span>
            <strong className="env-stat-box__value">
              {activeStats.coverage !== null ? `${activeStats.coverage.toFixed(2)}%` : UNAVAILABLE_LABEL}
            </strong>
          </div>

          <div className="env-stat-box">
            <span className="env-stat-box__label" title="Standard deviation (σ) across valid pixels">
              Variation across the village
            </span>
            <strong className="env-stat-box__value">
              {formatEnvValue(activeStats.variation, activeStats.digits, activeStats.unit)}
            </strong>
          </div>
        </div>

        {/* Genuine Land Cover Composition Chart (only when real class-area data exists) */}
        {effectiveLayerId === 'lulc' && lulcClasses.length > 0 && (
          <div className="env-lulc-bars">
            <h3>Exploratory Land Cover Composition (ML Predicted)</h3>
            <div className="env-lulc-bars__list">
              {lulcClasses.map((cls) => (
                <div key={cls.name} className="env-lulc-bar-row">
                  <div className="env-lulc-bar-row__meta">
                    <span>{cls.name}</span>
                    <code>
                      {cls.pct.toFixed(1)}% ({cls.hectares.toFixed(1)} ha)
                    </code>
                  </div>
                  <div className="env-lulc-bar-row__track">
                    <div
                      className="env-lulc-bar-row__fill"
                      style={{ width: `${Math.min(100, cls.pct)}%`, backgroundColor: cls.color }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        <details className="env-technical-details" style={{ marginTop: '14px' }}>
          <summary>
            <span>Advanced statistics &amp; raster downloads</span>
            <ChevronDown size={15} aria-hidden="true" />
          </summary>
          <div className="env-technical-details__body">
            <div>
              <strong>Median (50th percentile):</strong>{' '}
              <code>{formatEnvValue(activeStats.median, activeStats.digits, activeStats.unit)}</code>
            </div>
            <div>
              <strong>Valid pixel count:</strong>{' '}
              <code>
                {activeStats.validPixels != null
                  ? Number(activeStats.validPixels).toLocaleString()
                  : UNAVAILABLE_LABEL}
              </code>
            </div>
            <div>
              <strong>Cloud-masked pixels:</strong>{' '}
              <code>
                {activeStats.cloudPixels != null
                  ? Number(activeStats.cloudPixels).toLocaleString()
                  : UNAVAILABLE_LABEL}
              </code>
            </div>
            {activeIndexRecord?.download_url && (
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '6px' }}>
                <a href={activeIndexRecord.download_url} download className="btn btn-secondary btn-sm">
                  <Download size={14} aria-hidden="true" /> Download GeoTIFF (.tif)
                </a>
                {activeIndexRecord.png_url && (
                  <a href={activeIndexRecord.png_url} download className="btn btn-secondary btn-sm">
                    <Download size={14} aria-hidden="true" /> Download PNG Overlay
                  </a>
                )}
              </div>
            )}
          </div>
        </details>
      </section>

      {/* 6. Data Quality & Transparency — About these observations */}
      <section className="card env-quality-section" aria-labelledby="env-quality-heading">
        <div className="env-section-head">
          <h2 id="env-quality-heading" className="env-section-title">
            About these observations
          </h2>
          <p className="env-section-sub">{boundaryNotice}</p>
        </div>

        <details className="env-technical-details">
          <summary>
            <span>Data quality, resolution, cloud masking &amp; methodology</span>
            <ChevronDown size={15} aria-hidden="true" />
          </summary>
          <div className="env-technical-details__body">
            <div>
              <strong>Satellite missions:</strong> Sentinel-2 Level-2A (optical) and Sentinel-1 IW
              RTC (C-band SAR radar).
            </div>
            <div>
              <strong>Observation date / window:</strong> {observationPeriodLabel}.
            </div>
            <div>
              <strong>Spatial resolution (10 m):</strong> Spatial resolution describes the
              approximate ground area represented by one satellite image pixel (10 m &times; 10 m
              for Sentinel-2 NDVI/NDWI and aligned outputs).
            </div>
            <div>
              <strong>Cloud masking:</strong> Areas affected by clouds or cloud shadows may be
              excluded using Sentinel-2 Scene Classification Layer (SCL) masks because they can
              interfere with satellite measurements. Cloud masking reduces errors but does not
              guarantee removal of every atmospheric effect.
            </div>
            <div>
              <strong>Missing observations:</strong> Excluded or uncovered pixels are preserved as
              NoData (&ldquo;{NODATA_EXPLANATION}&rdquo;) and are never converted into zeros.
            </div>
            <div>
              <strong>Monitoring scope &amp; boundary safeguards:</strong> Gram Darpan monitors 100
              administrative villages across 10 Indian states plus 2 special monitoring areas
              (102 locations total). Authoritative administrative boundaries carry NWDP / Survey of
              India provenance where verified; Kuldhara uses a project-defined analysis area,
              Bhadla uses a synthetic 1.5 km buffer, and Mandawa is excluded from temporal
              Sentinel-1 comparisons.
            </div>
          </div>
        </details>
      </section>

      {/* 7. Contextual Navigation to Change Detection */}
      {onNavigateToChange && (
        <section className="env-next-banner" aria-label="Explore Environmental Change Detection">
          <div className="env-next-banner__text">
            <Layers size={20} aria-hidden="true" />
            <div>
              <strong>Want to understand what changed over time?</strong>
              <span>
                Explore Environmental Change Detection to compare 2024 and 2026 observations side by
                side.
              </span>
            </div>
          </div>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onNavigateToChange(activeVillageObj)}
          >
            Explore Environmental Change Detection <ArrowRight size={15} aria-hidden="true" />
          </button>
        </section>
      )}
    </div>
  );
}

export default EnvironmentalAnalytics;
