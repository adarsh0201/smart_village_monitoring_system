import React, { useState, useEffect, useCallback } from 'react';
import AppLayout from './components/layout/AppLayout';
import ImmersiveGisHero from './components/gis/ImmersiveGisHero';
import VillageMap from './components/gis/VillageMap';
import VillageRegistry from './components/villages/VillageRegistry';
import SatellitePage from './components/satellite/SatellitePage';
import EnvironmentalAnalytics from './components/analytics/EnvironmentalAnalytics';
import ChangeDetection from './components/change-detection/ChangeDetection';
import Reports from './components/reports/Reports';
import Loading from './components/common/Loading';
import ErrorState from './components/common/ErrorState';
import { getApiStatus, getAvailableModels, getVillages, getSatelliteScenes } from './services/api';
import { DEFAULT_MODEL_ID } from './utils/lulcClassPalette';

function App() {
  const [activePage, setActivePage] = useState('landing');
  const [analyticsInitialTab, setAnalyticsInitialTab] = useState('ndvi');
  const [villages, setVillages] = useState([]);
  const [selectedVillage, setSelectedVillage] = useState(null);
  const [scenes, setScenes] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const [isConnected, setIsConnected] = useState(false);
  const [selectedModelId, setSelectedModelId] = useState(DEFAULT_MODEL_ID);
  const [availableModels, setAvailableModels] = useState([]);
  const [modelsLoadError, setModelsLoadError] = useState(null);

  // Fetch registered land cover models (GET /api/models/)
  useEffect(() => {
    const controller = new AbortController();
    getAvailableModels({ signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted && Array.isArray(res?.models)) {
          setAvailableModels(res.models);
          setModelsLoadError(null);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted && err?.name !== 'CanceledError') {
          setModelsLoadError('Unable to load model registry metadata; using default configuration.');
        }
      });
    return () => controller.abort();
  }, []);

  // Initial data loading on mount
  useEffect(() => {
    let isMounted = true;

    async function fetchInitialData() {
      try {
        const [, villagesRes, scenesRes] = await Promise.all([
          getApiStatus().catch((err) => {
            console.warn('Status check warning:', err);
            return null;
          }),
          getVillages(),
          getSatelliteScenes().catch((err) => {
            console.warn('Satellite scenes warning:', err);
            return [];
          }),
        ]);

        if (isMounted) {
          const villageList = Array.isArray(villagesRes) ? villagesRes : [];
          const scenesList = Array.isArray(scenesRes) ? scenesRes : [];

          setVillages(villageList);
          setScenes(scenesList);
          setIsConnected(true);
          setSelectedVillage((prev) => {
            if (prev && villageList.some((v) => v.id === prev.id)) {
              return villageList.find((v) => v.id === prev.id);
            }
            return villageList[0] || null;
          });
          setIsLoading(false);
        }
      } catch (err) {
        if (isMounted) {
          console.error('Failed to load application data:', err);
          setIsConnected(false);

          let msg = 'Failed to connect to the Django REST API server.';
          if (err.code === 'ERR_NETWORK') {
            msg = 'Network Error: Django server is unreachable at http://127.0.0.1:8001. Please ensure the backend is running.';
          } else if (err.response) {
            msg = `Server Error (${err.response.status}): ${err.response.statusText || 'Unable to fetch data'}`;
          } else if (err.message) {
            msg = err.message;
          }
          setError(msg);
          setIsLoading(false);
        }
      }
    }

    fetchInitialData();

    return () => {
      isMounted = false;
    };
  }, []);

  // Refresh handler for user action
  const handleRefresh = useCallback(async () => {
    setIsRefreshing(true);
    setError(null);

    try {
      const [, villagesRes, scenesRes] = await Promise.all([
        getApiStatus().catch(() => null),
        getVillages(),
        getSatelliteScenes().catch(() => []),
      ]);

      const villageList = Array.isArray(villagesRes) ? villagesRes : [];
      const scenesList = Array.isArray(scenesRes) ? scenesRes : [];

      setVillages(villageList);
      setScenes(scenesList);
      setIsConnected(true);
    } catch (err) {
      console.error('Refresh error:', err);
    } finally {
      setIsRefreshing(false);
    }
  }, []);

  // Refresh satellite scenes specifically (after an ingestion)
  const refreshScenes = useCallback(async () => {
    try {
      const refreshed = await getSatelliteScenes();
      setScenes(Array.isArray(refreshed) ? refreshed : []);
    } catch (err) {
      console.warn('Failed to refresh satellite scenes:', err);
    }
  }, []);

  // Cross-page navigation helper
  const navigateTo = (page, village = null, options = {}) => {
    const targetPage = page === 'overview' ? 'landing' : page;
    if (options.initialTab) {
      setAnalyticsInitialTab(options.initialTab);
    } else if (targetPage === 'analytics') {
      setAnalyticsInitialTab('ndvi');
    }
    setActivePage(targetPage);
    if (village) {
      setSelectedVillage(village);
    }
    if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  };

  if (activePage === 'landing') {
    if (isLoading) {
      return (
        <div className="gis-zoom gis-zoom--loading">
          <Loading message="Connecting to village database & satellite photos..." />
        </div>
      );
    }

    return (
      <ImmersiveGisHero
        villages={villages}
        scenes={scenes}
        selectedVillage={selectedVillage}
        onSelectVillage={setSelectedVillage}
        onNavigate={navigateTo}
        onNavigateRegistry={() => navigateTo('villages')}
      />
    );
  }

  return (
    <AppLayout
      activePage={activePage}
      onNavigate={(page) => navigateTo(page)}
      villages={villages}
      scenes={scenes}
      selectedVillage={selectedVillage}
      onSelectVillage={setSelectedVillage}
      isConnected={isConnected}
      onRefresh={handleRefresh}
      isLoading={isRefreshing}
    >
      {/* Global Error Banner */}
      {error && (
        <div style={{ marginBottom: 'var(--space-lg)' }}>
          <ErrorState
            title="Village Portal Connection Notice"
            message={error}
            onRetry={handleRefresh}
          />
        </div>
      )}

      {/* Main Workspace Router */}
      {isLoading ? (
        <Loading message="Connecting to village database & satellite photos..." />
      ) : (
        <>
          {activePage === 'gis' && (
            <div id="gis-analytical-workspace">
              <VillageMap
                villages={villages}
                selectedVillage={selectedVillage}
                onSelectVillage={setSelectedVillage}
                scenes={scenes}
                onNavigateToSatellite={(village) => navigateTo('satellite', village)}
                onNavigateToAnalytics={(village) => navigateTo('analytics', village)}
                onNavigateToChange={(village) => navigateTo('change', village)}
                onRefresh={handleRefresh}
              />
            </div>
          )}

          {activePage === 'villages' && (
            <VillageRegistry
              villages={villages}
              selectedVillage={selectedVillage}
              onSelectVillage={setSelectedVillage}
              scenes={scenes}
              onNavigate={navigateTo}
            />
          )}

          {activePage === 'satellite' && (
            <SatellitePage
              villages={villages}
              selectedVillage={selectedVillage}
              onSelectVillage={setSelectedVillage}
              scenes={scenes}
              onRefreshScenes={refreshScenes}
              onNavigateToGis={(village) => navigateTo('gis', village)}
            />
          )}

          {activePage === 'analytics' && (
            <EnvironmentalAnalytics
              key={`analytics-${analyticsInitialTab}`}
              villages={villages}
              selectedVillage={selectedVillage}
              onSelectVillage={setSelectedVillage}
              scenes={scenes}
              selectedModelId={selectedModelId}
              onSelectModel={setSelectedModelId}
              availableModels={availableModels}
              modelsLoadError={modelsLoadError}
              onNavigateToSatellite={() => navigateTo('satellite')}
              onNavigateToGis={() => navigateTo('gis')}
              onNavigateToChange={() => navigateTo('change')}
              initialIndex={analyticsInitialTab}
            />
          )}

          {activePage === 'change' && (
            <ChangeDetection
              villages={villages}
              selectedVillage={selectedVillage}
              onSelectVillage={setSelectedVillage}
              scenes={scenes}
              onNavigateToSatellite={() => navigateTo('satellite')}
              onNavigateToReports={() => navigateTo('reports')}
            />
          )}

          {activePage === 'reports' && (
            <Reports
              villages={villages}
              selectedVillage={selectedVillage}
              onSelectVillage={setSelectedVillage}
              scenes={scenes}
            />
          )}
        </>
      )}
    </AppLayout>
  );
}

export default App;