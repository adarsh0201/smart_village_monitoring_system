import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileText,
  Info,
  Loader2,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { normalizePhase4ApiError } from '../../services/phase4Api';
import {
  DOWNLOAD_UNAVAILABLE,
  PHASE4_DOWNLOAD_SPECS,
  buildMetadataProvenanceSummary,
  formatBytes,
} from '../../utils/phase4DownloadsHelpers';

function triggerBrowserBlobDownload(blob, filename) {
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

export function Phase4DownloadsPanel({
  metadataState,
  regionalState,
  onRetryMetadata,
  onRetryRegional,
}) {
  const [downloadStates, setDownloadStates] = useState({});
  const controllersRef = useRef({});
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    const controllers = controllersRef.current;
    return () => {
      mountedRef.current = false;
      Object.values(controllers).forEach((ctrl) => {
        if (ctrl) ctrl.abort();
      });
    };
  }, []);

  const handleDownload = async (spec) => {
    if (controllersRef.current[spec.key]) {
      controllersRef.current[spec.key].abort();
    }
    const controller = new AbortController();
    controllersRef.current[spec.key] = controller;

    setDownloadStates((prev) => ({
      ...prev,
      [spec.key]: { status: 'loading', message: 'Preparing verified download...', error: null },
    }));

    try {
      const res = await spec.fetcher({ signal: controller.signal });
      if (controller.signal.aborted || !mountedRef.current) return;
      triggerBrowserBlobDownload(res.blob, res.filename);
      setDownloadStates((prev) => ({
        ...prev,
        [spec.key]: {
          status: 'success',
          message: `Download initiated: ${res.filename} (${formatBytes(res.size)}, ${res.contentType})`,
          error: null,
        },
      }));
    } catch (err) {
      const normalized = await normalizePhase4ApiError(err);
      if (normalized.code === 'CANCELED' || controller.signal.aborted || !mountedRef.current) {
        return;
      }
      setDownloadStates((prev) => ({
        ...prev,
        [spec.key]: {
          status: 'error',
          message: null,
          error: normalized,
        },
      }));
    } finally {
      if (controllersRef.current[spec.key] === controller) {
        delete controllersRef.current[spec.key];
      }
    }
  };

  const metaLoading = metadataState?.status === 'idle' || metadataState?.status === 'loading';
  const regLoading = regionalState?.status === 'idle' || regionalState?.status === 'loading';
  const summary = buildMetadataProvenanceSummary(metadataState?.data, regionalState?.data);

  return (
    <div>
      {/* Scientific Scope Notice */}
      <div className="alert-banner alert-info" style={{ marginBottom: '16px', alignItems: 'flex-start' }}>
        <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ fontSize: '12px', lineHeight: 1.5 }}>
          <strong>Verified Phase 4.8D Deliverables (20-Village Pilot, Oct–Nov 2024 vs Oct–Nov 2026):</strong>{' '}
          Downloads are streamed directly from checksum-verified reporting artifacts. All values represent two-period spectral-index and radar-backscatter differences and do not establish environmental improvement, degradation, water volume, or groundwater storage.
        </div>
      </div>

      {/* Section 1: Download Interface */}
      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">
              <Download size={18} />
              Report Downloads
            </h2>
            <p className="card-subtitle">
              CSV, JSON, and Markdown deliverables served with server-verified SHA-256 integrity checks
            </p>
          </div>
        </div>

        <div style={{ display: 'grid', gap: '12px' }}>
          {PHASE4_DOWNLOAD_SPECS.map((spec) => {
            const st = downloadStates[spec.key] || { status: 'idle', message: null, error: null };
            const isDownloading = st.status === 'loading';
            const expectedSha = metadataState?.data?.output_checksums?.[spec.checksumKey]?.sha256;

            return (
              <div
                key={spec.key}
                style={{
                  border: '1px solid var(--color-border)',
                  borderRadius: 'var(--radius-md)',
                  padding: '14px',
                  background: 'var(--color-surface-muted)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '8px',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px', flexWrap: 'wrap' }}>
                  <div style={{ flex: '1 1 280px' }}>
                    <strong style={{ fontSize: '14px', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      <FileText size={15} /> {spec.title}
                    </strong>
                    <p style={{ margin: '4px 0', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
                      {spec.description}
                    </p>
                    <div style={{ fontSize: '11px', fontFamily: 'var(--font-mono)', color: 'var(--color-text-muted)' }}>
                      {spec.endpoint}
                      {expectedSha ? ` • SHA-256: ${expectedSha.slice(0, 16)}...` : ''}
                    </div>
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={isDownloading}
                      onClick={() => handleDownload(spec)}
                    >
                      {isDownloading ? (
                        <>
                          <Loader2 size={13} className="spin" /> Downloading...
                        </>
                      ) : st.status === 'error' ? (
                        <>
                          <RefreshCw size={13} /> Retry Download
                        </>
                      ) : (
                        <>
                          <Download size={13} /> Download
                        </>
                      )}
                    </button>
                  </div>
                </div>

                {st.status === 'loading' && (
                  <div role="status" style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                    {st.message}
                  </div>
                )}

                {st.status === 'success' && st.message && (
                  <div role="status" style={{ fontSize: '12px', color: 'var(--color-primary-dark)', display: 'flex', alignItems: 'center', gap: 6 }}>
                    <CheckCircle2 size={14} />
                    <span>{st.message}</span>
                  </div>
                )}

                {st.status === 'error' && st.error && (
                  <div role="alert" style={{ fontSize: '12px', color: 'var(--color-danger, #b91c1c)', display: 'flex', alignItems: 'center', gap: 6 }}>
                    <AlertTriangle size={14} />
                    <span>
                      <strong>{st.error.code}:</strong> {st.error.message}
                    </span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Section 2: Provenance, Checksums & Governance Counts */}
      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">
              <ShieldCheck size={18} />
              Artifact Provenance &amp; Integrity Metadata
            </h2>
            <p className="card-subtitle">
              Verified metadata from Phase 4.8E reporting endpoints
            </p>
          </div>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            {metadataState?.status === 'error' && onRetryMetadata && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={onRetryMetadata}>
                <RefreshCw size={13} /> Retry Metadata
              </button>
            )}
            {regionalState?.status === 'error' && onRetryRegional && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={onRetryRegional}>
                <RefreshCw size={13} /> Retry Regional Metadata
              </button>
            )}
          </div>
        </div>

        {(metaLoading || regLoading) && (
          <div role="status" style={{ fontSize: '13px', color: 'var(--color-text-secondary)', marginBottom: '10px' }}>
            Loading provenance metadata...
          </div>
        )}

        {metadataState?.status === 'error' && (
          <div role="alert" className="alert-banner alert-warning" style={{ marginBottom: '12px' }}>
            <AlertTriangle size={16} />
            <span style={{ fontSize: '12px' }}>
              Metadata endpoint unavailable: {metadataState.error?.message || DOWNLOAD_UNAVAILABLE}
            </span>
          </div>
        )}

        {regionalState?.status === 'error' && (
          <div role="alert" className="alert-banner alert-warning" style={{ marginBottom: '12px' }}>
            <AlertTriangle size={16} />
            <span style={{ fontSize: '12px' }}>
              Regional metadata unavailable: {regionalState.error?.message || DOWNLOAD_UNAVAILABLE}
            </span>
          </div>
        )}

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
            gap: '12px',
            marginBottom: '14px',
            fontSize: '12px',
          }}
        >
          <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '12px' }}>
            <strong style={{ display: 'block', marginBottom: 6 }}>Report &amp; Coverage Metadata</strong>
            <div><strong>Schema Version:</strong> <code>{summary.schemaVersion}</code></div>
            <div><strong>Validation Status:</strong> <code>{summary.validationStatus}</code></div>
            <div><strong>Generated At:</strong> <code>{summary.generatedAt}</code></div>
            <div>
              <strong>Pilot Villages:</strong> {summary.villageCount} &bull;{' '}
              <strong>S2:</strong> {summary.s2EligibleCount} &bull;{' '}
              <strong>S1:</strong> {summary.s1EligibleCount}
            </div>
          </div>

          <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '12px' }}>
            <strong style={{ display: 'block', marginBottom: 6 }}>Separated Governance Accounting</strong>
            <div>
              <strong>Automated Audit (Phase 4.6):</strong>{' '}
              {summary.automatedCounts.credible} CREDIBLE_PATTERN &bull; {summary.automatedCounts.conditional} CONDITIONAL_PATTERN
            </div>
            <div style={{ marginTop: 4 }}>
              <strong>Human Review (Phase 4.6.2):</strong>{' '}
              {summary.humanReviewCounts.visuallyInspected} visually inspected &bull;{' '}
              {summary.humanReviewCounts.agreedNotVisuallyInspected} agreed without visual inspection &bull;{' '}
              {summary.humanReviewCounts.unreviewed} unreviewed
            </div>
            <div style={{ marginTop: 4, color: 'var(--color-text-secondary)' }}>
              <strong>Stats Config:</strong> {summary.statisticalDefinitions.accumulatorDtype}, ddof={summary.statisticalDefinitions.stdDdof},{' '}
              percentile={summary.statisticalDefinitions.percentileMethod}, near-zero=&plusmn;{summary.statisticalDefinitions.nearZeroThreshold}
            </div>
          </div>
        </div>

        {summary.checksumEntries.length > 0 ? (
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Artifact Role</th>
                  <th>Filename</th>
                  <th>SHA-256 Digest</th>
                </tr>
              </thead>
              <tbody>
                {summary.checksumEntries.map((entry) => (
                  <tr key={`${entry.kind}-${entry.filename}`}>
                    <td>{entry.kind}</td>
                    <td><code>{entry.filename}</code></td>
                    <td style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', wordBreak: 'break-all' }}>
                      {entry.sha256}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
            Artifact checksums: {DOWNLOAD_UNAVAILABLE}
          </div>
        )}
      </div>

      {/* Section 3: Methodology & Project-Specific Caveats */}
      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-header">
          <div className="card-title-group">
            <h3 className="card-title">Methodology &amp; Interpretation Caveats</h3>
            <p className="card-subtitle">
              Mandatory scope, exclusion, boundary, and atmospheric caveats preserved across all Phase 4.8D deliverables
            </p>
          </div>
        </div>

        <ul style={{ margin: '0 0 12px', paddingLeft: '18px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.6 }}>
          <li>20-village pilot across Rajasthan and Uttar Pradesh only; not nationwide or state-representative validation.</li>
          <li>Two-period comparison (October–November 2024 vs October–November 2026), not a continuous time series.</li>
          <li>Mandawa (ID 3) is excluded from Sentinel-1 SAR comparisons (1.27% orbit-136 boundary gap).</li>
          <li>12 villages remain unreviewed in Phase 4.6.2; 7 were visually inspected, and Tulsipur (ID 34) was agreed without visual inspection (<code>AGREE_NOT_VISUALLY_INSPECTED</code>).</li>
          <li>Sonbarsa (ID 29) has 92.53% optical coverage with a northeastern cloud/NoData gap.</li>
          <li>Kuldhara (ID 5) uses a project-defined mapped analysis area (no official boundary); Bhadla (ID 4) uses a synthetic analysis boundary; all 20 villages carry <code>registry_status = unverified</code>.</li>
          <li>Seasonal crop phenology, intra-window acquisition offsets, and residual thin cloud/haze / SCL uncertainty affect optical comparisons; <code>BOA_ADD_OFFSET</code> status is <code>UNKNOWN</code>.</li>
        </ul>

        {summary.knownCaveats.length > 0 && (
          <div style={{ marginTop: 8 }}>
            <strong style={{ fontSize: '12px', display: 'block', marginBottom: 4 }}>
              Metadata Known Caveats ({summary.knownCaveats.length}):
            </strong>
            <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.55 }}>
              {summary.knownCaveats.map((c, idx) => (
                <li key={idx}>{c}</li>
              ))}
            </ul>
          </div>
        )}

        {summary.scientificLimitations.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <strong style={{ fontSize: '12px', display: 'block', marginBottom: 4 }}>
              Regional Scientific Limitations ({summary.scientificLimitations.length}):
            </strong>
            <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.55 }}>
              {summary.scientificLimitations.map((lim, idx) => (
                <li key={idx}>{lim}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}

export default Phase4DownloadsPanel;
