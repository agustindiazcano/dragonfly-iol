'use client';

import { useEffect, useRef, useState } from 'react';
import { useAuth } from '@/context/AuthContext';
import { useTerminal } from '@/context/TerminalContext';

export function orderCount(text: string) {
  const t = text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  if (/\b(no|sin|short\w*|cort[oa]s?|vend\w*|venta\w*|cerr\w*|simul\w*|paper|opciones|apalanc\w*|backtest\w*|ejemplo|como)\b/.test(t)) return 0;
  if (!/\b(abr\w*|levant\w*|compr\w*|arm\w*|lanz\w*|divid\w*|repart\w*|prepar\w*)\b/.test(t)) return 0;
  return Number(t.match(/\b(\d{1,3})\s+(?:operaciones|operacion|ordenes|orden|compras?|posiciones|posicion)\b/)?.[1] ?? 0);
}

type Row = {
  params: {asset: string; market: string; quantity: number; limit_price: number};
  strategy: string; cost: number; timestamp: string; ticket: string;
};
type Plan = { rows: Row[]; cash: number; budget: number; mode: string; errors: number };
type Result = {
  status: string; messages?: string[]; warnings?: string[]; url?: string;
  expires?: string; ticket?: string; order_id?: string;
};
function Status({id}: {id: string}) {
  const [status, setStatus] = useState('Ejecución sin verificar');
  async function refresh() {
    setStatus('Consultando…');
    try {
      const response = await fetch('/api/iol/status?order_id=' + encodeURIComponent(id), {cache: 'no-store'});
      const data = await response.json();
      const current = data?.status ?? data?.result?.status ?? data?.order?.status;
      if (!response.ok || typeof current !== 'string') throw new Error();
      setStatus(current);
    } catch { setStatus('Consultá el estado en IOL'); }
  }
  return <div className="text-emerald-300">Enviada #{id} · {status}
    <button type="button" className="block underline" onClick={refresh}>Actualizar estado</button>
  </div>;
}

const button = 'rounded-lg bg-violet-300 px-3 py-2 text-slate-950 font-semibold disabled:opacity-40';
const accounts = {arg_ars: 'Argentina · ARS', arg_usd: 'Argentina · USD', eeuu_usd: 'EE.UU. · USD'};

