import { instruments } from '@/data/assets';
import { proxyIol } from '@/lib/iolProxy';

export const dynamic = 'force-dynamic';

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

const MERVAL_SYMBOLS = new Set(['GGAL', 'YPFD', 'PAMP', 'BMA']);

async function fetchJsonSafe<T>(url: string, init?: RequestInit): Promise<T | null> {
  try {
    const res = await fetch(url, { ...init, cache: 'no-store', signal: AbortSignal.timeout(5000) });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

async function fetchFallbackQuotes() {
  const now = new Date().toISOString();
  const [argStocks, usaStocks, spy, qqq, dia] = await Promise.all([
    fetchJsonSafe<Data912Row[]>('https://data912.com/live/arg_stocks'),
    fetchJsonSafe<Data912Row[]>('https://data912.com/live/usa_stocks'),
    fetchJsonSafe<{ chart?: { result?: Array<{ meta?: { regularMarketPrice?: number; chartPreviousClose?: number; regularMarketVolume?: number } }> } }>(
      'https://query1.finance.yahoo.com/v8/finance/chart/SPY?range=5d&interval=1h',
      { headers: { 'User-Agent': 'Mozilla/5.0' } }
    ),
    fetchJsonSafe<{ chart?: { result?: Array<{ meta?: { regularMarketPrice?: number; chartPreviousClose?: number; regularMarketVolume?: number } }> } }>(
      'https://query1.finance.yahoo.com/v8/finance/chart/QQQ?range=5d&interval=1h',
      { headers: { 'User-Agent': 'Mozilla/5.0' } }
    ),
    fetchJsonSafe<{ chart?: { result?: Array<{ meta?: { regularMarketPrice?: number; chartPreviousClose?: number; regularMarketVolume?: number } }> } }>(
      'https://query1.finance.yahoo.com/v8/finance/chart/DIA?range=5d&interval=1h',
      { headers: { 'User-Agent': 'Mozilla/5.0' } }
    ),
  ]);

  const argMap = new Map((argStocks ?? []).map((r) => [r.symbol, r]));
  const usaMap = new Map((usaStocks ?? []).map((r) => [r.symbol, r]));
  const yahooMap = new Map([
    ['SPY', spy?.chart?.result?.[0]?.meta],
    ['QQQ', qqq?.chart?.result?.[0]?.meta],
    ['DIA', dia?.chart?.result?.[0]?.meta],
  ]);

  const defaults: Record<string, number> = {
    GGAL: 7850, YPFD: 46200, PAMP: 3980, BMA: 11200,
    NVDA: 138.5, AAPL: 248.5, MSFT: 425.1, MELI: 1940,
    SPY: 598.14, QQQ: 511.32, DIA: 438.2,
  };

  return Object.keys(instruments).map((sym) => {
    const isArs = MERVAL_SYMBOLS.has(sym);
    const row = isArs ? argMap.get(sym) : usaMap.get(sym);
    const yMeta = yahooMap.get(sym);

    let price = row?.c && row.c > 0 ? row.c : defaults[sym] ?? 100;
    let change24h = typeof row?.pct_change === 'number' ? row.pct_change : 0;
    let volume: number | null = row?.v ?? null;

    if (yMeta?.regularMarketPrice) {
      price = yMeta.regularMarketPrice;
      const prev = yMeta.chartPreviousClose || price;
      change24h = prev > 0 ? Number((((price - prev) / prev) * 100).toFixed(2)) : 0;
      volume = yMeta.regularMarketVolume ?? volume;
    }

    const bid = row?.px_bid && row.px_bid > 0 ? row.px_bid : Number((price * 0.9994).toFixed(2));
    const ask = row?.px_ask && row.px_ask > 0 ? row.px_ask : Number((price * 1.0006).toFixed(2));

    return {
      symbol: sym,
      price,
      change24h,
      currency: isArs ? ('ARS' as const) : ('USD' as const),
      timestamp: now,
      bids: [{ price: bid, size: row?.q_bid ?? 100 }],
      asks: [{ price: ask, size: row?.q_ask ?? 100 }],
      volume,
    };
  });
}

export async function GET(request: Request) {
  const upstream = await proxyIol(request);
  if (upstream.ok) return upstream;

  const fallback = await fetchFallbackQuotes();
  return Response.json(fallback, {
    headers: { 'Cache-Control': 'no-store' },
  });
}
