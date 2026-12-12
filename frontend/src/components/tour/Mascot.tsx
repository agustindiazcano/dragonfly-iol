'use client';

import React from 'react';

/** «Wieli», el robot volador que recorre la pantalla de ejemplo y aprieta los botones. */
export function Mascot({ x, y, pressing, moving, flip }: {
  x: number; y: number; pressing: boolean; moving: boolean; flip: boolean;
}) {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute left-0 top-0 z-20"
      style={{ transform: `translate(${x}px, ${y}px)`, transition: 'transform 900ms cubic-bezier(.45,.05,.25,1)' }}
    >
      <div className={`relative -translate-x-[59px] -translate-y-[47px] ${moving ? 'wieli-fly' : 'wieli-hover'}`}>
        {pressing && <span className="wieli-ripple absolute left-[59px] top-[47px] h-8 w-8 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[#b8a0ff]" />}
        <svg width="64" height="68" viewBox="0 0 64 68" style={{ transform: flip ? 'scaleX(-1)' : undefined }}>
          <g className="wieli-wing"><ellipse cx="14" cy="26" rx="12" ry="6" fill="#8ee0ff" opacity=".75" transform="rotate(-25 14 26)" /></g>
          <g className="wieli-wing"><ellipse cx="50" cy="26" rx="12" ry="6" fill="#8ee0ff" opacity=".75" transform="rotate(25 50 26)" /></g>
          <line x1="32" y1="6" x2="32" y2="14" stroke="#c2afff" strokeWidth="2" />
          <circle cx="32" cy="5" r="3.5" fill="#42dfb1" />
          <rect x="16" y="14" width="32" height="28" rx="12" fill="#b8a0ff" />
          <rect x="21" y="20" width="22" height="14" rx="7" fill="#140d31" />
          <circle cx="28" cy="27" r="2.6" fill="#7ff0cd" /><circle cx="36" cy="27" r="2.6" fill="#7ff0cd" />
          <rect x="22" y="42" width="20" height="12" rx="6" fill="#8d72f0" />
          <g style={{ transformOrigin: '46px 46px', transform: pressing ? 'rotate(-35deg)' : 'rotate(0deg)', transition: 'transform 180ms' }}>
            <rect x="44" y="44" width="14" height="5" rx="2.5" fill="#b8a0ff" /><circle cx="59" cy="47" r="3.2" fill="#f4e9ff" />
          </g>
          <rect x="8" y="44" width="14" height="5" rx="2.5" fill="#b8a0ff" />
          <ellipse cx="32" cy="64" rx="9" ry="2.5" fill="#000" opacity=".25" />
        </svg>
      </div>
    </div>
  );
}
