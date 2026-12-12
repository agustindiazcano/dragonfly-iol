'use client';

import React from 'react';
import { usePathname } from 'next/navigation';
import { History, Maximize2, MessageSquareCode } from 'lucide-react';
import { EvaButton } from '@/components/evangelion/EvaUI';
import { TerminalProvider, useTerminal } from '@/context/TerminalContext';
import { AuthProvider, useAuth } from '@/context/AuthContext';
import { AuthGate } from '@/components/auth/AuthGate';
import { MonitorSync } from '@/components/terminal/MonitorSync';
import { useIol } from '@/lib/account';
import { fmt, money } from '@/lib/format';
import { AgentDrawer } from '@/components/terminal/AgentDrawer';
import { Header } from '@/components/terminal/Header';
import { Modals } from '@/components/terminal/Modals';
import { TickerTape } from '@/components/terminal/TickerTape';

function SequoiaWallpaper() {
  return (
    <div
      aria-hidden="true"
      className="bg-noise pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-gradient-to-br from-[#070b14] via-[#0c1428] to-[#110c24]"
    >
      {/* Ambient CSS Aurora Blobs (zero WebGL overhead) */}
      <div className="aurora-blob absolute -top-28 -right-24 w-[520px] h-[520px] rounded-full bg-[#38bdf8]/[0.12] blur-[115px]" />
      <div
        className="aurora-blob absolute -bottom-32 -left-24 w-[560px] h-[560px] rounded-full bg-[#a855f7]/[0.11] blur-[120px]"
        style={{ animationDelay: '-8s' }}
      />
      <div
        className="aurora-blob absolute top-1/3 left-1/2 -translate-x-1/2 w-[420px] h-[420px] rounded-full bg-[#34d399]/[0.06] blur-[125px]"
        style={{ animationDelay: '-14s' }}
      />
      <div className="bg-dot-pattern absolute inset-0 opacity-70" />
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
  const { isAgentOpen, openAgent, isEvangelionMode } = useTerminal();
  if (isAgentOpen) return null;

  if (isEvangelionMode) {
    return (
      <div className="fixed right-4 bottom-5 z-25">
        <EvaButton
          type="button"
          variant="primary"
          onClick={openAgent}
          className="inline-flex items-center gap-2 px-4 py-2.5 shadow-[0_0_16px_rgba(240,135,36,0.5)]"
        >
          <span className="w-2 h-2 bg-[#060405] eu-blink" />
          <MessageSquareCode className="w-4 h-4" />
          <span>MAGI IA // CHAT</span>
        </EvaButton>
      </div>
    );
  }

  return (
    <div className="fixed right-4 bottom-5 z-25 border-beam-wrap shadow-[0_18px_36px_-8px_rgba(0,0,0,0.65)]">
      <button
        type="button"
        onClick={openAgent}
        title="Hablar con el Agente IA"
        className="inline-flex items-center gap-2 bg-[#16132b]/95 backdrop-blur-xl text-[#eef3fc] font-semibold px-4 py-2.5 rounded-full hover:bg-[#1e193b] active:scale-[0.97] transition cursor-pointer"
      >
        <span className="w-2 h-2 rounded-full bg-[#b8a0ff] shadow-[0_0_8px_#b8a0ff] animate-pulse" />
        <MessageSquareCode className="w-4 h-4 text-[#b8a0ff]" />
        <span className="text-[13px]">Chat Agente IA</span>
      </button>
    </div>
  );
}

function MinimizedDock() {
  const { minimizedPanels, restorePanel, isEvangelionMode } = useTerminal();
  if (minimizedPanels.length === 0) return null;

  if (isEvangelionMode) {
    return (
      <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-30 flex items-center gap-2 px-3 py-2 bg-[#0b0607] border border-[#f08724]/60 shadow-[0_0_20px_rgba(240,135,36,0.25)]">
        {minimizedPanels.map((panel) => (
          <EvaButton
            key={panel.id}
            type="button"
            variant="secondary"
            onClick={() => restorePanel(panel.id)}
            className="inline-flex items-center gap-2 px-3 py-1"
          >
            <span>RESTORE: {panel.label}</span>
          </EvaButton>
        ))}
      </div>
    );
  }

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

type SimBannerSnapshot = {
  last?: string;
  events?: unknown[];
  rules?: { fee?: number };
  pnl?: {
    AR: { total: number; percent: number; count: number };
    US: { total: number; percent: number; count: number };
  };
  confirmed?: { value: number; rate: number; time: string };
};

function SimulatedHistoryBanner() {
  const { argentina } = useTerminal();
  const sim = useIol<SimBannerSnapshot>('/api/iol/monitor', 10000);
  const d = sim.data;
  const rate = argentina.data?.exchange_rate ?? d?.confirmed?.rate;
  const simTotalArs =
    d?.pnl && rate ? d.pnl.AR.total + d.pnl.US.total * rate : d?.confirmed?.value ?? null;
  const eventsCount = d?.events?.length ?? 0;
  const fee = d?.rules?.fee ?? 0;

  return (
    <div
      role="status"
      className="mx-[2%] mt-2 px-3.5 py-2 rounded-[10px] bg-white/[0.05] border border-white/15 backdrop-blur-md flex flex-wrap items-center justify-between gap-2 text-[12px] text-[#b7c5dc]"
    >
      <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1">
        <span className="inline-flex items-center gap-1.5 font-semibold text-[#c2afff]">
          <History className="w-3.5 h-3.5 shrink-0" />
          <span>Historial simulado interno (referencia)</span>
        </span>
        {simTotalArs !== null && d?.pnl ? (
          <>
            <span className="tabular-nums">
              PnL simulado:{' '}
              <strong className={simTotalArs >= 0 ? 'text-teal-300' : 'text-rose-300'}>
                {simTotalArs >= 0 ? '+' : '−'}
                {money(Math.abs(simTotalArs), 'ARS')}
              </strong>
            </span>
            <span className="tabular-nums text-[#9baac1]">
              AR {d.pnl.AR.total >= 0 ? '+' : '−'}
              {money(Math.abs(d.pnl.AR.total), 'ARS')} ({fmt(d.pnl.AR.percent)}%) · US{' '}
              {d.pnl.US.total >= 0 ? '+' : '−'}
              {money(Math.abs(d.pnl.US.total), 'USD')} ({fmt(d.pnl.US.percent)}%)
            </span>
            <span className="text-[#9baac1]">
              {eventsCount} eventos · Comisión {fee}% · Registro local
            </span>
          </>
        ) : (
          <span className="text-[#9baac1]">Cargando historial simulado interno…</span>
        )}
      </div>
      <span className="text-[10.5px] font-semibold uppercase tracking-wide px-2 py-0.5 rounded-full bg-[#b8a0ff]/15 text-[#c2afff] border border-[#b8a0ff]/30">
        Solo Referencia · No es IOL
      </span>
    </div>
  );
}

function ShellFrame({ children }: { children: React.ReactNode }) {
  const { isEvangelionMode } = useTerminal();

  if (isEvangelionMode) {
    return (
      <div className="eu-shell eu-crt-grid eu-scanlines min-h-screen">
        <Header />
        <div className="px-3 py-1 bg-[#12090a] border-b border-[#f08724]/35 flex flex-wrap items-center justify-between gap-2 text-[10.5px] uppercase tracking-wider text-[#f08724]/85">
          <span>CENTRAL DOGMA // LCL PURITY 99.8% // UMBILICAL: CONNECTED</span>
          <span className="text-[#5ee39b]">PILOTS: IKARI · AYANAMI · SORYU // MAGI ONLINE</span>
        </div>
        <TickerTape />
        <SimulatedHistoryBanner />
        {children}
        <MinimizedDock />
        <FloatingAgentButton />
        <AgentDrawer />
        <Modals />
      </div>
    );
  }

  return (
    <>
      <SequoiaWallpaper />
      <Header />
      <TickerTape />
      <SimulatedHistoryBanner />
      {children}
      <MinimizedDock />
      <FloatingAgentButton />
      <AgentDrawer />
      <Modals />
    </>
  );
}

export function Providers({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const publicPath = pathname.replace(/\/$/, '');
  if (publicPath === '/mcp' || publicPath === '/recorrido') {
    return (
      <>
        <SequoiaWallpaper />
        {children}
      </>
    );
  }

  return (
    <AuthProvider>
      <AuthGate>
        <AuthedTerminal>{children}</AuthedTerminal>
      </AuthGate>
    </AuthProvider>
  );
}

function AuthedTerminal({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  // Al cambiar de cuenta se reinicia todo el estado de la terminal.
  return (
    <TerminalProvider key={user?.id}>
      <MonitorSync />
      <ShellFrame>{children}</ShellFrame>
    </TerminalProvider>
  );
}
