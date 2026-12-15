/**
 * Shared presentation helpers separating technical geometry validity,
 * official registry provenance verification, and satellite monitoring status.
 *
 * Never fabricates missing LGD codes, subdistricts, boundary sources, or versions.
 */

export function getRegistryStatusDisplay(village) {
  const raw = (village?.registry_status || 'unverified').toLowerCase();
  if (raw === 'verified') {
    return {
      key: 'verified',
      label: 'Registry Verified',
      tone: 'green',
      isVerified: true,
    };
  }
  if (raw === 'pending_review') {
    return {
      key: 'pending_review',
      label: 'Pending Review',
      tone: 'amber',
      isVerified: false,
    };
  }
  if (raw === 'duplicate_flagged') {
    return {
      key: 'duplicate_flagged',
      label: 'Duplicate Flagged',
      tone: 'amber',
      isVerified: false,
    };
  }
  return {
    key: 'unverified',
    label: 'Registry Unverified',
    tone: 'amber',
    isVerified: false,
  };
}

export function getGeometryValidityDisplay(village) {
  const hasBoundary = Boolean(village?.boundary);
  return {
    hasBoundary,
    label: hasBoundary ? 'Valid Geometry (MultiPolygon)' : 'Centroid Only (No Boundary)',
    shortLabel: hasBoundary ? 'Valid Geometry' : 'Centroid Only',
    tone: hasBoundary ? 'green' : 'amber',
  };
}

export function getMonitoringStatusDisplay(village) {
  const raw = (village?.monitoring_status || 'idle').toLowerCase();
  if (raw === 'completed') {
    return { key: 'completed', label: 'Monitoring Completed', shortLabel: 'Completed', tone: 'green' };
  }
  if (raw === 'processing') {
    return { key: 'processing', label: 'Monitoring Processing', shortLabel: 'Processing', tone: 'blue' };
  }
  if (raw === 'scheduled') {
    return { key: 'scheduled', label: 'Monitoring Scheduled', shortLabel: 'Scheduled', tone: 'blue' };
  }
  if (raw === 'failed') {
    return { key: 'failed', label: 'Monitoring Failed', shortLabel: 'Failed', tone: 'danger' };
  }
  return { key: 'idle', label: 'Monitoring Pending', shortLabel: 'Pending', tone: 'gray' };
}

export function getProvenanceDetails(village) {
  const lgd = village?.lgd_code != null && String(village.lgd_code).trim() !== ''
    ? String(village.lgd_code).trim()
    : null;
  const subdistrict = (village?.subdistrict || '').trim() || null;
  const boundarySource = (village?.boundary_source || '').trim() || null;
  const boundaryVersion = (village?.boundary_version || '').trim() || null;

  return {
    lgdCode: lgd || 'Missing (Unrecorded)',
    hasLgdCode: Boolean(lgd),
    subdistrict: subdistrict || 'Missing (Unrecorded)',
    hasSubdistrict: Boolean(subdistrict),
    boundarySource: boundarySource || 'Unavailable (Not Recorded)',
    boundaryVersion: boundaryVersion || 'Unavailable',
    hasBoundaryProvenance: Boolean(boundarySource && boundaryVersion),
  };
}
