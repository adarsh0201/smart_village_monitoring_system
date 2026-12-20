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
          sizeBytes: res.size,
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
          <strong>Two-Period Monitoring Deliverables (October–November 2024 vs. October–November 2026):</strong>{' '}
          All downloadable reports compare two observation periods rather than a continuous environmental time series. Satellite observations, automated scientific assessments, and human reviews are reported separately and verified with SHA-256 integrity checks.
        </div>
      </div>

      {/* Section 1: Categorized Download Interface */}
      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h2 className="card-title">
              <Download size={18} />
              Reports &amp; Analytical Data
            </h2>
            <p className="card-subtitle">
              Verified downloadable datasets and written reports supported by active reporting endpoints
            </p>
          </div>
        </div>

        <div style={{ display: 'grid', gap: '14px' }}>
          {PHASE4_DOWNLOAD_SPECS.map((spec) => {
            const st = downloadStates[spec.key] || { status: 'idle', message: null, error: null };
            const isDownloading = st.status === 'loading';
            const artifactMeta = metadataState?.data?.output_checksums?.[spec.checksumKey];
            const reportedBytes = artifactMeta?.size_bytes ?? artifactMeta?.bytes ?? st.sizeBytes ?? null;
            const sizeLabel = typeof reportedBytes === 'number' ? formatBytes(reportedBytes) : 'Verified on download';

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
                <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.03em', color: 'var(--color-primary)' }}>
                  {spec.category}
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px', flexWrap: 'wrap' }}>
                  <div style={{ flex: '1 1 280px' }}>
                    <strong style={{ fontSize: '14px', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      <FileText size={15} /> {spec.title}
                    </strong>
                    <p style={{ margin: '4px 0 8px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
                      {spec.description}
                    </p>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', fontSize: '11px', color: 'var(--color-text-secondary)' }}>
                      <span className="badge badge-gray">Format: {spec.format}</span>
                      <span className="badge badge-gray">Scope: {spec.scope}</span>
                      <span className="badge badge-gray">Period: {spec.period}</span>
                      <span className="badge badge-gray">Size: {sizeLabel}</span>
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
                          <Download size={13} /> Download {spec.format.split(' ')[0]}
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

      {/* Section 2: Plain-Language Governance & Boundary Summary */}
      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="card-header">
          <div className="card-title-group">
            <h3 className="card-title">Understanding This Data</h3>
            <p className="card-subtitle">
              Key scope boundaries and separation between observations, automated audits, and human review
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

        <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '12px', color: 'var(--color-text-secondary)', lineHeight: 1.6 }}>
          <li><strong>Two-period snapshot:</strong> Compares October–November 2024 against October–November 2026; does not represent a continuous trend.</li>
          <li><strong>Original pilot cohort:</strong> Covers 20 pilot villages across Rajasthan and Uttar Pradesh (with Mandawa ID 3 excluded from Sentinel-1 due to a 1.27% orbit-136 boundary gap), alongside 82 expanded administrative villages across 10 states.</li>
          <li><strong>Separated governance:</strong> Satellite measurements, automated spatial-coherence audits, and human visual reviews are tracked independently.</li>
          <li><strong>Boundary provenance:</strong> All 20 village boundaries carry <code>registry_status = unverified</code>; Kuldhara (ID 5) and Bhadla (ID 4) use project-defined analysis boundaries.</li>
        </ul>
      </div>

      {/* Section 3: Expandable Technical Provenance, Checksums & Methodology */}
      <div className="card" style={{ marginBottom: 0 }}>
        <details>
          <summary style={{ cursor: 'pointer', fontWeight: 700, fontSize: '14px', color: 'var(--color-text-primary)', display: 'flex', alignItems: 'center', gap: 8 }}>
            <ShieldCheck size={17} /> Technical Provenance, Checksums &amp; Methodology Details
          </summary>

          <div style={{ marginTop: 14, display: 'grid', gap: '14px' }}>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
                gap: '12px',
                fontSize: '12px',
              }}
            >
              <div style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '12px' }}>
                <strong style={{ display: 'block', marginBottom: 6 }}>Schema &amp; Validation Metadata</strong>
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
                <strong style={{ display: 'block', marginBottom: 6 }}>Governance &amp; Statistical Definitions</strong>
                <div>
                  <strong>Automated Audit:</strong>{' '}
                  {summary.automatedCounts.credible} CREDIBLE_PATTERN &bull; {summary.automatedCounts.conditional} CONDITIONAL_PATTERN
                </div>
                <div style={{ marginTop: 4 }}>
                  <strong>Human Review:</strong>{' '}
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

            <div>
              <strong style={{ fontSize: '12px', display: 'block', marginBottom: 4 }}>
                Endpoint References:
              </strong>
              <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '11px', fontFamily: 'var(--font-mono)', color: 'var(--color-text-secondary)' }}>
                {PHASE4_DOWNLOAD_SPECS.map((spec) => (
                  <li key={spec.key}>{spec.title}: {spec.endpoint}</li>
                ))}
              </ul>
            </div>

            {summary.knownCaveats.length > 0 && (
              <div>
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
              <div>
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
        </details>
      </div>
    </div>
  );
}

export default Phase4DownloadsPanel;
