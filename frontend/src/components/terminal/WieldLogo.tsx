'use client';

import React from 'react';

export function WieldLogo({
  eva = false,
  size = 28,
}: {
  eva?: boolean;
  size?: number;
}) {
  if (eva) {
    return (
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        <polygon
          points="8,2 56,2 62,8 62,56 56,62 8,62 2,56 2,8"
          fill="#0b0607"
          stroke="#f08724"
          strokeWidth="2.5"
        />
        <path
          d="M14 21L22.5 44L32 25.5L41.5 44L50 18"
          stroke="#f08724"
          strokeWidth="5"
          strokeLinecap="square"
          strokeLinejoin="miter"
        />
        <rect x="47" y="15" width="6" height="6" fill="#5ee39b" />
      </svg>
    );
  }

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      className="shrink-0 drop-shadow-[0_4px_10px_rgba(52,211,153,0.22)]"
    >
      <defs>
        <linearGradient id="wlBg" x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#162238" />
          <stop offset="100%" stopColor="#090e1a" />
        </linearGradient>
        <linearGradient id="wlStroke" x1="12" y1="16" x2="52" y2="48" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#38bdf8" />
          <stop offset="55%" stopColor="#34d399" />
          <stop offset="100%" stopColor="#6ee7b7" />
        </linearGradient>
      </defs>
      <rect
        x="2"
        y="2"
        width="60"
        height="60"
        rx="16"
        fill="url(#wlBg)"
        stroke="rgba(255,255,255,0.20)"
        strokeWidth="2"
      />
      <path
        d="M14 21L22.5 44L32 25.5L41.5 44L50 18"
        stroke="url(#wlStroke)"
        strokeWidth="5.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="50" cy="18" r="3.5" fill="#34d399" />
    </svg>
  );
}
