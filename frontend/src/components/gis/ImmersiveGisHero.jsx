import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  ArrowUpRight,
  FileText,
  GitCompare,
  Layers,
  MapPin,
} from 'lucide-react';
import { clampZoomProgress } from '../../utils/gisZoomHelpers';

const BOUNDARY_PATH =
  'M 58 26 L 71 24 L 74 36 L 83 38 L 86 52 L 89 67 L 78 71 L 69 78 L 57 73 L 49 63 L 45 48 L 52 34 Z';

const LAND_INDICES = Object.freeze([
  { code: 'NDVI', name: 'Vegetation Health', tone: 'green', desc: 'Tracks crop & tree canopy vigor' },
  { code: 'NDWI', name: 'Surface Water', tone: 'teal', desc: 'Highlights ponds, canals & moisture' },
  { code: 'SAVI', name: 'Soil-Adjusted Veg', tone: 'olive', desc: 'Adjusts for dry or sparse soil cover' },
  { code: 'MNDWI', name: 'Open Water', tone: 'blue', desc: 'Separates water bodies from built-up land' },
  { code: 'LULC', name: 'Land Use / Cover', tone: 'amber', desc: 'Uncalibrated land-cover class overview' },
]);

const CHANGE_INDICATORS = Object.freeze([
  { code: '\u0394NDVI', sensor: 'Optical', desc: 'Greenery gain or vegetation decline' },
  { code: '\u0394NDWI', sensor: 'Optical', desc: 'Surface water & moisture shifts' },
  { code: '\u0394VV', sensor: 'SAR Radar', desc: 'Surface roughness & moisture change' },
  { code: '\u0394VH', sensor: 'SAR Radar', desc: 'Volume scattering & canopy structure' },
  { code: '\u0394RVI', sensor: 'SAR Radar', desc: 'All-weather radar vegetation change' },
  { code: '\u0394CR', sensor: 'SAR Radar', desc: 'Cross-ratio backscatter dynamics' },
]);

const REPORT_OUTPUTS = Object.freeze([
  { badge: 'CSV', title: 'Village Comparison Sheet', desc: 'Side-by-side optical, radar, and review metrics' },
  { badge: 'JSON', title: 'Regional Statistical Summary', desc: 'State-level and pooled-pixel summaries' },
  { badge: 'MD', title: 'Environmental Brief', desc: 'Structured narrative with explicit caveats' },
]);

const ALL_SECTION_IDS = ['explore', 'land', 'change', 'reports', 'outro'];

