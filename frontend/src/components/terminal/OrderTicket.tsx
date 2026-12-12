'use client';

import Link from 'next/link';
import { useTerminal } from '@/context/TerminalContext';
import { fmt, money } from '@/lib/format';
import { PanelMinimizeToggle } from './MacToggle';

export function OrderTicket() {
  const { selectedAsset: asset, argentina, usa, minimizePanel, isPanelMinimized } = useTerminal();
  if (isPanelMinimized('ticket')) return null;
  const local = asset.currency === 'ARS';
  const { data, error } = local ? argentina : usa;
  const balance = local ? data?.balances.arg_ars : data?.balances.eeuu_usd;
  const holding = data?.positions.find(p => p.asset.symbol === asset.symbol);
  const fields = [
    ['Último precio', money(asset.price, asset.currency)],
    ['Volumen nominal', asset.volume == null ? '—' : fmt(asset.volume)],
    ['Tenencia', data ? fmt(holding?.quantity ?? 0) : '—'],
    ['Disponible T0', balance ? money(balance.available.t0, asset.currency) : '—'],
    ['Total de la cuenta', data ? money(data.total_valuation, data.currency) : '—'],
  ];
  return (
    <section id="ticket" className="macos-glass p-[15px] min-w-0">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">{asset.source} · {asset.symbol}</h3>
        <PanelMinimizeToggle minimized={false} onToggle={() => minimizePanel('ticket','Detalle IOL')} />
      </div>
      <p className="text-xs text-slate-400 my-3">T+1 · {new Date(asset.timestamp).toLocaleString('es-AR', {hourCycle: 'h23', timeZone: 'America/Argentina/Buenos_Aires'})}</p>
      <dl className="space-y-3 text-sm tabular-nums">
        {fields.map(([label,value]) => <div key={label} className="flex flex-wrap justify-between gap-1">
          <dt className="text-slate-400">{label}</dt><dd>{value}</dd>
        </div>)}
      </dl>
      {error && <p>{error}</p>}
      <p className="mt-5 text-xs text-teal-300">{local ? 'Argentina' : 'Estados Unidos'} · Solo lectura</p>
      <Link href="/trading-system#monitor" className="block mt-4 p-3 rounded-lg text-center bg-teal-300 text-slate-950 font-semibold">Bot, alertas y backtest</Link>
    </section>
  );
}
