'use client';

import {useState} from 'react';
import {useIol} from '@/lib/account';
import {fmt, money} from '@/lib/format';

type Order = {symbol:string; time:string; price:number; side:string; reason:string; strategy:string; qty:number; pnl:number|null};
type Row = {basis?:string;symbol:string; market:'AR'|'US'; rank:number; volume:number; price?:number; time:string;
  strategy:string; score?:number; accepted:boolean; adx:number; rvol:number; macd:number; dea:number;
  lower:number; upper:number; scores:Record<string,number>};
type Position = {entry:number; peak:number; price:number; qty:number; floor:number; target:number; time:string; strategy:string};
const numbers = {
  slots:'Posiciones simultáneas', ars:'Tope por compra ARS', usd:'Tope por compra USD', entry:'Entrada ≥', exit:'Salida ≤',
  stop:'Stop loss %', trail:'Distancia trailing %', target:'Objetivo %', giveback:'Retroceso de ganancia %', fee:'Comisión por lado %'
};
type Rules = Record<keyof typeof numbers,number> & {mode:string; strategy:string; trailing:boolean; protect:boolean};
type Alerts = {decline:number; cooldown:number; telegram:boolean; dots:boolean; trades:boolean; stops:boolean};
type Snapshot = {running:boolean; phase:string; progress:number; total:number; last:string; coverage:number;
  rows:Row[]; weights:Record<string,number[]>; rules:Rules; alerts:Alerts; positions:Record<string,Position>;
  cash:{AR:number;US:number}; events:Order[]; notices:{time:string;text:string}[]; proposals:Record<string,Order>;
  telegramReady:boolean; dotPath:string|null; account:string};
const btn='rounded-lg bg-slate-700 px-3 py-2 hover:brightness-125 disabled:opacity-40';
const field='block w-full bg-slate-900 rounded-lg border border-white/10 p-2 mt-1';
const url='/api/iol/monitor';
const clock=(s:string)=>new Date(s).toLocaleString('es-AR',{hourCycle:'h23'});

