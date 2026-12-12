'use client';

import React, { useState } from 'react';
import { Plus } from 'lucide-react';
import { EvaBadge, EvaButton, EvaCard } from '@/components/evangelion/EvaUI';
import { ShimmerButton } from '@/components/terminal/MacButtons';
import { MacToggle, PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { AnimatedMoney, SpotlightCard } from '@/components/terminal/SpotlightCard';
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
    isEvangelionMode,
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

  if (isEvangelionMode) {
    return (
      <EvaCard
        id="ticket"
        title="Nueva Orden"
        kanji="発令盤"
        code="O-03"
        headerRight={<EvaBadge tone="amber">{selectedAsset.symbol}</EvaBadge>}
      >
        <div className="grid grid-cols-2 gap-1 mb-2">
          {SIDES.map((side) => (
            <EvaButton
              key={side}
              variant={ticketSide === side ? (side === 'Compra' ? 'nominal' : 'emergency') : 'secondary'}
              onClick={() => setTicketSide(side)}
            >
              {side === 'Compra' ? 'COMPRAR' : 'VENDER'}
            </EvaButton>
          ))}
        </div>
        <select
          value={ticketType}
          onChange={(e) => setTicketType(e.target.value as OrderType)}
          className="w-full bg-[#060405] border border-[#f08724]/45 p-2 text-[12px] text-[#f4e8dc] mb-2"
        >
          {ORDER_TYPES.map((t) => (
            <option key={t} value={t} className="bg-[#0b0607]">
              {t}
            </option>
          ))}
        </select>
        <label className="block text-[11px] text-[#f08724] mb-1">PRECIO ({selectedAsset.currency})</label>
        <input
          type="number"
          step="any"
          disabled={isMarket}
          value={isMarket ? selectedAsset.price : ticketPrice}
          onChange={(e) => setTicketPrice(e.target.value)}
          className="w-full bg-[#060405] border border-[#f08724]/45 p-2 text-[12.5px] text-[#f4e8dc] mb-2 disabled:opacity-50"
        />
        <label className="block text-[11px] text-[#f08724] mb-1">CANTIDAD ({selectedAsset.symbol})</label>
        <input
          type="number"
          step="any"
          min="0"
          value={ticketQty}
          onChange={(e) => setTicketQty(e.target.value)}
          className="w-full bg-[#060405] border border-[#f08724]/45 p-2 text-[12.5px] text-[#f4e8dc] mb-2"
        />
        <div className="grid grid-cols-4 gap-1 mb-3">
          {PORTIONS.map((ratio) => (
            <EvaButton key={ratio} onClick={() => applyPortion(ratio)}>
              {ratio * 100}%
            </EvaButton>
          ))}
        </div>
        <div className="border-t border-[#f08724]/30 pt-2 space-y-1 text-[12px]">
          <div className="flex justify-between text-[10px] text-[#4c96ff]">
            <span>ENTRY PLUG // DEPTH -180m</span>
            <span>LCL: NOMINAL</span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#f4e8dc]/60">DISPONIBLE</span>
            <b>{isSell ? `${fmtQty(holding)} ${selectedAsset.symbol}` : money(availableNative, selectedAsset.currency)}</b>
          </div>
          <div className="flex justify-between">
            <span className="text-[#f4e8dc]/60">ESTIMADO</span>
            <b className="text-[#f08724]">{money(estimatedTotal, selectedAsset.currency)}</b>
          </div>
        </div>
        <EvaButton
          type="button"
          variant={isSell ? 'emergency' : 'nominal'}
          onClick={executeTrade}
          className="w-full py-2.5 mt-3"
        >
          {isSell ? 'EJECT // VENDER' : 'LAUNCH // COMPRAR'} {selectedAsset.symbol}
        </EvaButton>
        {tradeMessage && <div className="text-[11px] text-[#f08724] mt-2">{tradeMessage}</div>}
        <div className="border-t border-[#f08724]/30 mt-3 pt-2.5 flex items-center justify-between">
          <div>
            <small className="block text-[10px] text-[#f4e8dc]/55">PATRIMONIO DEMO</small>
            <b className="eu-telop text-[22px] text-[#f08724]">
              <AnimatedMoney value={equity} currency="USD" />
            </b>
          </div>
          <EvaButton variant="primary" onClick={() => openModal('fund')}>
            + FONDOS
          </EvaButton>
        </div>
      </EvaCard>
    );
  }

  return (
    <SpotlightCard
      id="ticket"
      spotlightColor={isSell ? 'rgba(251, 113, 133, 0.10)' : 'rgba(52, 211, 153, 0.10)'}
      className={`p-[15px] min-w-0 border-t-2 ${
        isSell ? '!border-t-[#fb7185]/70' : '!border-t-[#34d399]/70'
      }`}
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
          const activeStyle =
            side === 'Compra'
              ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-400/35 shadow-[0_2px_8px_rgba(52,211,153,0.18)]'
              : 'bg-rose-500/20 text-rose-300 border border-rose-400/35 shadow-[0_2px_8px_rgba(251,113,133,0.18)]';
          return (
            <button
              key={side}
              type="button"
              onClick={() => setTicketSide(side)}
              className={`macos-seg-btn ${active ? activeStyle : ''}`}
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

      {/* Price input with inline currency suffix */}
      <label className="block text-[12.5px] text-white/60 mt-3 mb-1.5">
        Precio
      </label>
      <div className="macos-inset flex items-center pr-3">
        <input
          type="number"
          step="any"
          disabled={isMarket}
          value={isMarket ? selectedAsset.price : ticketPrice}
          onChange={(e) => setTicketPrice(e.target.value)}
          className="w-full min-w-0 bg-transparent p-[10px] text-white/95 tabular-nums disabled:opacity-55 focus:outline-none"
        />
        <span className="text-[11px] font-semibold tracking-wider text-white/45 shrink-0">
          {selectedAsset.currency}
        </span>
      </div>

      {/* Quantity input with inline symbol suffix */}
      <label className="block text-[12.5px] text-white/60 mt-3 mb-1.5">
        Cantidad
      </label>
      <div className="macos-inset flex items-center pr-3">
        <input
          type="number"
          step="any"
          min="0"
          value={ticketQty}
          onChange={(e) => setTicketQty(e.target.value)}
          className="w-full min-w-0 bg-transparent p-[10px] text-white/95 tabular-nums focus:outline-none"
        />
        <span className="text-[11px] font-semibold tracking-wider text-white/45 shrink-0">
          {selectedAsset.symbol}
        </span>
      </div>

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

      <hr className="macos-divider my-[14px]" />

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

      <ShimmerButton
        type="button"
        variant={isSell ? 'sell' : 'buy'}
        onClick={executeTrade}
        className="w-full py-3 px-4 mt-[14px]"
      >
        {isSell ? 'Vender' : 'Comprar'} {selectedAsset.symbol}
      </ShimmerButton>

      <small
        aria-live="polite"
        className="block min-h-[18px] mt-2 text-[13px] text-[#9baac1]"
      >
        {tradeMessage}
      </small>

      <hr className="macos-divider my-[14px]" />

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

      <label className="block text-[13px] text-white/60 mt-3 mb-1">Patrimonio · USD</label>
      <b className="block text-[26px] sm:text-[29px] tracking-[-0.03em] font-bold">
        <AnimatedMoney value={equity} currency="USD" />
      </b>
      <small className="block mt-1 text-[12px] text-white/50">
        Precios reales en vivo · Cartera simulada
      </small>
    </SpotlightCard>
  );
}
