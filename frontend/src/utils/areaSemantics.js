/**
 * Shared frontend area-presentation semantics.
 *
 * Strictly distinguishes:
 * 1. official_village_area_hectares — displayed ONLY when registry provenance is verified
 *    and the boundary is an established official administrative boundary.
 * 2. analysis_area_hectares — EPSG:6933 area of the project's mapped analysis geometry.
 * 3. area_hectares — legacy or stored database attribute; never labelled as official
 *    administrative area on its own.
 */

function toFiniteNumber(value) {
  if (value === null || value === undefined || value === '') return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
}

export function formatHectares(value, decimals = 2) {
  const num = toFiniteNumber(value);
  if (num === null) return null;
  return `${num.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })} ha`;
}

export function hectaresToSqKm(value) {
  const num = toFiniteNumber(value);
  if (num === null) return null;
  return num / 100;
}

export function formatSqKm(value) {
  const sqKm = hectaresToSqKm(value);
  if (sqKm === null) return null;
  const decimals = toFiniteNumber(value) < 10 ? 3 : 2;
  return `${sqKm.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })} km²`;
}

export function formatAreaWithSqKm(value) {
  const haText = formatHectares(value);
  const kmText = formatSqKm(value);
  if (!haText || !kmText) return null;
  return `${haText} (${kmText})`;
}

export function isSyntheticBufferVillage(village) {
  if (!village) return false;
  const authority = (village.boundary_authority || '').toLowerCase();
  if (authority === 'synthetic_buffer_boundary') return true;

  const nameNorm = (village.name || '').trim().toLowerCase();
  if (village.id === 4 || nameNorm === 'bhadla') return true;

  const src = `${village.boundary_source || ''} ${village.area_note || ''}`.toLowerCase();
  return src.includes('synthetic') || src.includes('16-gon') || src.includes('monitoring buffer');
}

export function isUnestablishedBoundaryVillage(village) {
  if (!village) return false;
  const authority = (village.boundary_authority || '').toLowerCase();
  const scope = (village.area_scope || '').toLowerCase();
  const nameNorm = (village.name || '').trim().toLowerCase();
  return (
    authority === 'boundary_authority_not_established' ||
    scope === 'mapped_analysis_area' ||
    village.id === 5 ||
    nameNorm === 'kuldhara'
  );
}

/**
 * Derive consistent area labels, values, unit conversions, and limitation notes
 * for tables, map popups, spatial inspectors, and report cards.
 */
