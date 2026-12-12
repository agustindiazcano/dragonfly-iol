import type { Asset, AssetCategory, CandlePoint, Timeframe } from '@/types/market';

/**
 * Initial curated instruments across Merval, Bolsa USA, ETFs, and Argentine Options.
 * Prices and order-book fields are hydrated in real time from /api/market/quotes & /api/market/stream.
 */
export const INITIAL_ASSETS: Asset[] = [
  // Merval (BYMA / BCBA - ARS)
  { symbol: 'GGAL', name: 'Grupo Galicia', price: 7850, change24h: 0, category: 'Merval', currency: 'ARS', color: '#347bd6', badge: 'G', source: 'Referencia' },
  { symbol: 'YPFD', name: 'YPF S.A.', price: 46200, change24h: 0, category: 'Merval', currency: 'ARS', color: '#2576ac', badge: 'Y', source: 'Referencia' },
  { symbol: 'PAMP', name: 'Pampa Energía', price: 3980, change24h: 0, category: 'Merval', currency: 'ARS', color: '#297f75', badge: 'P', source: 'Referencia' },
  { symbol: 'BMA', name: 'Banco Macro', price: 11200, change24h: 0, category: 'Merval', currency: 'ARS', color: '#666ed1', badge: 'B', source: 'Referencia' },

  // Bolsa USA (NYSE / NASDAQ - USD)
  { symbol: 'NVDA', name: 'NVIDIA', price: 138.5, change24h: 0, category: 'Bolsa USA', currency: 'USD', color: '#62982b', badge: 'N', source: 'Referencia' },
  { symbol: 'AAPL', name: 'Apple', price: 248.5, change24h: 0, category: 'Bolsa USA', currency: 'USD', color: '#596476', badge: 'A', source: 'Referencia' },
  { symbol: 'MSFT', name: 'Microsoft', price: 425.1, change24h: 0, category: 'Bolsa USA', currency: 'USD', color: '#347bd6', badge: 'M', source: 'Referencia' },
  { symbol: 'MELI', name: 'Mercado Libre', price: 1940.0, change24h: 0, category: 'Bolsa USA', currency: 'USD', color: '#bf961a', badge: 'M', source: 'Referencia' },

  // ETF (USD)
  { symbol: 'SPY', name: 'SPDR S&P 500', price: 598.14, change24h: 0, category: 'ETF', currency: 'USD', color: '#297f75', badge: 'S', source: 'Referencia' },
  { symbol: 'QQQ', name: 'Invesco Nasdaq 100', price: 511.32, change24h: 0, category: 'ETF', color: '#2576ac', currency: 'USD', badge: 'Q', source: 'Referencia' },
  { symbol: 'DIA', name: 'SPDR Dow Jones', price: 438.2, change24h: 0, category: 'ETF', currency: 'USD', color: '#8647ba', badge: 'D', source: 'Referencia' },

  // Opciones (BYMA / IOL - ARS, dynamically refreshed with top liquid contracts)
  { symbol: 'GFGC7800DI', name: 'Call GGAL 7800 Dic', price: 240, change24h: 0, category: 'Opciones', currency: 'ARS', color: '#ea9122', badge: 'C', source: 'Referencia' },
  { symbol: 'GFGV7400DI', name: 'Put GGAL 7400 Dic', price: 125, change24h: 0, category: 'Opciones', currency: 'ARS', color: '#cc3949', badge: 'P', source: 'Referencia' },
];

export const INITIAL_CASH_USD = 12450;
export const INITIAL_POSITIONS_BY_SYMBOL: Record<string, number> = {
  GGAL: 120,
  YPFD: 15,
  NVDA: 10,
  AAPL: 8,
  SPY: 2,
};

export const TIMEFRAMES: Timeframe[] = ['5m', '15m', '1h', '4h', '1D'];
export const TIMEFRAME_MINUTES: Record<Timeframe, number> = {
  '5m': 5,
  '15m': 15,
  '1h': 60,
  '4h': 240,
  '1D': 1440,
};

export const CATEGORIES: Array<'Todos' | AssetCategory> = [
  'Todos',
  'Merval',
  'Bolsa USA',
  'ETF',
  'Opciones',
];

/**
 * Fallback sparkline series when historical points haven't loaded yet.
 */
export function buildFallbackCandles(asset: Asset, timeframe: Timeframe, points = 40): CandlePoint[] {
  const stepMs = TIMEFRAME_MINUTES[timeframe] * 60_000;
  const now = Date.now();
  const base = asset.price || 100;
  return Array.from({ length: points }, (_, i) => {
    const time = now - (points - 1 - i) * stepMs;
    return {
      time,
      open: base,
      high: base,
      low: base,
      close: base,
      volume: asset.volume ? Math.round(asset.volume / points) : 0,
    };
  });
}
