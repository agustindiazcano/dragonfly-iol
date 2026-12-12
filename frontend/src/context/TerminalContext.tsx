'use client';

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';

import { usePathname } from 'next/navigation';
import { Monitor } from '@/components/terminal/Monitor';
import { usePaper } from '@/lib/paper';

import Link from 'next/link';

import { instruments } from '@/data/assets';
import { useIol, type Portfolio } from '@/lib/account';
import { accountReply } from '@/lib/chatAccount';
import { proposeAction } from '@/lib/chatActions';
import { isMonitorAction, monitorAction } from '@/lib/chatMonitor';
import { streamAiChat } from '@/lib/aiClient';
import { useChats } from '@/lib/useChats';
import { useAuth } from '@/context/AuthContext';
import { useCloudSync } from '@/lib/useCloudSync';
import { api } from '@/lib/auth';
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

type RawQuote = Omit<Asset, 'name' | 'category' | 'color' | 'badge' | 'source'> & { source?: Asset['source'] };

export interface MinimizedPanel {
  id: string;
  label: string;
}

interface TerminalContextValue {
  paper: ReturnType<typeof usePaper>;
  cloud: { loaded: boolean; error: string };
  assets: Asset[];
  selectedAssetIndex: number;
  selectedAsset: Asset;
  argentina: ReturnType<typeof useIol<Portfolio>>;
  usa: ReturnType<typeof useIol<Portfolio>>;
  alerts: Alert[];
  activePortfolioTab: PortfolioTab;
  isAgentOpen: boolean;
  chatMessages: ChatMessage[];
  chatHistory: ReturnType<typeof useChats>['chatHistory'];
  selectChat: (id: string) => void;
  deleteChat: (id: string) => void;
  historyEnabled: boolean;
  setHistoryEnabled: (enabled: boolean) => void;
  getChatHistory: ReturnType<typeof useChats>['getChatHistory'];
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
  isEvangelionMode: boolean;
  toggleEvangelionMode: () => void;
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
  pendingAction: boolean;
  resolveAction: (accept: boolean) => void;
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
  const [isLiveEnabled, setIsLiveEnabled] = useState(true);
  const [isEvangelionMode, setIsEvangelionMode] = useState(false);
  const toggleEvangelionMode = useCallback(() => setIsEvangelionMode((p) => !p), []);
  const pathname = usePathname();
  const [symbol, setSymbol] = useState('GGAL');
  const { aiIdentity, chatMessages, setChatMessages, getChatHistory, open, deleteChat: removeChat,
    chatHistory, historyEnabled, setHistoryEnabled, historyError } = useChats();
  const quotes = useIol<RawQuote[]>('/api/market/quotes?progressive=true', 30000, isLiveEnabled);
  const argentina = useIol<Portfolio>('/api/iol/portfolio?country=argentina', 60000, !!aiIdentity.sessionId, aiIdentity.sessionId);
  const usa = useIol<Portfolio>('/api/iol/portfolio?country=estados_Unidos', 60000, !!aiIdentity.sessionId, aiIdentity.sessionId);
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
      return {...q, ...info, source: q.source ?? 'IOL', sparkline};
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
  const notify = (content: string) => setChatMessages(prev => [
    ...prev, { id: makeId('ast'), role: 'assistant', content, modality: 'text', ephemeral: true }
  ]);
  const paper = usePaper(selectedAsset, candles, timeframe, isLiveEnabled && !quotes.error && !!quotes.data?.some(q => q.symbol === selectedAsset?.symbol), notify);
  const { token } = useAuth();
  const cloud = useCloudSync(
    token,
    { strategy: paper.persisted.strategy, bot: paper.persisted.bot, preferences: { evangelion: isEvangelionMode } },
    (state) => {
      paper.hydrate({ strategy: state.strategy?.value, bot: state.bot?.value });
      const evangelion = state.preferences?.value?.evangelion;
      if (typeof evangelion === 'boolean') setIsEvangelionMode(evangelion);
    },
  );
  const historySource = process.env.NEXT_PUBLIC_BASE_PATH
    ? (candles.length ? 'Data912 · Diario' : 'Histórico público diario de acciones argentinas')
    : candles.length ? 'IOL · MCP' : bars.error || bars.data ? 'Sin velas de IOL' : isLiveEnabled ? 'Consultando IOL…' : 'Pausado';
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [activePortfolioTab, setActivePortfolioTab] = useState<PortfolioTab>(0);
  const [isAgentOpen, setIsAgentOpen] = useState<boolean>(false);
  const [isChatStreaming, setIsChatStreaming] = useState<boolean>(false);
  const [portfolioAuthorized, setPortfolioAuthorized] = useState<boolean>(false);

