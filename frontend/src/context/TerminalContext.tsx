'use client';

import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';

import { usePathname } from 'next/navigation';
import { Monitor } from '@/components/terminal/Monitor';
import { usePaper } from '@/lib/paper';

import Link from 'next/link';

import { instruments } from '@/data/assets';
import { useIol, type Portfolio } from '@/lib/account';
import { fmt, fmtQty, money } from '@/lib/format';
import type {
  Alert,
  Asset,
  CandlePoint,
  ChatMessage,
  ModalType,
  PortfolioTab,
  Timeframe,
} from '@/types/market';

export type TerminalView = 'terminal' | 'trading-system';

type RawQuote = Omit<Asset, 'name' | 'category' | 'color' | 'badge' | 'source'>;

export interface MinimizedPanel {
  id: string;
  label: string;
}

interface TerminalContextValue {
  paper: ReturnType<typeof usePaper>;
  assets: Asset[];
  selectedAssetIndex: number;
  selectedAsset: Asset;
  argentina: ReturnType<typeof useIol<Portfolio>>;
  usa: ReturnType<typeof useIol<Portfolio>>;
  alerts: Alert[];
  activePortfolioTab: PortfolioTab;
  isAgentOpen: boolean;
  chatMessages: ChatMessage[];
  activeModal: ModalType;
  activeView: TerminalView;
  setActiveView: (view: TerminalView) => void;
  isLiveEnabled: boolean;
  setIsLiveEnabled: (enabled: boolean) => void;
  minimizedPanels: MinimizedPanel[];
  minimizePanel: (id: string, label: string) => void;
  restorePanel: (id: string) => void;
  isPanelMinimized: (id: string) => boolean;
  candles: CandlePoint[];
  historySource: string;
  timeframe: Timeframe;
  setTimeframe: (tf: Timeframe) => void;
  selectAsset: (index: number) => void;
  addAlert: (assetSymbol: string, targetPrice: number) => void;
  removeAlert: (id: string) => void;
  setActivePortfolioTab: (tab: PortfolioTab) => void;
  openAgent: () => void;
  closeAgent: () => void;
  sendChatMessage: (text: string) => void;
  openModal: (modal: ModalType) => void;
  closeModal: () => void;
}

const TerminalContext = createContext<TerminalContextValue | null>(null);

function makeId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

