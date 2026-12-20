import React from 'react';

export default function DateRangePicker({ availableDates = [], beforeDate, afterDate, fromDate, toDate, onChangeBefore, onChangeAfter, onChangeFrom, onChangeTo }) {
  const fromVal = fromDate ?? beforeDate ?? '';
  const toVal = toDate ?? afterDate ?? '';
  const handleFrom = onChangeFrom || onChangeBefore;
  const handleTo = onChangeTo || onChangeAfter;
  const items = Array.isArray(availableDates) ? availableDates : [];

  const renderOptions = () =>
    items.map((d, idx) => {
      const val = typeof d === 'string' ? d : String(d?.date || '');
      const sensor = typeof d === 'object' && d?.sensor ? ` (${d.sensor})` : '';
      const key = typeof d === 'string' ? `${d}|${idx}` : `${val}|${d?.sensor || ''}|${d?.scene_id || idx}`;
      return (
        <option key={key} value={val}>
          {val}{sensor}
        </option>
      );
    });

  return (
    <div className="gd-date-picker">
      <label>
        <span>From:</span>
        <select value={fromVal} onChange={(e) => handleFrom?.(e.target.value)} disabled={items.length === 0}>
          {renderOptions()}
        </select>
      </label>
      <label>
        <span>To:</span>
        <select value={toVal} onChange={(e) => handleTo?.(e.target.value)} disabled={items.length === 0}>
          {renderOptions()}
        </select>
      </label>
    </div>
  );
}
