'use client';

import React from 'react';
import { EvaBadge, EvaCard } from '@/components/evangelion/EvaUI';
import { PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { SpotlightCard } from '@/components/terminal/SpotlightCard';
import { useTerminal } from '@/context/TerminalContext';
import { fmt } from '@/lib/format';

export function OrderBook() {
  const { selectedAsset, quotePrice, minimizePanel, isPanelMinimized, isEvangelionMode } = useTerminal();

  if (isPanelMinimized('orderbook')) return null;

  const handleQuote = (price: number) => {
    quotePrice(price);
    document.getElementById('ticket')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  const baseBid = selectedAsset.bid ?? Number((selectedAsset.price * 0.9994).toFixed(2));
  const baseAsk = selectedAsset.ask ?? Number((selectedAsset.price * 1.0006).toFixed(2));
  const baseBidQty = selectedAsset.bidQty ?? 100;
  const baseAskQty = selectedAsset.askQty ?? 100;

  const asks = [
    { price: Number((baseAsk * 1.0012).toFixed(2)), vol: Math.max(1, Math.round(baseAskQty * 1.8)) },
    { price: Number((baseAsk * 1.0006).toFixed(2)), vol: Math.max(1, Math.round(baseAskQty * 1.3)) },
    { price: baseAsk, vol: baseAskQty },
  ];

  const bids = [
    { price: baseBid, vol: baseBidQty },
    { price: Number((baseBid * 0.9994).toFixed(2)), vol: Math.max(1, Math.round(baseBidQty * 1.3)) },
    { price: Number((baseBid * 0.9988).toFixed(2)), vol: Math.max(1, Math.round(baseBidQty * 1.8)) },
  ];

  const maxVol = Math.max(...asks.map((a) => a.vol), ...bids.map((b) => b.vol), 1);
  const spread = Math.max(0, baseAsk - baseBid);
  const spreadPct = baseAsk > 0 ? (spread / baseAsk) * 100 : 0;

  if (isEvangelionMode) {
    return (
      <EvaCard
        title="Puntas / Libro"
        kanji="板情報"
        code="B-05"
        headerRight={<EvaBadge tone="amber">{selectedAsset.symbol}</EvaBadge>}
      >
        <div className="space-y-0.5 text-[12px]">
          {asks.map((row, idx) => (
            <button
              key={`eva-ask-${idx}`}
              type="button"
              onClick={() => handleQuote(row.price)}
              className="w-full flex justify-between px-2 py-1 border border-[#e31c18]/35 bg-[#4a0700]/45 text-[#ff8e8c] hover:border-[#e31c18] cursor-pointer"
            >
              <span>{fmt(row.price)}</span>
              <span>{row.vol}</span>
            </button>
          ))}
          <div className="py-1 px-2 border border-[#f08724]/50 bg-[#f08724]/15 flex justify-between text-[11px] text-[#f08724]">
            <span>SPREAD</span>
            <span>{fmt(spread)} ({fmt(spreadPct)}%)</span>
          </div>
          {bids.map((row, idx) => (
            <button
              key={`eva-bid-${idx}`}
              type="button"
              onClick={() => handleQuote(row.price)}
              className="w-full flex justify-between px-2 py-1 border border-[#5ee39b]/35 bg-[#5ee39b]/10 text-[#5ee39b] hover:border-[#5ee39b] cursor-pointer"
            >
              <span>{fmt(row.price)}</span>
              <span>{row.vol}</span>
            </button>
          ))}
        </div>
      </EvaCard>
    );
  }

  return (
    <SpotlightCard className="p-[15px] min-w-0">
      <div className="flex items-center gap-2 mb-3.5">
        <h3 className="text-[16px] font-semibold tracking-[-0.015em] m-0">Puntas / Libro</h3>
        <div className="flex-1" />
        <small className="text-[12px] text-white/55">
          {selectedAsset.symbol} · {selectedAsset.currency}
        </small>
        <PanelMinimizeToggle
          minimized={false}
          onToggle={() => minimizePanel('orderbook', 'Puntas / Libro')}
        />
      </div>

      <div className="flex items-center justify-between text-[12px] text-white/50 mb-1.5 px-1">
        <small>Precio {selectedAsset.currency}</small>
        <small>Cantidad</small>
      </div>

      <div className="flex flex-col gap-0.5">
        {asks.map((row, idx) => {
          const pct = Math.min(98, Math.max(8, Math.round((row.vol / maxVol) * 100)));
          return (
            <button
              key={`ask-${idx}`}
              type="button"
              onClick={() => handleQuote(row.price)}
              style={{
                background: `linear-gradient(to left, rgba(251, 113, 133, 0.18) ${pct}%, transparent 0)`,
              }}
              className="w-full flex justify-between items-center px-2 py-[5px] rounded-[6px] text-[12.5px] font-mono tabular-nums text-[#fb7185] hover:brightness-125 transition cursor-pointer"
            >
              <span>{fmt(row.price)}</span>
              <span className="text-white/80">{row.vol}</span>
            </button>
          );
        })}

        {/* FrontDEX-style Spread Row */}
        <div className="my-1 px-2 py-1 rounded-[7px] bg-white/[0.04] border border-white/[0.07] flex items-center justify-between text-[11px] text-white/55 tabular-nums">
          <span>Spread</span>
          <span className="font-mono text-white/80">
            {fmt(spread)} ({fmt(spreadPct)}%)
          </span>
        </div>

        {bids.map((row, idx) => {
          const pct = Math.min(98, Math.max(8, Math.round((row.vol / maxVol) * 100)));
          return (
            <button
              key={`bid-${idx}`}
              type="button"
              onClick={() => handleQuote(row.price)}
              style={{
                background: `linear-gradient(to left, rgba(52, 211, 153, 0.18) ${pct}%, transparent 0)`,
              }}
              className="w-full flex justify-between items-center px-2 py-[5px] rounded-[6px] text-[12.5px] font-mono tabular-nums text-[#34d399] hover:brightness-125 transition cursor-pointer"
            >
              <span>{fmt(row.price)}</span>
              <span className="text-white/80">{row.vol}</span>
            </button>
          );
        })}
      </div>
    </SpotlightCard>
  );
}
