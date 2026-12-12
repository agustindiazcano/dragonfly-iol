'use client';

import React from 'react';
import { IolAccount } from '@/components/terminal/IolAccount';
import { PanelMinimizeToggle } from '@/components/terminal/MacToggle';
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
  } = useTerminal();

  if (isPanelMinimized('portfolio')) return null;

  const tabs: Array<{ id: PortfolioTab; label: string }> = [
    { id: 0, label: 'Posiciones demo' },
    { id: 1, label: `Órdenes (${orders.length})` },
    { id: 2, label: `Alertas (${alerts.length})` },
    { id: 3, label: 'Historial' },
    { id: 4, label: 'Cuenta IOL' },
  ];

  return (
    <section
      id="portfolio"
      className="terminal-bottom macos-glass p-[15px] min-w-0 overflow-x-auto"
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

      {activePortfolioTab === 4 ? <IolAccount /> : <table className="w-full border-collapse whitespace-nowrap tabular-nums">
        <thead>
          {activePortfolioTab === 0 && (
            <tr className="border-b border-white/10 text-[#9baac1] text-[13px]">
              <th className="text-left font-normal p-2.5">Activo</th>
              <th className="text-right font-normal p-2.5">Cantidad</th>
              <th className="text-right font-normal p-2.5">Precio</th>
              <th className="text-right font-normal p-2.5">24 h</th>
              <th className="text-right font-normal p-2.5">Valor</th>
            </tr>
          )}
          {(activePortfolioTab === 1 || activePortfolioTab === 3) && (
            <tr className="border-b border-white/10 text-[#9baac1] text-[13px]">
              <th className="text-left font-normal p-2.5">Activo</th>
              <th className="text-right font-normal p-2.5">Lado</th>
              <th className="text-right font-normal p-2.5">Tipo</th>
              <th className="text-right font-normal p-2.5">Cantidad</th>
              <th className="text-right font-normal p-2.5">Precio</th>
              {activePortfolioTab === 1 && <th className="p-2.5" />}
            </tr>
          )}
          {activePortfolioTab === 2 && (
            <tr className="border-b border-white/10 text-[#9baac1] text-[13px]">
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
                <tr key={pos.symbol} className="border-b border-white/10">
                  <td className="text-left p-2.5 font-medium">{pos.symbol}</td>
                  <td className="text-right p-2.5">{fmtQty(pos.quantity)}</td>
                  <td className="text-right p-2.5">{money(pos.price, pos.currency)}</td>
                  <td
                    className={`text-right p-2.5 ${
                      pos.change24h >= 0 ? 'text-[#42dfb1]' : 'text-[#ff768c]'
                    }`}
                  >
                    {fmtPct(pos.change24h)}
                  </td>
                  <td className="text-right p-2.5">{money(pos.value, pos.currency)}</td>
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
                      className="bg-[#192335] border border-[#2c3950] px-2.5 py-1 rounded-[7px] text-[13px] hover:bg-[#263960] hover:text-[#b9cdff] hover:border-[#536da8] cursor-pointer"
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
                      className="bg-[#192335] border border-[#2c3950] px-2.5 py-1 rounded-[7px] text-[13px] hover:bg-[#263960] hover:text-[#b9cdff] hover:border-[#536da8] cursor-pointer"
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
      </table>}
    </section>
  );
}
