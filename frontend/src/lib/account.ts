import { useEffect, useState } from 'react';
import { API_BASE, loadSession } from './auth';
import { instruments } from '@/data/assets';

type Currency = 'ARS' | 'USD';
type Cash = { available: { t0: number } };
export type Portfolio = {
  currency: Currency;
  access_mode?: string;
  exchange_rate: number | null;
  total_valuation: number;
  portfolio_gain_amount?: number | null;
  portfolio_gain_pct?: number | null;
  balances: Record<'arg_ars' | 'arg_usd' | 'eeuu_usd', Cash | null>;
  positions: Array<{
    asset: { currency?: string | null; type?: string | null; symbol: string; description: string; market: string };
    quantity: number;
    unit_price: number;
    daily_change_pct: number;
    valuation: number | null;
  }>;
};

interface Data912Row {
  symbol: string;
  c?: number;
  v?: number;
  q_bid?: number;
  px_bid?: number;
  px_ask?: number;
  q_ask?: number;
  pct_change?: number;
}

const MERVAL_SYMS = new Set(['GGAL', 'YPFD', 'PAMP', 'BMA']);

async function fetchStaticFallback(url: string, signal: AbortSignal): Promise<unknown | null> {
  try {
    if (url.startsWith('/api/market/quotes')) {
      const [argRes, usaRes] = await Promise.all([
        fetch('https://data912.com/live/arg_stocks', { signal }).then((r) => (r.ok ? r.json() : [])).catch(() => []),
        fetch('https://data912.com/live/usa_stocks', { signal }).then((r) => (r.ok ? r.json() : [])).catch(() => []),
      ]);
      const argMap = new Map(((Array.isArray(argRes) ? argRes : []) as Data912Row[]).map((r) => [r.symbol, r]));
      const usaMap = new Map(((Array.isArray(usaRes) ? usaRes : []) as Data912Row[]).map((r) => [r.symbol, r]));
      const defaults: Record<string, number> = {
        GGAL: 7850, YPFD: 46200, PAMP: 3980, BMA: 11200,
        NVDA: 138.5, AAPL: 248.5, MSFT: 425.1, MELI: 1940,
        SPY: 598.14, QQQ: 511.32, DIA: 438.2,
      };
      const now = new Date().toISOString();
      return Object.keys(instruments).map((sym) => {
        const isArs = MERVAL_SYMS.has(sym);
        const row = isArs ? argMap.get(sym) : usaMap.get(sym);
        const price = row?.c && row.c > 0 ? row.c : defaults[sym] ?? 100;
        return {
          symbol: sym,
          source: row?.c && row.c > 0 ? 'Data912' : 'Demo',
          price,
          change24h: typeof row?.pct_change === 'number' ? row.pct_change : 0,
          currency: isArs ? 'ARS' : 'USD',
          timestamp: now,
          bids: row?.px_bid && row.q_bid ? [{ price: row.px_bid, size: row.q_bid }] : [],
          asks: row?.px_ask && row.q_ask ? [{ price: row.px_ask, size: row.q_ask }] : [],
          volume: row?.v ?? null,
        };
      });
    }

    if (url.startsWith('/api/market/history')) {
      const parsed = new URL(url, 'http://localhost');
      const sym = (parsed.searchParams.get('symbol') ?? 'GGAL').toUpperCase();
      // Un CEDEAR en pesos no es el histórico del activo en USD.
      if (!MERVAL_SYMS.has(sym) || parsed.searchParams.get('timeframe') !== '1D') return [];
      const endpoint = `https://data912.com/historical/stocks/${encodeURIComponent(sym)}`;
      const hist = await fetch(endpoint, { signal }).then((r) => (r.ok ? r.json() : [])).catch(() => []);
      if (Array.isArray(hist) && hist.length > 0) {
        return hist.slice(-84).map((d: { date: string; o: number; h: number; l: number; c: number; v: number }) => ({
          time: new Date(d.date).getTime(),
          open: d.o,
          high: d.h,
          low: d.l,
          close: d.c,
          volume: d.v,
        }));
      }
      return [];
    }
  } catch {
    return null;
  }
  return null;
}

const CACHE_PREFIX = 'wiel.iol.cache:';

function readCache<T>(url: string): T | undefined {
  if (!url.startsWith('/api/market/') || typeof window === 'undefined') return undefined;
  try {
    const raw = window.localStorage.getItem(CACHE_PREFIX + url);
    if (!raw) return undefined;
    const parsed = JSON.parse(raw) as { data?: T };
    return parsed?.data;
  } catch {
    return undefined;
  }
}

