import React from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  CheckCircle,
  Clock,
  Info,
  MapPin,
} from 'lucide-react';
import {
  getGeometryValidityDisplay,
  getMonitoringStatusDisplay,
  getProvenanceDetails,
  getRegistryStatusDisplay,
} from '../../utils/registryStatus';
import { getVillageAreaPresentation } from '../../utils/areaSemantics';
import { getVillageSensorAvailability } from '../../utils/villageRegistryHelpers';

function SortHeaderButton({ label, sortKey, activeSortKey, sortDirection, onSort }) {
  const isActive = activeSortKey === sortKey;
  const Icon = isActive ? (sortDirection === 'asc' ? ArrowUp : ArrowDown) : ArrowUpDown;
  return (
    <button
      type="button"
      onClick={() => onSort(sortKey)}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '4px',
        background: 'transparent',
        border: 'none',
        padding: 0,
        font: 'inherit',
        fontWeight: 700,
        color: 'inherit',
        cursor: 'pointer',
        textAlign: 'left',
      }}
    >
      <span>{label}</span>
      <Icon size={13} aria-hidden="true" />
    </button>
  );
}

function getAriaSort(sortKey, activeSortKey, sortDirection) {
  if (activeSortKey !== sortKey) return 'none';
  return sortDirection === 'asc' ? 'ascending' : 'descending';
}

function VillageTable({
  villages = [],
  scenes = [],
  selectedVillage = null,
  onSelectVillage = () => {},
  onNavigateToGis = () => {},
  sortKey = 'id',
  sortDirection = 'asc',
  onSort = () => {},
}) {
  if (villages.length === 0) {
    return (
      <div className="empty-state">
        No villages match the active search or filter criteria.
      </div>
    );
  }

  return (
    <div className="table-container">
      <table className="data-table">
        <thead>
          <tr>
            <th aria-sort={getAriaSort('id', sortKey, sortDirection)}>
              <SortHeaderButton label="ID" sortKey="id" activeSortKey={sortKey} sortDirection={sortDirection} onSort={onSort} />
            </th>
            <th aria-sort={getAriaSort('name', sortKey, sortDirection)}>
              <SortHeaderButton label="Village Name" sortKey="name" activeSortKey={sortKey} sortDirection={sortDirection} onSort={onSort} />
            </th>
            <th aria-sort={getAriaSort('district', sortKey, sortDirection)}>
              <SortHeaderButton label="District" sortKey="district" activeSortKey={sortKey} sortDirection={sortDirection} onSort={onSort} />
            </th>
            <th aria-sort={getAriaSort('state', sortKey, sortDirection)}>
              <SortHeaderButton label="State" sortKey="state" activeSortKey={sortKey} sortDirection={sortDirection} onSort={onSort} />
            </th>
            <th aria-sort={getAriaSort('area', sortKey, sortDirection)}>
              <SortHeaderButton label="Analysis Area" sortKey="area" activeSortKey={sortKey} sortDirection={sortDirection} onSort={onSort} />
            </th>
            <th aria-sort={getAriaSort('registry', sortKey, sortDirection)}>
              <SortHeaderButton label="Registry / Boundary" sortKey="registry" activeSortKey={sortKey} sortDirection={sortDirection} onSort={onSort} />
            </th>
            <th aria-sort={getAriaSort('monitoring', sortKey, sortDirection)}>
              <SortHeaderButton label="Monitoring" sortKey="monitoring" activeSortKey={sortKey} sortDirection={sortDirection} onSort={onSort} />
            </th>
            <th aria-sort={getAriaSort('s2', sortKey, sortDirection)}>
              <SortHeaderButton label="Sentinel-2" sortKey="s2" activeSortKey={sortKey} sortDirection={sortDirection} onSort={onSort} />
            </th>
            <th aria-sort={getAriaSort('s1', sortKey, sortDirection)}>
              <SortHeaderButton label="Sentinel-1" sortKey="s1" activeSortKey={sortKey} sortDirection={sortDirection} onSort={onSort} />
            </th>
            <th style={{ textAlign: 'right' }}>Actions</th>
          </tr>
        </thead>
        <tbody>
          {villages.map((village) => {
            const isSelected = String(selectedVillage?.id) === String(village.id);
            const regInfo = getRegistryStatusDisplay(village);
            const geomInfo = getGeometryValidityDisplay(village);
            const monInfo = getMonitoringStatusDisplay(village);
            const prov = getProvenanceDetails(village);
            const areaInfo = getVillageAreaPresentation(village);
            const sensors = getVillageSensorAvailability(village, scenes);
            const MonIcon =
              monInfo.key === 'completed'
                ? CheckCircle
                : monInfo.key === 'failed'
                  ? AlertTriangle
                  : Clock;

            return (
              <tr
                key={village.id || village.name}
                style={
                  isSelected
                    ? { backgroundColor: 'var(--color-pale-green)', outline: '1px solid var(--color-primary)' }
                    : undefined
                }
              >
                <td style={{ fontWeight: 600, color: 'var(--color-text-secondary)', fontSize: '12px', fontFamily: 'var(--font-mono)' }}>
                  #{village.id}
                </td>
                <td>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                    <strong style={{ color: 'var(--color-primary)', fontSize: '14px' }}>
                      {village.name}
                    </strong>
                    {isSelected && <span className="badge badge-green">Selected</span>}
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                    {prov.hasLgdCode ? `LGD: ${prov.lgdCode}` : 'LGD: Unrecorded'}
                  </div>
                </td>
                <td>{village.district || 'Unavailable'}</td>
                <td>
                  <span className="badge badge-gray">{village.state || 'Unavailable'}</span>
                </td>
                <td>
                  <div title={areaInfo.limitationNote}>
                    <div style={{ fontWeight: 600, fontSize: '12.5px', color: 'var(--color-text-primary)' }}>
                      {areaInfo.primaryFormatted || 'Unavailable'}
                    </div>
                    <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                      {areaInfo.shortLabel}
                    </div>
                  </div>
                </td>
                <td>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', alignItems: 'flex-start' }}>
                    <span className={`badge badge-${regInfo.tone}`}>{regInfo.label}</span>
                    <span className={`badge badge-${geomInfo.tone}`} title={`Boundary Source: ${prov.boundarySource}`}>
                      {geomInfo.shortLabel}
                    </span>
                  </div>
                </td>
                <td>
                  <span className={`badge badge-${monInfo.tone}`}>
                    <MonIcon size={11} />
                    {monInfo.shortLabel}
                  </span>
                </td>
                <td>
                  <span className={`badge ${sensors.s2Available ? 'badge-green' : 'badge-gray'}`}>
                    {sensors.s2Label}
                  </span>
                </td>
                <td>
                  <span
                    className={`badge ${
                      sensors.s1Excluded ? 'badge-amber' : sensors.s1Available ? 'badge-green' : 'badge-gray'
                    }`}
                    title={sensors.s1Note || undefined}
                  >
                    {sensors.s1Label}
                  </span>
                </td>
                <td style={{ textAlign: 'right' }}>
                  <div style={{ display: 'inline-flex', gap: '6px', justifyContent: 'flex-end' }}>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => onSelectVillage(village)}
                      aria-label={`Inspect details for ${village.name}`}
                    >
                      <Info size={12} /> Details
                    </button>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => {
                        onSelectVillage(village);
                        onNavigateToGis(village);
                      }}
                      aria-label={`Open ${village.name} in GIS Explorer`}
                    >
                      <MapPin size={12} /> GIS
                    </button>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default VillageTable;
