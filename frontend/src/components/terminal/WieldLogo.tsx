'use client';

import React from 'react';
import { Wieli } from '@/components/tour/Wieli';

export function WieldLogo({
  eva = false,
  size = 28,
}: {
  eva?: boolean;
  size?: number;
}) {
  if (eva) {
    // W sólida y angular, de una sola pieza, sobre la placa naranja del tema.
    return (
      <svg width={size} height={size} viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" className="shrink-0">
        <polygon points="8,2 56,2 62,8 62,56 56,62 8,62 2,56 2,8" fill="#0b0607" stroke="#f08724" strokeWidth="2.5" />
        <polygon points="11,16 20,16 25,38 32,22 39,38 44,16 53,16 44,50 36,50 32,40 28,50 20,50" fill="#f08724" />
      </svg>
    );
  }
  // En el tema normal el logo es la propia mascota.
  return <Wieli size={size + 6} animated={false} className="drop-shadow-[0_4px_10px_rgba(185,160,255,0.35)]" />;
}
