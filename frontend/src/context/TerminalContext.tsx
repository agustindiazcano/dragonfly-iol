'use client';

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  INITIAL_ASSETS,
  INITIAL_CASH_USD,
  INITIAL_POSITIONS_BY_SYMBOL,
} from '@/data/assets';
import { fmt, fmtQty, money } from '@/lib/format';
import {
  clearAiSession,
  getOrCreateAiIdentity,
  resetAiSession,
  streamAiChat,
} from '@/lib/aiClient';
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
  isChatStreaming: boolean;
  aiSessionId: string;
  aiUserId: string;
  portfolioAuthorized: boolean;
  setPortfolioAuthorized: (authorized: boolean) => void;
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
  cancelChatMessage: () => void;
  clearChatSession: () => void;
  appendVoiceTranscript: (role: 'user' | 'assistant', text: string, toolsUsed?: string[]) => void;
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
  const [aiIdentity, setAiIdentity] = useState<{ userId: string; sessionId: string }>(() => ({
    userId: '',
    sessionId: '',
  }));
  const [isChatStreaming, setIsChatStreaming] = useState<boolean>(false);
  const [portfolioAuthorized, setPortfolioAuthorized] = useState<boolean>(false);
  const chatAbortRef = useRef<AbortController | null>(null);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      role: 'assistant',
      modality: 'text',
      content:
        'Soy el asistente financiero de Wiel (Gemini IA). Podés escribirme o hablarme por micrófono para consultar cotizaciones, indicadores técnicos, volumen, betas/régimen o tu cartera autorizada.',
    },
  ]);

  useEffect(() => {
    setAiIdentity(getOrCreateAiIdentity());
  }, []);
  const [activeModal, setActiveModal] = useState<ModalType>(null);
  const [activeView, setActiveView] = useState<TerminalView>('terminal');
  const [isLiveEnabled, setIsLiveEnabled] = useState<boolean>(true);
  const [minimizedPanels, setMinimizedPanels] = useState<MinimizedPanel[]>([]);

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

  const cancelChatMessage = useCallback(() => {
    if (chatAbortRef.current) {
      chatAbortRef.current.abort();
      chatAbortRef.current = null;
    }
    setIsChatStreaming(false);
    setChatMessages((prev) =>
      prev.map((m) => (m.isStreaming ? { ...m, isStreaming: false } : m))
    );
  }, []);

  const clearChatSession = useCallback(() => {
    cancelChatMessage();
    const prevSessionId = aiIdentity.sessionId;
    const prevUserId = aiIdentity.userId;
    if (prevSessionId && prevUserId) {
      void clearAiSession(prevSessionId, prevUserId);
    }
    const nextIdentity = resetAiSession();
    setAiIdentity(nextIdentity);
    setChatMessages([
      {
        id: makeId('welcome'),
        role: 'assistant',
        modality: 'text',
        content:
          'Nueva sesión iniciada. Podés escribirme o activar el micrófono para continuar con Wiel.',
      },
    ]);
  }, [aiIdentity.sessionId, aiIdentity.userId, cancelChatMessage]);

  const appendVoiceTranscript = useCallback(
    (role: 'user' | 'assistant', rawText: string, toolsUsed?: string[]) => {
      const text = rawText.trim();
      if (!text) return;
      setChatMessages((prev) => [
        ...prev,
        {
          id: makeId(role === 'user' ? 'vusr' : 'vast'),
          role,
          content: text,
          modality: 'voice',
          toolsUsed: toolsUsed && toolsUsed.length > 0 ? [...toolsUsed] : undefined,
        },
      ]);
    },
    []
  );

  const sendChatMessage = useCallback(
    (rawText: string) => {
      const text = rawText.trim();
      if (!text) return;

      setIsAgentOpen(true);

      // Cancel any in-flight stream before starting a new turn
      if (chatAbortRef.current) {
        chatAbortRef.current.abort();
      }
      const controller = new AbortController();
      chatAbortRef.current = controller;

      const identity =
        aiIdentity.sessionId && aiIdentity.userId ? aiIdentity : getOrCreateAiIdentity();
      if (!aiIdentity.sessionId) {
        setAiIdentity(identity);
      }

      const userMsgId = makeId('usr');
      const assistantMsgId = makeId('ast');

      setChatMessages((prev) => [
        ...prev,
        { id: userMsgId, role: 'user', content: text, modality: 'text' },
        {
          id: assistantMsgId,
          role: 'assistant',
          content: '',
          modality: 'text',
          toolsUsed: [],
          isStreaming: true,
        },
      ]);
      setIsChatStreaming(true);

      const frontendContext: Record<string, unknown> = {
        selected_asset: {
          symbol: selectedAsset.symbol,
          name: selectedAsset.name,
          category: selectedAsset.category,
          price: selectedAsset.price,
          currency: selectedAsset.currency,
          change24h: selectedAsset.change24h,
          source: selectedAsset.source ?? 'En vivo',
        },
        mep_rate_ref: mepRate,
        simulated_terminal_summary: {
          is_simulated: true,
          cash_usd: cash,
          equity_usd: equity,
          pending_orders: orders.length,
          executed_orders: history.length,
        },
        quotes_snapshot: assets.slice(0, 12).map((a) => ({
          symbol: a.symbol,
          price: a.price,
          currency: a.currency,
          change24h: a.change24h,
          source: a.source ?? 'En vivo',
        })),
      };

      void streamAiChat(
        {
          message: text,
          sessionId: identity.sessionId,
          userId: identity.userId,
          tier: 'neon',
          selectedSymbol: selectedAsset.symbol,
          portfolioAuthorized,
          frontendContext,
        },
        {
          onDelta: (delta) => {
            setChatMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId ? { ...m, content: m.content + delta } : m
              )
            );
          },
          onToolCall: (toolName) => {
            setChatMessages((prev) =>
              prev.map((m) => {
                if (m.id !== assistantMsgId) return m;
                const current = m.toolsUsed ?? [];
                return current.includes(toolName)
                  ? m
                  : { ...m, toolsUsed: [...current, toolName] };
              })
            );
          },
          onDone: (payload) => {
            setChatMessages((prev) =>
              prev.map((m) => {
                if (m.id !== assistantMsgId) return m;
                const tools =
                  payload.tools_used && payload.tools_used.length > 0
                    ? payload.tools_used
                    : m.toolsUsed;
                return {
                  ...m,
                  content:
                    m.content.trim() ||
                    'No se recibió contenido de respuesta. Intentá reformular tu consulta.',
                  toolsUsed: tools,
                  isStreaming: false,
                };
              })
            );
            if (chatAbortRef.current === controller) {
              chatAbortRef.current = null;
            }
            setIsChatStreaming(false);
          },
          onError: (detail) => {
            setChatMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      content: m.content
                        ? `${m.content}\n\n[Error: ${detail}]`
                        : detail,
                      isStreaming: false,
                      isError: true,
                    }
                  : m
              )
            );
            if (chatAbortRef.current === controller) {
              chatAbortRef.current = null;
            }
            setIsChatStreaming(false);
          },
        },
        controller.signal
      );
    },
    [
      aiIdentity,
      assets,
      cash,
      equity,
      history.length,
      mepRate,
      orders.length,
      portfolioAuthorized,
      selectedAsset,
    ]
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
      isChatStreaming,
      aiSessionId: aiIdentity.sessionId,
      aiUserId: aiIdentity.userId,
      portfolioAuthorized,
      setPortfolioAuthorized,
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
      cancelChatMessage,
      clearChatSession,
      appendVoiceTranscript,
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
    }),
    [
      activeModal,
      activeView,
      isLiveEnabled,
      isPanelMinimized,
      minimizePanel,
      minimizedPanels,
      restorePanel,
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
      isChatStreaming,
      aiIdentity.sessionId,
      aiIdentity.userId,
      portfolioAuthorized,
      cancelChatMessage,
      clearChatSession,
      appendVoiceTranscript,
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
