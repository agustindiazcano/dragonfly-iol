import React from 'react';

/** Wieli: la mascota kawaii de Wiel. Una sola ilustración para el chat, el logo y el recorrido. */
export function Wieli({ size = 48, happy = true, className = '', animated = true, pressing = false }: {
  size?: number; happy?: boolean; className?: string; animated?: boolean; pressing?: boolean;
}) {
  return (
    <svg width={size} height={size} viewBox="0 0 80 80" aria-hidden="true" className={`shrink-0 ${className}`}>
      <g className={animated ? 'wieli-bob' : undefined}>
        <g className={animated ? 'wieli-wing' : undefined}><ellipse cx="13" cy="40" rx="8" ry="5" fill="#bfeaff" transform="rotate(-20 13 40)" /></g>
        <g className={animated ? 'wieli-wing' : undefined}><ellipse cx="67" cy="40" rx="8" ry="5" fill="#bfeaff" transform="rotate(20 67 40)" /></g>
        <path d="M40 12 Q38 5 44 4" stroke="#ffb3d1" strokeWidth="2.6" fill="none" strokeLinecap="round" />
        <circle cx="45" cy="4" r="3.6" fill="#ff7eb6" />
        <ellipse cx="40" cy="43" rx="27" ry="25" fill="#d9c8ff" />
        <ellipse cx="40" cy="47" rx="23" ry="19" fill="#efe6ff" />
        <ellipse cx="29" cy="40" rx="5.6" ry="6.6" fill="#2a1f4d" />
        <ellipse cx="51" cy="40" rx="5.6" ry="6.6" fill="#2a1f4d" />
        <circle cx="30.8" cy="37.6" r="2.2" fill="#fff" /><circle cx="52.8" cy="37.6" r="2.2" fill="#fff" />
        <circle cx="27.6" cy="42.6" r="1" fill="#fff" /><circle cx="49.6" cy="42.6" r="1" fill="#fff" />
        <ellipse cx="20" cy="50" rx="5" ry="3.2" fill="#ff9ec7" opacity=".75" />
        <ellipse cx="60" cy="50" rx="5" ry="3.2" fill="#ff9ec7" opacity=".75" />
        {happy ? <path d="M34 50 Q40 57 46 50" stroke="#2a1f4d" strokeWidth="2.4" fill="#ff7a9c" strokeLinecap="round" strokeLinejoin="round" />
               : <path d="M36 52 Q40 54 44 52" stroke="#2a1f4d" strokeWidth="2.4" fill="none" strokeLinecap="round" />}
        <g style={{ transformOrigin: '64px 56px', transform: pressing ? 'rotate(-40deg)' : 'rotate(0deg)', transition: 'transform 180ms' }}>
          <ellipse cx="66" cy="58" rx="5.5" ry="4.2" fill="#d9c8ff" />
        </g>
        <ellipse cx="14" cy="58" rx="5.5" ry="4.2" fill="#d9c8ff" />
        <ellipse cx="32" cy="69" rx="6" ry="3.6" fill="#c2afff" /><ellipse cx="48" cy="69" rx="6" ry="3.6" fill="#c2afff" />
      </g>
    </svg>
  );
}
