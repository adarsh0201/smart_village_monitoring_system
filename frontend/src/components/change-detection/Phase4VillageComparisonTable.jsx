import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ExternalLink,
  Info,
  RefreshCw,
  Search,
} from 'lucide-react';
import {
  COMPARISON_UNAVAILABLE,
  filterComparisonRows,
  formatComparisonNumber,
  formatComparisonPercent,
  sortComparisonRows,
} from '../../utils/phase4ComparisonHelpers';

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

export function Phase4VillageComparisonTable({
  comparisonState,
  selectedVillageId,
  onSelectVillageForReport,
  onRetry,
}) {
  const [stateFilter, setStateFilter] = useState('ALL');
  const [automatedFilter, setAutomatedFilter] = useState('ALL');
  const [reviewFilter, setReviewFilter] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortKey, setSortKey] = useState('village_name');
  const [sortDirection, setSortDirection] = useState('asc');

  const rows = useMemo(
    () => (Array.isArray(comparisonState?.rows) ? comparisonState.rows : []),
    [comparisonState]
  );

  const filteredAndSorted = useMemo(() => {
    const filtered = filterComparisonRows(rows, {
      stateFilter,
      automatedFilter,
      reviewFilter,
      searchQuery,
    });
    return sortComparisonRows(filtered, sortKey, sortDirection);
  }, [rows, stateFilter, automatedFilter, reviewFilter, searchQuery, sortKey, sortDirection]);

  const handleSort = (key) => {
    if (sortKey === key) {
      setSortDirection((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDirection('asc');
    }
  };

  const resetFilters = () => {
    setStateFilter('ALL');
    setAutomatedFilter('ALL');
    setReviewFilter('ALL');
    setSearchQuery('');
  };

  const isLoading = comparisonState?.status === 'idle' || comparisonState?.status === 'loading';
  const isError = comparisonState?.status === 'error';

  return (
    <div>
      {/* Two-Period & Pilot Scope Disclaimer */}
      <div className="alert-banner alert-info" style={{ marginBottom: '16px', alignItems: 'flex-start' }}>
        <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ fontSize: '12px', lineHeight: 1.5 }}>
          <strong>20-Village Pilot Comparison (Delta = October–November 2026 &minus; October–November 2024):</strong>{' '}
          Values are two-period spectral-index (dimensionless) and radar-backscatter differences across 20 selected pilot villages; they do not represent all villages in Rajasthan or Uttar Pradesh, nor do they measure water volume, groundwater storage, improvement, or degradation.
        </div>
      </div>

      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">Pilot Village Comparison Table</h2>
            <p className="card-subtitle">
              Source: Phase 4.8D CSV report ({rows.length} pilot villages) &bull; Showing {filteredAndSorted.length} of {rows.length} villages
            </p>
          </div>
          {isError && onRetry && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
              <RefreshCw size={13} /> Retry CSV Load
            </button>
          )}
        </div>

        {isLoading && (
          <div role="status" style={{ fontSize: '13px', color: 'var(--color-text-secondary)', padding: '8px 0' }}>
            Loading Phase 4.8D 20-village CSV comparison data...
          </div>
        )}

        {!isLoading && isError && (
          <div role="alert" className="alert-banner alert-warning" style={{ marginBottom: 0 }}>
            <AlertTriangle size={16} />
            <span style={{ fontSize: '12px' }}>
              {comparisonState.error?.message || 'Unable to load Phase 4.8D village CSV.'}
            </span>
          </div>
        )}

        {!isLoading && !isError && rows.length === 0 && (
          <div style={{ fontSize: '13px', color: 'var(--color-text-secondary)' }}>
            No pilot village comparison records available.
          </div>
        )}

        {!isLoading && !isError && rows.length > 0 && (
          <>
            {/* Filter Controls */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
                gap: '12px',
                marginBottom: '14px',
                alignItems: 'end',
              }}
            >
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="comp-search">Search Village</label>
                <div style={{ position: 'relative' }}>
                  <input
                    id="comp-search"
                    type="search"
                    className="form-input"
                    placeholder="Name or ID..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                  />
                </div>
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="comp-state-filter">State</label>
                <select
                  id="comp-state-filter"
                  className="form-select"
                  value={stateFilter}
                  onChange={(e) => setStateFilter(e.target.value)}
                >
                  <option value="ALL">All States</option>
                  <option value="Rajasthan">Rajasthan</option>
                  <option value="Uttar Pradesh">Uttar Pradesh</option>
                </select>
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="comp-auto-filter">Automated Audit (Phase 4.6)</label>
                <select
                  id="comp-auto-filter"
                  className="form-select"
                  value={automatedFilter}
                  onChange={(e) => setAutomatedFilter(e.target.value)}
                >
                  <option value="ALL">All Automated Statuses</option>
                  <option value="CREDIBLE_PATTERN">CREDIBLE_PATTERN</option>
                  <option value="CONDITIONAL_PATTERN">CONDITIONAL_PATTERN</option>
                </select>
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="comp-review-filter">Human Review (Phase 4.6.2)</label>
                <select
                  id="comp-review-filter"
                  className="form-select"
                  value={reviewFilter}
                  onChange={(e) => setReviewFilter(e.target.value)}
                >
                  <option value="ALL">All Review Statuses</option>
                  <option value="AGREE_VISUALLY_INSPECTED">AGREE_VISUALLY_INSPECTED</option>
                  <option value="AGREE_NOT_VISUALLY_INSPECTED">AGREE_NOT_VISUALLY_INSPECTED</option>
                  <option value="UNREVIEWED">UNREVIEWED</option>
                </select>
              </div>
            </div>

            {(stateFilter !== 'ALL' || automatedFilter !== 'ALL' || reviewFilter !== 'ALL' || searchQuery) && (
              <div style={{ marginBottom: '12px', display: 'flex', alignItems: 'center', gap: 10, fontSize: '12px' }}>
                <Search size={13} aria-hidden="true" />
                <span>
                  Showing <strong>{filteredAndSorted.length}</strong> of <strong>{rows.length}</strong> pilot villages
                </span>
                <button type="button" className="btn btn-secondary btn-sm" onClick={resetFilters}>
                  Reset Filters
                </button>
              </div>
            )}

            {filteredAndSorted.length === 0 ? (
              <div style={{ padding: '16px', fontSize: '13px', color: 'var(--color-text-secondary)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }}>
                No villages match the active filters.
              </div>
            ) : (
              <div className="table-container">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th aria-sort={getAriaSort('village_name', sortKey, sortDirection)}>
                        <SortHeaderButton label="Village (ID)" sortKey="village_name" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th aria-sort={getAriaSort('state', sortKey, sortDirection)}>
                        <SortHeaderButton label="State" sortKey="state" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th aria-sort={getAriaSort('delta_ndvi_mean', sortKey, sortDirection)}>
                        <SortHeaderButton label="ΔNDVI Mean" sortKey="delta_ndvi_mean" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th aria-sort={getAriaSort('delta_ndvi_median', sortKey, sortDirection)}>
                        <SortHeaderButton label="ΔNDVI Median" sortKey="delta_ndvi_median" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th>ΔNDVI SD</th>
                      <th aria-sort={getAriaSort('ndvi_coverage_pct', sortKey, sortDirection)}>
                        <SortHeaderButton label="NDVI Cov." sortKey="ndvi_coverage_pct" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th aria-sort={getAriaSort('delta_ndwi_mean', sortKey, sortDirection)}>
                        <SortHeaderButton label="ΔNDWI Mean" sortKey="delta_ndwi_mean" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th aria-sort={getAriaSort('delta_ndwi_median', sortKey, sortDirection)}>
                        <SortHeaderButton label="ΔNDWI Median" sortKey="delta_ndwi_median" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th>NDWI Cov.</th>
                      <th aria-sort={getAriaSort('s1_available', sortKey, sortDirection)}>
                        <SortHeaderButton label="Sentinel-1 SAR" sortKey="s1_available" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th>Automated Audit (4.6)</th>
                      <th>Human Review (4.6.2)</th>
                      <th>Visually Inspected</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredAndSorted.map((row) => {
                      const isSelected = String(row.villageId) === String(selectedVillageId);
                      return (
                        <tr
                          key={row.villageId}
                          style={
                            isSelected
                              ? { backgroundColor: 'var(--color-success-bg)', outline: '1px solid var(--color-primary)' }
                              : undefined
                          }
                        >
                          <td>
                            <strong>{row.villageName}</strong>{' '}
                            <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)' }}>
                              (ID {row.villageId ?? COMPARISON_UNAVAILABLE})
                            </span>
                            {isSelected && (
                              <span className="badge badge-green" style={{ marginLeft: 6 }}>
                                Selected
                              </span>
                            )}
                          </td>
                          <td>{row.state}</td>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>
                            {formatComparisonNumber(row.deltaNdviMean, 4, { signed: true })}
                          </td>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>
                            {formatComparisonNumber(row.deltaNdviMedian, 4, { signed: true })}
                          </td>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>
                            {formatComparisonNumber(row.deltaNdviStd, 4)}
                          </td>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>
                            {formatComparisonPercent(row.ndviCoveragePct)}
                          </td>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>
                            {formatComparisonNumber(row.deltaNdwiMean, 4, { signed: true })}
                          </td>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>
                            {formatComparisonNumber(row.deltaNdwiMedian, 4, { signed: true })}
                          </td>
                          <td style={{ fontFamily: 'var(--font-mono)' }}>
                            {formatComparisonPercent(row.ndwiCoveragePct)}
                          </td>
                          <td>
                            {row.s1Available ? (
                              <span className="badge badge-green">Available</span>
                            ) : (
                              <div>
                                <span className="badge badge-amber">Excluded</span>
                                {row.s1ExclusionReason && (
                                  <div style={{ fontSize: '10px', color: 'var(--color-text-secondary)', marginTop: 3, maxWidth: '200px' }}>
                                    {row.s1ExclusionReason}
                                  </div>
                                )}
                              </div>
                            )}
                          </td>
                          <td>
                            <span className={`badge ${row.automatedStatus === 'CREDIBLE_PATTERN' ? 'badge-blue' : 'badge-amber'}`}>
                              {row.automatedStatus}
                            </span>
                          </td>
                          <td>
                            <span
                              className={`badge ${
                                row.humanReviewStatus === 'AGREE_VISUALLY_INSPECTED'
                                  ? 'badge-green'
                                  : row.humanReviewStatus === 'AGREE_NOT_VISUALLY_INSPECTED'
                                    ? 'badge-amber'
                                    : 'badge-gray'
                              }`}
                            >
                              {row.humanReviewStatus}
                            </span>
                          </td>
                          <td>
                            {row.visuallyInspected === true
                              ? 'Yes'
                              : row.visuallyInspected === false
                                ? 'No'
                                : COMPARISON_UNAVAILABLE}
                          </td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => onSelectVillageForReport(row.villageId)}
                              aria-label={`Open Village Report & Map for ${row.villageName}`}
                            >
                              <ExternalLink size={12} /> Open
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export default Phase4VillageComparisonTable;
