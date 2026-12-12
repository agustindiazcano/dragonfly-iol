'use client';

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  INITIAL_ASSETS,
  INITIAL_CASH_USD,
  INITIAL_POSITIONS_BY_SYMBOL,
} from '@/data/assets';
import { fmt, fmtQty, money } from '@/lib/format';
import type {
  Alert,
  Asset,
  CandlePoint,
  ChatMessage,
  ModalType,
  Order,
  OrderSide,
  OrderType,
  PortfolioTab,
  Position,
  Timeframe,
} from '@/types/market';

type LiveConnectionStatus = 'connecting' | 'live' | 'ws';
export type TerminalView = 'terminal' | 'trading-system';

interface MarketStreamPayload {
  assets: Asset[];
  mep: number | null;
  sources: string[];
  updatedAt: string;
}

export interface MinimizedPanel {
  id: string;
  label: string;
}

interface TerminalContextValue {
  assets: Asset[];
  selectedAssetIndex: number;
  selectedAsset: Asset;
  cash: number;
  mepRate: number;
  liveStatus: LiveConnectionStatus;
  activeSources: string[];
  positionsBySymbol: Record<string, number>;
  portfolioPositions: Position[];
  equity: number;
  orders: Order[];
  alerts: Alert[];
  history: Order[];
  activePortfolioTab: PortfolioTab;
  ticketSide: OrderSide;
  ticketType: OrderType;
  ticketPrice: string;
  ticketQty: string;
  tradeMessage: string;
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
  isEvangelionMode: boolean;
  toggleEvangelionMode: () => void;
  candles: CandlePoint[];
  historySource: string;
  timeframe: Timeframe;
  setTimeframe: (tf: Timeframe) => void;
  selectAsset: (index: number) => void;
  setTicketSide: (side: OrderSide) => void;
  setTicketType: (type: OrderType) => void;
  setTicketPrice: (price: string) => void;
  setTicketQty: (qty: string) => void;
  quotePrice: (price: number) => void;
  executeTrade: () => boolean;
  cancelOrder: (id: string) => void;
  addAlert: (assetSymbol: string, targetPrice: number) => void;
  removeAlert: (id: string) => void;
  addFunds: (amount: number) => void;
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
  const [assets, setAssets] = useState<Asset[]>(INITIAL_ASSETS);
  const [selectedAssetIndex, setSelectedAssetIndex] = useState<number>(0);
  const [cash, setCash] = useState<number>(INITIAL_CASH_USD);
  const [mepRate, setMepRate] = useState<number>(1180);
  const [liveStatus, setLiveStatus] = useState<LiveConnectionStatus>('connecting');
  const [activeSources, setActiveSources] = useState<string[]>([]);
  const [positionsBySymbol, setPositionsBySymbol] = useState<Record<string, number>>(
    INITIAL_POSITIONS_BY_SYMBOL
  );
  const [orders, setOrders] = useState<Order[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [history, setHistory] = useState<Order[]>([]);
  const [activePortfolioTab, setActivePortfolioTab] = useState<PortfolioTab>(0);

  const [timeframe, setTimeframe] = useState<Timeframe>('1h');
  const [candles, setCandles] = useState<CandlePoint[]>([]);
  const [historySource, setHistorySource] = useState<string>('Cargando...');

  const [ticketSide, setTicketSideState] = useState<OrderSide>('Compra');
  const [ticketType, setTicketTypeState] = useState<OrderType>('Mercado');
  const [ticketPrice, setTicketPrice] = useState<string>(String(INITIAL_ASSETS[0].price));
  const [ticketQty, setTicketQty] = useState<string>('10');
  const [tradeMessage, setTradeMessage] = useState<string>('');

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
  const [isLiveEnabled, setIsLiveEnabled] = useState<boolean>(true);
  const [minimizedPanels, setMinimizedPanels] = useState<MinimizedPanel[]>([]);
  const [isEvangelionMode, setIsEvangelionMode] = useState<boolean>(false);

  const toggleEvangelionMode = useCallback(() => {
    setIsEvangelionMode((prev) => !prev);
  }, []);

  const selectedAsset = assets[selectedAssetIndex] ?? assets[0];
  const selectedSymbolRef = useRef<string>(selectedAsset.symbol);
  selectedSymbolRef.current = selectedAsset.symbol;

  // 1. Live SSE stream from /api/market/stream (Data912 + Yahoo + IOL)
  useEffect(() => {
    if (!isLiveEnabled) return;
    const es = new EventSource('/api/market/stream');

    es.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as MarketStreamPayload;
        if (Array.isArray(payload.assets) && payload.assets.length > 0) {
          setAssets((prev) => {
            // Preserve any faster Finnhub WS tick if newer, otherwise apply snapshot
            const prevMap = new Map(prev.map((a) => [a.symbol, a]));
            return payload.assets.map((nextAsset) => {
              const existing = prevMap.get(nextAsset.symbol);
              if (existing?.source === 'Finnhub WS' && nextAsset.category !== 'Merval') {
                return {
                  ...nextAsset,
                  price: existing.price,
                  source: 'Finnhub WS',
                };
              }
              return nextAsset;
            });
          });
          setLiveStatus((prev) => (prev === 'ws' ? 'ws' : 'live'));
        }
        if (typeof payload.mep === 'number' && payload.mep > 0) {
          setMepRate(payload.mep);
        }
        if (Array.isArray(payload.sources)) {
          setActiveSources(payload.sources);
        }
      } catch {
        // Ignore malformed SSE frame
      }
    };

    return () => {
      es.close();
    };
  }, [isLiveEnabled]);

  // 2. Optional Finnhub WebSocket for sub-second US/ETF ticks when NEXT_PUBLIC_FINNHUB_TOKEN is set
  useEffect(() => {
    const token = process.env.NEXT_PUBLIC_FINNHUB_TOKEN;
    if (!token) return;

    const usSymbols = INITIAL_ASSETS.filter(
      (a) => a.category === 'Bolsa USA' || a.category === 'ETF'
    ).map((a) => a.symbol);

    const ws = new WebSocket(`wss://ws.finnhub.io?token=${encodeURIComponent(token)}`);

    ws.onopen = () => {
      setLiveStatus('ws');
      usSymbols.forEach((sym) => {
        ws.send(JSON.stringify({ type: 'subscribe', symbol: sym }));
      });
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data) as {
          type?: string;
          data?: Array<{ s: string; p: number; v: number }>;
        };
        if (msg.type === 'trade' && Array.isArray(msg.data) && msg.data.length > 0) {
          const latestBySym = new Map<string, number>();
          msg.data.forEach((tick) => {
            if (tick.s && tick.p > 0) latestBySym.set(tick.s, tick.p);
          });
          if (latestBySym.size > 0) {
            setAssets((prev) =>
              prev.map((a) => {
                const wsPrice = latestBySym.get(a.symbol);
                return wsPrice ? { ...a, price: wsPrice, source: 'Finnhub WS' } : a;
              })
            );
          }
        }
      } catch {
        // Ignore malformed WS frame
      }
    };

    return () => {
      if (ws.readyState === WebSocket.OPEN) {
        usSymbols.forEach((sym) => {
          ws.send(JSON.stringify({ type: 'unsubscribe', symbol: sym }));
        });
      }
      ws.close();
    };
  }, []);

  // 3. Fetch real historical OHLCV candles when selected asset or timeframe changes
  useEffect(() => {
    const controller = new AbortController();
    const sym = selectedAsset.symbol;
    const cat = selectedAsset.category;

    setHistorySource('Cargando...');
    fetch(
      `/api/market/history?symbol=${encodeURIComponent(sym)}&category=${encodeURIComponent(
        cat
      )}&timeframe=${encodeURIComponent(timeframe)}`,
      { signal: controller.signal }
    )
      .then((r) => r.json())
      .then((data: { candles?: CandlePoint[]; source?: string }) => {
        if (selectedSymbolRef.current !== sym) return;
        setCandles(Array.isArray(data.candles) ? data.candles : []);
        setHistorySource(data.source || 'Referencia');
      })
      .catch(() => {
        // Ignore aborted fetches
      });

    return () => controller.abort();
  }, [selectedAsset.symbol, selectedAsset.category, timeframe]);

  const equity = useMemo(() => {
    const assetMap = new Map(assets.map((a) => [a.symbol, a]));
    const investedUsd = Object.entries(positionsBySymbol).reduce((sum, [sym, qty]) => {
      if (qty <= 0) return sum;
      const asset = assetMap.get(sym);
      if (!asset) return sum;
      const valueUsd = asset.currency === 'ARS' ? (qty * asset.price) / mepRate : qty * asset.price;
      return sum + valueUsd;
    }, 0);
    return cash + investedUsd;
  }, [assets, cash, mepRate, positionsBySymbol]);

  const portfolioPositions = useMemo<Position[]>(() => {
    return assets.flatMap((asset, idx) => {
      const qty = positionsBySymbol[asset.symbol] ?? 0;
      if (qty <= 0) return [];
      return [
        {
          assetIndex: idx,
          symbol: asset.symbol,
          name: asset.name,
          currency: asset.currency,
          quantity: Number(qty.toFixed(6)),
          price: asset.price,
          change24h: asset.change24h,
          value: qty * asset.price,
        },
      ];
    });
  }, [assets, positionsBySymbol]);

  const selectAsset = useCallback(
    (index: number) => {
      const target = assets[index];
      if (!target) return;
      setSelectedAssetIndex(index);
      setTicketPrice(String(target.price));
      setTicketQty(target.currency === 'ARS' ? '10' : '1');
      setTradeMessage('');
    },
    [assets]
  );

  const setTicketSide = useCallback((side: OrderSide) => {
    setTicketSideState(side);
    setTradeMessage('');
  }, []);

  const setTicketType = useCallback(
    (type: OrderType) => {
      setTicketTypeState(type);
      if (type === 'Mercado') {
        setTicketPrice(String(selectedAsset.price));
      }
      setTradeMessage('');
    },
    [selectedAsset.price]
  );

  const quotePrice = useCallback((price: number) => {
    setTicketTypeState('Límite');
    setTicketPrice(String(price));
    setTradeMessage('');
  }, []);

  const executeTrade = useCallback((): boolean => {
    const qty = Number(ticketQty);
    const price = ticketType === 'Mercado' ? selectedAsset.price : Number(ticketPrice);
    const totalNative = qty * price;
    const totalUsd = selectedAsset.currency === 'ARS' ? totalNative / mepRate : totalNative;
    const isSell = ticketSide === 'Venta';
    const currentHolding = positionsBySymbol[selectedAsset.symbol] ?? 0;

    if (
      !(qty > 0 && price > 0 && Number.isFinite(totalNative)) ||
      (isSell ? qty > currentHolding : totalUsd > cash)
    ) {
      setTradeMessage('Revisá el importe y el saldo disponible.');
      return false;
    }

    const order: Order = {
      id: makeId('ord'),
      assetSymbol: selectedAsset.symbol,
      side: ticketSide,
      type: ticketType,
      quantity: qty,
      price,
      currency: selectedAsset.currency,
      createdAt: new Date().toISOString(),
    };

    if (ticketType !== 'Mercado') {
      setOrders((prev) => [order, ...prev]);
      setTradeMessage('Pendiente demo · Sin ejecución automática');
      setActivePortfolioTab(1);
    } else {
      setPositionsBySymbol((prev) => ({
        ...prev,
        [selectedAsset.symbol]: Math.max(0, (prev[selectedAsset.symbol] ?? 0) + (isSell ? -qty : qty)),
      }));
      setCash((prev) => prev + (isSell ? totalUsd : -totalUsd));
      setHistory((prev) => [order, ...prev]);
      setTradeMessage('Operación simulada completada');
      setActivePortfolioTab(3);
    }
    return true;
  }, [
    cash,
    mepRate,
    positionsBySymbol,
    selectedAsset.currency,
    selectedAsset.price,
    selectedAsset.symbol,
    ticketPrice,
    ticketQty,
    ticketSide,
    ticketType,
  ]);

  const cancelOrder = useCallback((id: string) => {
    setOrders((prev) => prev.filter((o) => o.id !== id));
  }, []);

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

  const addFunds = useCallback((amount: number) => {
    if (amount > 0 && Number.isFinite(amount)) {
      setCash((prev) => prev + amount);
    }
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
      const holding = positionsBySymbol[matchedAsset.symbol] ?? 0;

      let reply = `${matchedAsset.symbol} (${matchedAsset.category}) cotiza a ${money(
        matchedAsset.price,
        matchedAsset.currency
      )} [${matchedAsset.source ?? 'En vivo'}]. Variación en 24 h de ${fmt(
        matchedAsset.change24h
      )} %. Tenés ${fmtQty(holding)} unidades por ${money(
        holding * matchedAsset.price,
        matchedAsset.currency
      )}.`;

      if (/saldo|cartera|efectivo|mep/i.test(text)) {
        reply = `Patrimonio total estimado de ${money(equity)}. Efectivo disponible ${money(
          cash
        )}. Invertido ${money(equity - cash)} (Dólar MEP ref: $ ${fmt(mepRate)}).`;
      } else if (/orden/i.test(text)) {
        reply = `${orders.length} órdenes pendientes y ${history.length} ejecuciones simuladas.`;
      } else if (/compar|mejor/i.test(text)) {
        const sorted = [...assets].sort((a, b) => b.change24h - a.change24h);
        const best = sorted[0];
        const worst = sorted[sorted.length - 1];
        reply = `Mayor suba en 24 h: ${best.symbol} (+${fmt(
          best.change24h
        )} %). Mayor caída: ${worst.symbol} (${fmt(worst.change24h)} %).`;
      } else if (
        !/activ|precio|posici|analiz|resum|cotiza/i.test(text) &&
        !assets.some((a) => text.toUpperCase().includes(a.symbol))
      ) {
        reply =
          'Puedo consultar el saldo (y dólar MEP), resumir activos de Merval, Bolsa USA, ETF u Opciones, comparar variaciones o contar órdenes.';
      }

      setChatMessages((prev) => [
        ...prev,
        { id: makeId('usr'), role: 'user', content: text },
        { id: makeId('ast'), role: 'assistant', content: reply },
      ]);
    },
    [assets, cash, equity, history.length, mepRate, orders.length, positionsBySymbol, selectedAsset]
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

  const value = useMemo<TerminalContextValue>(
    () => ({
      assets,
      selectedAssetIndex,
      selectedAsset,
      cash,
      mepRate,
      liveStatus,
      activeSources,
      positionsBySymbol,
      portfolioPositions,
      equity,
      orders,
      alerts,
      history,
      activePortfolioTab,
      ticketSide,
      ticketType,
      ticketPrice,
      ticketQty,
      tradeMessage,
      isAgentOpen,
      chatMessages,
      activeModal,
      candles,
      historySource,
      timeframe,
      setTimeframe,
      selectAsset,
      setTicketSide,
      setTicketType,
      setTicketPrice,
      setTicketQty,
      quotePrice,
      executeTrade,
      cancelOrder,
      addAlert,
      removeAlert,
      addFunds,
      setActivePortfolioTab,
      openAgent,
      closeAgent,
      sendChatMessage,
      openModal,
      closeModal,
      activeView,
      setActiveView,
      isLiveEnabled,
      setIsLiveEnabled,
      minimizedPanels,
      minimizePanel,
      restorePanel,
      isPanelMinimized,
      isEvangelionMode,
      toggleEvangelionMode,
    }),
    [
      activeModal,
      activeView,
      isEvangelionMode,
      isLiveEnabled,
      isPanelMinimized,
      minimizePanel,
      minimizedPanels,
      restorePanel,
      toggleEvangelionMode,
      activePortfolioTab,
      activeSources,
      addAlert,
      addFunds,
      alerts,
      assets,
      cancelOrder,
      candles,
      cash,
      chatMessages,
      closeAgent,
      closeModal,
      equity,
      executeTrade,
      history,
      historySource,
      isAgentOpen,
      liveStatus,
      mepRate,
      openAgent,
      openModal,
      orders,
      portfolioPositions,
      positionsBySymbol,
      quotePrice,
      removeAlert,
      selectAsset,
      selectedAsset,
      selectedAssetIndex,
      sendChatMessage,
      setTicketSide,
      setTicketType,
      ticketPrice,
      ticketQty,
      ticketSide,
      ticketType,
      timeframe,
      tradeMessage,
    ]
  );

  return <TerminalContext.Provider value={value}>{children}</TerminalContext.Provider>;
}

export function useTerminal(): TerminalContextValue {
  const ctx = useContext(TerminalContext);
  if (!ctx) {
    throw new Error('useTerminal must be used inside a TerminalProvider');
  }
  return ctx;
}
