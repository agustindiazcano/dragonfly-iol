'use client';

import React, { useRef } from 'react';
import type { LucideIcon } from 'lucide-react';

interface ShimmerButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'buy' | 'sell' | 'agent' | 'primary';
  children: React.ReactNode;
}

export function ShimmerButton({
  variant = 'primary',
  className = '',
  children,
  ...props
}: ShimmerButtonProps) {
  const palette: Record<NonNullable<ShimmerButtonProps['variant']>, string> = {
    buy: 'text-[#061814] bg-gradient-to-b from-[#52e5b7] to-[#34d399] shadow-[0_0_22px_-4px_rgba(52,211,153,0.48),inset_0_1px_0_rgba(255,255,255,0.4)] hover:shadow-[0_0_28px_-2px_rgba(52,211,153,0.7)]',
    sell: 'text-[#1d070c] bg-gradient-to-b from-[#ff8fa3] to-[#fb7185] shadow-[0_0_22px_-4px_rgba(251,113,133,0.48),inset_0_1px_0_rgba(255,255,255,0.4)] hover:shadow-[0_0_28px_-2px_rgba(251,113,133,0.7)]',
    agent:
      'text-[#140d31] bg-gradient-to-b from-[#cbb8ff] to-[#b8a0ff] shadow-[0_0_20px_-4px_rgba(184,160,255,0.5),inset_0_1px_0_rgba(255,255,255,0.45)] hover:brightness-105',
    primary:
      'text-white bg-gradient-to-b from-[#38bdf8] to-[#0a84ff] shadow-[0_0_20px_-4px_rgba(10,132,255,0.5),inset_0_1px_0_rgba(255,255,255,0.35)] hover:brightness-105',
  };

  return (
    <button
      {...props}
      className={`shimmer-btn font-semibold rounded-[10px] transition-all cursor-pointer active:scale-[0.98] hover:-translate-y-px disabled:opacity-45 ${palette[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

interface MagnetToolButtonProps {
  icon: LucideIcon;
  label: string;
  onClick: () => void;
  tintClass?: string;
}

/**
 * React Bits Magnet-inspired quick tool button with zero-rerender DOM transform.
 */
export function MagnetToolButton({
  icon: Icon,
  label,
  onClick,
  tintClass = 'bg-[#5AC8FA]/12 text-[#5AC8FA]',
}: MagnetToolButtonProps) {
  const ref = useRef<HTMLButtonElement | null>(null);

  const handleMove = (e: React.MouseEvent<HTMLButtonElement>) => {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const dx = (e.clientX - (rect.left + rect.width / 2)) * 0.14;
    const dy = (e.clientY - (rect.top + rect.height / 2)) * 0.14;
    el.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0)`;
  };

  const handleLeave = () => {
    if (ref.current) {
      ref.current.style.transform = 'translate3d(0, 0, 0)';
    }
  };

  return (
    <button
      ref={ref}
      type="button"
      onClick={onClick}
      onMouseMove={handleMove}
      onMouseLeave={handleLeave}
      className="macos-btn flex flex-col items-center justify-center gap-1.5 py-2 px-1 text-[11.5px] sm:text-[12px] cursor-pointer transition-transform duration-200 ease-out"
    >
      <span className={`w-7 h-7 rounded-[8px] grid place-items-center border border-white/10 ${tintClass}`}>
        <Icon className="w-3.5 h-3.5" />
      </span>
      <span className="font-medium text-white/85">{label}</span>
    </button>
  );
}
