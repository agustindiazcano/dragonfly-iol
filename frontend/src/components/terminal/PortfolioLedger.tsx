'use client';

import React from 'react';
import { EvaBadge, EvaButton, EvaCard } from '@/components/evangelion/EvaUI';
import { PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { SpotlightCard } from '@/components/terminal/SpotlightCard';
import { useTerminal } from '@/context/TerminalContext';
import { fmtPct, fmtQty, money } from '@/lib/format';
import type { PortfolioTab } from '@/types/market';

export function PortfolioLedger() {
  const {
    portfolioPositions,
    orders,
    alerts,
    history,
    activePortfolioTab,
    setActivePortfolioTab,
    cancelOrder,
    removeAlert,
    minimizePanel,
    isPanelMinimized,
    isEvangelionMode,
  } = useTerminal();

  if (isPanelMinimized('portfolio')) return null;

  const tabs: Array<{ id: PortfolioTab; label: string }> = [
    { id: 0, label: 'Posiciones' },
    { id: 1, label: `Órdenes (${orders.length})` },
    { id: 2, label: `Alertas (${alerts.length})` },
    { id: 3, label: 'Historial' },
  ];

  if (isEvangelionMode) {
    return (
      <EvaCard
        id="portfolio"
        title="Registro Táctico"
        kanji="戦術一覧"
        code="L-04"
        className="terminal-bottom overflow-x-auto"
      >
        <div className="flex flex-wrap gap-1 mb-2.5">
          {tabs.map((tab) => (
            <EvaButton
              key={tab.id}
              variant={activePortfolioTab === tab.id ? 'primary' : 'secondary'}
              onClick={() => setActivePortfolioTab(tab.id)}
            >
              {tab.label}
            </EvaButton>
          ))}
        </div>
        <table className="w-full border-collapse whitespace-nowrap text-[12px]">
          <thead>
            <tr className="border-b border-[#f08724]/40 text-[#f08724]">
              <th className="text-left p-2">ACTIVO</th>
              <th className="text-right p-2">{activePortfolioTab === 2 ? 'NIVEL' : 'CANT.'}</th>
              {activePortfolioTab !== 2 && <th className="text-right p-2">PRECIO</th>}
              {activePortfolioTab === 0 && <th className="text-right p-2">24H</th>}
              {activePortfolioTab === 0 && <th className="text-right p-2">VALOR</th>}
            </tr>
          </thead>
          <tbody>
            {activePortfolioTab === 0 &&
              portfolioPositions.map((pos) => (
                <tr key={pos.symbol} className="border-b border-[#f08724]/15">
                  <td className="p-2 font-bold text-[#f08724]">{pos.symbol}</td>
                  <td className="p-2 text-right">{fmtQty(pos.quantity)}</td>
                  <td className="p-2 text-right">{money(pos.price, pos.currency)}</td>
                  <td className="p-2 text-right">
                    <EvaBadge tone={pos.change24h >= 0 ? 'mint' : 'alert'}>{fmtPct(pos.change24h)}</EvaBadge>
                  </td>
                  <td className="p-2 text-right">{money(pos.value, pos.currency)}</td>
                </tr>
              ))}
            {activePortfolioTab === 1 &&
              orders.map((ord) => (
                <tr key={ord.id} className="border-b border-[#f08724]/15">
                  <td className="p-2 font-bold text-[#f08724]">{ord.assetSymbol} ({ord.side})</td>
                  <td className="p-2 text-right">{fmtQty(ord.quantity)}</td>
                  <td className="p-2 text-right">{money(ord.price, ord.currency)}</td>
                  <td className="p-2 text-right">
                    <EvaButton variant="emergency" onClick={() => cancelOrder(ord.id)}>DEL</EvaButton>
                  </td>
                </tr>
              ))}
            {activePortfolioTab === 2 &&
              alerts.map((alt) => (
                <tr key={alt.id} className="border-b border-[#f08724]/15">
                  <td className="p-2 font-bold text-[#f08724]">{alt.assetSymbol}</td>
                  <td className="p-2 text-right">{money(alt.targetPrice, alt.currency)}</td>
                  <td className="p-2 text-right">
                    <EvaButton variant="emergency" onClick={() => removeAlert(alt.id)}>DEL</EvaButton>
                  </td>
                </tr>
              ))}
            {activePortfolioTab === 3 &&
              history.map((item) => (
                <tr key={item.id} className="border-b border-[#f08724]/15">
                  <td className="p-2 font-bold text-[#f08724]">{item.assetSymbol} ({item.side})</td>
                  <td className="p-2 text-right">{fmtQty(item.quantity)}</td>
                  <td className="p-2 text-right">{money(item.price, item.currency)}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </EvaCard>
    );
  }

  return (
    <SpotlightCard
      id="portfolio"
      className="terminal-bottom p-[15px] min-w-0 overflow-x-auto"
    >
      <div className="flex items-center gap-2 mb-[11px]">
        <div className="macos-segmented flex-1">
          {tabs.map((tab) => {
            const active = activePortfolioTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActivePortfolioTab(tab.id)}
                className={`macos-seg-btn ${active ? 'active' : ''}`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>
        <PanelMinimizeToggle
          minimized={false}
          onToggle={() => minimizePanel('portfolio', 'Cartera / Órdenes')}
        />
      </div>

      <table className="w-full border-collapse whitespace-nowrap tabular-nums">
        <thead>
          {activePortfolioTab === 0 && (
            <tr className="border-b border-white/[0.06] text-white/55 text-[12px] sticky top-0 bg-[#0b0f19]/80 backdrop-blur-md">
              <th className="text-left font-normal p-2.5">Activo</th>
              <th className="text-right font-normal p-2.5">Cantidad</th>
              <th className="text-right font-normal p-2.5">Precio</th>
              <th className="text-right font-normal p-2.5">24 h</th>
              <th className="text-right font-normal p-2.5">Valor</th>
            </tr>
          )}
          {(activePortfolioTab === 1 || activePortfolioTab === 3) && (
            <tr className="border-b border-white/[0.06] text-white/55 text-[12px] sticky top-0 bg-[#0b0f19]/80 backdrop-blur-md">
              <th className="text-left font-normal p-2.5">Activo</th>
              <th className="text-right font-normal p-2.5">Lado</th>
              <th className="text-right font-normal p-2.5">Tipo</th>
              <th className="text-right font-normal p-2.5">Cantidad</th>
              <th className="text-right font-normal p-2.5">Precio</th>
              {activePortfolioTab === 1 && <th className="p-2.5" />}
            </tr>
          )}
          {activePortfolioTab === 2 && (
            <tr className="border-b border-white/[0.06] text-white/55 text-[12px] sticky top-0 bg-[#0b0f19]/80 backdrop-blur-md">
              <th className="text-left font-normal p-2.5">Activo</th>
              <th className="text-right font-normal p-2.5">Nivel</th>
              <th className="p-2.5" />
            </tr>
          )}
        </thead>

        <tbody>
          {activePortfolioTab === 0 &&
            (portfolioPositions.length === 0 ? (
              <tr>
                <td colSpan={5} className="p-2.5 text-[#9baac1]">
                  Sin registros
                </td>
              </tr>
            ) : (
              portfolioPositions.map((pos) => (
                <tr key={pos.symbol} className="border-b border-white/[0.04] hover:bg-white/[0.03] transition-colors">
                  <td className="text-left p-2.5 font-semibold text-white/95">{pos.symbol}</td>
                  <td className="text-right p-2.5 font-mono">{fmtQty(pos.quantity)}</td>
                  <td className="text-right p-2.5 font-mono">{money(pos.price, pos.currency)}</td>
                  <td className="text-right p-2.5">
                    <span
                      className={`inline-block px-2 py-0.5 rounded-full text-[11.5px] font-semibold ${
                        pos.change24h >= 0 ? 'tremor-badge-up' : 'tremor-badge-down'
                      }`}
                    >
                      {fmtPct(pos.change24h)}
                    </span>
                  </td>
                  <td className="text-right p-2.5 font-mono font-medium">{money(pos.value, pos.currency)}</td>
                </tr>
              ))
            ))}

          {activePortfolioTab === 1 &&
            (orders.length === 0 ? (
              <tr>
                <td colSpan={6} className="p-2.5 text-[#9baac1]">
                  Sin registros
                </td>
              </tr>
            ) : (
              orders.map((ord) => (
                <tr key={ord.id} className="border-b border-white/10">
                  <td className="text-left p-2.5 font-medium">{ord.assetSymbol}</td>
                  <td className="text-right p-2.5">{ord.side}</td>
                  <td className="text-right p-2.5">{ord.type}</td>
                  <td className="text-right p-2.5">{fmtQty(ord.quantity)}</td>
                  <td className="text-right p-2.5">{money(ord.price, ord.currency)}</td>
                  <td className="text-right p-2.5">
                    <button
                      type="button"
                      onClick={() => cancelOrder(ord.id)}
                      className="px-2.5 py-1 rounded-[7px] text-[12px] font-medium text-white/65 hover:bg-rose-500/15 hover:text-rose-300 border border-transparent hover:border-rose-400/25 transition cursor-pointer"
                    >
                      Eliminar
                    </button>
                  </td>
                </tr>
              ))
            ))}

          {activePortfolioTab === 2 &&
            (alerts.length === 0 ? (
              <tr>
                <td colSpan={3} className="p-2.5 text-[#9baac1]">
                  Sin registros
                </td>
              </tr>
            ) : (
              alerts.map((alt) => (
                <tr key={alt.id} className="border-b border-white/10">
                  <td className="text-left p-2.5 font-medium">{alt.assetSymbol}</td>
                  <td className="text-right p-2.5">{money(alt.targetPrice, alt.currency)}</td>
                  <td className="text-right p-2.5">
                    <button
                      type="button"
                      onClick={() => removeAlert(alt.id)}
                      className="px-2.5 py-1 rounded-[7px] text-[12px] font-medium text-white/65 hover:bg-rose-500/15 hover:text-rose-300 border border-transparent hover:border-rose-400/25 transition cursor-pointer"
                    >
                      Eliminar
                    </button>
                  </td>
                </tr>
              ))
            ))}

          {activePortfolioTab === 3 &&
            (history.length === 0 ? (
              <tr>
                <td colSpan={5} className="p-2.5 text-[#9baac1]">
                  Sin registros
                </td>
              </tr>
            ) : (
              history.map((item) => (
                <tr key={item.id} className="border-b border-white/10">
                  <td className="text-left p-2.5 font-medium">{item.assetSymbol}</td>
                  <td className="text-right p-2.5">{item.side}</td>
                  <td className="text-right p-2.5">{item.type}</td>
                  <td className="text-right p-2.5">{fmtQty(item.quantity)}</td>
                  <td className="text-right p-2.5">{money(item.price, item.currency)}</td>
                </tr>
              ))
            ))}
        </tbody>
      </table>
    </SpotlightCard>
  );
}
