import { useCallback, useEffect, useMemo, useState, type SetStateAction } from 'react';
import type { ChatMessage } from '@/types/market';
import { clearAiSession, getOrCreateAiIdentity, resetAiSession } from './aiClient';
import { useAuth } from '@/context/AuthContext';
import { deleteState } from './auth';
import { useCloudSync } from './useCloudSync';

// El historial local es por cuenta: dos usuarios en el mismo navegador no ven los chats del otro.
const KEY_PREFIX = 'wiel.chat.v1.';
const welcome: ChatMessage = {
  id: 'welcome', role: 'assistant', modality: 'text',
  content: 'Soy Wiel. Podés escribirme o hablarme sobre el mercado, tu cartera autorizada o el simulador.',
};

type Chat = { id: string; updatedAt: number; messages: ChatMessage[] };

function empty(id: string): Chat {
  return { id, updatedAt: Date.now(), messages: [welcome] };
}

// Solo intercambios completos. Nunca restaurar propuestas, respuestas privadas ni errores.
export function completed(messages: ChatMessage[]): ChatMessage[] {
  const safe: ChatMessage[] = [];
  for (let i = 1; i < messages.length; i++) {
    const pair = [messages[i - 1], messages[i]];
    if (pair[0]?.role !== 'user' || pair[1]?.role !== 'assistant') continue;
    if (pair.some(m => m.ephemeral || m.isStreaming || m.isError ||
      typeof m.content !== 'string' || !m.content.trim() ||
      m.toolsUsed?.includes('get_portfolio_composition'))) continue;
    if (pair.some(m => /\b(?:access_token|refresh_token|api_key|password|contraseña|cbu|cvu|total_valuation)\b/i.test(m.content))) continue;
    if (/\b(?:mi saldo|mis tenencias|mi cartera|mi cuenta|mi portafolio|mis posiciones)\b/i.test(pair[0].content)) continue;
    safe.push(...pair);
  }
  return safe.slice(-80);
}

function cleanRows(rows: unknown): Chat[] {
  if (!Array.isArray(rows)) return [];
  return rows.slice(0, 20).flatMap(row => {
    if (!/^ses_[\w-]{1,100}$/.test(row?.id) || !Array.isArray(row.messages) ||
        !Number.isFinite(row.updatedAt)) return [];
    const messages = completed(row.messages).map(m => ({
      id: String(m.id), role: m.role, content: m.content,
      modality: m.modality === 'voice' ? 'voice' as const : 'text' as const,
    }));
    return [{ id: row.id, updatedAt: row.updatedAt, messages: [welcome, ...messages] }];
  });
}

function readHistory(key: string): Chat[] | null {
  try {
    const rows = JSON.parse(localStorage.getItem(key) ?? 'null');
    return Array.isArray(rows) ? cleanRows(rows) : null;
  } catch { return null; }
}

