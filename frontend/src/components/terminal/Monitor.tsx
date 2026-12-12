'use client';

import {useState,useRef,useEffect} from 'react';
import { Bot, SlidersHorizontal, Pause, Play, Activity, ArrowDownRight, ArrowUpRight } from 'lucide-react';
import {useTerminal} from '@/context/TerminalContext';
import {useIol} from '@/lib/account';
import {fmt, money} from '@/lib/format';

type Order = {symbol:string; time:string; price:number; side:string; reason:string; strategy:string; qty:number; pnl:number|null};
type Outcome = {bonus:number;wins:number;losses:number;count:number};
type Row = {rsi?:number;reason?:string;learning?:{asset:Outcome;pair:Outcome;strategy:number;branch:number};priority:number; exploratory:boolean;basis?:string;symbol:string; market:'AR'|'US'; rank:number; volume:number; price?:number; time:string;
  strategy:string; score?:number; accepted:boolean; adx:number; rvol:number; macd:number; dea:number;
  lower:number; upper:number; scores:Record<string,number>};
type Position = {short?:boolean;multiple?:number;margin?:number;debt?:number;option?:OptionQuote|null;cost:number;entry:number; peak:number; price:number; qty:number; floor:number; target:number; time:string; strategy:string};
const numbers = {
  slots:'Posiciones simultáneas', ars:'Tope por compra ARS', usd:'Tope por compra USD', entry:'Entrada ≥', exit:'Salida ≤',
  stop:'Stop loss %', trail:'Distancia trailing %', target:'Objetivo %', giveback:'Retroceso de ganancia %', fee:'Comisión por lado %'
};
type Rules = Record<keyof typeof numbers,number> & {short?:boolean;leverage?:boolean;options?:boolean;entries:boolean; overrides: Record<string,string>; mode:string; strategy:string; rotate:boolean; fast:boolean; trailing:boolean; protect:boolean};
type Alerts = {decline:number; cooldown:number; telegram:boolean; dots:boolean; trades:boolean; stops:boolean};
type MarketPnl = {realized:number;floating:number;total:number;percent:number;count:number};
type Total = {value:number; rate:number; time:string};
type OptionQuote = {symbol:string;kind:'C'|'P';strike:number;expiry:string;bid:number;ask:number;time:string};
type Budget = {limit:number;loss:number;reserved:number;available:number};
type Snapshot = {regimes?:Record<string,{trend:string;bears:number;count:number}>;generation?:number;locked?:boolean;risk?:Record<'AR'|'US',Budget>;optionQuotes?:OptionQuote[];optionError?:string;confirmed?:Total; markets:Record<string,string>; failures:number; authRequired:boolean;
  pnl: Record<'AR'|'US',MarketPnl>;
  rewards: Record<string,{wins:number;losses:number;count:number;bonus:number}>;
  deadline:string|null;
  running:boolean; phase:string; progress:number; total:number; last:string; coverage:number;
  rows:Row[]; weights:Record<string,number[]>; rules:Rules; alerts:Alerts; positions:Record<string,Position>;
  cash:{AR:number;US:number}; events:Order[]; notices:{time:string;text:string}[]; proposals:Record<string,Order>;
  telegramReady:boolean; dotPath:string|null; account:string};
const btn='rounded-lg bg-slate-700 px-3 py-2 hover:brightness-125 disabled:opacity-40';
const field='block w-full bg-slate-900 rounded-lg border border-white/10 p-2 mt-1';
const url='/api/iol/monitor';
const clock=(s:string)=>new Date(s).toLocaleString('es-AR',{hourCycle:'h23'});

function Result({value, currency}:{value:number;currency:'ARS'|'USD'}) {
  return <span className={value>0?'text-teal-300':value<0?'text-rose-300':'text-slate-300'}>
    {value>0?'+':value<0?'−':''}{money(Math.abs(value),currency)}
  </span>;
}

