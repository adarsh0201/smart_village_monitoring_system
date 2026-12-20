import React from 'react';
import {
  Map,
  Building2,
  Satellite,
  Activity,
  GitCompare,
  FileText,
  ChevronLeft,
  ChevronRight,
  Layers,
} from 'lucide-react';

function Sidebar({
  activePage,
  onNavigate,
  isCollapsed,
  onToggleCollapse,
  isMobileOpen,
  onCloseMobile,
  isConnected,
  villageCount = 0,
  sceneCount = 0,
}) {
  const navSections = [
    {
      title: 'Analytical Workflow',
      items: [
        { id: 'villages', label: 'Village Registry', icon: Building2, badge: villageCount > 0 ? villageCount : null },
        { id: 'gis', label: 'GIS Explorer', icon: Map },
        { id: 'analytics', label: 'Environment Analytics', icon: Activity },
        { id: 'change', label: 'Change Detection', icon: GitCompare },
        { id: 'reports', label: 'Reports', icon: FileText },
      ],
    },
    {
      title: 'Satellite Data',
      items: [
        { id: 'satellite', label: 'Satellite Imagery', icon: Satellite, badge: sceneCount > 0 ? sceneCount : null },
      ],
    },
  ];

  return (
    <aside
      className={`app-sidebar ${isCollapsed ? 'collapsed' : ''} ${
        isMobileOpen ? 'mobile-open' : ''
      }`}
      aria-label="Primary Sidebar Navigation"
    >
      {/* Sidebar Header & Brand */}
      <div className="sidebar-header">
        <button
          type="button"
          className="sidebar-brand"
          onClick={() => {
            onNavigate('landing');
            onCloseMobile();
          }}
          style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer', textAlign: 'left' }}
          title="Return to Gram Darpan Landing Page"
        >
          <div className="brand-logo-icon" aria-hidden="true">
            <Layers size={20} />
          </div>
          {!isCollapsed && (
            <div className="brand-text-block">
              <span className="brand-title">Gram Darpan</span>
              <span className="brand-subtitle">See Every Village. Understand Every Change.</span>
            </div>
          )}
        </button>

        <button
          type="button"
          className="btn-sidebar-toggle"
          onClick={onToggleCollapse}
          aria-label={isCollapsed ? 'Expand sidebar navigation' : 'Collapse sidebar navigation'}
        >
          {isCollapsed ? (
            <>
              <ChevronRight size={15} />
              <span>Expand</span>
            </>
          ) : (
            <>
              <ChevronLeft size={15} />
              <span>Hide</span>
            </>
          )}
        </button>
      </div>

      {/* Nav Items — All icons always carry text labels */}
      <nav className="sidebar-nav-container" aria-label="Workspace Sections">
        {navSections.map((section) => (
          <div key={section.title} className="nav-section-group">
            {!isCollapsed && <span className="nav-section-title">{section.title}</span>}
            {section.items.map((item) => {
              const Icon = item.icon;
              const isActive = activePage === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`nav-item-btn ${isActive ? 'active' : ''}`}
                  onClick={() => {
                    onNavigate(item.id);
                    onCloseMobile();
                  }}
                  aria-current={isActive ? 'page' : undefined}
                >
                  <span className="nav-item-icon" aria-hidden="true">
                    <Icon size={18} />
                  </span>
                  <span className="nav-item-label">{item.label}</span>
                  {!isCollapsed && item.badge && (
                    <span className="nav-item-badge">{item.badge}</span>
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </nav>

      {/* Sidebar Footer: System Status */}
      <div className="sidebar-footer">
        <div className="system-status-pill">
          <span className={`status-dot ${isConnected ? 'online' : 'offline'}`} aria-hidden="true"></span>
          <span>
            {isCollapsed
              ? isConnected
                ? 'Online'
                : 'Offline'
              : isConnected
                ? 'PostGIS Server Online'
                : 'Server Disconnected'}
          </span>
        </div>
        {!isCollapsed && (
          <div className="system-meta-text">
            <span>Django 5.2 REST &bull; PostGIS 3.6</span>
            <br />
            <span>Sentinel-2 L2A &bull; GDAL 3.9.2</span>
          </div>
        )}
      </div>
    </aside>
  );
}

export default Sidebar;