export function ImmersiveGisHero({
  villages = [],
  scenes = [],
  selectedVillage = null,
  onNavigate = () => {},
  onNavigateRegistry = () => {},
}) {
  const activeVillage = selectedVillage || villages[0] || null;
  const [boundaryProgress, setBoundaryProgress] = useState(0);
  const [visibleSections, setVisibleSections] = useState(() =>
    typeof IntersectionObserver === 'undefined'
      ? Object.fromEntries(ALL_SECTION_IDS.map((id) => [id, true]))
      : {}
  );
  const trackRef = useRef(null);
  const sectionRefs = useRef({});

  const latestSceneDate = useMemo(() => {
    if (!activeVillage || !Array.isArray(scenes) || scenes.length === 0) return null;
    const villageScenes = scenes
      .filter((s) => String(s.village_id ?? s.village) === String(activeVillage.id))
      .map((s) => s.acquisition_date || s.date || s.acquired_at)
      .filter(Boolean)
      .sort()
      .reverse();
    return villageScenes[0] || null;
  }, [activeVillage, scenes]);

  const previewVillages = useMemo(() => {
    if (!Array.isArray(villages) || villages.length === 0) return [];
    return villages.slice(0, 3);
  }, [villages]);

  const stateList = useMemo(() => {
    if (!Array.isArray(villages) || villages.length === 0) return [];
    return Array.from(new Set(villages.map((v) => v.state).filter(Boolean)));
  }, [villages]);

  useEffect(() => {
    const updateFromScroll = () => {
      const track = trackRef.current;
      if (!track) return;
      const maxScroll = Math.max(1, track.offsetHeight - window.innerHeight);
      const next = clampZoomProgress(window.scrollY / maxScroll);
      setBoundaryProgress(next);
    };

    updateFromScroll();
    window.addEventListener('scroll', updateFromScroll, { passive: true });
    window.addEventListener('resize', updateFromScroll, { passive: true });
    return () => {
      window.removeEventListener('scroll', updateFromScroll);
      window.removeEventListener('resize', updateFromScroll);
    };
  }, []);

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') {
      return undefined;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          const id = entry.target.getAttribute('data-reveal-id');
          if (entry.isIntersecting && id) {
            setVisibleSections((prev) => (prev[id] ? prev : { ...prev, [id]: true }));
          }
        });
      },
      { threshold: 0.1 }
    );

    const checkVisibleByScroll = () => {
      const vh = window.innerHeight || 800;
      Object.entries(sectionRefs.current).forEach(([id, el]) => {
        if (!el) return;
        const rect = el.getBoundingClientRect();
        if (rect.top < vh * 0.9 && rect.bottom > 0) {
          setVisibleSections((prev) => (prev[id] ? prev : { ...prev, [id]: true }));
        }
      });
    };

    Object.values(sectionRefs.current).forEach((el) => {
      if (el) observer.observe(el);
    });
    checkVisibleByScroll();
    window.addEventListener('scroll', checkVisibleByScroll, { passive: true });

    return () => {
      observer.disconnect();
      window.removeEventListener('scroll', checkVisibleByScroll);
    };
  }, []);

  const showBoundary = boundaryProgress > 0.02;
  const isGisStage = boundaryProgress >= 0.45;

  return (
    <div className="landing-page">
      {/* Primary Map-Led Hero Sequence: Landing -> GIS Explorer */}
      <div ref={trackRef} className="gis-zoom-track">
        <section className="gis-zoom" aria-label="Gram Darpan Satellite Landing and GIS Explorer">
          <div className="gis-zoom__map">
            <img
              src="/images/landing-satellite.jpg"
              alt="High-resolution satellite view of rural Indian fields and villages"
              className="gis-zoom__image"
              onError={(e) => {
                e.currentTarget.style.display = 'none';
              }}
            />

            {/* Scroll-Defined Vector Boundary Overlay */}
            <svg
              className="gis-zoom__boundary-svg"
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              <defs>
                <filter id="boundary-glow" x="-20%" y="-20%" width="140%" height="140%">
                  <feGaussianBlur stdDeviation="0.65" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>

              {showBoundary && (
                <>
                  <path
                    d={BOUNDARY_PATH}
                    className="gis-zoom__boundary-fill"
                    style={{ opacity: Math.min(1, boundaryProgress) * 0.22 }}
                  />
                  <path
                    d={BOUNDARY_PATH}
                    pathLength={1}
                    filter="url(#boundary-glow)"
                    className="gis-zoom__boundary-stroke"
                    style={{
                      strokeDasharray: 1,
                      strokeDashoffset: Math.max(0, 1 - boundaryProgress),
                      opacity: Math.min(1, boundaryProgress * 1.4),
                    }}
                  />
                </>
              )}
            </svg>
          </div>

          <div className="gis-zoom__shade" aria-hidden="true" />

          {/* Lower-right imagery metadata */}
          <div className="gis-zoom__attribution">
            <span>High-Resolution Satellite View</span>
            <span className="gis-zoom__attribution-sep" aria-hidden="true">
              &bull;
            </span>
            <span>
              {latestSceneDate
                ? `Latest Satellite Photo: ${latestSceneDate}`
                : 'Multi-Period Satellite Archive'}
            </span>
          </div>

          <div className="gis-zoom__content gis-zoom__content--centered">
            <div className="gis-zoom__left">
              <div
                key={isGisStage ? 'gis' : 'intro'}
                className="gis-zoom__copy gis-zoom__copy--animated"
              >
                {isGisStage ? (
                  <>
                    <h1 className="gis-zoom__headline">
                      GIS Explorer
                      <br />
                      <span className="gis-zoom__headline-accent">
                        Interactive village maps &amp; land views
                      </span>
                    </h1>
                    <p className="gis-zoom__lead">
                      Explore your village map and see what surrounds it.
                    </p>
                    <p className="gis-zoom__description">
                      Look at clear satellite views of each village, see where farms, trees, homes,
                      and water bodies are located, and explore the mapped area directly on an
                      interactive map.
                    </p>
                    <div className="gis-zoom__actions">
                      <button
                        type="button"
                        className="gis-zoom__cta-primary"
                        onClick={() => onNavigate('gis')}
                      >
                        Open GIS Explorer
                        <ArrowUpRight size={15} aria-hidden="true" />
                      </button>
                    </div>
                  </>
                ) : (
                  <>
                    <h1 className="gis-zoom__headline">
                      Gram Darpan
                      <br />
                      <span className="gis-zoom__headline-accent">Smart Village Monitoring</span>
                    </h1>
                    <p className="gis-zoom__lead">
                      See Every Village. Understand Every Change.
                    </p>
                    <p className="gis-zoom__description">
                      Gram Darpan transforms satellite observations into meaningful insights about
                      farmland, vegetation, surface water, land cover and environmental changes
                      across rural India — helping communities, researchers and planners make
                      informed local decisions.
                    </p>
                    <div className="gis-zoom__actions">
                      <button
                        type="button"
                        className="gis-zoom__cta-primary"
                        onClick={onNavigateRegistry}
                      >
                        Explore Village Registry
                        <ArrowUpRight size={15} aria-hidden="true" />
                      </button>
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>
        </section>
      </div>

      {/* Section 1: Explore villages */}
      <section
        id="landing-explore"
        ref={(el) => {
          sectionRefs.current.explore = el;
        }}
        data-reveal-id="explore"
        className={`landing-section landing-section--light ${
          visibleSections.explore ? 'is-visible' : ''
        }`}
        aria-label="Explore villages"
      >
        <div className="landing-section__inner">
          <div className="landing-section__text landing-reveal-text">
            <div className="landing-section__eyebrow">
              <MapPin size={14} aria-hidden="true" />
              <span>Village Directory</span>
            </div>
            <h2 className="landing-section__title">Explore villages</h2>
            <p className="landing-section__desc">
              Browse the structured village registry to inspect locations, mapped analysis areas,
              sensor availability, and boundary-verification status before opening any map or
              report.
            </p>
            <button
              type="button"
              className="landing-feature-card__btn"
              onClick={onNavigateRegistry}
            >
              Open Village Registry
              <ArrowUpRight size={15} aria-hidden="true" />
            </button>
          </div>

          <div className="landing-section__panel landing-reveal-panel">
            <div className="landing-preview-header">
              <span className="landing-preview-header__title">Registry Preview</span>
              {stateList.length > 0 && (
                <span className="landing-preview-header__meta">{stateList.join(' \u00B7 ')}</span>
              )}
            </div>
            <div className="landing-registry-list">
              {previewVillages.length > 0 ? (
                previewVillages.map((v) => (
                  <div key={v.id} className="landing-registry-row">
                    <div>
                      <strong className="landing-registry-row__name">{v.name}</strong>
                      <div className="landing-registry-row__loc">
                        {v.district}, {v.state}
                      </div>
                    </div>
                    <span className="landing-registry-row__tag">Mapped Area</span>
                  </div>
                ))
              ) : (
                <div className="landing-registry-row">
                  <div>
                    <strong className="landing-registry-row__name">Pilot Village Directory</strong>
                    <div className="landing-registry-row__loc">Rajasthan &amp; Uttar Pradesh</div>
                  </div>
                  <span className="landing-registry-row__tag">Live Database</span>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Section 2: Read the land */}
      <section
        id="landing-land"
        ref={(el) => {
          sectionRefs.current.land = el;
        }}
        data-reveal-id="land"
        className={`landing-section landing-section--tinted ${
          visibleSections.land ? 'is-visible' : ''
        }`}
        aria-label="Read the land"
      >
        <div className="landing-section__inner landing-section__inner--reverse">
          <div className="landing-section__text landing-reveal-text">
            <div className="landing-section__eyebrow">
              <Activity size={14} aria-hidden="true" />
              <span>Environment Analysis</span>
            </div>
            <h2 className="landing-section__title">Read the land</h2>
            <p className="landing-section__desc">
              Understand vegetation, water, soil, and land-cover patterns using satellite indices:
              <strong> NDVI</strong> and <strong>SAVI</strong> track greenery and crops,
              <strong> NDWI</strong> and <strong>MNDWI</strong> map moisture and surface water, and
              <strong> LULC</strong> summarizes land-cover classes.
            </p>
            <button
              type="button"
              className="landing-feature-card__btn"
              onClick={() => onNavigate('analytics')}
            >
              Open Environment Analysis
              <ArrowUpRight size={15} aria-hidden="true" />
            </button>
          </div>

          <div className="landing-section__panel landing-reveal-panel">
            <div className="landing-preview-header">
              <span className="landing-preview-header__title">Spectral &amp; Land Indices</span>
              <span className="landing-preview-header__meta">Sentinel-2 &amp; LULC</span>
            </div>
            <div className="landing-index-grid">
              {LAND_INDICES.map((item) => (
                <div key={item.code} className={`landing-index-chip landing-index-chip--${item.tone}`}>
                  <div className="landing-index-chip__top">
                    <span className="landing-index-chip__code">{item.code}</span>
                    <span className="landing-index-chip__name">{item.name}</span>
                  </div>
                  <span className="landing-index-chip__desc">{item.desc}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Section 3: See what changed */}
      <section
        id="landing-change"
        ref={(el) => {
          sectionRefs.current.change = el;
        }}
        data-reveal-id="change"
        className={`landing-section landing-section--light ${
          visibleSections.change ? 'is-visible' : ''
        }`}
        aria-label="See what changed"
      >
        <div className="landing-section__inner">
          <div className="landing-section__text landing-reveal-text">
            <div className="landing-section__eyebrow">
              <GitCompare size={14} aria-hidden="true" />
              <span>Change Detection</span>
            </div>
            <h2 className="landing-section__title">See what changed</h2>
            <p className="landing-section__desc">
              Compare matching seasons across time using optical (<strong>NDVI</strong>,
              <strong> NDWI</strong>) and radar (<strong>VV</strong>, <strong>VH</strong>,
              <strong> RVI</strong>, and cross-ratio) change indicators. View color-coded difference
              maps and click any coordinate to inspect measured change.
            </p>
            <button
              type="button"
              className="landing-feature-card__btn"
              onClick={() => onNavigate('change')}
            >
              Open Change Detection
              <ArrowUpRight size={15} aria-hidden="true" />
            </button>
          </div>

          <div className="landing-section__panel landing-reveal-panel">
            <div className="landing-preview-header">
              <span className="landing-preview-header__title">Multi-Sensor Delta Indicators</span>
              <span className="landing-preview-header__meta">Past vs Present</span>
            </div>
            <div className="landing-delta-grid">
              {CHANGE_INDICATORS.map((ind) => (
                <div key={ind.code} className="landing-delta-card">
                  <div className="landing-delta-card__head">
                    <span className="landing-delta-card__code">{ind.code}</span>
                    <span className="landing-delta-card__sensor">{ind.sensor}</span>
                  </div>
                  <span className="landing-delta-card__desc">{ind.desc}</span>
                </div>
              ))}
            </div>
            <div className="landing-scale-preview" aria-hidden="true">
              <span>Decline</span>
              <div className="landing-scale-preview__bar" />
              <span>Gain</span>
            </div>
          </div>
        </div>
      </section>

      {/* Section 4: Turn evidence into action */}
      <section
        id="landing-reports"
        ref={(el) => {
          sectionRefs.current.reports = el;
        }}
        data-reveal-id="reports"
        className={`landing-section landing-section--tinted ${
          visibleSections.reports ? 'is-visible' : ''
        }`}
        aria-label="Turn evidence into action"
      >
        <div className="landing-section__inner landing-section__inner--reverse">
          <div className="landing-section__text landing-reveal-text">
            <div className="landing-section__eyebrow">
              <FileText size={14} aria-hidden="true" />
              <span>Reports &amp; Evidence</span>
            </div>
            <h2 className="landing-section__title">Turn evidence into action</h2>
            <p className="landing-section__desc">
              Assemble detected changes, village-level statistics, and review notes into structured
              reports ready for local planning, review meetings, and transparent recordkeeping.
            </p>
            <button
              type="button"
              className="landing-feature-card__btn"
              onClick={() => onNavigate('reports')}
            >
              Open Reports
              <ArrowUpRight size={15} aria-hidden="true" />
            </button>
          </div>

          <div className="landing-section__panel landing-reveal-panel">
            <div className="landing-preview-header">
              <span className="landing-preview-header__title">Report Deliverables</span>
              <span className="landing-preview-header__meta">Verified Outputs</span>
            </div>
            <div className="landing-report-list">
              {REPORT_OUTPUTS.map((rep) => (
                <div key={rep.badge} className="landing-report-item">
                  <span className="landing-report-item__badge">{rep.badge}</span>
                  <div>
                    <strong className="landing-report-item__title">{rep.title}</strong>
                    <div className="landing-report-item__desc">{rep.desc}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Outro Section */}
      <section
        id="landing-outro"
        ref={(el) => {
          sectionRefs.current.outro = el;
        }}
        data-reveal-id="outro"
        className={`landing-outro ${visibleSections.outro ? 'is-visible' : ''}`}
        aria-label="Gram Darpan Closing Call to Action"
      >
        <div className="landing-outro__inner landing-reveal-text">
          <div className="landing-outro__icon" aria-hidden="true">
            <Layers size={24} />
          </div>
          <h2 className="landing-outro__slogan">Making Every Village Visible.</h2>
          <button
            type="button"
            className="gis-zoom__cta-primary landing-outro__btn"
            onClick={onNavigateRegistry}
          >
            Open village registry
            <ArrowUpRight size={15} aria-hidden="true" />
          </button>
        </div>
      </section>
    </div>
  );
}

export default ImmersiveGisHero;
