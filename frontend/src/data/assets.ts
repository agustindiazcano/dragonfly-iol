import type { Asset, AssetCategory, Timeframe } from '@/types/market';

export const instruments: Record<string, Pick<Asset, 'name'|'category'|'color'|'badge'>> = {
  // Merval (BYMA / BCBA - ARS)
  GGAL: { name: 'Grupo Galicia', category: 'Merval', color: '#347bd6', badge: 'G' },
  YPFD: { name: 'YPF S.A.', category: 'Merval', color: '#2576ac', badge: 'Y' },
  PAMP: { name: 'Pampa Energía', category: 'Merval', color: '#297f75', badge: 'P' },
  BMA: { name: 'Banco Macro', category: 'Merval', color: '#666ed1', badge: 'B' },

  // Bolsa USA (NYSE / NASDAQ - USD)
  NVDA: { name: 'NVIDIA', category: 'Bolsa USA', color: '#62982b', badge: 'N' },
  AAPL: { name: 'Apple', category: 'Bolsa USA', color: '#596476', badge: 'A' },
  MSFT: { name: 'Microsoft', category: 'Bolsa USA', color: '#347bd6', badge: 'M' },
  MELI: { name: 'Mercado Libre', category: 'Bolsa USA', color: '#bf961a', badge: 'M' },

  // ETF (USD)
  SPY: { name: 'SPDR S&P 500', category: 'ETF', color: '#297f75', badge: 'S' },
  QQQ: { name: 'Invesco Nasdaq 100', category: 'ETF', color: '#2576ac', badge: 'Q' },
  DIA: { name: 'SPDR Dow Jones', category: 'ETF', color: '#8647ba', badge: 'D' },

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