export function PnlStrip({data,rate}:{data?: Snapshot;rate?:number|null}) {
  const {argentina} = useTerminal();
  const pf = argentina.data;
  const totalVal = pf?.total_valuation ?? null;
  const exchange = pf?.exchange_rate ?? rate ?? data?.confirmed?.rate ?? null;
  const pnlPost = pf?.portfolio_gain_amount ?? null;
  const pnlPostPct = pf?.portfolio_gain_pct ?? null;

  const positions = pf?.positions ?? [];
  const usdCedears = positions.filter(p => p.asset.currency === 'USD');
  const arsPositions = positions.filter(p => p.asset.currency === 'ARS');
  const usdValArs = usdCedears.reduce((acc, p) => acc + (p.valuation ?? 0), 0);
  const arsValArs = arsPositions.reduce((acc, p) => acc + (p.valuation ?? 0), 0);
  const usdValUsd = exchange && exchange > 0 ? usdValArs / exchange : null;
  const arsFree = pf?.balances.arg_ars?.available.t0 ?? 0;
  const usdFree = pf?.balances.arg_usd?.available.t0 ?? 0;
  const usdAvgChg = usdCedears.length
    ? usdCedears.reduce((acc, p) => acc + p.daily_change_pct, 0) / usdCedears.length
    : 0;
  const arsAvgChg = arsPositions.length
    ? arsPositions.reduce((acc, p) => acc + p.daily_change_pct, 0) / arsPositions.length
    : 0;

  return <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
    <div className="rounded-xl border border-teal-300/30 bg-gradient-to-r from-teal-500/15 to-sky-500/10 px-5 py-4 tabular-nums">
      <div className="flex items-center justify-between text-teal-100 text-xs font-bold uppercase tracking-wider">
        <span>Cuenta IOL · Resultado de cartera</span>
        <button
          type="button"
          onClick={() => argentina.refresh()}
          className="text-[11px] font-semibold px-2 py-0.5 rounded bg-white/10 hover:bg-white/20 text-white cursor-pointer"
        >
          Actualizar
        </button>
      </div>
      <div className="text-[26px] leading-tight my-1.5 font-bold">
        {pnlPost !== null ? <Result value={pnlPost} currency="ARS"/> : '—'}
        {pnlPostPct !== null && (
          <small className="ml-2 text-sm text-slate-300">
            {pnlPostPct >= 0 ? '+' : ''}{fmt(pnlPostPct)} %
          </small>
        )}
      </div>
      <div className="text-xs text-slate-200 flex flex-wrap gap-x-3 gap-y-0.5">
        <span>Patrimonio: <strong>{totalVal !== null ? money(totalVal, 'ARS') : '—'}</strong></span>
      </div>
      <div className="text-[11px] text-slate-400 mt-1">
        IOL · {argentina.cached ? 'Último dato disponible · ' : ''} {positions.length} posiciones abiertas{exchange ? ` · US$ 1 = $ ${fmt(exchange)}` : ''}
      </div>
    </div>

    <div className="rounded-xl border border-white/10 bg-slate-950/45 px-5 py-4 tabular-nums">
      <div className="flex justify-between items-center text-xs text-slate-300">
        <b>Activos en USD · Cuenta IOL</b>
        <span className="text-teal-300">{usdCedears.length} abiertas</span>
      </div>
      <div className="text-[23px] font-semibold my-1 text-white">
        {usdValUsd !== null ? money(usdValUsd, 'USD') : money(usdValArs, 'ARS')}{' '}
        <small className={`text-sm ${usdAvgChg >= 0 ? 'text-teal-300' : 'text-rose-300'}`}>
          {usdAvgChg >= 0 ? '+' : ''}{fmt(usdAvgChg)} % día
        </small>
      </div>
      <div className="flex gap-4 flex-wrap text-xs text-slate-300">
        <span>Equiv. {money(usdValArs, 'ARS')}</span>
        <span>Libre: <strong className="text-white">{money(usdFree, 'USD')}</strong></span>
      </div>
    </div>

    <div className="rounded-xl border border-white/10 bg-slate-950/45 px-5 py-4 tabular-nums">
      <div className="flex justify-between items-center text-xs text-slate-300">
        <b>Activos en ARS · Cuenta IOL</b>
        <span className="text-teal-300">{arsPositions.length} abiertas</span>
      </div>
      <div className="text-[23px] font-semibold my-1 text-white">
        {money(arsValArs, 'ARS')}{' '}
        <small className={`text-sm ${arsAvgChg >= 0 ? 'text-teal-300' : 'text-rose-300'}`}>
          {arsAvgChg >= 0 ? '+' : ''}{fmt(arsAvgChg)} % día
        </small>
      </div>
      <div className="flex gap-4 flex-wrap text-xs text-slate-300">
        <span>{arsPositions.length} posiciones en ARS</span>
        <span>Libre: <strong className="text-white">{money(arsFree, 'ARS')}</strong></span>
      </div>
    </div>
  </div>;
}

export function DashboardPnl() {
  const rate=useTerminal().argentina.data?.exchange_rate;
  return <div className="px-3 pb-2"><PnlStrip rate={rate}/></div>;
}

type IolOperation = {
  symbol: string;
  quantity: number;
  amount: number;
  price: number;
  currency: 'ARS' | 'USD';
  market: string;
  term: string;
  transaction_id: number;
  order_date: string;
  type: string;
  status: string;
  description?: string;
};
type IolActivities = { operations?: IolOperation[]; movements?: unknown[] };

