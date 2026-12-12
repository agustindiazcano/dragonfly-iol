'use client';

import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { useTerminal } from '@/context/TerminalContext';
import { fmtPct, money } from '@/lib/format';

export function Modals() {
  const {
    activeModal,
    closeModal,
    assets,
    selectedAsset,
    ticketQty,
    addFunds,
    addAlert,
    isEvangelionMode,
  } = useTerminal();

  const [amountInput, setAmountInput] = useState<string>('1000');
  const [deltaPct, setDeltaPct] = useState<string>('5');

  useEffect(() => {
    if (activeModal === 'fund') {
      setAmountInput('1000');
    } else if (activeModal === 'alert') {
      setAmountInput((selectedAsset.price * 1.05).toFixed(2));
    } else if (activeModal === 'simulate') {
      setDeltaPct('5');
    }
  }, [activeModal, selectedAsset.price]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && activeModal) {
        closeModal();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [activeModal, closeModal]);

  if (!activeModal) return null;

  const titles: Record<Exclude<typeof activeModal, null>, string> = {
    compare: 'Comparar · últimas 24 h',
    fund: 'Agregar fondos ficticios (USD)',
    alert: `Alerta demo · ${selectedAsset.symbol}`,
    simulate: `Simular rendimiento · ${selectedAsset.symbol}`,
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    const val = Number(amountInput);
    if (!Number.isFinite(val) || val < 0.01) return;
    if (activeModal === 'alert') {
      addAlert(selectedAsset.symbol, val);
    } else if (activeModal === 'fund') {
      addFunds(val);
    }
    closeModal();
  };

  const qtyNum = Number(ticketQty) || 0;
  const deltaNum = Number(deltaPct) || 0;
  const simResult = (selectedAsset.price * qtyNum * deltaNum) / 100;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) closeModal();
      }}
      className="fixed inset-0 z-40 grid place-items-center bg-[#030811bb] p-4"
    >
      <div
        className={`w-[min(440px,94vw)] p-[15px] text-white ${
          isEvangelionMode ? 'eu-card' : 'macos-glass'
        }`}
      >
        <div className="flex items-center gap-2 mb-2">
          <h3 id="modal-title" className="text-[16px] font-semibold m-0">
            {titles[activeModal]}
          </h3>
          <div className="flex-1" />
          <button
            type="button"
            onClick={closeModal}
            aria-label="Cerrar"
            className="macos-btn p-1.5 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {activeModal === 'compare' && (
          <div className="space-y-3 mt-3 max-h-[60vh] overflow-y-auto pr-1">
            {[...assets]
              .sort((a, b) => b.change24h - a.change24h)
              .map((asset) => {
                const isUp = asset.change24h >= 0;
                const widthPct = Math.min(100, Math.abs(asset.change24h) * 25);
                return (
                  <div key={asset.symbol} className="flex items-center gap-2.5 tabular-nums">
                    <span className="w-24 font-medium truncate">{asset.symbol}</span>
                    <div className="flex-1" />
                    <span className={isUp ? 'text-[#42dfb1]' : 'text-[#ff768c]'}>
                      {fmtPct(asset.change24h)}
                    </span>
                    <div className="w-[38%] bg-[#0c1320] rounded-sm overflow-hidden">
                      <div
                        style={{
                          width: `${widthPct}%`,
                          backgroundColor: isUp ? '#42dfb1' : '#ff768c',
                        }}
                        className="h-2"
                      />
                    </div>
                  </div>
                );
              })}
          </div>
        )}

        {(activeModal === 'fund' || activeModal === 'alert') && (
          <form onSubmit={handleSave}>
            <label className="block text-[13px] text-[#9baac1] mt-3 mb-1.5">
              {activeModal === 'alert' ? selectedAsset.currency : 'USD'}
            </label>
            <input
              type="number"
              min="0.01"
              step="any"
              required
              autoFocus
              value={amountInput}
              onChange={(e) => setAmountInput(e.target.value)}
              className="w-full min-w-0 macos-inset p-[11px] text-white/95 tabular-nums"
            />
            <button
              type="submit"
              className="mt-4 bg-[#b8a0ff] text-[#140d31] font-bold px-5 py-2.5 rounded-[7px] hover:brightness-105 active:scale-[0.97] transition cursor-pointer"
            >
              Guardar
            </button>
          </form>
        )}

        {activeModal === 'simulate' && (
          <div>
            <label className="block text-[13px] text-[#9baac1] mt-3 mb-1.5">
              Variación hipotética (%)
            </label>
            <input
              type="number"
              step="any"
              autoFocus
              value={deltaPct}
              onChange={(e) => setDeltaPct(e.target.value)}
              className="w-full min-w-0 macos-inset p-[11px] text-white/95 tabular-nums"
            />
            <p className="mt-3 leading-[1.55] bg-[#1c2940] p-[14px] rounded-[12px] tabular-nums">
              Resultado sobre la cantidad de la orden:{' '}
              {money(simResult, selectedAsset.currency)}
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