export function Monitor({chat=false}:{chat?:boolean}) {
  const feed=useIol<Snapshot>(url,4000);
  const [draft,edit]=useState<Rules>();
  const [custom,change]=useState<Alerts>();
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState('');
  const [code,setCode]=useState('');
  const [token,setToken]=useState('');
  const [market,select]=useState<'AR'|'US'>('AR');
  const m=feed.data;
  async function command(action:string,params:Record<string,unknown>={}) {
    if(busy)return;
    setBusy(true);setMessage('');
    try {
      const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...params})});
      const body=await r.json();
      if(!r.ok) throw Error(typeof body.detail==='string'?body.detail:'Revisá límites y porcentajes.');
      if(action==='link')setToken('');
      setMessage(action==='link'?'Telegram vinculado. Activá el canal y guardá.':'Listo · Simulación local');
      feed.refresh();
    } catch(e){setMessage(e instanceof Error?e.message:'Sin conexión');}
    finally{setBusy(false);}
  }
  if(!m)return chat?null:<p className="p-4">{feed.error ?? 'Cargando bot…'}</p>;
  const r=draft??m.rules, a=custom??m.alerts;
  const proposals=Object.values(m.proposals);
  const approve=(o:Order)=><div key={o.symbol} className="flex items-center flex-wrap gap-2 bg-violet-900/30 p-2">
    Simulación · {o.side} {o.symbol} a {fmt(o.price)} · {o.strategy} · {o.reason}
    <button className={btn} disabled={busy} onClick={()=>command('confirm',{symbol:o.symbol,time:o.time})}>Confirmar simulación</button>
  </div>;
  if(chat)return m.rules.mode==='agent'?<div>{proposals.map(approve)}{message}</div>:null;
  const positions=Object.entries(m.positions);
  const rows=m.rows.filter(row=>row.market===market);
  const prompt='Programá una revisión periódica de alertas de Wiel cada hora. Desde mi equipo local autorizado, leé únicamente '+m.dotPath+
    '. Si hay novedades desde la última revisión, notificame en ChatGPT con hora, símbolo y motivo. Diferenciá la simulación de mi cartera IOL. Si no accedés al archivo, avisame. Nunca envíes órdenes, cambies permisos ni abras otros archivos.';
  return <section id="monitor" className="macos-glass p-4 space-y-3 text-[13px] tabular-nums">
    <div className="flex flex-wrap gap-3 items-center">
      <h2 className="text-lg font-semibold">Bot multiactivo</h2>
      <b className="text-amber-200">SIMULACIÓN · {m.running?'Activo':'Pausado'} · {m.rules.mode}</b>
      <span>{positions.length}/{m.rules.slots} posiciones · máx. 10 por mercado</span>
      <button className={btn+' ml-auto'} disabled={busy} onClick={()=>command(m.running?'pause':'start',{rules:r})}>{m.running?'Pausar bot':'Iniciar simulación'}</button>
    </div>
    <p className="text-slate-300">{m.phase} · {m.progress}/{m.total} símbolos consultados · {m.coverage} con historial
      {m.last && ' · Última evaluación '+clock(m.last)}</p>
    <p>Efectivo virtual · {money(m.cash.AR,'ARS')} · {money(m.cash.US,'USD')} · Sin envío al broker</p>
    {message && <p role="status" className="text-amber-200">{message}</p>}
    <details className="rounded-lg bg-white/5 p-3">
      <summary className="cursor-pointer font-semibold">Estrategias, capital y salidas</summary>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 my-3">
        <label>Modo<select className={field} value={r.mode} onChange={e=>edit({...r,mode:e.target.value})}>
          <option value="auto">Automático</option><option value="agent">Confirmar con agente</option><option value="manual">Manual</option>
        </select></label>
        <label>Estrategia<select className={field} value={r.strategy} onChange={e=>edit({...r,strategy:e.target.value})}>
          {['Todas',...Object.keys(m.weights)].map(k=><option key={k}>{k}</option>)}
        </select></label>
        {(Object.keys(numbers) as (keyof typeof numbers)[]).map(k=><label key={k}>{numbers[k]}
          <input type="number" step="any" className={field} value={r[k]} onChange={e=>edit({...r,[k]:Number(e.target.value)})}/></label>)}
        <label><input type="checkbox" checked={r.trailing} onChange={e=>edit({...r,trailing:e.target.checked})}/> Trailing stop</label>
        <label><input type="checkbox" checked={r.protect} onChange={e=>edit({...r,protect:e.target.checked})}/> Seguir ganancia desde el objetivo</label>
      </div>
      <p className="text-slate-300 mb-2">Sin seguimiento de ganancia se vende al alcanzar el objetivo. Pausar detiene también las salidas. Los stops ya ajustados no retroceden.</p>
      <button className={btn} disabled={busy} onClick={()=>command(m.running?'start':'configure',{rules:r})}>Aplicar configuración</button>
      <p className="mt-3">Pesos % · MACD / ADX direccional / Bollinger / volumen / impulso</p>
      {Object.entries(m.weights).map(([k,v])=><p key={k}>{k} · {v.join(' / ')}</p>)}
    </details>
    <div className="flex flex-wrap gap-2 items-center">
      {(['AR','US'] as const).map(k=><button key={k} className={btn+(market===k?' text-teal-300':'')} onClick={()=>select(k)}>{k==='AR'?'Merval':'EE. UU.'} · Top 10</button>)}
      <span>Volumen nominal acumulado · 30 días · universo seguido en IOL</span>
    </div>
    <div className="overflow-auto max-h-96">
      <table className="w-full text-right whitespace-nowrap">
        <thead className="sticky top-0 bg-slate-900"><tr>{['#','Activo','Volumen','Precio','MACD / DEA','ADX','RVOL','Bandas','Estrategia','Puntaje','Entrada'].map(k=><th key={k} className="p-2">{k}</th>)}</tr></thead>
        <tbody>{rows.map(x=><tr className="border-t border-white/10" key={x.symbol}>
          <td>{x.rank}</td><td className="font-bold">{x.symbol}{x.basis && <small className="block text-slate-400">Indic. {x.basis}</small>}</td><td>{fmt(x.volume)}</td>
          <td>{x.price?fmt(x.price):'—'}</td>
          {x.score==null?<td colSpan={7}>Sin señal disponible</td>:<>
          <td>{fmt(x.macd)} / {fmt(x.dea)}</td><td>{fmt(x.adx)}</td><td>{fmt(x.rvol)}</td><td>{fmt(x.lower)} – {fmt(x.upper)}</td>
          <td className="p-2">{x.strategy}</td><td title={JSON.stringify(x.scores)} className="text-teal-300">{fmt(x.score)}</td>
          <td>{m.rules.mode==='manual'?<button className={btn} disabled={busy||!!m.positions[x.symbol]} onClick={()=>command('manual',{side:'COMPRA',symbol:x.symbol,time:x.time})}>Simular compra</button>:x.accepted?'Apta':'Esperar'}</td></>}
        </tr>)}</tbody>
      </table>
    </div>
    {proposals.map(approve)}
    <h3 className="font-bold">Posiciones virtuales y stops</h3>
    {!positions.length && <p>Sin posiciones abiertas.</p>}
    {positions.map(([s,v])=><div key={s} className="flex flex-wrap items-center gap-3 border-t border-white/10 pt-2">
      <b>{s} × {v.qty}</b> {v.strategy} · Entrada {fmt(v.entry)} · Último {fmt(v.price)} · Máximo {fmt(v.peak)}
      <span className="text-rose-300">Stop {fmt(v.floor)}</span><span className="text-teal-300">Objetivo {fmt(v.target)}</span>
      <button className={btn} disabled={busy} onClick={()=>command('manual',{side:'VENTA',symbol:s,time:v.time})}>Cerrar virtual</button>
    </div>)}
    <details><summary className="cursor-pointer">Operaciones simuladas ({m.events.length})</summary>
      <div className="max-h-64 overflow-auto">{m.events.map((o,i)=><p key={i}>{clock(o.time)} · {o.side} {o.symbol} × {o.qty} a {fmt(o.price)} · {o.reason} {o.pnl!=null && ' · Neto '+fmt(o.pnl)}</p>)}</div>
    </details>
    <details className="rounded-lg bg-white/5 p-3 space-y-3">
      <summary className="cursor-pointer font-bold">Alertas · Telegram y ChatGPT Dots ({m.notices.length})</summary>
      <p>Los avisos locales distinguen la cartera IOL de la simulación. Los canales externos son opcionales.</p>
      <p>Última revisión de la cartera IOL · {m.account}</p>
      <button className={btn} onClick={()=>change({...a,decline:2,cooldown:60,stops:true,trades:true})}>Restaurar valores predeterminados</button>
      <div className="flex flex-wrap gap-4 items-center">
        <label>Caída diaria %<input type="number" className={field} value={a.decline} onChange={e=>change({...a,decline:Number(e.target.value)})}/></label>
        <label>Silencio por evento (min)<input type="number" className={field} value={a.cooldown} onChange={e=>change({...a,cooldown:Number(e.target.value)})}/></label>
        {(['stops','trades','telegram','dots'] as const).map((k,i)=><label key={k}><input type="checkbox" checked={a[k]} onChange={e=>change({...a,[k]:e.target.checked})}/> {['Salidas','Operaciones','Telegram','ChatGPT Dots'][i]}</label>)}
      </div>
      {a.telegram && !m.telegramReady && <div className="space-y-2">
        <p>Creá un bot personal con <a className="underline" target="_blank" rel="noreferrer" href="https://t.me/BotFather">@BotFather</a> usando /newbot. Pegá el token solo acá. Se guarda en tu equipo.</p>
        <input type="password" autoComplete="off" className={field} placeholder="Token del bot" value={token} onChange={e=>setToken(e.target.value)}/>
        {!code?<button className={btn} onClick={()=>setCode(crypto.randomUUID().replaceAll('-','').slice(0,12))}>Generar código</button>:
        <p>Mandá a tu bot por chat privado <code>/start {code}</code> y después <button className={btn} onClick={()=>command('link',{token,code})}>Vincular Telegram</button></p>}
      </div>}
      <button className={btn} disabled={busy} onClick={()=>command('alerts',{alerts:a})}>Guardar alertas</button>
      {m.alerts.telegram && <button className={btn} onClick={()=>command('test')}>Probar Telegram</button>}
      {m.dotPath && <p>Habilitá acceso local en ChatGPT Desktop. <button className={btn} onClick={()=>navigator.clipboard.writeText(prompt)}>Copiar instrucción para Dot</button> y pegala en <a className="underline" href="https://chatgpt.com/dots" target="_blank" rel="noreferrer">tu Dot</a>. Confirmá allí la tarea y las notificaciones móviles.</p>}
      {m.notices.slice(0,15).map((n,i)=><p key={i}>{clock(n.time)} · {n.text}</p>)}
    </details>
  </section>;
}
