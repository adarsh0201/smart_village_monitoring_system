import React, { useEffect, useMemo, useRef, useState } from 'react';

export default function VillageSearchCombobox({
  villages = [],
  stateFilter = 'ALL',
  selectedVillageId,
  onSelectVillage,
}) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const containerRef = useRef(null);

  const selectedObj = useMemo(
    () => villages.find((v) => String(v.id) === String(selectedVillageId)) || null,
    [villages, selectedVillageId]
  );

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    return villages.filter((v) => {
      if (stateFilter !== 'ALL' && v.state !== stateFilter) return false;
      if (!q) return true;
      return `${v.name} ${v.district || ''} ${v.state || ''} ${v.id}`.toLowerCase().includes(q);
    });
  }, [villages, stateFilter, query]);

  useEffect(() => {
    const handleOutside = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, []);

  const commitSelection = (v) => {
    if (!v) return;
    onSelectVillage?.(v);
    setQuery('');
    setOpen(false);
  };

  const handleKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setOpen(true);
      setActiveIndex((i) => Math.min(i + 1, Math.max(matches.length - 1, 0)));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (matches.length === 1) {
        commitSelection(matches[0]);
      } else if (open && matches[activeIndex]) {
        commitSelection(matches[activeIndex]);
      }
    } else if (e.key === 'Escape') {
      setOpen(false);
      setQuery('');
    }
  };

  return (
    <div ref={containerRef} style={{ position: 'relative', minWidth: '250px' }}>
      <input
        type="text"
        role="combobox"
        aria-expanded={open}
        aria-label="Search or select village"
        className="form-input"
        placeholder={selectedObj ? `${selectedObj.name} (${selectedObj.district})` : 'Search village...'}
        value={query}
        onFocus={() => {
          setOpen(true);
          setActiveIndex(0);
        }}
        onChange={(e) => {
          setQuery(e.target.value);
          setOpen(true);
          setActiveIndex(0);
        }}
        onKeyDown={handleKeyDown}
        style={{ width: '100%' }}
      />
      {open && (
        <ul
          role="listbox"
          style={{
            position: 'absolute',
            top: '100%',
            left: 0,
            right: 0,
            zIndex: 1200,
            maxHeight: '260px',
            overflowY: 'auto',
            margin: '4px 0 0',
            padding: '4px',
            listStyle: 'none',
            background: '#ffffff',
            border: '1px solid var(--color-border, #d1ddd6)',
            borderRadius: '8px',
            boxShadow: '0 8px 24px rgba(14, 41, 32, 0.14)',
          }}
        >
          {matches.length === 0 ? (
            <li style={{ padding: '8px 10px', fontSize: '12.5px', color: 'var(--color-text-secondary)' }}>
              No matching villages found
            </li>
          ) : (
            matches.map((v, idx) => {
              const isSelected = String(v.id) === String(selectedVillageId);
              const isHighlighted = idx === activeIndex;
              return (
                <li
                  key={v.id}
                  role="option"
                  aria-selected={isSelected}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    commitSelection(v);
                  }}
                  style={{
                    padding: '7px 10px',
                    borderRadius: '6px',
                    cursor: 'pointer',
                    fontSize: '13px',
                    background: isSelected ? '#e8f5ee' : isHighlighted ? '#f4f7f5' : 'transparent',
                    fontWeight: isSelected ? 600 : 400,
                    color: '#1b4d3e',
                  }}
                >
                  {v.name}{' '}
                  <span style={{ fontSize: '11.5px', color: '#526b5f' }}>
                    ({v.district}, {v.state})
                  </span>
                </li>
              );
            })
          )}
        </ul>
      )}
    </div>
  );
}