export function IolOrders({prompt, count, close}: {prompt: string; count: number; close: () => void}) {
  const {token} = useAuth();
  const {portfolioAuthorized, setPortfolioAuthorized, aiSessionId} = useTerminal();
  const [account, setAccount] = useState('arg_ars');
  const [plan, setPlan] = useState<Plan>();
  const [results, setResults] = useState<Record<string, Result>>({});
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const panel = useRef<HTMLDivElement>(null);
  const locked = useRef(false);
  useEffect(() => { panel.current?.scrollIntoView({block: 'start'}); }, []);
  const money = (value: number) => value.toLocaleString('es-AR', {
    style: 'currency', currency: account.slice(-3).toUpperCase(), currencyDisplay: 'code', maximumFractionDigits: 4,
  });

  async function run(action: 'plan' | 'validate' | 'place', row?: Row) {
    if (locked.current || !token || !aiSessionId) return;
    if (!portfolioAuthorized) {
      if (action !== 'plan') return;
      setPortfolioAuthorized(true);
    }
    locked.current = true;
    setBusy(row?.ticket ?? 'plan');
    setError('');
    if (!row) { setPlan(undefined); setResults({}); }
    try {
      const response = await fetch('/api/iol/orders', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + token},
        body: JSON.stringify({
          action, account, count, session: aiSessionId, authorized: true, confirmed: action === 'place',
          ticket: action === 'place' && row ? results[row.ticket].ticket : row?.ticket,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Revisá la conexión local con IOL.');
      if (row) setResults(prev => ({...prev, [row.ticket]: data}));
      else setPlan(data);
    } catch (e) {
      const message = e instanceof Error ? e.message : 'Sin respuesta de IOL.';
      if (!row) setError(message);
      else setResults(prev => ({...prev, [row.ticket]: {status: 'error', messages: [
        action === 'place' ? 'Envío sin verificar. Consultá las órdenes en IOL antes de reintentar.' : message,
      ]}}));
    } finally {
      setBusy('');
      locked.current = false;
    }
  }

  const canValidate = plan?.mode && !['read_only','readonly'].includes(plan.mode);
  return <div ref={panel} className="rounded-xl border border-violet-400/40 bg-slate-950 p-3 space-y-3 text-sm text-slate-200">
    <p className="break-words text-slate-400">{prompt}</p>
    <div className="flex justify-between"><strong>Compras en IOL · {count}</strong>
      <button disabled={!!busy} onClick={close}>Cerrar</button></div>
    {count > 20 ? <p>Pedí de 1 a 20 compras por propuesta.</p> : <>
      <p>Reparto genérico del efectivo T+1 en partes iguales, con 1% de reserva. Sin ventas ni apalancamiento.</p>
      <p className="text-amber-200">Cuenta vinculada al MCP local. Puede operar con dinero real. Verificá el entorno en IOL antes de enviar.</p>
      <select aria-label="Cuenta IOL" className="bg-slate-800 rounded p-2" value={account} disabled={!!busy}
        onChange={e => { setAccount(e.target.value); setPlan(undefined); setError(''); }}>
        {Object.entries(accounts).map(([id,label]) => <option key={id} value={id}>{label}</option>)}
      </select>
      <div><button className={button} disabled={!!busy || !token || !aiSessionId} onClick={() => run('plan')}>
        {busy === 'plan' ? 'Consultando IOL…' : !portfolioAuthorized ? 'Autorizar lectura y preparar' : plan ? 'Recalcular propuestas' : 'Preparar sin enviar'}
      </button></div>
      {(!token || !aiSessionId) && <p>Iniciá sesión en Wiel para continuar.</p>}
      {error && <p role="alert">{error}</p>}
      {portfolioAuthorized && plan && <>
        <p>Disponible {money(plan.cash)} · hasta {money(plan.budget)} por compra, sin comisiones incluidas.</p>
        <p>{plan.rows.length} de {count} propuestas · permiso {plan.mode || 'sin verificar'}.
          {plan.rows.length < count && ' Faltan saldo u ofertas recientes aptas.'}
          {plan.errors > 0 && ' Consultas fallidas: ' + plan.errors}</p>
        <p>{canValidate ? 'Elegí una compra para validarla. Las propuestas duran 3 minutos. El envío es individual.' : 'Revisá el permiso de operación en IOL.'}</p>
        {plan.rows.map(row => {
          const result = results[row.ticket];
          const p = row.params;
          return <div key={row.ticket} className="border-t border-slate-700 pt-3 space-y-1.5">
            <strong>{p.asset} · {p.market} · {money(row.cost)}</strong>
            <p>{p.quantity} × límite {money(p.limit_price)} · T+1</p>
            <p className="text-xs text-slate-400">{row.strategy} · {new Date(row.timestamp).toLocaleTimeString('es-AR')}</p>
            {result?.warnings?.map((w,i) => <p key={i} className="text-amber-200">{w}</p>)}
            {busy === row.ticket ? <p>Esperando a IOL…</p> : !result && canValidate ?
              <button disabled={!!busy} className={button} onClick={() => run('validate', row)}>Validar {p.asset}</button>
              : result?.status === 'validated' ?
                <button disabled={!!busy} className={button} onClick={() => run('place', row)}>Confirmar y enviar {p.asset} a IOL · 60 s</button>
              : result?.url ? <a className="underline" href={result.url} target="_blank" rel="noreferrer">Confirmar en IOL hasta {result.expires}</a>
              : result?.order_id ? <Status id={result.order_id} />
              : result && <p>{result.status === 'requires_ddjj' ? 'Completá la DDJJ en IOL. ' : result.status === 'rejected' ? 'Rechazada. ' : ''}{result.messages?.join(' ')}</p>}
          </div>;
        })}
      </>}
    </>}
  </div>;
}
