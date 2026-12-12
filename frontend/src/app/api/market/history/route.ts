import { proxyIol } from '@/lib/iolProxy';
import type { CandlePoint } from '@/types/market';

export const dynamic = 'force-dynamic';

const MERVAL_SYMBOLS = new Set(['GGAL', 'YPFD', 'PAMP', 'BMA']);

const RANGE_MAP: Record<string, { range: string; interval: string }> = {
  '5m': { range: '1d', interval: '5m' },
  '15m': { range: '5d', interval: '15m' },
  '1h': { range: '1mo', interval: '1h' },
  '4h': { range: '3mo', interval: '1h' },
  '1D': { range: '6mo', interval: '1d' },
};

async function fetchYahooFallback(symbol: string, timeframe: string): Promise<CandlePoint[]> {
  if (!symbol) return [];
  const ticker = MERVAL_SYMBOLS.has(symbol) ? `${symbol}.BA` : symbol;
  const { range, interval } = RANGE_MAP[timeframe] ?? RANGE_MAP['1D'];
  try {
    const res = await fetch(
      `https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(ticker)}?range=${range}&interval=${interval}`,
      { headers: { 'User-Agent': 'Mozilla/5.0' }, cache: 'no-store', signal: AbortSignal.timeout(6000) }
    );
    if (!res.ok) return [];
    const data = (await res.json()) as {
      chart?: {
        result?: Array<{
          timestamp?: number[];
          indicators?: {
            quote?: Array<{
              open?: Array<number | null>;
              high?: Array<number | null>;
              low?: Array<number | null>;
              close?: Array<number | null>;
              volume?: Array<number | null>;
            }>;
          };
        }>;
      };
    };
    const result = data.chart?.result?.[0];
    if (!result) return [];
    const timestamps = result.timestamp ?? [];
    const quote = result.indicators?.quote?.[0];
    const candles: CandlePoint[] = [];
    for (let i = 0; i < timestamps.length; i++) {
      const close = quote?.close?.[i];
      if (close == null || !Number.isFinite(close)) continue;
      const open = quote?.open?.[i] ?? close;
      const high = quote?.high?.[i] ?? Math.max(open, close);
      const low = quote?.low?.[i] ?? Math.min(open, close);
      candles.push({
        time: timestamps[i] * 1000,
        open,
        high,
        low,
        close,
        volume: quote?.volume?.[i] ?? 0,
      });
    }
    return candles.slice(-84);
  } catch {
    return [];
  }
}

export async function GET(request: Request) {
  const upstream = await proxyIol(request);
  if (upstream.ok) return upstream;

  const url = new URL(request.url);
  const symbol = (url.searchParams.get('symbol') ?? 'GGAL').toUpperCase();
  const timeframe = url.searchParams.get('timeframe') ?? '1D';
  const candles = await fetchYahooFallback(symbol, timeframe);
  return Response.json(candles, {
    headers: { 'Cache-Control': 'no-store' },
  });
}
