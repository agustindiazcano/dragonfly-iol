'use client';

import React, { useMemo } from 'react';
import Link from 'next/link';
import { ArrowUpRight, Bot, Flame, Wallet } from 'lucide-react';
import { EvaBadge, EvaCard, EvaProgress, EvaStatusPlate } from '@/components/evangelion/EvaUI';
import { AssetAvatar } from '@/components/terminal/AssetAvatar';
import { AnimatedMoney, SpotlightCard } from '@/components/terminal/SpotlightCard';
import { useTerminal } from '@/context/TerminalContext';
import { fmt, fmtPct, money } from '@/lib/format';

export function BentoSummary() {
  const { assets, selectedAsset, argentina, usa, selectAsset, isEvangelionMode } = useTerminal();

  const topGainer = useMemo(() => {
    if (!assets.length) return null;
    let bestIdx = 0;
    assets.forEach((a, idx) => {
      if (a.change24h > (assets[bestIdx]?.change24h ?? -Infinity)) {
        bestIdx = idx;
      }
    });
    return { asset: assets[bestIdx], index: bestIdx };
  }, [assets]);

  const exchangeRate = argentina.data?.exchange_rate ?? 1180;
  const totalArs = argentina.data?.total_valuation ?? 0;
  const totalUsd = usa.data?.total_valuation ?? 0;
  const isUp = selectedAsset.change24h >= 0;

  if (isEvangelionMode) {
    return (
      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5 px-3 mb-2.5">
        <EvaCard title="Patrimonio // LCL" kanji="活動限界" code="EVA-01">
          <div className="flex items-center justify-between mb-1">
            <EvaStatusPlate status="NOMINAL" label="A.T. FIELD OK" />
            <EvaBadge tone="amber">TC $ {fmt(exchangeRate)}</EvaBadge>
          </div>
          <div className="eu-telop text-[26px] font-bold text-[#f08724] leading-tight">
            <AnimatedMoney value={totalArs} currency="ARS" />
          </div>
          <div className="text-[11px] text-[#f4e8dc]/65">EE.UU.: {money(totalUsd, 'USD')}</div>
        </EvaCard>

        <EvaCard title="Objetivo // Ángel" kanji="使徒識別" code="EVA-02">
          <div className="flex items-center justify-between">
            <b className="eu-telop text-[20px] text-[#f4e8dc]">{selectedAsset.symbol}</b>
            <EvaBadge tone={isUp ? 'mint' : 'alert'}>{fmtPct(selectedAsset.change24h)}</EvaBadge>
          </div>
          <div className="eu-telop text-[24px] font-bold text-[#f08724]">
            {money(selectedAsset.price, selectedAsset.currency)}
          </div>
          <div className="text-[11px] text-[#4c96ff]">
            PATTERN: {isUp ? 'BLUE' : 'ORANGE'} // {selectedAsset.source ?? 'IOL'}
          </div>
        </EvaCard>

        <EvaCard title="Sincronía Máxima" kanji="最大上昇" code="EVA-00">
          {topGainer && (
            <>
              <div className="flex items-center justify-between mb-1">
                <b className="eu-telop text-[20px] text-[#5ee39b]">{topGainer.asset.symbol}</b>
                <EvaBadge tone="mint">{fmtPct(topGainer.asset.change24h)}</EvaBadge>
              </div>
              <EvaProgress label="SYNC RATIO" value={94.2} tone="mint" displayValue="94.2%" />
              <button
                type="button"
                onClick={() => selectAsset(topGainer.index)}
                className="eu-btn px-2 py-0.5 text-[11px] mt-2"
              >
                FIJAR OBJETIVO
              </button>
            </>
          )}
        </EvaCard>

        <EvaCard title="MAGI Táctico" kanji="戦術回路" code="MAGI">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-[11px] text-[#f4e8dc]/75">MELCHIOR · BALTHASAR · CASPER</span>
            <EvaStatusPlate status="NOMINAL" label="READY" />
          </div>
          <Link
            href="/trading-system"
            className="eu-btn inline-flex items-center gap-1.5 px-3 py-1.5 text-[12px] mt-1"
            data-variant="primary"
          >
            <span>DESPLEGAR TRADING SYSTEM</span>
            <ArrowUpRight className="w-3.5 h-3.5" />
          </Link>
        </EvaCard>
      </section>
    );
  }

  return (
    <section
      aria-label="Resumen de cartera y mercado"
      className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5 px-3 mb-2.5"
    >
      <SpotlightCard
        as="div"
        spotlightColor="rgba(52, 211, 153, 0.14)"
        className="p-3.5 flex flex-col justify-between"
      >
        <div className="flex items-center justify-between text-[12px] text-white/60">
          <span className="inline-flex items-center gap-1.5 font-medium">
            <Wallet className="w-3.5 h-3.5 text-[#34d399]" />
            Cartera IOL
          </span>
          <span className="px-2 py-0.5 rounded-full text-[11px] tabular-nums tremor-badge-neutral">
            TC $ {fmt(exchangeRate)}
          </span>
        </div>
        <div className="text-[24px] font-bold tracking-[-0.03em] mt-1.5 text-white">
          <AnimatedMoney value={totalArs} currency="ARS" />
        </div>
        <div className="text-[11.5px] text-white/55 mt-1 tabular-nums">
          EE. UU.: <span className="text-white/85">{money(totalUsd, 'USD')}</span>
        </div>
      </SpotlightCard>

      <SpotlightCard
        as="div"
        spotlightColor={isUp ? 'rgba(52, 211, 153, 0.12)' : 'rgba(251, 113, 133, 0.12)'}
        className="p-3.5 flex items-center gap-3"
      >
        <AssetAvatar asset={selectedAsset} size="lg" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <b className="text-[15px] font-bold text-white truncate">{selectedAsset.symbol}</b>
            <span className="text-[10.5px] px-1.5 py-0.5 rounded bg-white/[0.08] text-white/70">
              {selectedAsset.category}
            </span>
          </div>
          <div className="text-[18px] font-bold tracking-[-0.02em] tabular-nums text-white/95">
            {money(selectedAsset.price, selectedAsset.currency)}
          </div>
          <div className="flex items-center gap-2 text-[11.5px] tabular-nums mt-0.5">
            <span
              className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                isUp ? 'tremor-badge-up' : 'tremor-badge-down'
              }`}
            >
              {fmtPct(selectedAsset.change24h)}
            </span>
            <span className="text-white/45 truncate">· {selectedAsset.source ?? 'IOL'}</span>
          </div>
        </div>
      </SpotlightCard>

      <SpotlightCard
        as="div"
        spotlightColor="rgba(251, 191, 36, 0.12)"
        className="p-3.5 flex items-center justify-between gap-3"
      >
        {topGainer && (
          <>
            <div className="min-w-0">
              <div className="inline-flex items-center gap-1 text-[12px] text-white/60 font-medium">
                <Flame className="w-3.5 h-3.5 text-[#fbbf24]" />
                <span>Mayor Suba 24 h</span>
              </div>
              <div className="flex items-center gap-2 mt-1.5">
                <AssetAvatar asset={topGainer.asset} size="sm" />
                <b className="text-[16px] font-bold text-white">{topGainer.asset.symbol}</b>
                <span className="px-2 py-0.5 rounded-full text-[11.5px] font-semibold tabular-nums tremor-badge-up">
                  {fmtPct(topGainer.asset.change24h)}
                </span>
              </div>
              <div className="text-[11.5px] text-white/55 mt-1 truncate">
                {topGainer.asset.name} · {money(topGainer.asset.price, topGainer.asset.currency)}
              </div>
            </div>
            <button
              type="button"
              onClick={() => selectAsset(topGainer.index)}
              className="macos-btn px-2.5 py-1.5 text-[11.5px] font-medium shrink-0 cursor-pointer"
            >
              Ver
            </button>
          </>
        )}
      </SpotlightCard>

      <SpotlightCard
        as="div"
        spotlightColor="rgba(184, 160, 255, 0.16)"
        className="p-3.5 flex flex-col justify-between"
      >
        <div className="flex items-center justify-between text-[12px] text-white/60">
          <span className="inline-flex items-center gap-1.5 font-medium">
            <Bot className="w-3.5 h-3.5 text-[#b8a0ff]" />
            Trading System & Bot
          </span>
          <span className="inline-flex items-center gap-1 text-[11px] text-[#34d399]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#34d399] animate-pulse" />
            Listo
          </span>
        </div>
        <div className="text-[12.5px] text-white/75 mt-1 leading-snug">
          Velas, RSI, MACD/DEA, Bollinger, VWAP y estrategias cuantitativas.
        </div>
        <div className="mt-2">
          <Link
            href="/trading-system"
            className="shimmer-btn inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[12px] font-semibold text-[#061814] bg-gradient-to-b from-[#52e5b7] to-[#34d399] shadow-[0_0_20px_-4px_rgba(52,211,153,0.5),inset_0_1px_0_rgba(255,255,255,0.4)] hover:-translate-y-px transition"
          >
            <span>Abrir Trading System</span>
            <ArrowUpRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      </SpotlightCard>
    </section>
  );
}
