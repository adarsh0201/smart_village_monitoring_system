import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  formatAreaWithSqKm,
  formatHectares,
  formatSqKm,
  getVillageAreaPresentation,
  hectaresToSqKm,
} from './areaSemantics.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

describe('Area unit formatting and conversion', () => {
  it('converts hectares to square kilometres accurately', () => {
    assert.equal(hectaresToSqKm(100), 1);
    assert.equal(hectaresToSqKm(500), 5);
    assert.equal(formatHectares(100), '100.00 ha');
    assert.equal(formatSqKm(100), '1.00 km²');
    assert.equal(formatAreaWithSqKm(100), '100.00 ha (1.00 km²)');
  });

  it('uses 3 decimals for km² on small villages under 10 ha', () => {
    assert.equal(formatSqKm(9.6), '0.096 km²');
    assert.equal(formatAreaWithSqKm(9.6), '9.60 ha (0.096 km²)');
  });
});

describe('getVillageAreaPresentation semantics', () => {
  it('handles a verified official administrative-area record', () => {
    const res = getVillageAreaPresentation({
      id: 99,
      name: 'VerifiedSample',
      registry_status: 'verified',
      is_official_administrative_boundary: true,
      boundary_authority: 'verified',
      area_scope: 'official_boundary',
      area_hectares: 450.25,
      analysis_area_hectares: 450.25,
      official_village_area_hectares: 450.25,
    });
    assert.equal(res.kind, 'verified_official');
    assert.equal(res.isOfficialVerified, true);
    assert.equal(res.hasOfficialArea, true);
    assert.equal(res.primaryLabel, 'Verified Official Area (EPSG:6933)');
    assert.equal(res.primaryFormatted, '450.25 ha (4.50 km²)');
    assert.equal(res.officialAreaText, '450.25 ha (4.50 km²)');
    assert.equal(res.hasStoredMismatch, false);
  });

  it('handles an unverified record with a mapped analysis area and null official area', () => {
    const res = getVillageAreaPresentation({
      id: 22,
      name: 'Gahmar',
      registry_status: 'unverified',
      is_official_administrative_boundary: false,
      boundary_authority: 'registry_unverified',
      area_scope: 'mapped_boundary',
      area_hectares: 821.87,
      analysis_area_hectares: 821.8674,
      official_village_area_hectares: null,
    });
    assert.equal(res.kind, 'mapped_boundary_unverified');
    assert.equal(res.isOfficialVerified, false);
    assert.equal(res.hasOfficialArea, false);
    assert.equal(res.primaryLabel, 'Mapped Boundary Area (Unverified)');
    assert.equal(res.primaryFormatted, '821.87 ha (8.22 km²)');
    assert.equal(res.officialAreaText, 'Unavailable (Registry Unverified)');
    assert.equal(res.hasStoredMismatch, false);
  });

  it('labels Kuldhara (ID 5) as mapped/project-defined analysis area and never marks 1,800 ha as official', () => {
    const res = getVillageAreaPresentation({
      id: 5,
      name: 'Kuldhara',
      registry_status: 'unverified',
      is_official_administrative_boundary: false,
      boundary_authority: 'boundary_authority_not_established',
      area_scope: 'mapped_analysis_area',
      area_hectares: 1800.0,
      analysis_area_hectares: 688.8475,
      official_village_area_hectares: null,
    });
    assert.equal(res.kind, 'mapped_analysis_area');
    assert.equal(res.isOfficialVerified, false);
    assert.equal(res.hasOfficialArea, false);
    assert.equal(res.primaryLabel, 'Mapped Analysis Area (Project-Defined)');
    assert.equal(res.primaryFormatted, '688.85 ha (6.89 km²)');
    assert.equal(res.officialAreaText, 'Unavailable (No Official Boundary)');
    assert.equal(res.storedLabel, 'Legacy Stored Record (Not Official)');
    assert.equal(res.storedFormatted, '1,800.00 ha (18.00 km²)');
    assert.equal(res.hasStoredMismatch, true);
  });

  it('labels Bhadla (ID 4) with synthetic-buffer limitations even if official flags were mistakenly set', () => {
    const res = getVillageAreaPresentation({
      id: 4,
      name: 'Bhadla',
      registry_status: 'unverified',
      is_official_administrative_boundary: false,
      boundary_authority: 'registry_unverified',
      area_scope: 'mapped_boundary',
      area_hectares: 3500.0,
      analysis_area_hectares: 687.9708,
      official_village_area_hectares: null,
    });
    assert.equal(res.kind, 'synthetic_buffer_boundary');
    assert.equal(res.isOfficialVerified, false);
    assert.equal(res.hasOfficialArea, false);
    assert.equal(res.primaryLabel, 'Synthetic Buffer Analysis Area (1.5 km)');
    assert.equal(res.primaryFormatted, '687.97 ha (6.88 km²)');
    assert.equal(res.officialAreaText, 'Unavailable (Synthetic Buffer Only)');
    assert.equal(res.storedLabel, 'Legacy Stored Record (Unverified)');
    assert.equal(res.storedFormatted, '3,500.00 ha (35.00 km²)');
    assert.equal(res.hasStoredMismatch, true);
    assert.match(res.limitationNote, /synthetic 1\.5 km monitoring buffer/i);
  });

  it('flags differing stored and mapped areas (e.g. Piplantri)', () => {
    const res = getVillageAreaPresentation({
      id: 1,
      name: 'Piplantri',
      registry_status: 'unverified',
      is_official_administrative_boundary: false,
      boundary_authority: 'registry_unverified',
      area_scope: 'mapped_boundary',
      area_hectares: 1050.0,
      analysis_area_hectares: 273.3032,
      official_village_area_hectares: null,
    });
    assert.equal(res.hasStoredMismatch, true);
    assert.equal(res.primaryFormatted, '273.30 ha (2.73 km²)');
    assert.equal(res.storedFormatted, '1,050.00 ha (10.50 km²)');
    assert.equal(res.officialAreaText, 'Unavailable (Registry Unverified)');
  });

  it('provides an explicit unavailable state when boundary and official areas are null', () => {
    const res = getVillageAreaPresentation({
      id: 101,
      name: 'NoBoundaryVillage',
      registry_status: 'unverified',
      is_official_administrative_boundary: false,
      area_hectares: 500,
      analysis_area_hectares: null,
      official_village_area_hectares: null,
    });
    assert.equal(res.kind, 'area_unavailable');
    assert.equal(res.primaryFormatted, 'Unavailable (No Boundary)');
    assert.equal(res.officialAreaText, 'Unavailable (No Boundary)');
    assert.equal(res.storedLabel, 'Stored DB Record (Unverified)');
  });
});

describe('Mounted component consistency (Table, Map Popup, Spatial Inspector)', () => {
  const components = [
    path.resolve(__dirname, '../components/villages/VillageTable.jsx'),
    path.resolve(__dirname, '../components/gis/VillageMap.jsx'),
    path.resolve(__dirname, '../components/gis/SpatialInspector.jsx'),
    path.resolve(__dirname, '../components/reports/Reports.jsx'),
  ];

  for (const filePath of components) {
    it(`${path.basename(filePath)} uses getVillageAreaPresentation instead of raw village.area_hectares`, () => {
      const src = fs.readFileSync(filePath, 'utf8');
      assert.match(src, /getVillageAreaPresentation/);
      assert.doesNotMatch(src, /selectedVillage\.area_hectares|village\.area_hectares|activeVillageObj\.area_hectares/);
    });
  }
});
