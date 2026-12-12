'use client';
import { Monitor } from './Monitor';

import React, { useEffect, useRef, useState } from 'react';
import { Proposal } from './PaperPanel';
import { Sparkles, X } from 'lucide-react';
import { EvaButton, EvaStatusPlate } from '@/components/evangelion/EvaUI';
import { ShimmerButton } from '@/components/terminal/MacButtons';
import { useTerminal } from '@/context/TerminalContext';

export function AgentDrawer() {
  const { isAgentOpen, closeAgent, chatMessages, sendChatMessage, selectedAsset, isEvangelionMode } = useTerminal();
  const [input, setInput] = useState('');
  const inputRef = useRef<HTMLInputElement | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (isAgentOpen) {
      inputRef.current?.focus();
    }
  }, [isAgentOpen]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [chatMessages, isAgentOpen]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isAgentOpen) {
        closeAgent();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [closeAgent, isAgentOpen]);

  if (!isAgentOpen) return null;

  const suggestions = [
    { label: 'Resumí el activo', prompt: `Resumí ${selectedAsset.symbol}` },
    { label: 'Mi saldo', prompt: 'Mi saldo' },
    { label: 'Comparar', prompt: 'Comparar' },
    { label: 'Órdenes', prompt: 'Órdenes' },
  ];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim()) return;
    sendChatMessage(input);
    setInput('');
  };

  if (isEvangelionMode) {
    return (
      <aside
        aria-label="MAGI IA"
        className="fixed right-3 top-3 bottom-3 w-[min(398px,95vw)] eu-card flex flex-col z-30 shadow-[0_0_0_100vw_rgba(6,4,5,0.8)]"
      >
        <div className="eu-card-head px-3 py-2 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <EvaStatusPlate status="NOMINAL" label="MAGI 1·2·3" />
            <h3 className="eu-telop text-[15px] font-bold text-[#f08724] m-0">
              SEELE // MELCHIOR · IA
            </h3>
          </div>
          <EvaButton variant="emergency" onClick={closeAgent}>CERRAR</EvaButton>
        </div>
        <div className="p-3 flex-1 flex flex-col min-h-0">
          <div className="flex-1 overflow-y-auto space-y-2 pr-1 text-[12px]">
            {chatMessages.map((msg) => (
              <p
                key={msg.id}
                className={`p-2.5 border whitespace-pre-line m-0 ${
                  msg.role === 'user'
                    ? 'border-[#5ee39b]/60 bg-[#5ee39b]/10 ml-6 text-[#5ee39b]'
                    : 'border-[#f08724]/45 bg-[#060405] text-[#f4e8dc]'
                }`}
              >
                {msg.content}
              </p>
            ))}
            <div ref={bottomRef} />
          </div>
          <div className="flex flex-wrap gap-1 my-2">
            {[
              { label: 'RESUMIR', prompt: `Resumí ${selectedAsset.symbol}` },
              { label: 'SALDO', prompt: 'Mi saldo' },
              { label: 'COMPARAR', prompt: 'Comparar' },
              { label: 'ÓRDENES', prompt: 'Órdenes' },
            ].map((item) => (
              <EvaButton key={item.label} onClick={() => sendChatMessage(item.prompt)} className="flex-1">
                {item.label}
              </EvaButton>
            ))}
          </div>
          <form onSubmit={handleSubmit} className="flex gap-1.5">
            <input
              ref={inputRef}
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="CONSULTA MAGI..."
              className="flex-1 bg-[#060405] border border-[#f08724]/50 px-2.5 py-2 text-[12px] text-[#f4e8dc] focus:outline-none focus:border-[#f08724]"
            />
            <EvaButton type="submit" variant="primary">ENVIAR</EvaButton>
          </form>
        </div>
      </aside>
    );
  }

  return (
    <aside
      aria-label="Agente Wield"
      className="fixed right-3 top-3 bottom-3 w-[min(398px,95vw)] macos-glass border-[#b8a0ff]/35 p-[15px] flex flex-col z-30 shadow-[0_0_0_100vw_#02071477]"
    >
      <div className="flex items-center gap-2">
        <h3 className="text-[16px] font-semibold m-0 text-[#c2afff] inline-flex items-center gap-1.5">
          <Sparkles className="w-4 h-4" />
          <span>Agente Wield</span>
        </h3>
        <div className="flex-1" />
        <button
          type="button"
          onClick={closeAgent}
          className="macos-btn inline-flex items-center gap-1 px-2.5 py-1.5 text-[12.5px] cursor-pointer"
        >
          <span>Cerrar</span>
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      <label className="block text-[13px] text-[#9baac1] mt-3 mb-2">
        Consultas locales sobre datos de IOL
      </label>

      <div className="flex-1 overflow-y-auto space-y-2.5 pr-1">
        {chatMessages.map((msg) => (
          <p
            key={msg.id}
            className={`leading-[1.55] p-[14px] rounded-[12px] whitespace-pre-line m-0 ${
              msg.role === 'user'
                ? 'bg-[#b8a0ff]/25 border border-[#b8a0ff]/35 ml-[35px]'
                : 'bg-white/[0.06] border border-white/10'
            }`}
          >
            {msg.content}
          </p>
        ))}
        <Monitor chat />
        <Proposal />
        <div ref={bottomRef} />
      </div>

      <div className="flex flex-wrap gap-1 my-[11px]">
        {suggestions.map((item) => (
          <button
            key={item.label}
            type="button"
            onClick={() => sendChatMessage(item.prompt)}
            className="flex-auto text-[12.5px] px-2.5 py-1.5 rounded-full bg-white/[0.04] border border-white/10 text-white/75 hover:text-white hover:border-[#b8a0ff]/50 hover:bg-[#b8a0ff]/10 transition cursor-pointer"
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
        <ShimmerButton
          type="submit"
          variant="agent"
          className="px-4 py-2.5 !rounded-[10px]"
        >
          Enviar
        </ShimmerButton>
      </form>
    </aside>
  );
}
