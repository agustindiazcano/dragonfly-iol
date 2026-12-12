'use client';

import React from 'react';
import { Wieli } from './Wieli';

/** «Wieli» volando por la pantalla de ejemplo del recorrido para apretar botones. */
export function Mascot({ x, y, pressing, moving, flip }: {
  x: number; y: number; pressing: boolean; moving: boolean; flip: boolean;
}) {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute left-0 top-0 z-20"
      style={{ transform: `translate(${x}px, ${y}px)`, transition: 'transform 900ms cubic-bezier(.45,.05,.25,1)' }}
    >
      <div className={`relative -translate-x-[66px] -translate-y-[58px] ${moving ? 'wieli-fly' : 'wieli-hover'}`}>
        {pressing && <span className="wieli-ripple absolute left-[66px] top-[58px] h-8 w-8 rounded-full border-2 border-[#ff9ec7]" />}
        <div style={{ transform: flip ? 'scaleX(-1)' : undefined }}><Wieli size={80} pressing={pressing} animated /></div>
      </div>
    </div>
  );
}