export function TerminalProvider({ children }: { children: React.ReactNode }) {
  const [isLiveEnabled, setIsLiveEnabled] = useState(true);
  const pathname = usePathname();
  const [symbol, setSymbol] = useState('GGAL');
  const quotes = useIol<RawQuote[]>('/api/market/quotes?progressive=true', 30000, isLiveEnabled);
  const argentina = useIol<Portfolio>('/api/iol/portfolio?country=argentina', 60000, !!quotes.data?.length);
  const usa = useIol<Portfolio>('/api/iol/portfolio?country=estados_Unidos', 60000, !!quotes.data?.length);
  const [assets, setAssets] = useState<Asset[]>([]);
  useEffect(() => {
    if (!quotes.data?.length) return;
    setAssets(previous => (quotes.data ?? []).map(q => {
      const info = instruments[q.symbol] ?? {
        category: 'Opciones' as const, name: 'Opción GGAL', color: '#ea9122', badge: q.symbol[3],
      };
      const last = previous.find(a => a.symbol === q.symbol);
      const points = last?.sparkline ?? [];
      const sparkline = last?.timestamp === q.timestamp ? points : [...points.slice(-19), q.price];
      return {...q, ...info, source: 'IOL', sparkline};
    }));
  }, [quotes.data]);
  const selectedAssetIndex = Math.max(0, assets.findIndex(a => a.symbol === symbol));
  const selectedAsset = assets[selectedAssetIndex];
  const selectAsset = (index: number) => { if (assets[index]) setSymbol(assets[index].symbol); };
  const [timeframe, setTimeframe] = useState<Timeframe>('1D');
  const bars = useIol<CandlePoint[]>(
    '/api/market/history?symbol=' + encodeURIComponent(selectedAsset?.symbol ?? '') + '&timeframe=' + timeframe,
    60000, !!selectedAsset && isLiveEnabled
  );
  const candles = bars.data ?? [];
  const paper = usePaper(selectedAsset, candles, timeframe, isLiveEnabled && !quotes.error && !!quotes.data?.some(q => q.symbol === selectedAsset?.symbol));
  const historySource = candles.length ? 'IOL · MCP' : bars.error || bars.data ? 'Sin velas de IOL' : isLiveEnabled ? 'Consultando IOL…' : 'Pausado';
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [activePortfolioTab, setActivePortfolioTab] = useState<PortfolioTab>(0);
  const [isAgentOpen, setIsAgentOpen] = useState<boolean>(false);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      role: 'assistant',
      content:
        'Conectado a precios reales de Merval, Bolsa USA, ETFs y Opciones. Elegí un activo y preguntame por su cotización, tu posición o tu saldo.',
    },
  ]);
  const [activeModal, setActiveModal] = useState<ModalType>(null);
  const [activeView, setActiveView] = useState<TerminalView>('terminal');
  const [minimizedPanels, setMinimizedPanels] = useState<MinimizedPanel[]>([]);

  const addAlert = useCallback(
    (assetSymbol: string, targetPrice: number) => {
      const target = assets.find((a) => a.symbol === assetSymbol) ?? selectedAsset;
      const newAlert: Alert = {
        id: makeId('alt'),
        assetSymbol,
        targetPrice,
        currency: target.currency,
        createdAt: new Date().toISOString(),
      };
      setAlerts((prev) => [newAlert, ...prev]);
      setActivePortfolioTab(2);
    },
    [assets, selectedAsset]
  );

  const removeAlert = useCallback((id: string) => {
    setAlerts((prev) => prev.filter((a) => a.id !== id));
  }, []);

  const openAgent = useCallback(() => setIsAgentOpen(true), []);
  const closeAgent = useCallback(() => setIsAgentOpen(false), []);

  const sendChatMessage = useCallback(
    (rawText: string) => {
      const text = rawText.trim();
      if (!text) return;

      setIsAgentOpen(true);

      const tokens = text.toUpperCase().split(/\W+/);
      const matchedAsset = assets.find((a) => tokens.includes(a.symbol)) ?? selectedAsset;
      const account = matchedAsset.currency === 'ARS' ? argentina.data : usa.data;
      const position = account?.positions.find(p => p.asset.symbol === matchedAsset.symbol);
      let reply = [matchedAsset.symbol, money(matchedAsset.price, matchedAsset.currency),
        '· IOL T+1 · Variación diaria', fmt(matchedAsset.change24h) + '%',
        account ? '· Tenencia ' + fmtQty(position?.quantity ?? 0) : '· Tenencia no disponible'].join(' ');
      if (/saldo|cartera|efectivo|mep/i.test(text)) {
        const ar = argentina.data;
        const balance = (v: number | undefined, currency: 'ARS'|'USD') => v === undefined ? 'sin datos' : money(v, currency);
        reply = 'Total Argentina ' + balance(ar?.total_valuation, 'ARS') +
          ' · Disponible T0 ' + balance(ar?.balances.arg_ars?.available.t0,'ARS') + ' y ' +
          balance(ar?.balances.arg_usd?.available.t0,'USD') + ' · Total EE. UU. ' +
          balance(usa.data?.total_valuation,'USD') + ' · Cambio IOL ' + (ar?.exchange_rate ? fmt(ar.exchange_rate) : 'sin datos');
      } else if (/orden/i.test(text)) {
        reply = 'Consultá Operaciones y Movimientos en la cartera. La ejecución está deshabilitada.';
      } else if (/compar|mejor/i.test(text)) {
        const sorted = [...assets].sort((a,b) => b.change24h - a.change24h);
        reply = sorted.map(a => a.symbol + ' ' + fmt(a.change24h) + '%').join(' · ');
      }
      setChatMessages((prev) => [
        ...prev,
        { id: makeId('usr'), role: 'user', content: text },
        { id: makeId('ast'), role: 'assistant', content: reply },
      ]);
    },
    [assets, argentina.data, usa.data, selectedAsset]
  );

  const openModal = useCallback((modal: ModalType) => setActiveModal(modal), []);
  const closeModal = useCallback(() => setActiveModal(null), []);

  const minimizePanel = useCallback((id: string, label: string) => {
    setMinimizedPanels((prev) =>
      prev.some((p) => p.id === id) ? prev : [...prev, { id, label }]
    );
  }, []);

  const restorePanel = useCallback((id: string) => {
    setMinimizedPanels((prev) => prev.filter((p) => p.id !== id));
  }, []);

  const isPanelMinimized = useCallback(
    (id: string) => minimizedPanels.some((p) => p.id === id),
    [minimizedPanels]
  );

  if (!selectedAsset) {
    return <main className="p-10 text-white space-y-4">
      <h1 className="text-xl">Wiel · IOL</h1>
      {!quotes.error && <div aria-hidden="true" className="h-1 w-40 animate-pulse rounded bg-teal-300" />}
      <p role="status">{quotes.error ?? (quotes.data && !quotes.pending ? 'Sin cotizaciones disponibles.' : 'Conectando con IOL…')}</p>
      {quotes.reconnect && <form action={`http://127.0.0.1:${Number(process.env.NEXT_PUBLIC_WIEL_PORT || 8000)}/iol/connect`} method="post" target="_blank" rel="noopener">
        <button className="rounded bg-slate-700 p-3">Vincular IOL · Elegí Solo lectura</button>
      </form>}

      {pathname === '/trading-system' && <Monitor rate={argentina.data?.exchange_rate} />}

      <div className="flex flex-wrap items-center gap-3">
        {(quotes.error || (quotes.data && !quotes.pending)) && <button className="rounded bg-white/10 hover:bg-white/20 px-4 py-2 text-sm cursor-pointer" onClick={() => {setIsLiveEnabled(true); quotes.refresh(); argentina.refresh(); usa.refresh();}}>Reintentar</button>}
        <Link href="/mcp" className="rounded bg-[#b8a0ff] text-[#140d31] font-semibold px-4 py-2 text-sm hover:brightness-105">Conectar MCP de Wiel →</Link>
      </div>

    </main>;
  }

  const value: TerminalContextValue = {
    paper, assets, selectedAssetIndex, selectedAsset, argentina, usa, alerts, activePortfolioTab,
    isAgentOpen, chatMessages, activeModal, candles, historySource, timeframe, setTimeframe,
    selectAsset, addAlert, removeAlert, setActivePortfolioTab, openAgent, closeAgent,
    sendChatMessage, openModal, closeModal, activeView, setActiveView, isLiveEnabled,
    setIsLiveEnabled, minimizedPanels, minimizePanel, restorePanel, isPanelMinimized,
  };

  return <TerminalContext.Provider value={value}>
    {quotes.error && <div role="alert" className="bg-amber-950 text-amber-100 p-2 text-center text-sm">
      {quotes.error} Mostrando la última cotización recibida.
      <button className="ml-3 underline" onClick={quotes.refresh}>Reintentar</button>
      {quotes.reconnect && <form action={`http://127.0.0.1:${Number(process.env.NEXT_PUBLIC_WIEL_PORT || 8000)}/iol/connect`} method="post" target="_blank" rel="noopener">
        <button className="underline">Vincular IOL</button>
      </form>}
    </div>}
    {children}
  </TerminalContext.Provider>;
}

export function useTerminal(): TerminalContextValue {
  const ctx = useContext(TerminalContext);
  if (!ctx) {
    throw new Error('useTerminal must be used inside a TerminalProvider');
  }
  return ctx;
}
