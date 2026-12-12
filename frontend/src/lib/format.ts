import type { Currency } from '@/types/market';

/**
 * Deterministic es-AR number formatter (dot thousands, comma decimals)
 * to guarantee identical SSR and CSR output without hydration mismatches.
 */
export function fmt(n: number): string {
  if (!Number.isFinite(n)) return '0,00';
  const sign = n < 0 ? '-' : '';
  const fixed = Math.abs(n).toFixed(2);
  const [intPart, decPart] = fixed.split('.');
  const withDots = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  return `${sign}${withDots},${decPart}`;
}

export function money(n: number, currency: Currency = 'USD'): string {
  const prefix = currency === 'ARS' ? '$ ' : 'US$ ';
  return `${prefix}${fmt(n)}`;
}

export function fmtPct(v: number): string {
  return `${v > 0 ? '+' : ''}${fmt(v)}%`;
}

export function fmtQty(q: number): string {
  return String(Number(q.toFixed(6)));
}

export function assetPath(path: string): string {
  const base = process.env.NEXT_PUBLIC_BASE_PATH ?? '';
  return `${base}${path}`;
}

const argentinaTime = new Intl.DateTimeFormat('es-AR', {
  timeZone: 'America/Argentina/Buenos_Aires', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

export function candleLabel(date: Date, timeframe: string) {
  return timeframe === '1D' ? date.toISOString().slice(5, 10) : argentinaTime.format(date);
}