export function Monitor({chat=false,rate}:{chat?:boolean;rate?:number|null}) {
  const {argentina} = useTerminal();
  const activities = useIol<IolActivities>('/api/iol/activities', 30000);
  const feed=useIol<Snapshot>(url,4000);
  const [contract,pick]=useState('');
  const [lots,size]=useState(1);
  const [draft,edit]=useState<Rules>();
  const [custom,change]=useState<Alerts>();
  const m=feed.data;
  const riskPanel=useRef<HTMLDetailsElement>(null);
  const [riskOpen,showRisk]=useState(false);
  useEffect(()=>{
    if(chat || !m)return;
    const openFromLink=()=>{
      if(window.location.hash==='#riesgo'){
        showRisk(true);
        riskPanel.current?.scrollIntoView({block:'center'});
      }
    };
    openFromLink();
    window.addEventListener('hashchange',openFromLink);
    return ()=>window.removeEventListener('hashchange',openFromLink);
  },[chat,!!m]);
  const settings=useRef<HTMLDetailsElement>(null);
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState('');
  const [code,setCode]=useState('');
  const [token,setToken]=useState('');
  const [market,select]=useState<'AR'|'US'>('AR');
  async function command(action:string,params:Record<string,unknown>={}) {
    if(busy)return;
    setBusy(true);setMessage('');
    try {
      const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...params})});
      const body=await r.json();
      if(!r.ok) throw Error(typeof body.detail==='string'?body.detail:'Revisá límites y porcentajes.');
      if(action==='link')setToken('');
      if(params.rules)edit(undefined);
      setMessage(action==='close_all' ? `Bot pausado. Posiciones simuladas cerradas: ${body.closed}. Propuestas canceladas.`
        : action==='link'?'Telegram vinculado. Activá el canal y guardá.':'Listo · Simulación local');
      feed.refresh();
    } catch(e){setMessage(e instanceof Error?e.message:'Sin conexión');}
    finally{setBusy(false);}
  }
  if(!m)return chat?null:<p className="p-4">{feed.error ?? 'Cargando bot…'}</p>;
  const r=draft??m.rules, a=custom??m.alerts;
  const proposals=Object.values(m.proposals);
  const approve=(o:Order)=><div key={o.symbol} className="flex items-center flex-wrap gap-2 bg-violet-900/30 p-2">
    Simulación · {m.rules.short?(o.side==='COMPRA'?'Abrir corto':'Cubrir corto'):o.side} {o.symbol} a {fmt(o.price)} · {o.strategy} · {o.reason}
    <button className={btn} disabled={busy} onClick={()=>command('confirm',{symbol:o.symbol,time:o.time})}>Confirmar simulación</button>
  </div>;
  if(chat)return m.rules.mode==='agent'?<div>{proposals.map(approve)}{message}</div>:null;
  const positions=Object.entries(m.positions);
  const currency=(s:string)=>m.markets?.[s]==='US'?'USD':'ARS';
  const apply=(patch:Partial<Rules>)=>command(m.running?'start':'configure',{rules:{...m.rules,...patch}});
  const assign=(s:string,strategy:string)=>{
    const overrides={...m.rules.overrides};
    if(strategy) overrides[s]=strategy; else delete overrides[s];
    void apply({overrides});
  };
  const strategyPicker=(s:string,current:string)=><select aria-label={'Estrategia de '+s} value={m.rules.overrides?.[s]??''}
    className="max-w-[155px] rounded-md bg-slate-800 border border-white/10 p-1.5" disabled={busy}
    onChange={e=>assign(s,e.target.value)}>
    <option value="">Auto · {current}</option>
    {Object.keys(m.weights).map(k=><option key={k}>{k}</option>)}
  </select>;
  const stale = !!feed.error || !m.last || Date.now()-Date.parse(m.last)>90000 || m.failures>0;

  const rows=m.rows.filter(row=>row.market===market);
  const quotes=(m.optionQuotes??[]).filter(x=>x.ask>0&&!m.positions[x.symbol]);
  const option=quotes.find(x=>x.symbol===contract);
  const premium=option ? option.ask*100*lots*(1+m.rules.fee/100) : 0;
  const overBudget=premium>Math.min(m.risk?.AR.available??0,m.cash.AR) || (option?.ask??0)*100*lots>m.rules.ars;
  const prompt='Programá una revisión periódica de alertas de Wiel cada hora. Desde mi equipo local autorizado, leé únicamente '+m.dotPath+
    '. Si hay novedades desde la última revisión, notificame en ChatGPT con hora, símbolo y motivo. Diferenciá la simulación de mi cartera IOL. Si no accedés al archivo, avisame. Nunca envíes órdenes, cambies permisos ni abras otros archivos.';
  return <section id="monitor" className="space-y-3 text-[13px] tabular-nums max-w-[1800px] mx-auto pt-2">
    <div className="flex flex-wrap gap-3 items-center px-1 lg:sticky lg:top-[56px] z-10 bg-[#080f1f] py-2 rounded-xl">
      <span className="rounded-xl bg-teal-300/10 text-teal-200 p-2.5"><Bot size={24}/></span>
      <div><h2 className="text-[21px] font-bold leading-tight">Bot multiactivo · Cuenta IOL</h2>
      <span className="text-slate-400">Simulación de Wiel · {positions.length}/{m.rules.slots} posiciones · {m.running?'Bot activo':'Pausado'}</span></div>
      <div className="flex items-center gap-1 rounded-xl p-1 border border-white/10 bg-slate-950/70 sm:ml-auto" role="group" aria-label="Modo del bot">
        {Object.entries({auto:'Automático',agent:'Con agente',manual:'Manual'}).map(([mode,label])=>
          <button key={mode} type="button" disabled={busy || mode===m.rules.mode} aria-pressed={mode===m.rules.mode}
            className={'px-3 py-2.5 rounded-lg font-semibold '+(mode===m.rules.mode?'bg-teal-300 text-slate-950':'text-slate-300 hover:bg-white/10')}
            onClick={()=>apply({mode})}>{label}</button>)}
      </div>
      <button className="flex items-center gap-2 rounded-lg bg-violet-300 text-slate-950 font-bold px-4 py-3"
        onClick={()=>{if(settings.current){settings.current.open=!settings.current.open;if(settings.current.open)settings.current.scrollIntoView({block:'nearest'});}}}>
        <SlidersHorizontal size={16}/> Estrategia · {m.rules.strategy}</button>
      <button type="button" aria-controls="riesgo" aria-expanded={riskOpen}
        className="rounded-lg border border-indigo-300/60 bg-indigo-400/15 text-indigo-100 font-semibold px-4 py-3 hover:bg-indigo-400/25"
        onClick={()=>{
          showRisk(!riskOpen);
          if(!riskOpen)riskPanel.current?.scrollIntoView({block:'center'});
        }}>Apalancamiento y opciones</button>
      <button className={btn} disabled={busy||m.locked} onClick={()=>apply({entries:!m.rules.entries})}>{m.rules.entries?'Pausar compras':'Habilitar compras'}</button>
      <button className={btn+' flex items-center gap-2 border border-white/10'} disabled={busy} onClick={()=>command(m.running?'pause':'start',{rules:m.rules})}>
        {m.running?<Pause size={15}/>:<Play size={15}/>}{m.running?'Pausar todo':'Iniciar bot'}</button>
      <button className={btn+' text-rose-200'} disabled={busy || !positions.length}
        onClick={()=>{
          if(window.confirm('¿Cerrar todas las posiciones simuladas al último precio registrado, que puede estar desactualizado? Se pausará el bot y se cancelarán las propuestas. No se enviarán órdenes a IOL.'))
            void command('close_all',{confirmed:true});
        }}>Cerrar todo simulado</button>
    </div>
    <div className="flex gap-3 flex-wrap items-center text-xs text-slate-300">
      <span className={stale?'text-amber-300':'text-teal-300'}>● {stale?'Verificando precios':'Último cálculo'} · {m.last?clock(m.last):'en espera'}</span>
      <span>{feed.error ?? m.phase}</span>
      {m.authRequired && <form method="post" target="_blank" rel="noopener" action={`http://127.0.0.1:${Number(process.env.NEXT_PUBLIC_WIEL_PORT||8000)}/iol/connect`}>
        <button className="text-amber-200 underline">Renovar autorización</button></form>}
      <span>{m.locked?'Compras bloqueadas por pérdida del 10%.':!m.running?'Entradas y salidas automáticas pausadas, incluidos los stops.':m.rules.mode==='manual'?'Solo botones manuales. Los stops avisan.':m.rules.mode==='agent'?'Confirmá cada entrada y salida desde el agente.':m.rules.entries?'Compras y salidas automáticas':'Solo salidas automáticas'}</span>
    </div>
    {m.locked && <p role="alert" className="rounded-xl border border-rose-400/50 bg-rose-950/60 p-3 text-rose-100">
      Límite del 10% alcanzado. Todas las compras están bloqueadas en ambos mercados, incluso al reiniciar. Los cierres siguen disponibles.
    </p>}
    {m.pnl && <PnlStrip data={m} rate={feed.error?null:rate}/>}
    <div className="flex gap-4 flex-wrap text-slate-300">
      <span>{m.rules.short?'Cortos simulados · 1 min':m.rules.fast?'Intradiario · 1 min':'Diario'}</span>
      {m.rules.short && Object.entries(m.regimes??{}).map(([k,v])=><span key={k}>{k} · {v.trend} · {v.bears}/{v.count} en baja</span>)}
      {m.deadline && <span>Fin de sesión · {clock(m.deadline)}</span>}
      <span>Comisión por lado · {m.rules.fee} %</span>
      {m.rules.rotate && <span className="text-amber-200">Rotación activa · permite entradas bajo el umbral</span>}
    </div>


    {message && <p role="status" className="text-amber-200">{message}</p>}
    <details id="riesgo" ref={riskPanel} open={riskOpen} onToggle={e=>showRisk(e.currentTarget.open)}
      className="scroll-mt-28 rounded-xl border border-indigo-300/25 bg-indigo-950/25 p-3">
      <summary className="cursor-pointer font-semibold">Riesgo simulado · {m.risk ? <>{m.rules.leverage?(m.rules.short?'Margen escalonado':'Margen 2×'):'Sin apalancamiento'} · Opciones {m.rules.options?'habilitadas':'apagadas'}</> : 'Configuración no disponible'}</summary>
      {!m.risk ? <p role="status" className="mt-3 text-amber-200">
        El backend conectado todavía no ofrece margen 2× ni opciones GGAL. Actualizá y reiniciá el backend de Wiel para habilitar los controles. Solo se aplican al simulador local.
      </p> : <>
      <div className="my-3 grid gap-3 sm:grid-cols-2">
        {(['AR','US'] as const).map(k=>{
          const b=m.risk![k], unit=k==='AR'?'ARS':'USD';
          return <div key={k} className="rounded-lg bg-slate-950/50 p-3">
            <b>{unit} · Límite {money(b.limit,unit)}</b>
            <p>Reservado {money(b.reserved,unit)} · Pérdidas {money(b.loss,unit)}</p>
            <p className="text-sky-200">Disponible para riesgo {money(m.locked?0:b.available,unit)}</p>
          </div>;
        })}
      </div>
      <p className="mb-3 text-slate-300">Margen y primas comparten el 10% inicial de cada moneda. Las ganancias no reponen pérdidas. Si se pierde ese 10% en una moneda, se bloquean todas las entradas. La simulación 2× no cobra intereses.</p>
      <div className="flex gap-3 flex-wrap">
        <button className={btn} disabled={busy||(!m.rules.leverage&&m.locked)} aria-pressed={!!m.rules.leverage}
          onClick={()=>apply({leverage:!m.rules.leverage})}>{m.rules.leverage?'Desactivar':'Activar'} {m.rules.short?'margen en el décimo cupo por mercado (AR 2×, US 3×)':'margen aislado 2× para nuevas compras de acciones'}</button>
        <button className={btn} disabled={busy||m.rules.short||(!m.rules.options&&m.locked)} aria-pressed={!!m.rules.options}
          onClick={()=>apply({options:!m.rules.options})}>{m.rules.options?'Desactivar':'Activar'} compra manual de opciones GGAL</button>
      </div>
      {m.rules.options && !m.locked && <div className="mt-3 space-y-2">
        <p>Solo compras simuladas sin financiación. Cada lote equivale a 100 unidades. Se compra a la oferta y se cierra a la demanda. Al vencer se liquida el valor intrínseco.</p>
        {m.optionError && <p className="text-amber-300">{m.optionError}</p>}
        <div className="flex flex-wrap gap-3 items-end">
          <label>Contrato GGAL<select value={option?.symbol??''} className={field} onChange={e=>pick(e.target.value)}>
            <option value="">{quotes.length?'Elegí un contrato':'Sin ofertas vigentes'}</option>
            {quotes.map(q=><option key={q.symbol} value={q.symbol}>{q.symbol} · {q.kind==='C'?'Call':'Put'} · {fmt(q.strike)} · {q.expiry.slice(0,10)}</option>)}
          </select></label>
          <label>Lotes<input type="number" min={1} max={10000} step={1} value={lots} onChange={e=>size(Number(e.target.value))} className={field}/></label>
          <button className={btn} disabled={busy||!!m.optionError||!option||!Number.isInteger(lots)||lots<1||lots>10000||overBudget||!m.rules.entries||m.pnl.AR.count>=10||positions.length>=m.rules.slots}
            onClick={()=>option&&command('buy_option',{symbol:option.symbol,time:option.time,lots})}>Simular compra</button>
        </div>
        {(positions.length>=m.rules.slots||m.pnl.AR.count>=10)&&<p>Sin cupos disponibles. Cerrá una posición para liberar un cupo.</p>}
        {option&&<p>Oferta {fmt(option.ask)} · Demanda {fmt(option.bid)} · Total con comisión {money(premium,'ARS')} {overBudget?'· Supera el límite disponible':''}</p>}
      </div>}
      </>}
    </details>
    <details ref={settings} className="rounded-lg bg-white/5 p-3">
      <summary className="cursor-pointer font-semibold">Estrategias, capital y salidas</summary>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 my-3">
        <label>Estrategia<select className={field} value={r.strategy} onChange={e=>edit({...r,strategy:e.target.value})}>
          {['Todas',...Object.keys(m.weights)].map(k=><option key={k}>{k}</option>)}
        </select></label>
        {(Object.keys(numbers) as (keyof typeof numbers)[]).map(k=><label key={k}>{numbers[k]}
          <input type="number" step="any" className={field} value={r[k]} onChange={e=>edit({...r,[k]:Number(e.target.value)})}/></label>)}
        <label><input type="checkbox" disabled={positions.length>0} checked={!!r.short}
          onChange={e=>edit({...r,short:e.target.checked,fast:true,rotate:false,options:false,leverage:false})}/> Solo cortos simulados · 50 min</label>
        <label><input type="checkbox" disabled={r.short} checked={r.fast} onChange={e=>edit({...r,fast:e.target.checked})}/> {r.short?'Sesión intradiaria':'Sesión rápida · 3 horas'}</label>
        <label><input type="checkbox" disabled={r.short} checked={r.rotate} onChange={e=>edit({...r,rotate:e.target.checked})}/> Completar cupos bajo el umbral</label>
        <label><input type="checkbox" checked={r.trailing} onChange={e=>edit({...r,trailing:e.target.checked})}/> Trailing stop</label>
        <label><input type="checkbox" checked={r.protect} onChange={e=>edit({...r,protect:e.target.checked})}/> Seguir ganancia desde el objetivo</label>
      </div>
      <p className="text-slate-300 mb-2">Sin seguimiento de ganancia se vende al alcanzar el objetivo. Pausar detiene también las salidas. Los stops ya ajustados no retroceden.</p>
      <button className={btn} disabled={busy} onClick={()=>command(m.running?'start':'configure',{rules:r})}>Aplicar configuración</button>
      <p className="mt-3">Pesos % · MACD / ADX direccional / Bollinger / volumen / impulso{m.rules.short?' / RSI':''}</p>
      {Object.entries(m.weights).map(([k,v])=><p key={k}>{k} · {v.join(' / ')}</p>)}
    </details>
    {proposals.map(approve)}
      <section className="macos-glass overflow-hidden min-w-0">
        <div className="flex flex-wrap justify-between gap-2 items-center px-4 py-3">
          <h3 className="text-base font-bold">Posiciones simuladas de Wiel · {positions.length}</h3>
          <span className="text-xs text-slate-400">Efectivo · {money(m.cash.AR,'ARS')} / {money(m.cash.US,'USD')}</span>
        </div>
        <div className="overflow-auto max-h-[345px]">
          <table className="w-full text-right whitespace-nowrap text-[12px]">
            <thead className="sticky top-0 bg-[#142137] text-slate-300"><tr>{['Activo','Estrategia','Entrada','Precio','PnL abierto','Stop','Objetivo',''].map(t=><th key={t} className="px-2 py-2">{t}</th>)}</tr></thead>
            <tbody>{positions.map(([s,v])=>{
              const row=m.rows.find(x=>x.symbol===s);
              const sync=(!!v.option || (row?.time===v.time && row.price===v.price && !!row.scores)) && Date.now()-Date.parse(v.time)<120000;
              return <tr key={s} className="border-t border-white/5 hover:bg-white/5">
                <td className="text-left px-3 py-1.5"><b>{s}</b> × {v.qty}{v.short?' · Corto '+v.multiple+'×':v.debt?' · 2×':''}
                  <div className={sync?'text-teal-300 text-[10px]':'text-amber-300 text-[10px]'}>{sync?(v.option?'Demanda':row?.basis):'Sin sincronizar'} · {v.time.slice(11,19)}</div></td>
                <td>{v.option?<>GGAL · {v.strategy} · {v.qty/100} lotes</>:strategyPicker(s,v.strategy)}</td>
                <td className="px-2">{fmt(v.entry)}</td><td className="px-2">{fmt(v.price)}</td>
                <td className="px-2 font-semibold"><Result value={Math.max(0,v.short?(v.margin??0)+(v.entry-v.price)*v.qty:v.price*v.qty-(v.debt??0))-v.cost} currency={currency(s)}/></td>
                <td className="px-2 text-rose-200">{fmt(v.floor)}</td><td className="px-2 text-teal-200">{fmt(v.target)}</td>
                <td><button className="mx-2 px-2 py-1 rounded-md border border-white/15 hover:bg-rose-400/20" disabled={busy} onClick={()=>command('manual',{side:'VENTA',symbol:s,time:v.time})}>Cerrar</button></td>
              </tr>;
            })}</tbody>
          </table>
          {!positions.length && <p className="p-5">Sin posiciones abiertas.</p>}
        </div>
      </section>
    <div className="grid gap-3 grid-cols-1 xl:grid-cols-[minmax(0,1.9fr)_minmax(320px,1fr)]">
      <section className="macos-glass overflow-hidden min-w-0">
        <div className="flex flex-wrap justify-between gap-2 items-center px-4 py-3">
          <h3 className="text-base font-bold">
            Posiciones abiertas en IOL · {argentina.data?.positions.length ?? 0}
          </h3>
          <span className="text-xs text-slate-300">
            Efectivo libre IOL ·{' '}
            {argentina.data?.balances.arg_ars ? money(argentina.data.balances.arg_ars.available.t0, 'ARS') : '—'}
            {' / '}
            {argentina.data?.balances.arg_usd ? money(argentina.data.balances.arg_usd.available.t0, 'USD') : '—'}
          </span>
        </div>
        <div className="overflow-auto max-h-[380px]">
          <table className="w-full text-right whitespace-nowrap text-[12px]">
            <thead className="sticky top-0 bg-[#142137] text-slate-300">
              <tr>
                {['Activo', 'Mercado', 'Cantidad', 'Precio unit. (ARS)', 'Var. diaria', 'Valuación (ARS)'].map(t => (
                  <th key={t} className={`px-3 py-2 ${t === 'Activo' ? 'text-left' : ''}`}>{t}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[...(argentina.data?.positions ?? [])]
                .sort((a, b) => b.daily_change_pct - a.daily_change_pct)
                .map((pos, idx) => (
                  <tr key={`${pos.asset.symbol}-${idx}`} className="border-t border-white/5 hover:bg-white/5">
                    <td className="text-left px-3 py-2">
                      <b>{pos.asset.symbol}</b>
                      <div className="text-[10.5px] text-slate-400 max-w-[200px] truncate">{pos.asset.description}</div>
                    </td>
                    <td className="px-3 text-slate-400">{pos.asset.market}</td>
                    <td className="px-3">{fmt(pos.quantity)}</td>
                    <td className="px-3">{money(pos.unit_price, 'ARS')}</td>
                    <td className={`px-3 font-semibold ${pos.daily_change_pct > 0 ? 'text-teal-300' : pos.daily_change_pct < 0 ? 'text-rose-300' : 'text-slate-300'}`}>
                      {pos.daily_change_pct > 0 ? '+' : ''}{fmt(pos.daily_change_pct)} %
                    </td>
                    <td className="px-3 font-semibold text-white">
                      {pos.valuation !== null ? money(pos.valuation, 'ARS') : '—'}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
          {!(argentina.data?.positions.length) && (
            <p className="p-5 text-slate-400">{argentina.error ?? (argentina.data ? 'Sin posiciones en IOL.' : 'Consultando IOL…')}</p>
          )}
        </div>
      </section>
      <section className="macos-glass overflow-hidden min-w-0">
        <div className="flex items-center justify-between px-4 py-3">
          <h3 className="text-base font-bold">
            Operaciones en IOL · {activities.data?.operations?.length ?? 0}
          </h3>
          <button
            type="button"
            onClick={() => { argentina.refresh(); activities.refresh(); }}
            className="text-xs px-2 py-1 rounded bg-white/10 hover:bg-white/20 text-slate-200 cursor-pointer"
          >
            Actualizar
          </button>
        </div>
        <div className="max-h-[380px] overflow-y-auto">
          {(activities.data?.operations ?? []).map((op) => {
            const isBuy = op.type.toLowerCase().includes('compra');
            return (
              <div key={op.transaction_id} className="flex gap-3 px-4 py-2.5 border-t border-white/10 items-center">
                <span className={isBuy ? 'text-teal-300' : 'text-rose-300'}>
                  {isBuy ? <ArrowDownRight size={18}/> : <ArrowUpRight size={18}/>}
                </span>
                <div className="flex-1 min-w-0">
                  <b>{op.type.toUpperCase()} · {op.symbol}</b>
                  <div className="text-xs text-slate-400 truncate">
                    {op.order_date.slice(11, 19)} · #{op.transaction_id} · {op.status} ({op.term.toUpperCase()})
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <div className="font-semibold text-white">
                    {money(op.amount, op.currency === 'USD' ? 'USD' : 'ARS')}
                  </div>
                  <div className="text-[11px] text-slate-400">{op.market}</div>
                </div>
              </div>
            );
          })}
          {!(activities.data?.operations?.length) && (
            <p className="p-4 text-slate-400">{activities.error ?? 'Consultando operaciones en IOL…'}</p>
          )}
        </div>
      </section>
    </div>
    <div className="grid gap-2 grid-cols-2 lg:grid-cols-5">
      {Object.entries(m.rewards??{}).map(([k,v])=><div key={k} className="rounded-xl border border-white/10 px-4 py-3 bg-slate-900/70">
        <div className="flex justify-between"><b>{k}</b><b className={v.bonus>=0?'text-teal-300':'text-rose-300'}>{v.bonus>0?'+':''}{v.bonus} pts</b></div>
        <div className="mt-1 text-xs text-slate-400">{v.wins} ganadas · {v.losses} perdidas</div>
        <div className="h-1 rounded-full bg-slate-700 mt-2"><div className="bg-teal-300 rounded-full h-1" style={{width:(v.count?100*v.wins/v.count:0)+'%'}}/></div>
      </div>)}
    </div>
    <div className="flex flex-wrap gap-2 items-center">
      {(['AR','US'] as const).map(k=><button key={k} className={btn+(market===k?' text-teal-300':'')} onClick={()=>select(k)}>{k==='AR'?'Merval':'EE. UU.'} · Top 10</button>)}
      <span>{m.rules.short?'Volumen de 15 velas · '+m.rows.length+' activos · Generación '+m.generation:'Volumen nominal · 30 días · '+m.coverage+'/'+m.total+' símbolos con historial'}</span>
    </div>
    <div className="overflow-auto max-h-96">
      <table className="w-full text-right whitespace-nowrap">
        <thead className="sticky top-0 bg-slate-900"><tr>{['#','Activo','Volumen','Precio','MACD / DEA','RSI','ADX','RVOL','Bandas','Estrategia','Base','Prioridad','Entrada'].map(k=><th key={k} className="p-2">{k}</th>)}</tr></thead>
        <tbody>{rows.map(x=><tr className="border-t border-white/10" key={x.symbol}>
          <td>{x.rank}</td><td className="font-bold">{x.symbol}{x.basis && <small className="block text-slate-400">Indic. {x.basis}</small>}</td><td>{fmt(x.volume)}</td>
          <td>{x.price?fmt(x.price):'—'}</td>
          {x.score==null?<td colSpan={10}>Sin señal disponible</td>:<>
          <td>{fmt(x.macd)} / {fmt(x.dea)}</td><td>{x.rsi==null?'—':fmt(x.rsi)}</td><td>{fmt(x.adx)}</td><td>{fmt(x.rvol)}</td><td>{fmt(x.lower)} – {fmt(x.upper)}</td>
          <td className="p-2">{strategyPicker(x.symbol,x.strategy)}</td><td title={JSON.stringify(x.scores)} className="text-teal-300">{fmt(x.score)}</td><td>{fmt(x.priority)}
            {x.learning && <small className="block text-slate-300">
              Activo {x.learning.asset.bonus} · Estrat. {x.learning.strategy} · Par {x.learning.pair.bonus} · Rama {x.learning.branch}
            </small>}
          </td>
          <td>{m.locked?'Bloqueada':m.rules.mode==='manual'?<button className={btn} disabled={busy||(m.rules.short&&!x.accepted)||!!m.positions[x.symbol]||!m.rules.entries} onClick={()=>command('manual',{side:'COMPRA',symbol:x.symbol,time:x.time})}>{m.rules.short?'Abrir corto':'Simular compra'}</button>:x.exploratory?'Rotación':x.accepted?'Apta':x.reason??'Esperar'}</td></>}
        </tr>)}</tbody>
      </table>
    </div>
    <details className="rounded-lg bg-white/5 p-3">
      <summary className="cursor-pointer font-bold">Aprendizaje · activos y estrategias</summary>
      <p className="my-2 text-slate-300">RVOL ≥ 1,3 favorece Volumen y Ruptura. Si no, ADX ≥ 22 favorece Tendencia e Impulso. En el resto se favorece Reversión. La rama suma 8 puntos. Por estrategia se cuentan 20 cierres a ±3 puntos, con tope de ±15. Por activo se cuentan 10 cierres a ±2, con tope de ±8. Para cada combinación de activo y estrategia se cuentan 5 cierres a ±2, con tope de ±6. Los empates valen cero. Solo afecta la prioridad de entrada.</p>
      {rows.map(x=>x.learning && <div key={x.symbol} className="flex flex-wrap justify-between gap-3 border-t border-white/10 py-1">
        <b>{x.symbol}</b><span>{x.learning.asset.wins} ganadas · {x.learning.asset.losses} perdidas · {x.learning.asset.bonus} pts</span>
        <span>Con {x.strategy} · {x.learning.pair.count} cierres · {x.learning.pair.bonus} pts</span>
      </div>)}
      {Object.entries(m.rewards??{}).map(([k,v])=><div key={k} className="flex justify-between gap-3 border-t border-white/10 py-1">
        <b>{k}</b><span>{v.wins} ganadas · {v.losses} perdidas · {v.count} cierres</span>
        <strong className={v.bonus>0?'text-teal-300':v.bonus<0?'text-rose-300':''}>{v.bonus>0?'+':''}{v.bonus} pts</strong>
      </div>)}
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