export function useChats() {
  const { token, user } = useAuth();
  const KEY = KEY_PREFIX + (user?.id ?? 'anon');
  const [aiIdentity, setIdentity] = useState({ userId: '', sessionId: '' });
  const [chats, setChats] = useState<Chat[]>([]);
  const [historyEnabled, enable] = useState(false);
  const [historyError, setError] = useState('');
  const current = aiIdentity.sessionId;
  const chatMessages = chats.find(c => c.id === current)?.messages ?? [welcome];

  useEffect(() => {
    const saved = readHistory(KEY);
    const tab = getOrCreateAiIdentity();
    const selected = saved?.find(c => c.id === tab.sessionId) ?? saved?.[0];
    const identity = resetAiSession(selected?.id);
    setIdentity(identity);
    setChats(saved?.length ? saved : [empty(identity.sessionId)]);
    enable(saved !== null);
    const changed = (event: StorageEvent) => {
      // Una pestaña antigua no debe volver a guardar chats borrados desde otra.
      if (event.key === KEY || event.key === null) {
        enable(false);
        if (event.newValue) setError('Se actualizó el historial en otra pestaña. Recargá para recuperar los cambios.');
      }
    };
    window.addEventListener('storage', changed);
    return () => window.removeEventListener('storage', changed);
  }, []);

  useEffect(() => {
    if (!historyEnabled || !current) return;
    if (chatMessages.some(m => m.isStreaming)) return;
    try {
      const rows = chats.map(c => ({ ...c, messages: completed(c.messages) }))
        .filter(c => c.messages.length);
      localStorage.setItem(KEY, JSON.stringify(rows));
      setError('');
    } catch {
      setError('El navegador no pudo guardar el historial. Revisá el espacio disponible.');
    }
  }, [chats, chatMessages, current, historyEnabled]);

  const setHistoryEnabled = (value: boolean) => {
    enable(value);
    setError('');
    if (!value) {
      if (token) void deleteState(token, 'chats').catch(() => setError('No se pudo borrar el historial de tu cuenta. Probá de nuevo.'));
      try { localStorage.removeItem(KEY); }
      catch { setError('No se pudo borrar la copia del navegador. Borrá los datos del sitio.'); }
    }
  };

  // Mismo historial ya filtrado que se guarda en el navegador: sin datos privados de cartera.
  const syncRows = useMemo(() => chats.map(c => ({ ...c, messages: completed(c.messages) }))
    .filter(c => c.messages.length).slice(0, 20), [chats]);
  useCloudSync(
    token,
    historyEnabled && current ? { chats: { rows: syncRows } } : {},
    (state) => {
      const remote = cleanRows(state.chats?.value?.rows);
      if (!remote.length) return;
      setChats(local => {
        const merged = new Map(local.map(c => [c.id, c]));
        for (const row of remote) {
          const mine = merged.get(row.id);
          if (!mine || (row.updatedAt > mine.updatedAt && !mine.messages.some(m => m.isStreaming))) merged.set(row.id, row);
        }
        return [...merged.values()].sort((a, b) => b.updatedAt - a.updatedAt).slice(0, 20);
      });
      enable(true);
    },
    5000,
  );

  const setChatMessages = useCallback((change: SetStateAction<ChatMessage[]>) => {
    const updatedAt = Date.now();
    setChats(all => all.map(c => {
      if (c.id !== current) return c;
      const messages = typeof change === 'function' ? change(c.messages) : change;
      return { ...c, updatedAt, messages: messages.slice(-81) };
    }));
  }, [current]);

  const getChatHistory = useCallback(() => completed(chatMessages).slice(-12)
    .map(({role, content}) => ({role, content: Array.from(content).slice(0, 1500).join('')})), [chatMessages]);

  const open = (id?: string, remove?: string) => {
    const identity = resetAiSession(id);
    setIdentity(identity);
    setChats(all => {
      const rest = all.filter(c => c.id !== remove && c.id !== id && c.messages.length > 1)
        .map(c => ({ ...c, messages: c.messages.filter(m => !m.ephemeral) }))
        .filter(c => c.messages.length > 1);
      const next = all.find(c => c.id === id) ?? empty(identity.sessionId);
      return [next, ...rest].slice(0, 20);
    });
  };

  const deleteChat = (id: string) => {
    if (!chats.some(c => c.id === id)) return;
    void clearAiSession(id, aiIdentity.userId).catch(() => setError('Chat eliminado del navegador. La copia temporal del servidor vencerá por inactividad.'));
    if (id === current) open(undefined, id);
    else setChats(all => all.filter(c => c.id !== id));
  };

  const chatHistory = chats.map(c => ({
    id: c.id, updatedAt: c.updatedAt,
    title: completed(c.messages)[0]?.content.slice(0, 64) ?? (c.messages.length > 1 ? 'Chat de la sesión' : 'Nuevo chat'),
  }));

  return { aiIdentity, chatMessages, setChatMessages, getChatHistory, open, deleteChat,
    historyEnabled, setHistoryEnabled, chatHistory, historyError };
}
