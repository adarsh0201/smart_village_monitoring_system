import React, { useState, useMemo, useEffect } from 'react';
import { Search, Filter } from 'lucide-react';
import VillageTable from './VillageTable';
import { getStateDashboardSummary } from '../../services/api';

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
  const [stateSummary, setStateSummary] = useState(null);

  useEffect(() => {
    let mounted = true;
    getStateDashboardSummary()
      .then((res) => {
        if (mounted) setStateSummary(res);
      })
      .catch(() => {});
    return () => {
      mounted = false;
    };
  }, [villages.length]);

  // Compute scene count per village
  const sceneCountsByVillage = useMemo(() => {
    const counts = {};
    scenes.forEach((s) => {
      counts[s.village] = (counts[s.village] || 0) + 1;
    });
    return counts;
  }, [scenes]);

  const states = useMemo(() => {
    const set = new Set(villages.map((v) => v.state).filter(Boolean));
    return ['ALL', ...Array.from(set).sort()];
  }, [villages]);

  // Extract unique districts
  const districts = useMemo(() => {
    const pool = stateFilter === 'ALL' ? villages : villages.filter((v) => v.state === stateFilter);
    const set = new Set(pool.map((v) => v.district).filter(Boolean));
    return ['ALL', ...Array.from(set).sort()];
  }, [villages, stateFilter]);

  // Filter villages by query, state, and district
  const filteredVillages = useMemo(() => {
    const q = searchQuery.toLowerCase();
    return villages.filter((v) => {
      const matchesSearch =
        v.name.toLowerCase().includes(q) ||
        v.district.toLowerCase().includes(q) ||
        (v.lgd_code && String(v.lgd_code).toLowerCase().includes(q));
      const matchesState = stateFilter === 'ALL' || v.state === stateFilter;
      const matchesDistrict = districtFilter === 'ALL' || v.district === districtFilter;
      return matchesSearch && matchesState && matchesDistrict;
    });
  }, [villages, searchQuery, stateFilter, districtFilter]);

  return (
    <div className="village-registry-page">
      <div className="page-header">
        <div className="page-header-title-block">
          <h1 className="page-title">Village Administrative Registry</h1>
          <p className="page-subtitle">
            Ground observation units mapped in PostGIS database &bull; Search, filter, and inspect state-wise coverage
          </p>
        </div>
      </div>

      {/* State-Wise Coverage Summary */}
      {stateSummary?.states?.length > 0 && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
            gap: '12px',
            marginBottom: '16px',
          }}
        >
          {stateSummary.states.map((st) => (
            <div key={st.state} className="card" style={{ padding: '14px 16px', marginBottom: 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                <strong style={{ fontSize: '14px', color: 'var(--color-text-primary)' }}>{st.state}</strong>
                <span className="badge badge-green">{st.total_villages} Villages</span>
              </div>
              <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)', display: 'flex', flexWrap: 'wrap', gap: '10px' }}>
                <span>Boundaries: <strong>{st.with_boundary}/{st.total_villages}</strong></span>
                <span>S1 SAR: <strong>{st.sentinel1_covered}/{st.total_villages}</strong></span>
                <span>S2 Optical: <strong>{st.sentinel2_covered}/{st.total_villages}</strong></span>
                <span>LULC: <strong>{st.lulc_predicted}/{st.total_villages}</strong></span>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Search and Filters Bar */}
      <div className="filter-bar">
        <div className="search-input-wrapper">
          <Search size={16} className="search-icon" />
          <input
            type="text"
            placeholder="Search villages by name, district, or LGD code..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="search-input"
          />
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Filter size={15} style={{ color: 'var(--color-text-secondary)' }} />
          <select
            value={stateFilter}
            onChange={(e) => {
              setStateFilter(e.target.value);
              setDistrictFilter('ALL');
            }}
            className="select-filter"
            aria-label="Filter by state"
          >
            {states.map((s) => (
              <option key={s} value={s}>
                {s === 'ALL' ? 'All States' : s}
              </option>
            ))}
          </select>
          <select
            value={districtFilter}
            onChange={(e) => setDistrictFilter(e.target.value)}
            className="select-filter"
            aria-label="Filter by district"
          >
            {districts.map((d) => (
              <option key={d} value={d}>
                {d === 'ALL' ? 'All Districts' : `District: ${d}`}
              </option>
            ))}
          </select>
        </div>

        <span style={{ fontSize: '12px', color: 'var(--color-text-secondary)', marginLeft: 'auto' }}>
          Showing <strong>{filteredVillages.length}</strong> of {villages.length} registered units
        </span>
      </div>

      {/* Main Village Records Table */}
      <div className="card" style={{ padding: '0', overflow: 'hidden' }}>
        <VillageTable
          villages={filteredVillages}
          selectedVillage={selectedVillage}
          onSelectVillage={onSelectVillage}
          onNavigateToGis={() => onNavigate('gis')}
          onNavigateToSatellite={() => onNavigate('satellite')}
          sceneCountsByVillage={sceneCountsByVillage}
        />
      </div>
    </div>
  );
}

export default VillageRegistry;
