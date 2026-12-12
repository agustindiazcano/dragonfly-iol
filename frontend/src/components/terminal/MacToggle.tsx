'use client';

import React from 'react';

interface MacToggleProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label?: string;
  accentColor?: string;
  size?: 'sm' | 'md';
  disabled?: boolean;
}

export function MacToggle({
  checked,
  onChange,
  label,
  accentColor = '#30D158',
  size = 'sm',
  disabled = false,
}: MacToggleProps) {
  const trackSize = size === 'sm' ? 'w-[32px] h-[18px]' : 'w-[38px] h-[22px]';
  const knobSize = size === 'sm' ? 'w-[14px] h-[14px]' : 'w-[18px] h-[18px]';
  const translate = size === 'sm' ? 'translate-x-[14px]' : 'translate-x-[16px]';

  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="inline-flex items-center gap-2 cursor-pointer disabled:opacity-45 select-none group"
    >
      <span
        style={{
          backgroundColor: checked ? accentColor : 'rgba(255, 255, 255, 0.16)',
        }}
        className={`${trackSize} relative inline-flex items-center rounded-full p-[2px] border border-white/15 shadow-[inset_0_1px_2px_rgba(0,0,0,0.35)] transition-colors duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] shrink-0`}
      >
        <span
          className={`${knobSize} rounded-full bg-white shadow-[0_1px_4px_rgba(0,0,0,0.45)] transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] ${
            checked ? translate : 'translate-x-0'
          }`}
        />
      </span>
      {label && (
        <span className="text-[12px] font-medium text-white/85 group-hover:text-white transition-colors">
          {label}
        </span>
      )}
    </button>
  );
}

interface PanelMinimizeToggleProps {
  minimized: boolean;
  onToggle: () => void;
  title?: string;
}

export function PanelMinimizeToggle({
  minimized,
  onToggle,
  title,
}: PanelMinimizeToggleProps) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={!minimized}
      title={title ?? (minimized ? 'Expandir al escritorio' : 'Minimizar al Dock')}
      aria-label={title ?? (minimized ? 'Expandir' : 'Minimizar')}
      className="group/min w-6 h-6 rounded-full grid place-items-center bg-white/[0.05] border border-white/12 hover:bg-white/[0.14] transition cursor-pointer shrink-0"
    >
      <span
        className={`w-2.5 h-2.5 rounded-full border grid place-items-center transition-colors ${
          minimized
            ? 'bg-[#28C840] border-[#1AAB29]'
            : 'bg-[#FEBC2E] border-[#DEA123]'
        }`}
      >
        <svg
          viewBox="0 0 8 8"
          className="w-2 h-2 opacity-0 group-hover/min:opacity-100 transition-opacity"
          stroke="rgba(0,0,0,0.65)"
          strokeWidth="1.5"
          strokeLinecap="round"
        >
          {minimized ? <path d="M4 1.5v5M1.5 4h5" /> : <path d="M1.5 4h5" />}
        </svg>
      </span>
    </button>
  );
}
