'use client';

import React, { useEffect, useRef, useState } from 'react';
import { money } from '@/lib/format';
import type { Currency } from '@/types/market';

interface SpotlightCardProps {
  children: React.ReactNode;
  className?: string;
  id?: string;
  spotlightColor?: string;
  as?: 'section' | 'div' | 'aside';
}

/**
 * React Bits-inspired SpotlightCard: updates CSS variables directly on the DOM node
 * so cursor tracking never triggers React re-renders.
 */
export function SpotlightCard({
  children,
  className = '',
  id,
  spotlightColor = 'rgba(56, 189, 248, 0.10)',
  as = 'section',
}: SpotlightCardProps) {
  const ref = useRef<HTMLElement | null>(null);

  const handleMouseMove = (e: React.MouseEvent<HTMLElement>) => {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    el.style.setProperty('--mx', `${e.clientX - rect.left}px`);
    el.style.setProperty('--my', `${e.clientY - rect.top}px`);
  };

  const Tag = as;

  return (
    <Tag
      ref={ref as React.RefObject<never>}
      id={id}
      onMouseMove={handleMouseMove}
      style={{ '--spotlight-color': spotlightColor } as React.CSSProperties}
      className={`macos-glass spotlight-surface ${className}`}
    >
      {children}
    </Tag>
  );
}

/**
 * Smooth CountUp ticker with easeOutExpo interpolation and tabular-nums.
 */
export function AnimatedMoney({
  value,
  currency = 'USD',
  className = '',
}: {
  value: number;
  currency?: Currency;
  className?: string;
}) {
  const [display, setDisplay] = useState<number>(value);
  const prevRef = useRef<number>(value);

  useEffect(() => {
    const start = prevRef.current;
    const diff = value - start;
    if (Math.abs(diff) < 0.01) {
      setDisplay(value);
      prevRef.current = value;
      return;
    }

    let rafId = 0;
    const duration = 520;
    const startTime = performance.now();

    const tick = (now: number) => {
      const t = Math.min(1, (now - startTime) / duration);
      const eased = t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
      setDisplay(start + diff * eased);
      if (t < 1) {
        rafId = requestAnimationFrame(tick);
      } else {
        prevRef.current = value;
      }
    };

    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [value]);

  return <span className={`tabular-nums ${className}`}>{money(display, currency)}</span>;
}
