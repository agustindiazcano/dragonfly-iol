import { INITIAL_ASSETS } from '@/data/assets';
import { fetchIolHistory, fetchIolPanel, isIolConfigured, type IolPanelTitulo } from '@/lib/iol';
import type { Asset, AssetCategory, CandlePoint, Timeframe } from '@/types/market';

interface Data912Row {
  symbol: string;
  c?: number;
  v?: number;
  q_bid?: number;
  px_bid?: number;
  px_ask?: number;
  q_ask?: number;
  q_op?: number;
  pct_change?: number;
}

interface Data912MepRow {
  ticker?: string;
  mep?: number;
  ccl?: number;
}

export interface MarketSnapshot {
  assets: Asset[];
  mep: number | null;
  sources: string[];
  updatedAt: string;
}

const YAHOO_HEADERS = {
  'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
};

async function fetchJsonSafe<T>(url: string, init?: RequestInit): Promise<T | null> {
  try {
    const res = await fetch(url, {
      ...init,
      cache: 'no-store',
      signal: AbortSignal.timeout(7000),
    });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

async function fetchYahooChart(
  ticker: string,
  range: string,
  interval: string
): Promise<{
  price: number;
  change24h: number;
  volume: number;
  candles: CandlePoint[];
} | null> {
  const url = `https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(
    ticker
  )}?range=${range}&interval=${interval}`;
  const data = await fetchJsonSafe<{
    chart?: {
      result?: Array<{
        meta?: {
          regularMarketPrice?: number;
          chartPreviousClose?: number;
          previousClose?: number;
          regularMarketVolume?: number;
        };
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
  }>(url, { headers: YAHOO_HEADERS });

  const result = data?.chart?.result?.[0];
  if (!result) return null;

  const meta = result.meta;
  const timestamps = result.timestamp ?? [];
  const quote = result.indicators?.quote?.[0];

  const candles: CandlePoint[] = [];
  for (let i = 0; i < timestamps.length; i++) {
    const close = quote?.close?.[i];
    if (close == null || !Number.isFinite(close)) continue;
    const open = quote?.open?.[i] ?? close;
    const high = quote?.high?.[i] ?? Math.max(open, close);
    const low = quote?.low?.[i] ?? Math.min(open, close);
    const volume = quote?.volume?.[i] ?? 0;
    candles.push({
      time: timestamps[i] * 1000,
      open,
      high,
      low,
      close,
      volume,
    });
  }

  const price = meta?.regularMarketPrice ?? candles[candles.length - 1]?.close ?? 0;
  const prevClose = meta?.previousClose ?? meta?.chartPreviousClose ?? price;
  const change24h = prevClose > 0 ? ((price - prevClose) / prevClose) * 100 : 0;

  return {
    price,
    change24h: Number(change24h.toFixed(2)),
    volume: meta?.regularMarketVolume ?? 0,
    candles,
  };
}

function mapIolToAsset(base: Asset, item: IolPanelTitulo): Asset {
  return {
    ...base,
    price: item.ultimoPrecio && item.ultimoPrecio > 0 ? item.ultimoPrecio : base.price,
    change24h:
      typeof item.variacionPorcentual === 'number' ? item.variacionPorcentual : base.change24h,
    bid: item.puntas?.precioCompra || undefined,
    ask: item.puntas?.precioVenta || undefined,
    bidQty: item.puntas?.cantidadCompra || undefined,
    askQty: item.puntas?.cantidadVenta || undefined,
    volume: item.volumen || undefined,
    operations: item.cantidadOperaciones || undefined,
    source: 'IOL',
  };
}

function mapData912ToAsset(base: Asset, row: Data912Row): Asset {
  return {
    ...base,
    price: row.c && row.c > 0 ? row.c : base.price,
    change24h: typeof row.pct_change === 'number' ? row.pct_change : base.change24h,
    bid: row.px_bid && row.px_bid > 0 ? row.px_bid : undefined,
    ask: row.px_ask && row.px_ask > 0 ? row.px_ask : undefined,
    bidQty: row.q_bid || undefined,
    askQty: row.q_ask || undefined,
    volume: row.v || undefined,
    operations: row.q_op || undefined,
    source: 'Data912',
  };
}

export async function getLiveMarketSnapshot(): Promise<MarketSnapshot> {
  const activeSources = new Set<string>();

  const [
    argStocks,
    usaStocks,
    argOptions,
    mepRows,
    spyYahoo,
    qqqYahoo,
    diaYahoo,
    iolMerval,
    iolUsa,
    iolOpciones,
  ] = await Promise.all([
    fetchJsonSafe<Data912Row[]>('https://data912.com/live/arg_stocks'),
    fetchJsonSafe<Data912Row[]>('https://data912.com/live/usa_stocks'),
    fetchJsonSafe<Data912Row[]>('https://data912.com/live/arg_options'),
    fetchJsonSafe<Data912MepRow[]>('https://data912.com/live/mep'),
    fetchYahooChart('SPY', '5d', '1h'),
    fetchYahooChart('QQQ', '5d', '1h'),
    fetchYahooChart('DIA', '5d', '1h'),
    isIolConfigured() ? fetchIolPanel('acciones', 'merval', 'argentina') : Promise.resolve([]),
    isIolConfigured() ? fetchIolPanel('acciones', 'todas', 'estados_Unidos') : Promise.resolve([]),
    isIolConfigured() ? fetchIolPanel('opciones', 'todas', 'argentina') : Promise.resolve([]),
  ]);

  if (argStocks?.length || usaStocks?.length || argOptions?.length) {
    activeSources.add('Data912');
  }
  if (spyYahoo || qqqYahoo || diaYahoo) {
    activeSources.add('Yahoo Finance');
  }
  if (iolMerval.length || iolUsa.length || iolOpciones.length) {
    activeSources.add('InvertirOnline');
  }

  const argMap = new Map((argStocks ?? []).map((r) => [r.symbol, r]));
  const usaMap = new Map((usaStocks ?? []).map((r) => [r.symbol, r]));
  const iolMervalMap = new Map(iolMerval.map((r) => [r.simbolo, r]));
  const iolUsaMap = new Map(iolUsa.map((r) => [r.simbolo, r]));

  const yahooEtfMap = new Map([
    ['SPY', spyYahoo],
    ['QQQ', qqqYahoo],
    ['DIA', diaYahoo],
  ]);

  // Base non-option assets
  const nonOptions = INITIAL_ASSETS.filter((a) => a.category !== 'Opciones').map((base) => {
    if (base.category === 'Merval') {
      const iolRow = iolMervalMap.get(base.symbol);
      if (iolRow) return mapIolToAsset(base, iolRow);
      const d912Row = argMap.get(base.symbol);
      if (d912Row) return mapData912ToAsset(base, d912Row);
      return base;
    }

    if (base.category === 'Bolsa USA') {
      const iolRow = iolUsaMap.get(base.symbol);
      if (iolRow) return mapIolToAsset(base, iolRow);
      const d912Row = usaMap.get(base.symbol);
      if (d912Row) return mapData912ToAsset(base, d912Row);
      return base;
    }

    // ETF
    const yData = yahooEtfMap.get(base.symbol);
    const d912Row = usaMap.get(base.symbol);
    if (yData) {
      return {
        ...base,
        price: yData.price,
        change24h: yData.change24h,
        volume: yData.volume || d912Row?.v,
        bid: d912Row?.px_bid || undefined,
        ask: d912Row?.px_ask || undefined,
        bidQty: d912Row?.q_bid || undefined,
        askQty: d912Row?.q_ask || undefined,
        sparkline: yData.candles.slice(-32).map((c) => c.close),
        source: 'Yahoo' as const,
      };
    }
    if (d912Row) return mapData912ToAsset(base, d912Row);
    return base;
  });

  // Dynamic top liquid Argentine Options (IOL or Data912)
  let optionAssets: Asset[] = [];
  if (iolOpciones.length > 0) {
    optionAssets = iolOpciones
      .filter((o) => (o.ultimoPrecio ?? 0) > 0 && (o.volumen ?? 0) > 0)
      .sort((a, b) => (b.volumen ?? 0) - (a.volumen ?? 0))
      .slice(0, 3)
      .map((o) => ({
        symbol: o.simbolo,
        name: o.descripcion || `Opción ${o.simbolo}`,
        price: o.ultimoPrecio ?? 0,
        change24h: o.variacionPorcentual ?? 0,
        category: 'Opciones' as const,
        currency: 'ARS' as const,
        color: o.simbolo.includes('V') ? '#cc3949' : '#ea9122',
        badge: o.simbolo.includes('V') ? 'P' : 'C',
        bid: o.puntas?.precioCompra || undefined,
        ask: o.puntas?.precioVenta || undefined,
        bidQty: o.puntas?.cantidadCompra || undefined,
        askQty: o.puntas?.cantidadVenta || undefined,
        volume: o.volumen || undefined,
        operations: o.cantidadOperaciones || undefined,
        source: 'IOL' as const,
      }));
  } else if (argOptions && argOptions.length > 0) {
    optionAssets = argOptions
      .filter((o) => (o.c ?? 0) > 0 && (o.v ?? 0) > 0)
      .sort((a, b) => (b.v ?? 0) - (a.v ?? 0))
      .slice(0, 3)
      .map((o) => {
        const isPut = o.symbol.slice(3, 4) === 'V';
        return {
          symbol: o.symbol,
          name: `${isPut ? 'Put' : 'Call'} ${o.symbol.slice(0, 3)} (${o.symbol.slice(4)})`,
          price: o.c ?? 0,
          change24h: o.pct_change ?? 0,
          category: 'Opciones' as const,
          currency: 'ARS' as const,
          color: isPut ? '#cc3949' : '#ea9122',
          badge: isPut ? 'P' : 'C',
          bid: o.px_bid && o.px_bid > 0 ? o.px_bid : undefined,
          ask: o.px_ask && o.px_ask > 0 ? o.px_ask : undefined,
          bidQty: o.q_bid || undefined,
          askQty: o.q_ask || undefined,
          volume: o.v || undefined,
          operations: o.q_op || undefined,
          source: 'Data912' as const,
        };
      });
  }

  if (optionAssets.length === 0) {
    optionAssets = INITIAL_ASSETS.filter((a) => a.category === 'Opciones');
  }

  const validMeps = (mepRows ?? []).map((r) => r.mep).filter((v): v is number => typeof v === 'number' && v > 0);
  const mep =
    validMeps.length > 0
      ? Number((validMeps.reduce((a, b) => a + b, 0) / validMeps.length).toFixed(2))
      : null;

  return {
    assets: [...nonOptions, ...optionAssets],
    mep,
    sources: Array.from(activeSources),
    updatedAt: new Date().toISOString(),
  };
}

const YAHOO_RANGE_MAP: Record<Timeframe, { range: string; interval: string }> = {
  '5m': { range: '1d', interval: '5m' },
  '15m': { range: '5d', interval: '15m' },
  '1h': { range: '1mo', interval: '1h' },
  '4h': { range: '3mo', interval: '1h' },
  '1D': { range: '6mo', interval: '1d' },
};

export async function getAssetHistory(
  symbol: string,
  category: AssetCategory,
  timeframe: Timeframe
): Promise<{ candles: CandlePoint[]; source: string }> {
  // 1. Try IOL historical if configured and daily/4h
  if (isIolConfigured() && timeframe === '1D' && category !== 'Opciones') {
    const end = new Date();
    const start = new Date(end.getTime() - 180 * 86_400_000);
    const mercado = category === 'Merval' ? 'bCBA' : 'nYSE';
    const iolRows = await fetchIolHistory(
      mercado,
      symbol,
      start.toISOString().slice(0, 10),
      end.toISOString().slice(0, 10)
    );
    if (iolRows.length > 0) {
      return {
        candles: iolRows.map((r) => ({
          time: new Date(r.fechaHora).getTime(),
          open: r.apertura,
          high: r.maximo,
          low: r.minimo,
          close: r.ultimoPrecio,
          volume: r.volumenNominal ?? 0,
        })),
        source: 'IOL',
      };
    }
  }

  // 2. Yahoo Finance OHLCV (Merval uses .BA suffix)
  if (category !== 'Opciones') {
    const yahooSymbol = category === 'Merval' ? `${symbol}.BA` : symbol;
    const { range, interval } = YAHOO_RANGE_MAP[timeframe] ?? YAHOO_RANGE_MAP['1h'];
    const yChart = await fetchYahooChart(yahooSymbol, range, interval);
    if (yChart && yChart.candles.length > 0) {
      return {
        candles: yChart.candles.slice(-84),
        source: 'Yahoo Finance',
      };
    }
  }

  // 3. Data912 historical fallback for Merval / Options
  if (category === 'Merval') {
    const d912Hist = await fetchJsonSafe<Array<{ date: string; o: number; h: number; l: number; c: number; v: number }>>(
      `https://data912.com/historical/stocks/${encodeURIComponent(symbol)}`
    );
    if (d912Hist && d912Hist.length > 0) {
      return {
        candles: d912Hist.slice(-84).map((d) => ({
          time: new Date(d.date).getTime(),
          open: d.o,
          high: d.h,
          low: d.l,
          close: d.c,
          volume: d.v,
        })),
        source: 'Data912',
      };
    }
  }

  return { candles: [], source: 'Referencia' };
}
