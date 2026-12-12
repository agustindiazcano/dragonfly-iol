'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { Bot, Sparkles, Zap } from 'lucide-react';
import { EvaBadge, EvaButton, EvaCountdown, EvaStatusPlate, EvaSwitch } from '@/components/evangelion/EvaUI';
import { ShimmerButton } from '@/components/terminal/MacButtons';
import { MacToggle } from '@/components/terminal/MacToggle';
import { WieldLogo } from '@/components/terminal/WieldLogo';
import { useTerminal } from '@/context/TerminalContext';
import { fmt } from '@/lib/format';

type NavSection = 'mercado' | 'cartera' | 'ordenes' | 'alertas';

export function Header() {
  const {
    activePortfolioTab,
    setActivePortfolioTab,
    openAgent,
    liveStatus,
    mepRate,
    activeSources,
    isLiveEnabled,
    setIsLiveEnabled,
    restorePanel,
    isEvangelionMode,
    toggleEvangelionMode,
  } = useTerminal();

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
              Órdenes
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
              MEP $ {fmt(mepRate)}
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
        <div className="hidden sm:flex items-center gap-1.5" aria-hidden="true">
          <span className="w-3 h-3 rounded-full bg-[#FF5F57] border border-[#E0443E]" />
          <span className="w-3 h-3 rounded-full bg-[#FEBC2E] border border-[#DEA123]" />
          <span className="w-3 h-3 rounded-full bg-[#28C840] border border-[#1AAB29]" />
        </div>
        <Link
          href="/"
          onClick={() => setActiveNav('mercado')}
          className="flex items-center gap-2.5 text-left"
        >
          <WieldLogo size={28} />
          <div className="leading-none">
            <strong className="block text-[18px] tracking-[-0.03em] font-bold text-white/95">
              Wield
            </strong>
            <small className="block text-[9.5px] font-semibold tracking-[0.14em] text-white/45 uppercase mt-0.5">
              Quant Terminal
            </small>
          </div>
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
          Órdenes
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
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[12.5px] font-semibold transition ${
            isTradingSystem
              ? 'bg-gradient-to-b from-[#52e5b7] to-[#34d399] text-[#061814] shadow-[0_0_18px_-4px_rgba(52,211,153,0.55)]'
              : 'hover-gradient-pill text-[#34d399]'
          }`}
        >
          <Bot className="w-3.5 h-3.5" />
          <span>Trading System</span>
        </Link>
      </nav>

      <div className="flex-1 hidden md:block" />

      <div className="flex items-center gap-3 ml-auto sm:ml-0">
        <small className="hidden lg:inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-medium tabular-nums tremor-badge-neutral">
          MEP $ {fmt(mepRate)}
        </small>
        <div
          title={activeSources.length ? `Fuentes: ${activeSources.join(', ')}` : 'Conectando...'}
          className="flex items-center gap-2"
        >
          <MacToggle
            checked={isLiveEnabled}
            onChange={setIsLiveEnabled}
            label={isLiveEnabled ? (liveStatus === 'ws' ? 'WS + Vivo' : 'En vivo') : 'Pausado'}
            accentColor="#34d399"
          />
        </div>
        <ShimmerButton
          type="button"
          variant="agent"
          onClick={openAgent}
          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 !rounded-full text-[12.5px]"
        >
          <Sparkles className="w-3.5 h-3.5" />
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
      </div>
    </header>
  );
}
