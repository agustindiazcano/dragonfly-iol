'use client';

import React from 'react';
import { PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { useTerminal } from '@/context/TerminalContext';
import { fmt } from '@/lib/format';

export function OrderBook() {
  const { selectedAsset, minimizePanel, isPanelMinimized } = useTerminal();

  if (isPanelMinimized('orderbook')) return null;

  const asks = [...selectedAsset.asks].reverse();
  const bids = selectedAsset.bids;
  const maxVol = Math.max(1, ...asks.map((a) => a.size), ...bids.map((b) => b.size));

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
        {!asks.length && <small>Sin ofertas de venta</small>}
        {!bids.length && <small>Sin ofertas de compra</small>}
        {asks.map((row, idx) => {
          const pct = Math.min(98, Math.max(8, Math.round((row.size / maxVol) * 100)));
          return (
            <div
              key={`ask-${idx}`}
              style={{
                background: `linear-gradient(to left, #482435 ${pct}%, transparent 0)`,
              }}
              className="w-full flex justify-between items-center px-1.5 py-[5px] text-[13px] tabular-nums text-[#ff768c] hover:brightness-125 transition"
            >
              <span>{fmt(row.price)}</span>
              <span>{row.size}</span>
            </div>
          );
        })}

        {bids.map((row, idx) => {
          const pct = Math.min(98, Math.max(8, Math.round((row.size / maxVol) * 100)));
          return (
            <div
              key={`bid-${idx}`}
              style={{
                background: `linear-gradient(to left, #153b38 ${pct}%, transparent 0)`,
              }}
              className="w-full flex justify-between items-center px-1.5 py-[5px] text-[13px] tabular-nums text-[#42dfb1] hover:brightness-125 transition"
            >
              <span>{fmt(row.price)}</span>
              <span>{row.size}</span>
            </div>
          );
        })}
      </div>
    </section>
  );
}
