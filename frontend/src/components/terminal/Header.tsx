'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { Bot, Compass, Plug, Zap } from 'lucide-react';
import { Wieli } from '@/components/tour/Wieli';
import { EvaBadge, EvaButton, EvaCountdown, EvaStatusPlate, EvaSwitch } from '@/components/evangelion/EvaUI';
import { ShimmerButton } from '@/components/terminal/MacButtons';
import { MacToggle } from '@/components/terminal/MacToggle';
import { useAuth } from '@/context/AuthContext';
import { sendVerification } from '@/lib/auth';
import { ConnectIolButton } from '@/components/terminal/ConnectIolButton';
import { WieldLogo } from '@/components/terminal/WieldLogo';
import { useTerminal } from '@/context/TerminalContext';
import { assetPath, fmt } from '@/lib/format';

type NavSection = 'mercado' | 'cartera' | 'ordenes' | 'alertas';

export function Header() {
  const {
    activePortfolioTab,
    setActivePortfolioTab,
    openAgent,
    argentina,
    isLiveEnabled,
    setIsLiveEnabled,
    restorePanel,
    isEvangelionMode,
    toggleEvangelionMode,
    cloud,
  } = useTerminal();
  const { user, token, signOut, notice, dismissNotice } = useAuth();
  const [verifyMsg, setVerifyMsg] = React.useState('');
  const resend = () => {
    if (!token) return;
    setVerifyMsg('Enviando…');
    sendVerification(token)
      .then(() => setVerifyMsg('Email enviado. Revisá tu bandeja.'))
      .catch((e) => setVerifyMsg(e instanceof Error ? e.message : 'No se pudo enviar.'));
  };
  const account = (
    <span className="inline-flex items-center gap-2 text-[12px] text-slate-300">
      <ConnectIolButton />
      <span title={cloud.error || 'Datos guardados en tu cuenta'} className={cloud.error ? 'text-amber-300' : ''}>
        {user?.email}{cloud.error ? ' ⚠' : ''}
      </span>
      {user && !user.verified && (
        <button type="button" onClick={resend} title="Tu email todavía no está verificado"
          className="text-amber-300 underline cursor-pointer">{verifyMsg || 'Verificar email'}</button>
      )}
      {notice && <button type="button" onClick={dismissNotice} className="text-[#9cf0d8]">{notice} ✕</button>}
      <button type="button" onClick={signOut} className="underline hover:text-white cursor-pointer">Salir</button>
    </span>
  );

  const pathname = usePathname();
  const router = useRouter();
  const isTradingSystem = pathname === '/trading-system';

  const [activeNav, setActiveNav] = useState<NavSection>('mercado');
  const pendingScrollRef = useRef<string | null>(null);

  // When returning from /trading-system to /, execute pending scroll after mount
  useEffect(() => {
    if (!isTradingSystem && pendingScrollRef.current) {
      const targetId = pendingScrollRef.current;
      pendingScrollRef.current = null;
      requestAnimationFrame(() => {
        setTimeout(() => {
          document.getElementById(targetId)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }, 60);
      });
    }
  }, [isTradingSystem]);

  // Keep navbar highlight in sync if portfolio tab is changed from elsewhere
  useEffect(() => {
    if (isTradingSystem) return;
    if (activeNav !== 'mercado') {
      if (activePortfolioTab === 0) setActiveNav('cartera');
      else if (activePortfolioTab === 1) setActiveNav('ordenes');
      else if (activePortfolioTab === 2) setActiveNav('alertas');
    }
  }, [activePortfolioTab, activeNav, isTradingSystem]);

  const navigateAndScroll = (section: NavSection, targetId: string, panelKey: string) => {
    setActiveNav(section);
    restorePanel(panelKey);

    if (isTradingSystem) {
      pendingScrollRef.current = targetId;
      router.push('/');
      return;
    }

    requestAnimationFrame(() => {
      document.getElementById(targetId)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    });
  };

  const goPortfolioTab = (section: Exclude<NavSection, 'mercado'>, tab: 0 | 1 | 2) => {
    setActivePortfolioTab(tab);
    navigateAndScroll(section, 'portfolio', 'portfolio');
  };

  const navBtnClass = (section: NavSection) => {
    const isActive = !isTradingSystem && activeNav === section;
    return `px-2.5 py-1.5 rounded-[7px] text-[13px] transition-colors cursor-pointer ${
      isActive
        ? 'text-white bg-white/15 font-medium shadow-[inset_0_1px_0_rgba(255,255,255,0.18)]'
        : 'text-white/70 hover:text-white hover:bg-white/10'
    }`;
  };

  if (isEvangelionMode) {
    return (
      <header className="sticky top-0 z-20 bg-[#0b0607] border-b border-[#f08724]/60">
        <div className="h-1.5 eu-hazard" />
        <div className="flex flex-wrap items-center gap-3 px-[2%] py-2">
          <Link href="/" onClick={() => setActiveNav('mercado')} className="flex items-center gap-2">
            <WieldLogo eva size={26} />
            <EvaStatusPlate status="NOMINAL" label="NERV HQ // TOKYO-3" />
            <strong className="eu-telop text-[22px] font-bold text-[#f08724] tracking-wider">
              WIELD <span className="text-[#4c96ff] text-[11px]">PATTERN: BLUE</span>
            </strong>
            <span aria-hidden="true" className="mx-1 h-5 w-px bg-[#f08724]/45" />
            <img
              src={assetPath('/logos/iol.svg')}
              className="w-[95px] h-auto brightness-0 invert"
              width="95"
              height="23"
              alt="IOL invertironline"
            />
          </Link>

          <div className="flex-1" />

          <nav className="flex flex-wrap items-center gap-1">
            <EvaButton
              variant={!isTradingSystem && activeNav === 'mercado' ? 'primary' : 'secondary'}
              onClick={() => navigateAndScroll('mercado', 'center', 'chart')}
            >
              Mercado
            </EvaButton>
            <EvaButton
              variant={!isTradingSystem && activeNav === 'cartera' ? 'primary' : 'secondary'}
              onClick={() => goPortfolioTab('cartera', 0)}
            >
              Cartera
            </EvaButton>
            <EvaButton
              variant={!isTradingSystem && activeNav === 'ordenes' ? 'primary' : 'secondary'}
              onClick={() => goPortfolioTab('ordenes', 1)}
            >
              Operaciones
            </EvaButton>
            <EvaButton
              variant={!isTradingSystem && activeNav === 'alertas' ? 'primary' : 'secondary'}
              onClick={() => goPortfolioTab('alertas', 2)}
            >
              Alertas
            </EvaButton>
            <Link
              href={isTradingSystem ? '/' : '/trading-system'}
              className="eu-btn px-3 py-1.5 text-[12px] inline-flex items-center gap-1.5"
              data-variant={isTradingSystem ? 'nominal' : 'secondary'}
            >
              <Bot className="w-3.5 h-3.5" />
              <span>Trading System</span>
            </Link>
            <Link href="/recorrido" className="eu-btn px-3 py-1.5 text-[12px] inline-flex items-center gap-1.5" data-variant="secondary">
              <Compass className="w-3.5 h-3.5" />
              <span>Recorrido</span>
            </Link>
          </nav>

          <div className="flex-1 hidden md:block" />

          <div className="flex items-center gap-2 ml-auto sm:ml-0">
            <div className="hidden xl:block">
              <EvaCountdown />
            </div>
            <EvaBadge tone="blue" className="hidden lg:inline-flex">
              EVA-01 SYNC 94.2%
            </EvaBadge>
            <EvaBadge tone="amber" className="hidden lg:inline-flex">
              TC {argentina.data?.exchange_rate ? fmt(argentina.data.exchange_rate) : '—'}
            </EvaBadge>
            <EvaSwitch
              checked={isLiveEnabled}
              onChange={setIsLiveEnabled}
              label={isLiveEnabled ? 'SYNC' : 'HALT'}
            />
            <EvaButton
              type="button"
              variant="emergency"
              onClick={toggleEvangelionMode}
              className="inline-flex items-center gap-1"
            >
              <Zap className="w-3.5 h-3.5" />
              <span>Modo Evangelion: ON</span>
            </EvaButton>
            {account}
            <EvaButton type="button" variant="primary" onClick={openAgent}>
              MAGI IA
            </EvaButton>
          </div>
        </div>
      </header>
    );
  }

  return (
    <header className="macos-glass-bar sticky top-0 z-20 flex flex-wrap items-center gap-2 sm:gap-[18px] px-[2%] py-2.5">
      <div className="flex items-center gap-3">
        <Link
          href="/"
          onClick={() => setActiveNav('mercado')}
          className="flex items-center gap-2 text-left"
        >
          <WieldLogo size={28} />
          <strong className="text-[19px] tracking-[-0.03em] font-bold text-white/95">
            Wield
          </strong>
          <span aria-hidden="true" className="mx-1 h-6 w-px bg-white/20" />
          <img src={assetPath('/logos/iol.svg')} className="w-[105px] h-auto brightness-0 invert" width="105" height="25" alt="IOL invertironline" />
        </Link>
      </div>

      <div className="flex-1" />

      <nav className="flex items-center gap-1 bg-white/[0.05] border border-white/10 p-1 rounded-[10px]">
        <button
          type="button"
          onClick={() => navigateAndScroll('mercado', 'center', 'chart')}
          className={navBtnClass('mercado')}
        >
          Mercado
        </button>
        <button
          type="button"
          onClick={() => goPortfolioTab('cartera', 0)}
          className={navBtnClass('cartera')}
        >
          Cartera
        </button>
        <button
          type="button"
          onClick={() => goPortfolioTab('ordenes', 1)}
          className={navBtnClass('ordenes')}
        >
          Operaciones
        </button>
        <button
          type="button"
          onClick={() => goPortfolioTab('alertas', 2)}
          className={navBtnClass('alertas')}
        >
          Alertas
        </button>
        <Link
          href={isTradingSystem ? '/' : '/trading-system'}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[7px] text-[13px] font-semibold transition ${
            isTradingSystem
              ? 'bg-[#42dfb1] text-[#081822] shadow-[0_2px_10px_rgba(66,223,177,0.35)]'
              : 'text-[#42dfb1] hover:bg-[#42dfb1]/15'
          }`}
        >
          <Bot className="w-3.5 h-3.5" />
          <span>Trading System</span>
        </Link>
        <Link
          href="/mcp"
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[7px] text-[13px] font-semibold text-[#8ee0ff] hover:bg-[#5AC8FA]/15 transition"
        >
          <Plug className="w-3.5 h-3.5" />
          <span>MCP</span>
        </Link>
        <Link
          href="/recorrido"
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[7px] text-[13px] font-semibold text-[#c2afff] hover:bg-[#b8a0ff]/15 transition"
        >
          <Compass className="w-3.5 h-3.5" />
          <span>Recorrido</span>
        </Link>
      </nav>

      <div className="flex-1 hidden md:block" />

      <div className="flex items-center gap-3 ml-auto sm:ml-0">
        <small className="hidden lg:inline text-[12px] text-white/60 tabular-nums">
          Cambio IOL {argentina.data?.exchange_rate ? fmt(argentina.data.exchange_rate) : '—'}
        </small>
        <div
          title="Actualización periódica de cotizaciones"
          className="flex items-center gap-2"
        >
          <MacToggle
            checked={isLiveEnabled}
            onChange={setIsLiveEnabled}
            label={isLiveEnabled ? (process.env.NEXT_PUBLIC_BASE_PATH ? 'Demo · 30 s' : 'IOL · 30 s') : 'Pausado'}
            accentColor="#42dfb1"
          />
        </div>
        <ShimmerButton
          type="button"
          variant="agent"
          onClick={openAgent}
          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 !rounded-full text-[12.5px]"
        >
          <Wieli size={22} animated={false} />
          <span>Agente</span>
        </ShimmerButton>
        <button
          type="button"
          onClick={toggleEvangelionMode}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[12px] font-semibold border border-[#f08724]/50 bg-[#f08724]/15 text-[#f08724] hover:bg-[#f08724] hover:text-[#060405] transition cursor-pointer"
        >
          <Zap className="w-3.5 h-3.5" />
          <span>Modo Evangelion</span>
        </button>
        {account}
      </div>
    </header>
  );
}
