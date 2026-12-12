export type AssetCategory = 'Merval' | 'Bolsa USA' | 'ETF' | 'Opciones';
export type Currency = 'USD' | 'ARS';

export interface CandlePoint {
  time: number; // UNIX ms
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface Asset {
  symbol: string;
  name: string;
  price: number;
  change24h: number;
  category: AssetCategory;
  currency: Currency;
  color: string;
  badge: string;
  timestamp: string;
  bids: Array<{price: number; size: number}>;
  asks: Array<{price: number; size: number}>;
  volume: number | null;
  source: 'IOL' | 'Data912' | 'Demo';
  sparkline?: number[];
}

export interface Alert {
  id: string;
  assetSymbol: string;
  targetPrice: number;
  currency: Currency;
  createdAt: string;
}

export interface ChatMessage {
  id: string;
  role: 'assistant' | 'user';
  content: string;
  modality?: 'text' | 'voice';
  toolsUsed?: string[];
  ephemeral?: boolean;
  isStreaming?: boolean;
  isError?: boolean;
  createdAt?: string;
}

export type Timeframe = '5m' | '15m' | '1h' | '4h' | '1D';
export type PortfolioTab = 0 | 1 | 2 | 3 | 4;
export type SortMode = 0 | 1 | 2;
export type ModalType = 'compare' | 'alert' | 'simulate' | null;
