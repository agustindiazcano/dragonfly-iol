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
      title={title ?? (minimized ? 'Expandir pestaña' : 'Minimizar pestaña')}
      className="inline-flex items-center gap-1.5 px-2 py-1 rounded-full bg-white/[0.06] border border-white/12 hover:bg-white/[0.14] text-[11px] text-white/75 hover:text-white transition cursor-pointer shrink-0"
    >
      <span
        className={`w-2.5 h-2.5 rounded-full border transition-colors ${
          minimized
            ? 'bg-[#28C840] border-[#1AAB29]'
            : 'bg-[#FEBC2E] border-[#DEA123]'
        }`}
      />
      <span>{minimized ? 'Expandir' : 'Minimizar'}</span>
    </button>
  );
}
