'use client';
import { Proposal } from './PaperPanel';
import { Monitor } from './Monitor';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { RotateCcw, ShieldCheck, Sparkles, Square, X } from 'lucide-react';
import { useTerminal } from '@/context/TerminalContext';
import { fetchAiStatus, type VoiceName } from '@/lib/aiClient';
import { useGeminiVoice } from '@/lib/useGeminiVoice';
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
    appendVoiceTranscript,
    aiSessionId,
    aiUserId,
    portfolioAuthorized,
    setPortfolioAuthorized,
    selectedAsset,
  } = useTerminal();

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
    userId: aiUserId,
    selectedSymbol: selectedAsset.symbol,
    portfolioAuthorized,
    voice: selectedVoice as VoiceName,
    onUserTranscript: handleUserTranscript,
    onAssistantTranscript: handleAssistantTranscript,
    onToolCall: handleVoiceToolCall,
  });

  useEffect(() => {
    if (isAgentOpen) {
      inputRef.current?.focus();
    } else if (voice.isConnected) {
      voice.stopVoice();
    }
  }, [isAgentOpen, voice]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [chatMessages, voice.liveInputTranscript, voice.liveOutputTranscript, isAgentOpen]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isAgentOpen) {
        if (voice.isConnected) {
          voice.stopVoice();
        }
        closeAgent();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [closeAgent, isAgentOpen, voice]);

  if (!isAgentOpen) return null;

  const suggestions = [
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
    sendChatMessage(input);
    setInput('');
  };

  const handleClose = () => {
    if (voice.isConnected) {
      voice.stopVoice();
    }
    if (isChatStreaming) {
      cancelChatMessage();
    }
    closeAgent();
  };

  const handleReset = () => {
    if (voice.isConnected) {
      voice.stopVoice();
    }
    clearChatSession();
  };

  return (
    <aside
      aria-label="Agente Wield"
      className="fixed right-3 top-3 bottom-3 w-[min(410px,95vw)] macos-glass border-[#b8a0ff]/35 p-[15px] flex flex-col z-30 shadow-[0_0_0_100vw_#02071477]"
    >
      <div className="flex items-center gap-2">
        <h3 className="text-[16px] font-semibold m-0 text-[#c2afff] inline-flex items-center gap-1.5">
          <Sparkles className="w-4 h-4" />
          <span>Agente Wield</span>
        </h3>
        <div className="flex-1" />
        <button
          type="button"
          onClick={handleReset}
          title="Reiniciar conversación"
          className="macos-btn inline-flex items-center gap-1 px-2 py-1.5 text-[12px] cursor-pointer"
        >
          <RotateCcw className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={handleClose}
          className="macos-btn inline-flex items-center gap-1 px-2.5 py-1.5 text-[12.5px] cursor-pointer"
        >
          <span>Cerrar</span>
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      <div className="flex items-center justify-between gap-2 mt-2 mb-2.5">
        <span className="text-[12px] text-[#9baac1] truncate">{modelLabel} · IOL solo lectura</span>
        {!process.env.NEXT_PUBLIC_BASE_PATH && <label
          className="inline-flex items-center gap-1.5 text-[11.5px] text-[#afbdd1] cursor-pointer select-none"
          title="Autoriza explícitamente consultas de solo lectura a tu cartera IOL en esta sesión local"
        >
          <input
            type="checkbox"
            checked={portfolioAuthorized}
            onChange={(e) => setPortfolioAuthorized(e.target.checked)}
            className="accent-[#b8a0ff] cursor-pointer"
          />
          <ShieldCheck className="w-3.5 h-3.5 text-[#42dfb1]" />
          <span>Cartera IOL</span>
        </label>}
      </div>

      <div className="mb-2.5">
        <VoiceControls
          state={voice.state}
          isConnected={voice.isConnected}
          isMuted={voice.isMuted}
          inputLevel={voice.inputLevel}
          outputLevel={voice.outputLevel}
          selectedVoice={selectedVoice}
          availableVoices={availableVoices}
          liveInputTranscript={voice.liveInputTranscript}
          liveOutputTranscript={voice.liveOutputTranscript}
          error={voice.error}
          onStart={() => {
            void voice.startVoice();
          }}
          onStop={voice.stopVoice}
          onToggleMute={voice.toggleMute}
          onInterrupt={voice.interruptAssistant}
          onSelectVoice={setSelectedVoice}
        />
      </div>

      <div className="flex-1 overflow-y-auto space-y-2.5 pr-1">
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
        {pendingAction && <div className="flex gap-2 p-2">
          <button type="button" className="rounded bg-emerald-800 p-2" onClick={() => resolveAction(true)}>Confirmar simulación o ajuste</button>
          <button type="button" className="rounded bg-slate-700 p-2" onClick={() => resolveAction(false)}>Cancelar</button>
        </div>}
        <Monitor chat />
        <Proposal />
        <div ref={bottomRef} />
      </div>

      <div className="flex flex-wrap gap-1 my-[10px]">
        {suggestions.map((item) => (
          <button
            key={item.label}
            type="button"
            disabled={isChatStreaming}
            onClick={() => sendChatMessage(item.prompt)}
            className="flex-auto text-[12.5px] px-2 py-1.5 rounded-[7px] bg-transparent border border-transparent text-[#afbdd1] hover:text-white hover:bg-[#24314b] disabled:opacity-45 transition cursor-pointer"
          >
            {item.label}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="flex items-center gap-[9px]">
        <input
          ref={inputRef}
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Escribí tu consulta…"
          autoComplete="off"
          className="flex-1 min-w-0 macos-inset p-[11px] text-white/95 placeholder:text-white/40"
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
            disabled={!input.trim()}
            className="bg-[#b8a0ff] text-[#140d31] font-bold px-4 py-2.5 rounded-[7px] hover:brightness-105 active:scale-[0.97] disabled:opacity-50 transition cursor-pointer"
          >
            Enviar
          </button>
        )}
      </form>
    </aside>
  );
}