function writeCache<T>(url: string, data: T): void {
  if (!url.startsWith('/api/market/') || typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(
      CACHE_PREFIX + url,
      JSON.stringify({ data, savedAt: Date.now() })
    );
  } catch {
    // Quota or private mode
  }
}

export function useIol<T>(url: string, interval: number, enabled = true, session = '') {
  const [revision, update] = useState(0);
  const [result, setResult] = useState<{
    url: string;
    session?: string;
    updatedAt?: number;
    data?: T;
    pending?: boolean;
    error?: string;
    reconnect?: boolean;
    cached?: boolean;
  }>(() => {
    const cached = session ? undefined : readCache<T>(url);
    return cached !== undefined ? { url, data: cached, cached: true } : { url };
  });

  useEffect(() => {
    const cached = session ? undefined : readCache<T>(url);
    if (cached !== undefined) {
      setResult((prev) =>
        prev.url === url && prev.data !== undefined
          ? prev
          : { url, data: cached, cached: true }
      );
    }

    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        // En el sitio público la cuenta de IOL se lee del backend con la sesión del usuario.
        const cloudIol = !!process.env.NEXT_PUBLIC_BASE_PATH && /^\/api\/iol\/(portfolio|activities|stops|status)(\?|$)/.test(url);
        const authToken = cloudIol ? loadSession()?.token : undefined;
        if (cloudIol && !authToken) {
          setResult({ url, error: 'Iniciá sesión para ver tu cuenta.' });
          return;
        }
        if (process.env.NEXT_PUBLIC_BASE_PATH && !cloudIol) {
          if (!url.startsWith('/api/market/')) {
            setResult({ url, error: 'Disponible en la terminal local con IOL.' });
            return;
          }
          const data = await fetchStaticFallback(url, AbortSignal.any([controller.signal, AbortSignal.timeout(6000)]));
          if (controller.signal.aborted) return;
          setResult(data ? { url, data: data as T } : { url, error: 'Sin datos públicos disponibles.' });
          if (interval) timer = setTimeout(load, interval);
          return;
        }
        const response = await fetch(
          cloudIol ? API_BASE + url.replace('/api/iol/', '/api/iol/me/') : url,
          { signal: controller.signal, cache: 'no-store', ...(authToken && { headers: { Authorization: `Bearer ${authToken}` } }) },
        );
        const data = await response.json();
        if (controller.signal.aborted) return;
        if (response.status === 202) {
          setResult((previous) => {
            const prevData = previous.url === url && (!session || previous.session === session) ? previous.data : session ? undefined : readCache<T>(url);
            const nextData =
              Array.isArray(prevData) && Array.isArray(data) && prevData.length > data.length
                ? prevData
                : data;
            if (!session && nextData !== undefined) writeCache(url, nextData);
            return { url, session, pending: true, data: nextData };
          });
          timer = setTimeout(load, 1000);
          return;
        }
        if (response.ok) {
          if (!session) writeCache(url, data);
          setResult({ url, session, updatedAt: Date.now(), data, cached: false });
        } else {
          setResult((previous) => ({
            url, session,
            data: previous.url === url && (!session || previous.session === session) ? previous.data : session ? undefined : readCache<T>(url),
            updatedAt: previous.url === url && previous.session === session ? previous.updatedAt : undefined,
            cached: true,
            error: typeof data.detail === 'string' ? data.detail : 'Consulta sin datos.',
            reconnect: [401, 502, ...(cloudIol ? [409] : [])].includes(response.status),
          }));
        }
      } catch {
        if (!controller.signal.aborted) {
          setResult((previous) => ({
            url, session,
            data: previous.url === url && (!session || previous.session === session) ? previous.data : session ? undefined : readCache<T>(url),
            updatedAt: previous.url === url && previous.session === session ? previous.updatedAt : undefined,
            cached: true,
            error: 'Sin conexión a IOL.',
          }));
        }
      }
      if (!controller.signal.aborted && interval) timer = setTimeout(load, interval);
    }
    if (enabled) timer = setTimeout(load, 100);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [url, interval, enabled, revision, session]);

  const active: typeof result =
    result.url === url && (!session || result.session === session || process.env.NEXT_PUBLIC_BASE_PATH)
      ? result
      : (() => {
          const cached = session ? undefined : readCache<T>(url);
          return cached !== undefined ? { url, data: cached, cached: true } : { url };
        })();

  return { ...active, refresh: () => update((v) => v + 1) };
}
