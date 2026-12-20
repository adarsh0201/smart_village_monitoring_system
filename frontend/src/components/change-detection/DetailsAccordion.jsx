import React, { useState } from 'react';

export default function DetailsAccordion({ title = 'Details', children, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="gd-accordion">
      <button type="button" className="gd-accordion-toggle" onClick={() => setOpen((o) => !o)}>
        <span>{title}</span>
        <span>{open ? '−' : '+'}</span>
      </button>
      {open && <div className="gd-accordion-body">{children}</div>}
    </div>
  );
}
