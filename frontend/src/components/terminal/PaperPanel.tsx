'use client';

import { useTerminal } from '@/context/TerminalContext';
import { money, fmt } from '@/lib/format';

const btn = 'rounded-lg bg-slate-700 px-3 py-2 disabled:opacity-40 hover:brightness-125';
const fields = {qty:'Unidades',sl:'Stop loss % (0 desactiva)',tp:'Take profit %',fee:'Comisión %',capital:'Capital inicial'};

export function Proposal() {
  const {paper:p, selectedAsset:a} = useTerminal();
  if (p.mode !== 'agent') return null;
  return <div className="p-3 my-2 rounded-lg border border-violet-400/40 text-sm space-y-2">
    <b>Simulación · {a.symbol}</b>
    {p.proposal ? <>
      <p>{p.proposal.side} · {p.book.entry?.qty ?? p.cfg.qty} a {money(a.price,a.currency)}</p>
      <p>{p.proposal.reason}</p>
      <button className={btn} disabled={!p.ready || !p.live}
        onClick={() => p.proposal && p.execute(p.proposal.side, p.proposal.reason)}>Confirmar simulación</button>
    </> : <p>Sin propuesta para tu posición. Señal actual · {p.signal.action}</p>}
    {p.book.fills[0] && <p>Última simulación · {p.book.fills[0].side} a {money(p.book.fills[0].price,a.currency)}</p>}
  </div>;
}

export function PaperPanel() {
  const {paper:p, selectedAsset:a, openAgent, candles, timeframe} = useTerminal();
  const cash = (v:number) => money(v,a.currency);
  const {entry,fills} = p.book;
  const r = p.report;
  const trades = (rows: typeof fills) => <div className="max-h-48 overflow-y-auto">
    {rows.map((t,i) => <div key={i} className="border-t border-white/10 py-2">
      <span className={t.side === 'COMPRA' ? 'text-teal-300' : 'text-rose-300'}>{t.side}</span>
      {' '}{t.qty} × {cash(t.price)} {t.pnl !== undefined && '· Neto ' + cash(t.pnl)}
      <div className="text-slate-400">{new Date(t.time).toLocaleString('es-AR')} · {t.reason}</div>
    </div>)}
  </div>;
  return <div className="space-y-3 text-[13px] tabular-nums">
    <p className="rounded-lg bg-amber-300/10 p-2 text-amber-200">Laboratorio independiente · {a.symbol} · {timeframe} · No modifica el bot multiactivo</p>
    <label className="block">Modo
      <select aria-label="Modo de operación" value={p.mode} onChange={e=>p.setMode(e.target.value as typeof p.mode)}
        className="mt-1 w-full rounded-lg bg-slate-800 p-2">
        <option value="manual">Manual</option>
        <option value="agent">Con confirmación del agente</option>
        <option value="auto">Automático</option>
      </select>
    </label>
    <div className="grid grid-cols-2 gap-2">
      {(Object.keys(fields) as Array<keyof typeof fields>).map(k=><label key={k} className="block text-slate-300">
        {fields[k]}<input className="w-full macos-inset p-2 mt-1" type="number" step="any"
          disabled={p.running || (k==='capital' && !!fills.length)} value={p.settings[k]}
          onChange={e=>p.setSettings({...p.settings,[k]:e.target.value})}/>
      </label>)}
    </div>
    {!p.valid && <p role="alert">Revisá capital, unidades enteras y porcentajes.</p>}
    <p>Efectivo virtual · {cash(p.book.cash)}<br/>Posición · {entry?.qty ?? 0} {a.symbol}</p>
    {entry && <p>Entrada · {cash(entry.price)}<br/>Stop loss · {p.cfg.sl ? cash(entry.price*(1-p.cfg.sl/100)) : 'Desactivado'}<br/>Take profit · {cash(entry.price*(1+p.cfg.tp/100))}</p>}
    {!p.live && <p>Esperando cotización de IOL. Verificá que el mercado esté activado.</p>}
    {p.mode === 'manual' ? <div className="flex gap-2">
      <button className={btn+' text-teal-300'} disabled={!p.canBuy || !p.live} onClick={()=>p.execute('COMPRA','Manual')}>Simular compra</button>
      <button className={btn+' text-rose-300'} disabled={!p.canSell || !p.live} onClick={()=>p.execute('VENTA','Manual')}>Simular venta</button>
    </div> : p.mode === 'agent' ?
      <button className={btn} onClick={openAgent}>Revisar propuesta en el chat</button> :
      <button className={btn+' w-full text-teal-200'} disabled={!p.running && (!p.valid || !p.live || (!entry && candles.length < 35))}
        onClick={p.toggle}>{p.running ? 'Pausar bot' : 'Activar bot simulado'}</button>}
    <p className="text-slate-400">{!entry && !p.canBuy ? 'Revisá el efectivo y la cantidad. ' : ''}
      {p.mode === 'auto' ? 'Una posición por activo. Evalúa señales y salidas mientras esta pestaña y el activo sigan abiertos. Cambiar la configuración lo pausa.' :
       'Solo opera al confirmar. Los niveles de salida son referencias.'}
      {candles.length < 35 && ' Para más historial elegí 1D.'}</p>
    <b>Operaciones simuladas · {fills.length}</b>
    {trades(fills)}
    {!!fills.length && <button className={btn} onClick={()=>{if(window.confirm('¿Borrar la simulación de '+a.symbol+'?'))p.reset();}}>Reiniciar simulación</button>}
    <div className="border-t border-white/10 pt-3 space-y-2">
      <button className={btn+' w-full'} disabled={!p.valid || candles.length <= 35} onClick={p.replay}>Ejecutar backtest · {candles.length} velas</button>
      <p className="text-slate-400">35 velas iniciales para indicadores. Señal y stops al cierre, ejecución en la apertura siguiente. Comisión por lado, sin deslizamiento.</p>
      {r && <div className="space-y-2">
        <b>Backtest · {new Date(r.start).toLocaleDateString('es-AR')} – {new Date(r.end).toLocaleDateString('es-AR')}</b>
        <p>Capital final · {cash(r.equity)}<br/>Resultado · {cash(r.profit)} ({fmt(100*r.profit/p.cfg.capital)} %)<br/>
        Caída máxima · {fmt(r.drawdown)} %<br/>Aciertos · {r.win == null ? '—' : fmt(r.win)+' %'}<br/>
        Comisiones · {cash(r.fees)}<br/>Ejecuciones · {r.fills.length} {r.entry && '· Posición abierta'}</p>
        {trades(r.fills)}
      </div>}
    </div>
  </div>;
}
