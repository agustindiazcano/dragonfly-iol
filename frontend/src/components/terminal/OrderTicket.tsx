'use client';

import React, { useState } from 'react';
import { Plus } from 'lucide-react';
import { MacToggle, PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { useTerminal } from '@/context/TerminalContext';
import { fmtQty, money } from '@/lib/format';
import type { OrderSide, OrderType } from '@/types/market';

const SIDES: OrderSide[] = ['Compra', 'Venta'];
const ORDER_TYPES: OrderType[] = ['Mercado', 'Límite', 'Stop'];
const PORTIONS = [0.25, 0.5, 0.75, 1] as const;

export function OrderTicket() {
  const {
    selectedAsset,
    cash,
    mepRate,
    positionsBySymbol,
    equity,
    ticketSide,
    ticketType,
    ticketPrice,
    ticketQty,
    tradeMessage,
    setTicketSide,
    setTicketType,
    setTicketPrice,
    setTicketQty,
    executeTrade,
    openModal,
    minimizePanel,
    isPanelMinimized,
  } = useTerminal();

  const [showUsdEquiv, setShowUsdEquiv] = useState<boolean>(true);
  const isSell = ticketSide === 'Venta';

  if (isPanelMinimized('ticket')) return null;
  const isMarket = ticketType === 'Mercado';
  const effectivePrice = isMarket ? selectedAsset.price : Number(ticketPrice) || 0;
  const parsedQty = Number(ticketQty) || 0;
  const estimatedTotal = parsedQty * effectivePrice;
  const holding = positionsBySymbol[selectedAsset.symbol] ?? 0;

  const availableNative =
    selectedAsset.currency === 'ARS' ? cash * mepRate : cash;

  const applyPortion = (ratio: number) => {
    const unitPrice = effectivePrice || selectedAsset.price;
    const maxUnits = isSell ? holding : availableNative / unitPrice;
    const computed = Math.floor(maxUnits * ratio * 1e6) / 1e6;
    setTicketQty(String(computed));
  };

  return (
    <section
      id="ticket"
      className="macos-glass p-[15px] min-w-0"
    >
      <div className="flex items-center gap-2">
        <h3 className="text-[16px] font-semibold m-0">Nueva orden</h3>
        <div className="flex-1" />
        <small className="text-[13px] text-[#9baac1]">
          {selectedAsset.symbol} · {selectedAsset.currency}
        </small>
        <PanelMinimizeToggle
          minimized={false}
          onToggle={() => minimizePanel('ticket', 'Nueva orden')}
        />
      </div>

      {/* Buy / Sell tabs */}
      <div className="macos-segmented my-[11px]">
        {SIDES.map((side) => {
          const active = ticketSide === side;
          return (
            <button
              key={side}
              type="button"
              onClick={() => setTicketSide(side)}
              className={`macos-seg-btn ${active ? 'active' : ''}`}
            >
              {side === 'Compra' ? 'Comprar' : 'Vender'}
            </button>
          );
        })}
      </div>

      {/* Order Type */}
      <select
        value={ticketType}
        onChange={(e) => setTicketType(e.target.value as OrderType)}
        className="w-full min-w-0 macos-inset p-[10px] text-white/95 cursor-pointer"
      >
        {ORDER_TYPES.map((t) => (
          <option key={t} value={t} className="bg-[#1c1f2b]">
            {t}
          </option>
        ))}
      </select>

      {/* Price input */}
      <label className="block text-[12.5px] text-white/60 mt-3 mb-1.5">
        Precio · {selectedAsset.currency}
      </label>
      <input
        type="number"
        step="any"
        disabled={isMarket}
        value={isMarket ? selectedAsset.price : ticketPrice}
        onChange={(e) => setTicketPrice(e.target.value)}
        className="w-full min-w-0 macos-inset p-[10px] text-white/95 tabular-nums disabled:opacity-55"
      />

      {/* Quantity input */}
      <label className="block text-[12.5px] text-white/60 mt-3 mb-1.5">
        Cantidad · {selectedAsset.symbol}
      </label>
      <input
        type="number"
        step="any"
        min="0"
        value={ticketQty}
        onChange={(e) => setTicketQty(e.target.value)}
        className="w-full min-w-0 macos-inset p-[10px] text-white/95 tabular-nums"
      />

      {/* Percentage shortcuts */}
      <div className="macos-segmented my-[11px]">
        {PORTIONS.map((ratio) => (
          <button
            key={ratio}
            type="button"
            onClick={() => applyPortion(ratio)}
            className="macos-seg-btn text-[12px]"
          >
            {ratio * 100}%
          </button>
        ))}
      </div>

      <hr className="border-0 border-t border-white/10 my-[14px]" />

      {/* Available & Estimated Total */}
      <div className="flex items-center justify-between mb-3">
        <small className="text-[13px] text-[#9baac1]">Disponible</small>
        <b className="tabular-nums">
          {isSell
            ? `${fmtQty(holding)} ${selectedAsset.symbol}`
            : money(availableNative, selectedAsset.currency)}
        </b>
      </div>

      <div className="flex items-center justify-between">
        <small className="text-[13px] text-[#9baac1]">Total estimado</small>
        <b className="tabular-nums">{money(estimatedTotal, selectedAsset.currency)}</b>
      </div>

      {selectedAsset.currency === 'ARS' && (
        <div className="flex items-center justify-between mt-2.5">
          <MacToggle
            checked={showUsdEquiv}
            onChange={setShowUsdEquiv}
            label="Equiv. USD (MEP)"
            accentColor="#0A84FF"
          />
          {showUsdEquiv && (
            <small className="text-[12px] text-white/70 tabular-nums">
              {money(estimatedTotal / mepRate, 'USD')}
            </small>
          )}
        </div>
      )}

      <button
        type="button"
        onClick={executeTrade}
        style={{ backgroundColor: isSell ? '#ff768c' : '#42dfb1' }}
        className="w-full font-bold py-3 px-4 rounded-[7px] mt-[14px] text-[#081822] hover:brightness-105 active:scale-[0.98] transition cursor-pointer"
      >
        {isSell ? 'Vender' : 'Comprar'} {selectedAsset.symbol}
      </button>

      <small
        aria-live="polite"
        className="block min-h-[18px] mt-2 text-[13px] text-[#9baac1]"
      >
        {tradeMessage}
      </small>

      <hr className="border-0 border-t border-[#273145] my-[14px]" />

      {/* Demo account equity */}
      <div className="flex items-center gap-2">
        <h3 className="text-[16px] font-semibold m-0">Cuenta demo</h3>
        <div className="flex-1" />
        <button
          type="button"
          onClick={() => openModal('fund')}
          className="macos-btn inline-flex items-center gap-1 px-2.5 py-1.5 text-[12.5px] cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>Fondos</span>
        </button>
      </div>

      <label className="block text-[13px] text-[#9baac1] mt-3 mb-1">Patrimonio · USD</label>
      <b className="block text-[26px] sm:text-[29px] tracking-[-1px] font-bold tabular-nums">
        {money(equity)}
      </b>
      <small className="block mt-1 text-[13px] text-[#9baac1]">
        Precios reales en vivo · Cartera simulada
      </small>
    </section>
  );
}