export function getVillageAreaPresentation(village) {
  const storedHa = toFiniteNumber(village?.area_hectares);
  const analysisHa = toFiniteNumber(village?.analysis_area_hectares);
  const officialCandidateHa = toFiniteNumber(village?.official_village_area_hectares);
  const regStatus = (village?.registry_status || 'unverified').toLowerCase();

  const isKuldhara = isUnestablishedBoundaryVillage(village);
  const isSyntheticBuffer = !isKuldhara && isSyntheticBufferVillage(village);

  const isOfficialVerified =
    !isKuldhara &&
    !isSyntheticBuffer &&
    regStatus === 'verified' &&
    village?.is_official_administrative_boundary === true &&
    officialCandidateHa !== null;

  const primaryHa = isOfficialVerified ? officialCandidateHa : analysisHa;
  const hasStoredMismatch =
    storedHa !== null &&
    primaryHa !== null &&
    Math.abs(storedHa - primaryHa) > 0.05;

  const storedFormatted = storedHa !== null ? formatAreaWithSqKm(storedHa) : null;
  const primaryFormatted = primaryHa !== null ? formatAreaWithSqKm(primaryHa) : null;

  if (isOfficialVerified) {
    return {
      kind: 'verified_official',
      isOfficialVerified: true,
      primaryLabel: 'Verified Official Area (EPSG:6933)',
      shortLabel: 'Official Area',
      primaryHa,
      primaryFormatted,
      primaryHaText: formatHectares(primaryHa),
      primarySqKmText: formatSqKm(primaryHa),
      officialAreaLabel: 'Official Administrative Area',
      officialAreaText: primaryFormatted,
      hasOfficialArea: true,
      storedHa,
      storedLabel: 'Stored DB Record',
      storedFormatted,
      hasStoredMismatch,
      badgeTone: 'green',
      limitationNote:
        village?.area_note ||
        'Area computed inside verified official administrative boundary (EPSG:6933).',
    };
  }

  if (isKuldhara) {
    return {
      kind: 'mapped_analysis_area',
      isOfficialVerified: false,
      primaryLabel: 'Mapped Analysis Area (Project-Defined)',
      shortLabel: 'Mapped Analysis Area',
      primaryHa,
      primaryFormatted: primaryFormatted || 'Unavailable (No Boundary)',
      primaryHaText: formatHectares(primaryHa) || 'Unavailable',
      primarySqKmText: formatSqKm(primaryHa),
      officialAreaLabel: 'Official Administrative Area',
      officialAreaText: 'Unavailable (No Official Boundary)',
      hasOfficialArea: false,
      storedHa,
      storedLabel: 'Legacy Stored Record (Not Official)',
      storedFormatted,
      hasStoredMismatch,
      badgeTone: 'amber',
      limitationNote:
        village?.area_note ||
        'Abandoned site without an established official administrative boundary; area reflects the project-defined mapped analysis area (EPSG:6933).',
    };
  }

  if (isSyntheticBuffer) {
    return {
      kind: 'synthetic_buffer_boundary',
      isOfficialVerified: false,
      primaryLabel: 'Synthetic Buffer Analysis Area (1.5 km)',
      shortLabel: 'Synthetic Buffer Area',
      primaryHa,
      primaryFormatted: primaryFormatted || 'Unavailable (No Boundary)',
      primaryHaText: formatHectares(primaryHa) || 'Unavailable',
      primarySqKmText: formatSqKm(primaryHa),
      officialAreaLabel: 'Official Administrative Area',
      officialAreaText: 'Unavailable (Synthetic Buffer Only)',
      hasOfficialArea: false,
      storedHa,
      storedLabel: 'Legacy Stored Record (Unverified)',
      storedFormatted,
      hasStoredMismatch,
      badgeTone: 'amber',
      limitationNote:
        'Boundary is a synthetic 1.5 km monitoring buffer rather than an authoritative administrative village boundary.',
    };
  }

  if (analysisHa !== null) {
    return {
      kind: 'mapped_boundary_unverified',
      isOfficialVerified: false,
      primaryLabel: 'Mapped Boundary Area (Unverified)',
      shortLabel: 'Mapped Area (Unverified)',
      primaryHa,
      primaryFormatted,
      primaryHaText: formatHectares(primaryHa),
      primarySqKmText: formatSqKm(primaryHa),
      officialAreaLabel: 'Official Administrative Area',
      officialAreaText: 'Unavailable (Registry Unverified)',
      hasOfficialArea: false,
      storedHa,
      storedLabel: 'Stored DB Record (Unverified)',
      storedFormatted,
      hasStoredMismatch,
      badgeTone: 'amber',
      limitationNote:
        village?.area_note ||
        'Computed from mapped geometry in EPSG:6933; official administrative provenance is unverified.',
    };
  }

  return {
    kind: 'area_unavailable',
    isOfficialVerified: false,
    primaryLabel: 'Mapped Analysis Area',
    shortLabel: 'Unavailable',
    primaryHa: null,
    primaryFormatted: 'Unavailable (No Boundary)',
    primaryHaText: 'Unavailable',
    primarySqKmText: null,
    officialAreaLabel: 'Official Administrative Area',
    officialAreaText: 'Unavailable (No Boundary)',
    hasOfficialArea: false,
    storedHa,
    storedLabel: 'Stored DB Record (Unverified)',
    storedFormatted,
    hasStoredMismatch: false,
    badgeTone: 'gray',
    limitationNote:
      village?.area_note ||
      'No valid village boundary geometry is available to compute an EPSG:6933 area.',
  };
}
