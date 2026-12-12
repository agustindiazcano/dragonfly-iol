'use client';

import React from 'react';
import { usePathname } from 'next/navigation';
import { Maximize2, MessageSquareCode } from 'lucide-react';
import { TerminalProvider, useTerminal } from '@/context/TerminalContext';
import { AgentDrawer } from '@/components/terminal/AgentDrawer';
import { Header } from '@/components/terminal/Header';
import { Modals } from '@/components/terminal/Modals';
import { TickerTape } from '@/components/terminal/TickerTape';

function SequoiaWallpaper() {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-gradient-to-br from-[#070b1a] via-[#0d1936] to-[#130e2c]"
    >
      <svg
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMid slice"
        className="w-full h-full opacity-80"
        xmlns="http://www.w3.org/2000/svg"
      >
        <defs>
          <radialGradient id="seq1" cx="74%" cy="24%" r="55%">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.34" />
            <stop offset="55%" stopColor="#3b82f6" stopOpacity="0.14" />
            <stop offset="100%" stopColor="#070b1a" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="seq2" cx="24%" cy="72%" r="55%">
            <stop offset="0%" stopColor="#a855f7" stopOpacity="0.28" />
            <stop offset="50%" stopColor="#6366f1" stopOpacity="0.14" />
            <stop offset="100%" stopColor="#070b1a" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="seqSilk" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.16" />
            <stop offset="50%" stopColor="#818cf8" stopOpacity="0.14" />
            <stop offset="100%" stopColor="#e879f9" stopOpacity="0.10" />
          </linearGradient>
        </defs>
        <rect width="1440" height="900" fill="url(#seq1)" />
        <rect width="1440" height="900" fill="url(#seq2)" />
        <path
          d="M-120,640 C240,440 540,760 900,510 C1160,330 1340,430 1560,280 L1560,960 L-120,960 Z"
          fill="url(#seqSilk)"
        />
        <path
          d="M-80,430 C280,570 560,230 940,390 C1200,500 1360,250 1560,350 L1560,960 L-80,960 Z"
          fill="rgba(10, 20, 48, 0.35)"
        />
      </svg>
    </div>
  );
}

function FloatingAgentButton() {
  const { isAgentOpen, openAgent } = useTerminal();
  if (isAgentOpen) return null;

  return (
    <button
      type="button"
      onClick={openAgent}
      title="Hablar con el Agente IA"
      className="fixed right-4 bottom-5 z-25 inline-flex items-center gap-2 bg-[#b8a0ff]/90 backdrop-blur-xl text-[#140d31] font-bold px-4 py-3 rounded-full border border-white/30 shadow-[0_18px_36px_-8px_rgba(0,0,0,0.55),inset_0_1px_0_rgba(255,255,255,0.45)] hover:brightness-105 active:scale-[0.97] transition cursor-pointer"
    >
      <MessageSquareCode className="w-4 h-4" />
      <span>Chat Agente IA</span>
    </button>
  );
}

function MinimizedDock() {
  const { minimizedPanels, restorePanel } = useTerminal();
  if (minimizedPanels.length === 0) return null;

  return (
    <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-30 flex items-center gap-2 px-3 py-2 rounded-[20px] bg-[rgba(28,32,44,0.72)] backdrop-blur-2xl border border-white/20 shadow-[0_24px_48px_-12px_rgba(0,0,0,0.6),inset_0_1px_0_rgba(255,255,255,0.28)]">
      {minimizedPanels.map((panel) => (
        <button
          key={panel.id}
          type="button"
          onClick={() => restorePanel(panel.id)}
          title={`Restaurar ${panel.label}`}
          className="inline-flex items-center gap-2 px-3 py-1.5 rounded-[12px] bg-white/10 hover:bg-white/20 border border-white/15 text-[12.5px] font-medium text-white transition-transform hover:-translate-y-1 active:scale-95 cursor-pointer"
        >
          <span className="w-2.5 h-2.5 rounded-full bg-[#28C840] border border-[#1AAB29]" />
          <span>{panel.label}</span>
          <Maximize2 className="w-3 h-3 text-white/60" />
        </button>
      ))}
    </div>
  );
}

export function Providers({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (pathname === '/mcp') {
    return (
      <>
        <SequoiaWallpaper />
        {children}
      </>
    );
  }

  return (
    <TerminalProvider>
      <SequoiaWallpaper />
      <Header />
      <TickerTape />
      {children}
      <MinimizedDock />
      <FloatingAgentButton />
      <AgentDrawer />
      <Modals />
    </TerminalProvider>
  );
}
