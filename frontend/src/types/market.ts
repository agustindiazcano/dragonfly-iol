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
  bid?: number;
  ask?: number;
  bidQty?: number;
  askQty?: number;
  volume?: number;
  operations?: number;
  source?: 'IOL' | 'Data912' | 'Yahoo' | 'Finnhub WS' | 'Referencia';
  sparkline?: number[];
}

export type OrderSide = 'Compra' | 'Venta';
export type OrderType = 'Mercado' | 'Límite' | 'Stop';

export interface Order {
  id: string;
  assetSymbol: string;
  side: OrderSide;
  type: OrderType;
  quantity: number;
  price: number;
  currency: Currency;
  createdAt: string;
}

export interface Alert {
  id: string;
  assetSymbol: string;
  targetPrice: number;
  currency: Currency;
  createdAt: string;
}

export interface Position {
  assetIndex: number;
  symbol: string;
  name: string;
  currency: Currency;
  quantity: number;
  price: number;
  change24h: number;
  value: number;
}

export interface ChatMessage {
  id: string;
  role: 'assistant' | 'user';
  content: string;
  modality?: 'text' | 'voice';
  toolsUsed?: string[];
  isStreaming?: boolean;
  isError?: boolean;
  createdAt?: string;
}

export type Timeframe = '5m' | '15m' | '1h' | '4h' | '1D';
export type PortfolioTab = 0 | 1 | 2 | 3 | 4;
export type SortMode = 0 | 1 | 2;
export type ModalType = 'compare' | 'fund' | 'alert' | 'simulate' | null;
