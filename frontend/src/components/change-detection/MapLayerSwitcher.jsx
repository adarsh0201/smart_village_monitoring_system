import React from 'react';

export default function MapLayerSwitcher({ layers = [], activeLayer, onSelectLayer }) {
  return (
    <div className="gd-layer-switcher">
      {layers.map((layer) => {
        const id = typeof layer === 'string' ? layer : layer.id;
        const label = typeof layer === 'string' ? layer : layer.label;
        const disabled = typeof layer === 'object' && layer.disabled;
        return (
          <button
            key={id}
            type="button"
            disabled={disabled}
            className={`gd-layer-btn ${activeLayer === id ? 'active' : ''}`}
            onClick={() => onSelectLayer?.(id)}
          >
            {label}
          </button>
        );
      })}
    </div>
  );
}
