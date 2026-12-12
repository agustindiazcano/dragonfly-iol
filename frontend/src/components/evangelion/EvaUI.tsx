'use client';

import React, { useEffect, useState } from 'react';

export function EvaCard({
  title,
  kanji,
  code,
  headerRight,
  children,
  className = '',
  id,
}: {
  title: string;
  kanji?: string;
  code?: string;
  headerRight?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  id?: string;
}) {
  return (
    <section id={id} className={`eu-card flex flex-col min-w-0 ${className}`}>
      <div className="eu-card-head px-3 py-1.5 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          {code && (
            <span className="text-[10px] px-1.5 py-0.5 bg-[#f08724] text-[#060405] font-bold shrink-0">
              {code}
            </span>
          )}
          <h3 className="eu-telop text-[15px] font-bold text-[#f08724] truncate m-0">
            {title}
          </h3>
          {kanji && (
            <span className="text-[10px] text-[#f4e8dc]/55 hidden sm:inline shrink-0">
              {kanji}
            </span>
          )}
        </div>
        {headerRight && <div className="flex items-center gap-1.5 shrink-0">{headerRight}</div>}
      </div>
      <div className="p-3 flex-1 min-w-0">{children}</div>
    </section>
  );
}

export function EvaButton({
  variant = 'secondary',
  className = '',
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'nominal' | 'emergency' | 'monolith';
}) {
  return (
    <button
      {...props}
      data-variant={variant}
      className={`eu-btn px-3 py-1.5 text-[12px] disabled:opacity-40 ${className}`}
    >
      {children}
    </button>
  );
}

