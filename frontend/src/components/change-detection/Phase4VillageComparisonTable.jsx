import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  ChevronRight,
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
  const [radarFilter, setRadarFilter] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortKey, setSortKey] = useState('village_name');
  const [sortDirection, setSortDirection] = useState('asc');
  const [expandedVillageId, setExpandedVillageId] = useState(null);

  const rows = useMemo(
    () => (Array.isArray(comparisonState?.rows) ? comparisonState.rows : []),
    [comparisonState]
  );

  const filteredAndSorted = useMemo(() => {
    const filtered = filterComparisonRows(rows, {
      stateFilter,
      automatedFilter,
      reviewFilter,
      radarFilter,
      searchQuery,
    });
    return sortComparisonRows(filtered, sortKey, sortDirection);
  }, [rows, stateFilter, automatedFilter, reviewFilter, radarFilter, searchQuery, sortKey, sortDirection]);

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
    setRadarFilter('ALL');
    setSearchQuery('');
  };

  const hasActiveFilters =
    stateFilter !== 'ALL' ||
    automatedFilter !== 'ALL' ||
    reviewFilter !== 'ALL' ||
    radarFilter !== 'ALL' ||
    Boolean(searchQuery.trim());

  const isLoading = comparisonState?.status === 'idle' || comparisonState?.status === 'loading';
  const isError = comparisonState?.status === 'error';

  return (
    <div>
      {/* Two-Period & Pilot Scope Disclaimer */}
      <div className="alert-banner alert-info" style={{ marginBottom: '16px', alignItems: 'flex-start' }}>
        <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ fontSize: '12px', lineHeight: 1.5 }}>
          <strong>Original Pilot Comparison (Delta = October–November 2026 &minus; October–November 2024):</strong>{' '}
          Values are two-period spectral-index (dimensionless) and radar-backscatter differences across the 20 original pilot villages; they do not represent all villages in Rajasthan or Uttar Pradesh, nor do they measure water volume, groundwater storage, improvement, or degradation.
        </div>
      </div>

      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">Village Comparison Table</h2>
            <p className="card-subtitle">
              Validated comparison records ({rows.length} villages) &bull; Showing {filteredAndSorted.length} of {rows.length} villages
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
            Loading village comparison data...
          </div>
        )}

        {!isLoading && isError && (
          <div role="alert" className="alert-banner alert-warning" style={{ marginBottom: 0 }}>
            <AlertTriangle size={16} />
            <span style={{ fontSize: '12px' }}>
              {comparisonState.error?.message || 'Unable to load village comparison CSV.'}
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
                  {Array.from(new Set(rows.map((r) => r.state).filter(Boolean))).sort().map((st) => (
                    <option key={st} value={st}>{st}</option>
                  ))}
                </select>
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="comp-auto-filter">Scientific Assessment</label>
                <select
                  id="comp-auto-filter"
                  className="form-select"
                  value={automatedFilter}
                  onChange={(e) => setAutomatedFilter(e.target.value)}
                >
                  <option value="ALL">All Assessments</option>
                  <option value="CREDIBLE_PATTERN">Credible observed pattern</option>
                  <option value="CONDITIONAL_PATTERN">Interpret with caution</option>
                </select>
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="comp-review-filter">Human Review</label>
                <select
                  id="comp-review-filter"
                  className="form-select"
                  value={reviewFilter}
                  onChange={(e) => setReviewFilter(e.target.value)}
                >
                  <option value="ALL">All Review Statuses</option>
                  <option value="AGREE_VISUALLY_INSPECTED">Visually inspected and reviewed</option>
                  <option value="AGREE_NOT_VISUALLY_INSPECTED">Reviewed without visual inspection</option>
                  <option value="UNREVIEWED">Not yet reviewed</option>
                </select>
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="comp-radar-filter">Radar Availability</label>
                <select
                  id="comp-radar-filter"
                  className="form-select"
                  value={radarFilter}
                  onChange={(e) => setRadarFilter(e.target.value)}
                >
                  <option value="ALL">All Radar Statuses</option>
                  <option value="AVAILABLE">Radar Available</option>
                  <option value="EXCLUDED">Radar Excluded</option>
                </select>
              </div>
            </div>

            <div style={{ marginBottom: '12px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, fontSize: '12px' }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: 'var(--color-text-secondary)' }}>
                <Search size={13} aria-hidden="true" />
                Showing <strong>{filteredAndSorted.length}</strong> of <strong>{rows.length}</strong> pilot villages
              </span>
              {hasActiveFilters && (
                <button type="button" className="btn btn-secondary btn-sm" onClick={resetFilters}>
                  Reset Filters
                </button>
              )}
            </div>

            {filteredAndSorted.length === 0 ? (
              <div style={{ padding: '16px', fontSize: '13px', color: 'var(--color-text-secondary)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }}>
                No villages match the active filters. Try clearing your search or resetting filters.
              </div>
            ) : (
              <div className="table-container">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th aria-sort={getAriaSort('village_name', sortKey, sortDirection)}>
                        <SortHeaderButton label="Village" sortKey="village_name" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th aria-sort={getAriaSort('state', sortKey, sortDirection)}>
                        <SortHeaderButton label="District & State" sortKey="state" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th aria-sort={getAriaSort('delta_ndvi_mean', sortKey, sortDirection)}>
                        <SortHeaderButton label="ΔNDVI (dim.)" sortKey="delta_ndvi_mean" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th aria-sort={getAriaSort('delta_ndwi_mean', sortKey, sortDirection)}>
                        <SortHeaderButton label="ΔNDWI (dim.)" sortKey="delta_ndwi_mean" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th aria-sort={getAriaSort('ndvi_coverage_pct', sortKey, sortDirection)}>
                        <SortHeaderButton label="Coverage" sortKey="ndvi_coverage_pct" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th>Scientific Assessment</th>
                      <th>Human Review</th>
                      <th aria-sort={getAriaSort('s1_available', sortKey, sortDirection)}>
                        <SortHeaderButton label="Radar (S1)" sortKey="s1_available" activeSortKey={sortKey} sortDirection={sortDirection} onSort={handleSort} />
                      </th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredAndSorted.map((row) => {
                      const isSelected = String(row.villageId) === String(selectedVillageId);
                      const isExpanded = String(expandedVillageId) === String(row.villageId);
                      const assessmentLabel =
                        row.automatedStatus === 'CREDIBLE_PATTERN'
                          ? 'Credible observed pattern'
                          : row.automatedStatus === 'CONDITIONAL_PATTERN'
                            ? 'Interpret with caution'
                            : row.automatedStatus;
                      const reviewLabel =
                        row.humanReviewStatus === 'AGREE_VISUALLY_INSPECTED'
                          ? 'Visually inspected and reviewed'
                          : row.humanReviewStatus === 'AGREE_NOT_VISUALLY_INSPECTED'
                            ? 'Reviewed without visual inspection'
                            : 'Not yet reviewed';
                      return (
                        <React.Fragment key={row.villageId}>
                          <tr
                            style={
                              isSelected
                                ? { backgroundColor: 'var(--color-success-bg)', outline: '1px solid var(--color-primary)' }
                                : undefined
                            }
                          >
                            <td>
                              <strong>{row.villageName}</strong>{' '}
                              <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', fontFamily: 'var(--font-mono)' }}>
                                (#{row.villageId ?? COMPARISON_UNAVAILABLE})
                              </span>
                              {isSelected && (
                                <span className="badge badge-green" style={{ marginLeft: 6 }}>
                                  Selected
                                </span>
                              )}
                            </td>
                            <td>{row.district ? `${row.district}, ${row.state}` : row.state}</td>
                            <td style={{ fontFamily: 'var(--font-mono)', color: 'var(--color-text-primary)' }}>
                              {formatComparisonNumber(row.deltaNdviMean, 4, { signed: true })}
                            </td>
                            <td style={{ fontFamily: 'var(--font-mono)', color: 'var(--color-text-primary)' }}>
                              {formatComparisonNumber(row.deltaNdwiMean, 4, { signed: true })}
                            </td>
                            <td style={{ fontFamily: 'var(--font-mono)' }}>
                              {formatComparisonPercent(row.ndviCoveragePct)}
                            </td>
                            <td>
                              <span className={`badge ${row.automatedStatus === 'CREDIBLE_PATTERN' ? 'badge-blue' : 'badge-amber'}`}>
                                {assessmentLabel}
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
                                {reviewLabel}
                              </span>
                            </td>
                            <td>
                              {row.s1Available ? (
                                <span className="badge badge-green">Available</span>
                              ) : (
                                <span className="badge badge-amber">Excluded</span>
                              )}
                            </td>
                            <td>
                              <div style={{ display: 'inline-flex', gap: '6px', alignItems: 'center' }}>
                                <button
                                  type="button"
                                  className="btn btn-primary btn-sm"
                                  onClick={() => onSelectVillageForReport(row.villageId)}
                                  aria-label={`Explore Village ${row.villageName}`}
                                >
                                  <ExternalLink size={12} /> Explore Village
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => setExpandedVillageId(isExpanded ? null : row.villageId)}
                                  aria-expanded={isExpanded}
                                  aria-label={`${isExpanded ? 'Hide' : 'Show'} technical details for ${row.villageName}`}
                                >
                                  {isExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                                  Details
                                </button>
                              </div>
                            </td>
                          </tr>
                          {isExpanded && (
                            <tr style={{ background: 'var(--color-surface-muted)' }}>
                              <td colSpan={9} style={{ padding: '12px 14px' }}>
                                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '10px', fontSize: '12px' }}>
                                  <div>
                                    <strong>Optical Spread &amp; Medians:</strong>
                                    <div style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', marginTop: 2, color: 'var(--color-text-secondary)' }}>
                                      &Delta;NDVI Median: {formatComparisonNumber(row.deltaNdviMedian, 4, { signed: true })} &bull; SD:{' '}
                                      {formatComparisonNumber(row.deltaNdviStd, 4)}
                                    </div>
                                    <div style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--color-text-secondary)' }}>
                                      &Delta;NDWI Median: {formatComparisonNumber(row.deltaNdwiMedian, 4, { signed: true })} &bull; NDWI Cov:{' '}
                                      {formatComparisonPercent(row.ndwiCoveragePct)}
                                    </div>
                                  </div>
                                  <div>
                                    <strong>Radar &amp; Acquisition Metadata:</strong>
                                    <div style={{ fontSize: '11px', marginTop: 2, color: 'var(--color-text-secondary)' }}>
                                      {row.s1Available
                                        ? `Radar included (${row.deltaVvMean !== null ? `ΔVV ${formatComparisonNumber(row.deltaVvMean, 3, { signed: true })} dB` : 'Open Explore Village for full SAR metrics'})`
                                        : row.s1ExclusionReason || 'Radar excluded for this village'}
                                    </div>
                                    {(row.s2Date2024 || row.s2Dates2026) && (
                                      <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', marginTop: 2 }}>
                                        2024: {row.s2Date2024 || COMPARISON_UNAVAILABLE} &bull; 2026: {row.s2Dates2026 || COMPARISON_UNAVAILABLE}
                                      </div>
                                    )}
                                  </div>
                                  <div>
                                    <strong>Audit &amp; Limitations:</strong>
                                    <div style={{ fontSize: '11px', marginTop: 2, color: 'var(--color-text-secondary)' }}>
                                      Audit code: <code>{row.automatedStatus}</code> &bull; Review code: <code>{row.humanReviewStatus}</code>
                                    </div>
                                    {row.caveats && (
                                      <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', marginTop: 2 }}>
                                        {row.caveats}
                                      </div>
                                    )}
                                  </div>
                                </div>
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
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
