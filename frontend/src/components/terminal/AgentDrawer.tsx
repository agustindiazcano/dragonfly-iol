'use client';
import { Proposal } from './PaperPanel';
import { Monitor } from './Monitor';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft, CircleHelp, History, Plus, ShieldCheck, Square, Trash2, X } from 'lucide-react';
import { Wieli } from '@/components/tour/Wieli';
import { useTerminal } from '@/context/TerminalContext';
import { fetchAiStatus, type VoiceName } from '@/lib/aiClient';
import { useGeminiVoice } from '@/lib/useGeminiVoice';
import { AgentGuide } from './AgentGuide';
import { ChatMessageBubble } from './ChatMessageBubble';
import { VoiceControls, type VoiceOption } from './VoiceControls';

const DEFAULT_VOICES: VoiceOption[] = ['Aoede', 'Kore', 'Puck', 'Charon', 'Fenrir', 'Zephyr'];

export function AgentDrawer() {
  const {
    isAgentOpen,
    closeAgent,
    chatMessages,
    isChatStreaming,
    sendChatMessage, pendingAction, resolveAction,
    cancelChatMessage,
    clearChatSession,
    chatHistory,
    selectChat,
    deleteChat,
    historyEnabled,
    setHistoryEnabled,
    getChatHistory,
    appendVoiceTranscript,
    aiSessionId,
    aiUserId,
    portfolioAuthorized,
    setPortfolioAuthorized,
    selectedAsset,
  } = useTerminal();

  const [showHistory, setShowHistory] = useState(false);
  const [showGuide, setShowGuide] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [input, setInput] = useState('');
  const [selectedVoice, setSelectedVoice] = useState<VoiceOption>('Aoede');
  const [availableVoices, setAvailableVoices] = useState<VoiceOption[]>(DEFAULT_VOICES);
  const [modelLabel, setModelLabel] = useState<string>('Gemini IA · Texto y Voz');
  const voiceToolsRef = useRef<string[]>([]);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!isAgentOpen) return;
    let active = true;
    void fetchAiStatus()
      .then((status) => {
        if (!active || !status) return;
        if (status.voices && status.voices.length > 0) {
          setAvailableVoices(status.voices as VoiceOption[]);
        }
        const chatName = status.chatModel?.split('/').pop() ?? 'Gemini';
        setModelLabel(`${chatName} · Texto y Voz`);
      })
      .catch(() => {
        // Keep default label if status endpoint is unavailable
      });
    return () => {
      active = false;
    };
  }, [isAgentOpen]);

  const handleUserTranscript = useCallback(
    (text: string, final: boolean) => {
      if (final && text.trim()) {
        appendVoiceTranscript('user', text);
      }
    },
    [appendVoiceTranscript]
  );

  const handleAssistantTranscript = useCallback(
    (text: string, final: boolean) => {
      if (final && text.trim()) {
        appendVoiceTranscript('assistant', text, voiceToolsRef.current);
        voiceToolsRef.current = [];
      }
    },
    [appendVoiceTranscript]
  );

  const handleVoiceToolCall = useCallback((toolName: string) => {
    if (!voiceToolsRef.current.includes(toolName)) {
      voiceToolsRef.current = [...voiceToolsRef.current, toolName];
    }
  }, []);

  const voice = useGeminiVoice({
    sessionId: aiSessionId,
    getChatHistory,
    userId: aiUserId,
    selectedSymbol: selectedAsset.symbol,
    portfolioAuthorized,
    voice: selectedVoice as VoiceName,
    onUserTranscript: handleUserTranscript,
    onAssistantTranscript: handleAssistantTranscript,
    onToolCall: handleVoiceToolCall,
  });

  const stopVoice = useCallback(() => {
    voice.stopVoice();
    voiceToolsRef.current = [];
  }, [voice.stopVoice]);

  const handleClose = useCallback(() => {
    stopVoice();
    if (isChatStreaming) cancelChatMessage();
    setShowHistory(false);
    setDeleting(null);
    closeAgent();
  }, [stopVoice, isChatStreaming, cancelChatMessage, closeAgent]);

  useEffect(() => {
    if (!isAgentOpen) stopVoice();
    else if (!showHistory) inputRef.current?.focus();
  }, [isAgentOpen, showHistory, aiSessionId, stopVoice]);

  useEffect(() => {
    // En un chat nuevo se deja la guía de uso visible desde arriba.
    if (chatMessages.length <= 1 && !voice.liveInputTranscript && !voice.liveOutputTranscript) return;
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [chatMessages, voice.liveInputTranscript, voice.liveOutputTranscript, isAgentOpen, showHistory]);

  useEffect(() => {
    if (!isAgentOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (deleting) setDeleting(null);
      else if (showHistory) setShowHistory(false);
      else handleClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [deleting, handleClose, isAgentOpen, showHistory]);

  if (!isAgentOpen) return null;

  const suggestions = [
    { label: 'Revisar IOL', prompt: 'Verificá mi conexión con IOL y decime qué puedo hacer' },
    { label: 'Mi saldo', prompt: '¿Cuál es mi saldo?' },
    { label: 'Operaciones abiertas', prompt: '¿Tengo operaciones abiertas?' },
    { label: 'Cómo usar MCP', prompt: '¿Cómo uso el MCP de Wiel?' },
    { label: 'Simulador', prompt: '¿Cómo uso el simulador desde el chat?' },
    { label: `Analizá ${selectedAsset.symbol}`, prompt: `Analizá ${selectedAsset.symbol} con indicadores técnicos y régimen` },
    { label: 'Top volumen', prompt: 'Mostrame el ranking Top 10 por volumen' },
    { label: 'Betas y régimen', prompt: `¿Cómo están los betas y el régimen de mercado de ${selectedAsset.symbol}?` },
    ...(process.env.NEXT_PUBLIC_BASE_PATH ? [] : [{ label: 'Mi cartera IOL', prompt: 'Consultá la composición de mi cartera IOL' }]),
  ];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || isChatStreaming) return;
    stopVoice();
    sendChatMessage(input);
    setInput('');
  };

  const changeChat = (id?: string) => {
    stopVoice();
    if (id !== aiSessionId) {
      if (isChatStreaming) cancelChatMessage();
      setInput('');
      if (id) selectChat(id);
      else clearChatSession();
    }
    setDeleting(null);
    setShowHistory(false);
  };

  const removeChat = (id: string) => {
    stopVoice();
    if (id === aiSessionId) {
      if (isChatStreaming) cancelChatMessage();
      setInput('');
    }
    deleteChat(id);
    setDeleting(null);
  };

  return (
    <aside
      aria-label="Agente Wiel"
      className="fixed! right-0 sm:right-4 top-0 w-full sm:w-[400px] h-dvh rounded-none! overflow-hidden macos-glass bg-[#0b1020]/[0.97]! border-[#b8a0ff]/35 px-3 pt-[max(10px,env(safe-area-inset-top))] pb-[max(10px,env(safe-area-inset-bottom))] flex flex-col z-[100] shadow-[0_24px_60px_-10px_rgba(0,0,0,0.8)]"
    >
      <div className="flex items-center gap-2">
        <h3 className="flex-1 min-w-0 truncate text-[16px] font-semibold m-0 text-[#c2afff]">
          <Wieli size={26} className="inline-block align-middle mr-1.5 -mt-1" />
          {showHistory ? 'Historial' : 'Wiel'}
        </h3>
        <button
          type="button"
          onClick={() => {
            stopVoice();
            setDeleting(null);
            setShowHistory(!showHistory);
          }}
          aria-expanded={showHistory}
          className="macos-btn inline-flex items-center gap-1 px-2 py-1.5 text-[12px] cursor-pointer"
        >
          {showHistory ? <ArrowLeft className="w-3.5 h-3.5" /> : <History className="w-3.5 h-3.5" />}
          {showHistory ? 'Volver' : 'Historial'}
        </button>
        <button
          type="button"
          data-tour="agent-guide"
          onClick={() => setShowGuide((v) => !v)}
          aria-expanded={showGuide}
          aria-label="Cómo usar el agente"
          title="Cómo usar el agente"
          className="macos-btn px-2 py-2 cursor-pointer"
        >
          <CircleHelp className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={() => changeChat()}
          className="macos-btn inline-flex items-center gap-1 px-2 py-1.5 text-[12px] cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" />
          Nuevo<span className="hidden min-[370px]:inline">chat</span>
        </button>
        <button
          type="button"
          onClick={handleClose}
          data-tour="agent-close"
          aria-label="Cerrar agente"
          className="macos-btn px-2 py-2 cursor-pointer"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      {showHistory ? (
        <section aria-label="Historial de chats" className="mt-4 flex flex-col min-h-0 gap-3">
          <div className="rounded-xl border border-white/10 bg-white/[0.04] p-3">
            <label className="flex gap-2 items-center cursor-pointer text-sm font-medium">
              <input type="checkbox" checked={historyEnabled} className="accent-[#b8a0ff]"
                onChange={(event) => setHistoryEnabled(event.target.checked)} />
              Guardar chats en este navegador
            </label>
            <p className="mt-1.5 text-xs text-[#afbdd1]">
              {historyEnabled
                ? 'Al desactivar, se borran las copias guardadas. Los chats quedan abiertos en esta pestaña.'
                : 'Los chats duran hasta que recargues o cierres esta pestaña.'}
            </p>
            <p className="mt-1 text-xs text-[#afbdd1]">
              Hasta 20 chats de 80 mensajes. Se excluyen las consultas privadas de cartera y las acciones locales.
            </p>
          </div>
          <ul className="m-0 p-0 overflow-y-auto space-y-1">
            {chatHistory.length === 0 && <li className="p-3 text-sm text-[#afbdd1]">Todavía no hay conversaciones.</li>}
            {chatHistory.map((chat) => (
              <li key={chat.id} className={`flex items-center gap-1 rounded-lg p-1 ${chat.id === aiSessionId ? 'bg-[#b8a0ff]/15' : 'hover:bg-white/[0.05]'}`}>
                {deleting === chat.id ? (
                  <div className="w-full px-2 py-1 text-sm">
                    <p className="break-words">¿Borrar «{chat.title}»?</p>
                    <div className="mt-2 flex justify-end gap-2">
                      <button type="button" className="macos-btn px-2 py-1" onClick={() => setDeleting(null)}>Cancelar</button>
                      <button type="button" className="rounded-lg px-2 py-1 bg-rose-400/20 text-rose-200"
                        onClick={() => removeChat(chat.id)}>Borrar chat</button>
                    </div>
                  </div>
                ) : (
                  <>
                    <button type="button" aria-current={chat.id === aiSessionId ? 'true' : undefined}
                      onClick={() => changeChat(chat.id)} className="flex-1 min-w-0 p-2 text-left">
                      <span className="block truncate text-sm font-medium">{chat.title}</span>
                      <span className="block text-xs text-[#afbdd1]">
                        {chat.id === aiSessionId && 'Actual · '}
                        {new Date(chat.updatedAt).toLocaleString('es-AR', {dateStyle: 'short', timeStyle: 'short'})}
                      </span>
                    </button>
                    <button type="button" className="p-2.5 rounded-lg text-[#afbdd1] hover:bg-rose-400/15 hover:text-rose-200"
                      aria-label={`Borrar ${chat.title}`} onClick={() => setDeleting(chat.id)}>
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>
      ) : (
      <>
      <div className="flex items-center justify-between gap-2 my-1.5">
        <span className="text-[12px] text-[#9baac1] truncate">{modelLabel} · IOL solo lectura</span>
        {!process.env.NEXT_PUBLIC_BASE_PATH && <label
          className="shrink-0 inline-flex items-center gap-1.5 text-[11.5px] text-[#afbdd1] cursor-pointer select-none"
          title="Autoriza explícitamente consultas de solo lectura a tu cartera IOL en esta sesión local"
        >
          <input
            type="checkbox"
            checked={portfolioAuthorized}
            onChange={(e) => { stopVoice(); setPortfolioAuthorized(e.target.checked); }}
            className="accent-[#b8a0ff] cursor-pointer"
          />
          <ShieldCheck className="w-3.5 h-3.5 text-[#42dfb1]" />
          <span>Cartera IOL</span>
        </label>}
      </div>

      <div className="mb-2 shrink-0" data-tour="agent-voice">
        <VoiceControls
          startDisabled={isChatStreaming}
          state={voice.state}
          isConnected={voice.isConnected}
          isMuted={voice.isMuted}
          inputLevel={voice.inputLevel}
          outputLevel={voice.outputLevel}
          selectedVoice={selectedVoice}
          availableVoices={availableVoices}
          error={voice.error}
          onStart={() => {
            void voice.startVoice();
          }}
          onStop={stopVoice}
          onToggleMute={voice.toggleMute}
          onInterrupt={voice.interruptAssistant}
          onSelectVoice={setSelectedVoice}
        />
      </div>

      <div aria-label="Mensajes del agente" role="log" className="min-h-0 flex-1 overflow-y-auto overscroll-contain space-y-2.5 pr-1">
        {(showGuide || chatMessages.length <= 1) && <AgentGuide onClose={showGuide ? () => setShowGuide(false) : undefined} />}
        {chatMessages.map((msg) => (
          <ChatMessageBubble
            key={msg.id}
            role={msg.role}
            content={msg.content}
            modality={msg.modality}
            toolsUsed={msg.toolsUsed}
            isStreaming={msg.isStreaming}
            isError={msg.isError}
          />
        ))}
        {voice.liveInputTranscript && (
          <ChatMessageBubble role="user" modality="voice" content={voice.liveInputTranscript} />
        )}
        {voice.liveOutputTranscript && (
          <ChatMessageBubble role="assistant" modality="voice" content={voice.liveOutputTranscript} isStreaming />
        )}
        {pendingAction && <div className="flex gap-2 p-2">
          <button type="button" className="rounded bg-emerald-800 p-2" onClick={() => resolveAction(true)}>Confirmar simulación o ajuste</button>
          <button type="button" className="rounded bg-slate-700 p-2" onClick={() => resolveAction(false)}>Cancelar</button>
        </div>}
        <Monitor chat />
        <Proposal />
        <div ref={bottomRef} />
      </div>

      <div className="flex shrink-0 gap-1 my-1 overflow-x-auto [scrollbar-width:thin] max-[480px]:[scrollbar-width:none] [@media(max-height:480px)]:hidden">
        {suggestions.map((item) => (
          <button
            key={item.label}
            type="button"
            disabled={isChatStreaming}
            onClick={() => { stopVoice(); sendChatMessage(item.prompt); }}
            className="shrink-0 whitespace-nowrap text-[12.5px] px-2 py-1.5 rounded-[7px] bg-transparent border border-transparent text-[#afbdd1] hover:text-white hover:bg-[#24314b] disabled:opacity-45 transition cursor-pointer"
          >
            {item.label}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="flex items-center gap-[9px]">
        <input
          ref={inputRef}
          data-tour="agent-input"
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Escribí tu consulta…"
          autoComplete="off"
          className="flex-1 min-w-0 macos-inset p-2 text-white/95 placeholder:text-white/40"
        />
        {isChatStreaming ? (
          <button
            type="button"
            onClick={cancelChatMessage}
            className="bg-[#ff768c]/20 border border-[#ff768c]/45 text-[#ff9bab] font-semibold px-3 py-2.5 rounded-[7px] inline-flex items-center gap-1.5 hover:bg-[#ff768c]/30 transition cursor-pointer"
          >
            <Square className="w-3.5 h-3.5 fill-current" />
            <span>Parar</span>
          </button>
        ) : (
          <button
            type="submit"
            data-tour="agent-send"
            disabled={!input.trim()}
            className="bg-[#b8a0ff] text-[#140d31] font-bold px-4 py-2.5 rounded-[7px] hover:brightness-105 active:scale-[0.97] disabled:opacity-50 transition cursor-pointer"
          >
            Enviar
          </button>
        )}
      </form>
      </>
      )}
    </aside>
  );
}