export function EvaBadge({
  tone = 'amber',
  children,
  className = '',
}: {
  tone?: 'amber' | 'mint' | 'alert' | 'blue';
  children: React.ReactNode;
  className?: string;
}) {
  const styles = {
    amber: 'border-[#f08724]/60 text-[#f08724] bg-[#f08724]/10',
    mint: 'border-[#5ee39b]/60 text-[#5ee39b] bg-[#5ee39b]/10',
    alert: 'border-[#e31c18] text-[#ff8e8c] bg-[#4a0700]',
    blue: 'border-[#4c96ff]/60 text-[#4c96ff] bg-[#4c96ff]/10',
  };
  return (
    <span
      className={`inline-flex items-center gap-1 px-1.5 py-0.5 text-[10.5px] uppercase tracking-wider border ${styles[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function EvaStatusPlate({
  status,
  label,
}: {
  status: 'NOMINAL' | 'WARNING' | 'EMERGENCY' | 'STANDBY';
  label?: string;
}) {
  const styles = {
    NOMINAL: 'border-[#5ee39b] text-[#5ee39b] bg-[#5ee39b]/10',
    STANDBY: 'border-[#f08724]/60 text-[#f08724] bg-[#f08724]/10',
    WARNING: 'border-[#f08724] bg-[#f08724] text-[#060405]',
    EMERGENCY: 'border-[#e31c18] bg-[#e31c18] text-white eu-blink',
  };

  return (
    <span
      className={`eu-telop inline-flex items-center px-2 py-0.5 text-[11px] font-bold border ${styles[status]}`}
    >
      {label ?? status}
    </span>
  );
}

export function EvaProgress({
  label,
  value,
  max = 100,
  tone = 'amber',
  displayValue,
}: {
  label: string;
  value: number;
  max?: number;
  tone?: 'amber' | 'mint' | 'red';
  displayValue?: string;
}) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  const fill =
    tone === 'mint' ? 'bg-[#5ee39b]' : tone === 'red' ? 'bg-[#e31c18]' : 'bg-[#f08724]';

  return (
    <div className="border border-[#f08724]/30 bg-[#060405] p-1.5">
      <div className="flex items-center justify-between text-[10.5px] uppercase text-[#f4e8dc]/75 mb-1">
        <span>{label}</span>
        <span className="text-[#f08724] font-bold">{displayValue ?? `${pct.toFixed(0)}%`}</span>
      </div>
      <div className="h-2 bg-[#12090a] border border-[#f08724]/25 overflow-hidden">
        <div style={{ width: `${pct}%` }} className={`h-full ${fill} transition-all duration-200`} />
      </div>
    </div>
  );
}

export function EvaSwitch({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="inline-flex items-center gap-2 cursor-pointer text-[11px] uppercase tracking-wider"
    >
      <span
        className={`px-1.5 py-0.5 border font-bold text-[10px] ${
          checked
            ? 'border-[#5ee39b] bg-[#5ee39b]/20 text-[#5ee39b]'
            : 'border-[#f08724]/40 bg-[#12090a] text-[#f4e8dc]/50'
        }`}
      >
        {checked ? 'ON' : 'OFF'}
      </span>
      {label && <span className="text-[#f4e8dc]/85">{label}</span>}
    </button>
  );
}

/**
 * Iconic NERV Internal Battery Operational Limit Timer (活動限界)
 */
export function EvaCountdown() {
  const [secs, setSecs] = useState(299);

  useEffect(() => {
    const id = setInterval(() => {
      setSecs((s) => (s <= 1 ? 299 : s - 1));
    }, 1000);
    return () => clearInterval(id);
  }, []);

  const mm = String(Math.floor(secs / 60)).padStart(2, '0');
  const ss = String(secs % 60).padStart(2, '0');

  return (
    <div className="inline-flex items-center gap-2 px-2 py-0.5 border border-[#f08724]/50 bg-[#060405] text-[11px] tabular-nums">
      <span className="text-[#f4e8dc]/60 text-[10px]">活動限界</span>
      <span className="eu-telop text-[14px] font-bold text-[#f08724] tracking-widest">
        {mm}:{ss}
      </span>
    </div>
  );
}

/**
 * MAGI Triad Consensus Panel (MELCHIOR-1 / BALTHASAR-2 / CASPER-3)
 */
export function EvaMagiTriad({
  melchior,
  balthasar,
  casper,
}: {
  melchior: 'APPROVE' | 'REJECT' | 'STANDBY';
  balthasar: 'APPROVE' | 'REJECT' | 'STANDBY';
  casper: 'APPROVE' | 'REJECT' | 'STANDBY';
}) {
  const nodes = [
    { name: 'MELCHIOR-1', role: 'SCI // RSI', state: melchior },
    { name: 'BALTHASAR-2', role: 'MOM // MACD', state: balthasar },
    { name: 'CASPER-3', role: 'WOM // BB', state: casper },
  ];

  return (
    <div className="grid grid-cols-3 gap-1.5">
      {nodes.map((n) => {
        const cls =
          n.state === 'APPROVE'
            ? 'border-[#5ee39b] bg-[#5ee39b]/15 text-[#5ee39b]'
            : n.state === 'REJECT'
            ? 'border-[#e31c18] bg-[#4a0700] text-[#ff8e8c]'
            : 'border-[#f08724]/45 bg-[#12090a] text-[#f08724]';
        return (
          <div key={n.name} className={`border p-1.5 text-center ${cls}`}>
            <div className="eu-telop text-[11px] font-bold">{n.name}</div>
            <div className="text-[9px] opacity-70">{n.role}</div>
            <div className="text-[10px] font-bold mt-0.5">{n.state}</div>
          </div>
        );
      })}
    </div>
  );
}

/**
 * Iconic SEELE "SOUND ONLY" Monoliths (01–06)
 */
export function EvaSeeleMonoliths({ active = false }: { active?: boolean }) {
  const monoliths = ['01', '02', '03', '04', '05', '06'];
  return (
    <div className="grid grid-cols-6 gap-1">
      {monoliths.map((id, idx) => (
        <div
          key={id}
          className={`border py-1.5 px-1 text-center ${
            active && idx % 2 === 0
              ? 'border-[#e31c18] bg-[#4a0700]/70 text-[#ff8e8c]'
              : 'border-[#f08724]/35 bg-[#060405] text-[#f08724]/80'
          }`}
        >
          <div className="text-[7.5px] tracking-tighter opacity-75">SOUND ONLY</div>
          <div className="eu-telop text-[11px] font-bold">SEELE {id}</div>
        </div>
      ))}
    </div>
  );
}
