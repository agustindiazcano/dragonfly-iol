'use client';

import React from 'react';
import { PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { useTerminal } from '@/context/TerminalContext';
import { fmt } from '@/lib/format';

export function OrderBook() {
  const { selectedAsset, quotePrice, minimizePanel, isPanelMinimized } = useTerminal();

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

  return (
    <section className="macos-glass p-[15px] min-w-0">
      <div className="flex items-center gap-2 mb-3.5">
        <h3 className="text-[16px] font-semibold m-0">Puntas / Libro</h3>
        <div className="flex-1" />
        <small className="text-[13px] text-[#9baac1]">
          {selectedAsset.symbol} · {selectedAsset.currency}
        </small>
        <PanelMinimizeToggle
          minimized={false}
          onToggle={() => minimizePanel('orderbook', 'Puntas / Libro')}
        />
      </div>

      <div className="flex items-center justify-between text-[13px] text-[#9baac1] mb-1.5">
        <small>Precio {selectedAsset.currency}</small>
        <small>Cantidad</small>
      </div>

      <div className="flex flex-col">
        {asks.map((row, idx) => {
          const pct = Math.min(98, Math.max(8, Math.round((row.vol / maxVol) * 100)));
          return (
            <button
              key={`ask-${idx}`}
              type="button"
              onClick={() => handleQuote(row.price)}
              style={{
                background: `linear-gradient(to left, #482435 ${pct}%, transparent 0)`,
              }}
              className="w-full flex justify-between items-center px-1.5 py-[5px] text-[13px] tabular-nums text-[#ff768c] hover:brightness-125 transition cursor-pointer"
            >
              <span>{fmt(row.price)}</span>
              <span>{row.vol}</span>
            </button>
          );
        })}

        {bids.map((row, idx) => {
          const pct = Math.min(98, Math.max(8, Math.round((row.vol / maxVol) * 100)));
          return (
            <button
              key={`bid-${idx}`}
              type="button"
              onClick={() => handleQuote(row.price)}
              style={{
                background: `linear-gradient(to left, #153b38 ${pct}%, transparent 0)`,
              }}
              className="w-full flex justify-between items-center px-1.5 py-[5px] text-[13px] tabular-nums text-[#42dfb1] hover:brightness-125 transition cursor-pointer"
            >
              <span>{fmt(row.price)}</span>
              <span>{row.vol}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
