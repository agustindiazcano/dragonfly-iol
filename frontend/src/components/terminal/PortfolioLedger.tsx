'use client';

import React from 'react';
import { IolAccount } from '@/components/terminal/IolAccount';
import { PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { useTerminal } from '@/context/TerminalContext';
import { useIol } from '@/lib/account';
import { money } from '@/lib/format';
import type { PortfolioTab } from '@/types/market';

export function PortfolioLedger() {
  const {
    aiSessionId,
    alerts,
    activePortfolioTab,
    setActivePortfolioTab,
    removeAlert,
    minimizePanel,
    isPanelMinimized,
  } = useTerminal();

  const stops = useIol<Record<string,unknown>[]>('/api/iol/stops', 60000, activePortfolioTab === 4, aiSessionId);
  const [order,setOrder] = React.useState('');
  const status = useIol<Record<string,unknown>>('/api/iol/status?order_id='+order, 0, !!order);
  const showActivity = activePortfolioTab === 1 || activePortfolioTab === 3;
  const activity = useIol<Record<'operations'|'movements', Record<string, unknown>[]>>(
    '/api/iol/activities', 60000, showActivity, aiSessionId
  );
  const rows = activity.data?.[activePortfolioTab === 1 ? 'operations' : 'movements'];
  if (isPanelMinimized('portfolio')) return null;

  const tabs: Array<{ id: PortfolioTab; label: string }> = [
    { id: 0, label: 'Cuenta IOL' },
    { id: 1, label: 'Operaciones' },
    { id: 3, label: 'Movimientos' },
    { id: 4, label: 'Stops IOL' },
    { id: 2, label: 'Alertas locales (' + alerts.length + ')' },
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

      {activePortfolioTab === 0 && <IolAccount />}
      {activePortfolioTab === 4 && <div className="text-sm">
        <button className="text-teal-300 mr-3" onClick={stops.refresh}>Actualizar</button>
        {stops.error ?? (!stops.data ? 'Consultando IOL…' : !stops.data.length ? 'Sin stops ni alarmas registrados en IOL.' :
          stops.data.map((row,i)=><p key={i}>{Object.entries(row).map(([k,v])=>k+' · '+String(v)).join('  /  ')}</p>))}
      </div>}
      {showActivity && (
        <div className="space-y-2 text-sm">
          <div className="flex gap-4 text-slate-400">
            IOL · Últimos 30 días
            <button className="text-teal-300" onClick={activity.refresh}>Actualizar</button>
          </div>
          {order && activePortfolioTab===1 && <div><button onClick={()=>setOrder('')}>Cerrar estado</button>
            <pre className="text-xs">{status.error ?? JSON.stringify(status.data,null,2)}</pre></div>}
          {activity.error ?? (!rows ? 'Consultando IOL…' : rows.length === 0 ? 'Sin registros en este período.' :
            rows.map((row, i) => (
              <dl key={i} className="flex flex-wrap gap-5 border-t border-white/10 py-2">
                {Object.entries(row).filter(([key,v]) => v != null && !key.endsWith('_id')).map(([key,v]) => (
                  <div key={key}>
                    <dt className="text-xs text-slate-400">{labels[key] ?? key.replaceAll('_',' ')}</dt>
                    <dd>{typeof v === 'object' ? JSON.stringify(v) : key.endsWith('_date') ? String(v).slice(0,10) : String(v)}</dd>
                  </div>
                ))}
                {activePortfolioTab===1 && !!row.transaction_id && <button className="text-teal-300" onClick={()=>setOrder(String(row.transaction_id))}>Ver estado</button>}
              </dl>
            )))}
        </div>
      )}
      {activePortfolioTab === 2 && (alerts.length === 0 ? 'Sin alertas locales.' : alerts.map(a => (
        <div key={a.id} className="flex gap-5 py-2">
          {a.assetSymbol} · {money(a.targetPrice, a.currency)}
          <button onClick={() => removeAlert(a.id)}>Quitar</button>
        </div>
      )))}
    </section>
  );
}

const labels: Record<string,string> = {
  account_type: 'Cuenta', movement_type_name: 'Movimiento', trade_date: 'Fecha',
  settlement_date: 'Liquidación', amount: 'Importe', status: 'Estado', symbol: 'Activo',
  asset_quantity: 'Cantidad', currency_short: 'Moneda', asset_price: 'Precio',
};