  // El backend asocia cada sesión de chat y de voz con el usuario, para usar su cuenta de IOL conectada.
  useEffect(() => {
    if (!token || !aiIdentity.sessionId || !aiIdentity.userId) return;
    api('/api/ai/bind', { method: 'POST', token, body: JSON.stringify({ user_id: aiIdentity.userId, session_id: aiIdentity.sessionId }) })
      .catch(() => { /* sin vínculo el agente sigue funcionando sin la cuenta */ });
  }, [token, aiIdentity.sessionId, aiIdentity.userId]);

  // Al volver de autenticar en IOL, el agente verifica la conexión y cuenta qué quedó habilitado.
  useEffect(() => {
    if (!token) return;
    let flagged = false;
    try { flagged = sessionStorage.getItem('wiel.iol.check') === '1'; } catch { /* sin storage */ }
    if (!flagged) return;
    try { sessionStorage.removeItem('wiel.iol.check'); } catch { /* sin storage */ }
    type Check = { ok?: boolean; reason?: string; accessMode?: string | null; tools?: string[]; otherTools?: string[] };
    api<Check>('/api/iol/me/check', { token })
      .then((c) => {
        setIsAgentOpen(true);
        if (!c.ok) {
          notify(`No pude verificar la conexión con IOL: ${c.reason ?? 'sin respuesta'}. Probá «Conectar IOL» de nuevo.`);
          return;
        }
        const extra = c.otherTools?.length
          ? `IOL también habilita: ${c.otherTools.join(', ')}.`
          : 'Con este permiso puedo consultar tu saldo, cartera, operaciones y stops. Las operaciones que me pidas son simuladas y las confirmás vos.';
        notify(`Conexión con IOL verificada. Permiso: ${c.accessMode ?? 'no informado'}. Herramientas disponibles: ${(c.tools ?? []).join(', ') || 'ninguna'}. ${extra} Probá preguntarme «¿cuál es mi saldo?» o «¿tengo operaciones abiertas?».`);
      })
      .catch(() => notify('No pude verificar la conexión con IOL. Probá «Conectar IOL» de nuevo.'));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);
  const chatAbortRef = useRef<AbortController | null>(null);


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

  const [pending, setPending] = useState<{text: string; summary: string; expires: number} | null>(null);
  const resolving = useRef(false);
  const resolveAction = async (accept: boolean) => {
    if (!pending || resolving.current) return;
    setPending(null);
    if (!accept) return notify('Propuesta cancelada.');
    if (Date.now() > pending.expires) return notify('Propuesta vencida. Pedila de nuevo.');
    if (isMonitorAction(pending.text)) {
      resolving.current = true;
      try {
        const summary = await monitorAction(pending.text, false);
        if (summary !== pending.summary) return notify('Cambió el monitor. Revisá y repetí la solicitud.');
        notify(await monitorAction(pending.text, true));
      } catch {
        notify('No pude confirmar el estado del monitor. Revisalo antes de repetir la operación.');
      } finally {
        resolving.current = false;
      }
      return;
    }
    const fresh = selectedAsset && proposeAction(pending.text, selectedAsset, paper);
    if (!fresh || !('summary' in fresh) || fresh.summary !== pending.summary) {
      return notify('Cambió el activo, el precio o la simulación. Volvé a pedir la acción.');
    }
    fresh.apply();
    notify('Aplicado en el simulador. ' + fresh.summary);
  };

  const cancelChatMessage = useCallback(() => {
    if (chatAbortRef.current) {
      chatAbortRef.current.abort();
      chatAbortRef.current = null;
    }
    setIsChatStreaming(false);
    setChatMessages((prev) =>
      prev.map((m) => (m.isStreaming ? { ...m, isStreaming: false, ephemeral: true } : m))
    );
  }, [setChatMessages]);

  const switchChat = (id?: string, remove = false) => {
    if (resolving.current) return;
    if (remove && id && id !== aiIdentity.sessionId) return removeChat(id);
    cancelChatMessage();
    setPending(null);
    setPortfolioAuthorized(false);
    if (remove && id) removeChat(id);
    else open(id);
  };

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
          ephemeral: portfolioAuthorized || toolsUsed?.includes("get_portfolio_composition"),
          toolsUsed: toolsUsed && toolsUsed.length > 0 ? [...toolsUsed] : undefined,
        },
      ]);
    },
    [portfolioAuthorized, setChatMessages]
  );

  const sendChatMessage = useCallback(
    (rawText: string) => {
      const text = rawText.trim();
      if (!text || !selectedAsset || !aiIdentity.sessionId) return;

      setIsAgentOpen(true);

      if (resolving.current) return;
      setPending(null);
      const monitor = isMonitorAction(text);
      const action = monitor ? null : proposeAction(text, selectedAsset, paper);
      // En el sitio público, conectar IOL es la autorización: no hay casilla aparte.
      const authorized = portfolioAuthorized || (!!process.env.NEXT_PUBLIC_BASE_PATH && !!argentina.data);
      const account = accountReply(text, authorized,
        argentina.error ? null : argentina.data, usa.error ? null : usa.data);
      const localRequest = monitor || !!action || !!account;

      // Cancel any in-flight stream before starting a new turn
      if (chatAbortRef.current) cancelChatMessage();
      const controller = new AbortController();
      chatAbortRef.current = controller;

      const identity = aiIdentity;
      const history = getChatHistory();

      const userMsgId = makeId('usr');
      const assistantMsgId = makeId('ast');

      setChatMessages((prev) => [
        ...prev,
        { id: userMsgId, role: 'user', content: text, modality: 'text', ephemeral: localRequest },
        {
          id: assistantMsgId,
          role: 'assistant',
          content: '',
          modality: 'text',
          toolsUsed: [],
          isStreaming: true,
          ephemeral: localRequest,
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
          localRequest,
          history: localRequest ? undefined : history,
          selectedSymbol: selectedAsset.symbol,
          portfolioAuthorized,
          frontendContext: process.env.NEXT_PUBLIC_BASE_PATH ? undefined : frontendContext,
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
          onDone: async (payload) => {
            if (chatAbortRef.current !== controller) return;
            let reply = account;
            if (localRequest && payload.local_checked !== true) {
              reply = 'No se pudo validar el pedido local.';
            } else if (monitor || action) {
              let summary = '';
              if (monitor) {
                try {
                  if (process.env.NEXT_PUBLIC_BASE_PATH) reply = 'El monitor del bot solo está disponible en la terminal local.';
                  else summary = await monitorAction(text, false);
                } catch {
                  reply = 'No se pudo consultar el monitor local.';
                }
              } else if (action) {
                if ('error' in action) reply = action.error;
                else summary = action.summary;
              }
              if (chatAbortRef.current !== controller) return;
              if (summary) {
                setPending({ text, summary, expires: Date.now() + 60000 });
                reply = summary + ' Confirmá en 60 segundos o cancelá.';
              }
            }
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
                    reply || m.content.trim() ||
                    'No se recibió contenido de respuesta. Intentá reformular tu consulta.',
                  ephemeral: m.ephemeral || tools?.includes("get_portfolio_composition"),
                  toolsUsed: tools,
                  isStreaming: false,
                };
              })
            );
            if (chatAbortRef.current === controller) {
              chatAbortRef.current = null;
              setIsChatStreaming(false);
            }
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
              setIsChatStreaming(false);
            }
          },
        },
        controller.signal
      );
    },
    [
      aiIdentity, getChatHistory, setChatMessages,
      cancelChatMessage,
      assets,
      argentina.data, argentina.error,
      usa.data, usa.error, paper,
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

  if (!selectedAsset) {
    return <main className="p-10 text-white space-y-4">
      <h1 className="text-xl">Wield · Terminal</h1>
      {!quotes.error && <div aria-hidden="true" className="h-1 w-40 animate-pulse rounded bg-teal-300" />}
      <p role="status">{quotes.error ?? (quotes.data && !quotes.pending ? 'Sin cotizaciones disponibles.' : process.env.NEXT_PUBLIC_BASE_PATH ? 'Cargando demo…' : 'Conectando con IOL…')}</p>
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
    isChatStreaming, aiSessionId: aiIdentity.sessionId, aiUserId: aiIdentity.userId,
    portfolioAuthorized, setPortfolioAuthorized, cancelChatMessage, clearChatSession: () => switchChat(), appendVoiceTranscript,
    chatHistory, selectChat: id => switchChat(id), deleteChat: id => switchChat(id, true),
    historyEnabled, setHistoryEnabled, getChatHistory,
    paper, cloud, assets, selectedAssetIndex, selectedAsset, argentina, usa, alerts, activePortfolioTab,
    isAgentOpen, chatMessages, activeModal, candles, historySource, timeframe, setTimeframe,
    selectAsset, addAlert, removeAlert, setActivePortfolioTab, openAgent, closeAgent,
    pendingAction: !!pending, resolveAction, sendChatMessage, openModal, closeModal, activeView, setActiveView, isLiveEnabled,
    setIsLiveEnabled, minimizedPanels, minimizePanel, restorePanel, isPanelMinimized,
    isEvangelionMode, toggleEvangelionMode,
  };

  return <TerminalContext.Provider value={value}>
    {historyError && <div role="alert" className="p-2 bg-amber-950 text-amber-100">{historyError}</div>}
    {process.env.NEXT_PUBLIC_BASE_PATH && (
      <div className="relative z-10 bg-slate-900 px-3 py-2 text-center text-xs text-slate-200">
        Demo pública · {selectedAsset.source === 'Demo' ? 'Precio de ejemplo' : 'Datos de Data912'} · Cartera IOL y bot disponibles solo en local
      </div>
    )}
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
