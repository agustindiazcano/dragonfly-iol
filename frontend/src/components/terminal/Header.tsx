'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { Bot, Plug, Sparkles } from 'lucide-react';
import { MacToggle } from '@/components/terminal/MacToggle';
import { useTerminal } from '@/context/TerminalContext';
import { fmt } from '@/lib/format';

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
          className="flex items-center gap-2 text-left"
        >
          <strong className="text-[20px] tracking-[-0.03em] font-bold text-white/95">
            <em className="not-italic text-[#5AC8FA]">◢◤</em> Wield
          </strong>
          <small className="text-[11px] font-medium tracking-wide text-white/55 uppercase">
            Terminal
          </small>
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
      </nav>

      <div className="flex-1 hidden md:block" />

      <div className="flex items-center gap-3 ml-auto sm:ml-0">
        <small className="hidden lg:inline text-[12px] text-white/60 tabular-nums">
          Cambio IOL {argentina.data?.exchange_rate ? fmt(argentina.data.exchange_rate) : '—'}
        </small>
        <div
          title="Cotizaciones del MCP de IOL · actualización periódica"
          className="flex items-center gap-2"
        >
          <MacToggle
            checked={isLiveEnabled}
            onChange={setIsLiveEnabled}
            label={isLiveEnabled ? 'IOL · 30 s' : 'Pausado'}
            accentColor="#42dfb1"
          />
        </div>
        <button
          type="button"
          onClick={openAgent}
          className="inline-flex items-center gap-1.5 bg-[#b8a0ff]/90 text-[#140d31] font-bold px-3.5 py-1.5 rounded-full border border-white/25 shadow-[inset_0_1px_0_rgba(255,255,255,0.45)] hover:brightness-105 active:scale-[0.97] transition cursor-pointer"
        >
          <Sparkles className="w-3.5 h-3.5" />
          <span>Agente</span>
        </button>
      </div>
    </header>
  );
}
