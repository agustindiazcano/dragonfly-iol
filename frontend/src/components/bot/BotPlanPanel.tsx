'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { Bot, Plus, Trash2 } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import {
  BotApiError, BotPlan, BotStatus, EMPTY_PLAN, getPlan, getStatus, isMissing, localMissing,
  putPlan, startBot, stopBot,
  AllocationMethod, CapitalMode, Market, Sizing, StrategyId,
} from '@/lib/botPlan';

const UNSUPPORTED = 'Backend sin soporte de plan del bot.';
const input = 'w-full macos-inset p-2 mt-1 text-[13px]';
const bad = ' !border-rose-400 ring-1 ring-rose-400/60';

const CAPITAL: Record<CapitalMode, string> = { ALL_IN: 'Todo el capital simulado (ALL_IN)', FRACTION: 'Fracción del capital', AMOUNT: 'Monto fijo' };
const ALLOC: Record<AllocationMethod, string> = { EQUAL: 'Partes iguales', MANUAL: 'Manual (pesos)', SCORE: 'Por puntaje', VOL_PARITY: 'Paridad de volatilidad' };
const STRAT: Record<StrategyId, string> = { WEIGHTED_SCORE: 'Puntaje ponderado', QUANT_MOMENTUM: 'Momentum cuantitativo', MEAN_REVERSION: 'Reversión a la media', CUSTOM_DSL: 'Reglas propias (DSL)', FIXED: 'Fija' };
const SIZING: Record<Sizing, string> = { FIXED: 'Tamaño fijo', VOL_TARGET: 'Objetivo de volatilidad', QUARTER_KELLY: 'Cuarto de Kelly' };
const MARKETS: Market[] = ['bcba', 'nyse', 'nasdaq', 'crypto'];

const num = (v: string) => (v.trim() === '' || Number.isNaN(Number(v)) ? null : Number(v));
const pct = (n: number | null) => (n == null ? '—' : `${n}%`);

export function BotPlanPanel() {
  const { token } = useAuth();
  const [plan, setPlan] = useState<BotPlan>(EMPTY_PLAN);
  const [serverMissing, setServerMissing] = useState<string[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [status, setStatus] = useState<BotStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState<'idle' | 'pending' | 'saved'>('idle');
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [allInOk, setAllInOk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const dirty = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  const fail = useCallback((e: unknown) => {
    if (e instanceof BotApiError && e.unsupported) { setUnsupported(true); setError(UNSUPPORTED); return; }
    setError(e instanceof Error ? e.message : 'Error inesperado.');
  }, []);

  const refreshStatus = useCallback(async () => {
    try { setStatus(await getStatus(token)); } catch (e) { fail(e); }
  }, [token, fail]);

  useEffect(() => {
    if (window.location.hash === '#bot-plan') setOpen(true);
  }, []);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setLoading(true);
    getPlan(token)
      .then((r) => { if (!alive) return; setPlan(r.plan); setServerMissing(r.missing_fields); setWarnings(r.warnings); setError(null); setUnsupported(false); return refreshStatus(); })
      .catch((e) => alive && fail(e))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [open, token, fail, refreshStatus]);

  // Estado en vivo mientras corre.
  useEffect(() => {
    if (!open || unsupported || !status?.running) return;
    const id = setInterval(refreshStatus, 10000);
    return () => clearInterval(id);
  }, [open, unsupported, status?.running, refreshStatus]);

  const edit = (next: BotPlan) => {
    setPlan(next);
    dirty.current = true;
    setSaving('pending');
    clearTimeout(timer.current);
    if (unsupported) return;
    timer.current = setTimeout(async () => {
      try {
        const r = await putPlan(token, next);
        setServerMissing(r.missing_fields); setWarnings(r.warnings); setError(null); setSaving('saved');
      } catch (e) { fail(e); setSaving('idle'); }
    }, 700);
  };
  useEffect(() => () => clearTimeout(timer.current), []);

  const missing = [...new Set([...localMissing(plan), ...serverMissing])];
  const running = !!status?.running;
  const allIn = plan.capital.mode === 'ALL_IN';
  const canStart = !running && !busy && !unsupported && !localMissing(plan).length && !serverMissing.length && saving !== 'pending';
  const miss = (f: string) => (isMissing(missing, f) ? bad : '');

  const confirmStart = async () => {
    setBusy(true);
    try { setStatus(await startBot(token, allIn && allInOk)); setConfirmOpen(false); setError(null); }
    catch (e) {
      if (e instanceof BotApiError && e.status === 409) { setServerMissing(e.missing); setConfirmOpen(false); setError(e.missing.length ? 'Faltan campos del plan.' : e.message); }
      else fail(e);
    } finally { setBusy(false); setAllInOk(false); }
  };
  const doStop = async () => {
    setBusy(true);
    try { setStatus(await stopBot(token)); setError(null); } catch (e) { fail(e); } finally { setBusy(false); }
  };

  const setAsset = (i: number, patch: Partial<BotPlan['assets'][number]>) =>
    edit({ ...plan, assets: plan.assets.map((a, j) => (j === i ? { ...a, ...patch } : a)) });
  const setRisk = (k: keyof BotPlan['risk'], v: string) => edit({ ...plan, risk: { ...plan.risk, [k]: num(v) } });

  return (
    <details id="bot-plan" open={open} onToggle={(e) => setOpen(e.currentTarget.open)} className="macos-glass p-3.5">
      <summary className="cursor-pointer flex flex-wrap items-center gap-2 font-semibold">
        <Bot className="w-4 h-4 text-[#42dfb1]" />
        Bot · plan de inversión
        <span className="rounded bg-amber-300/15 text-amber-200 text-[11px] px-1.5 py-0.5">PAPER</span>
        {status && (
          <span className={`rounded text-[11px] px-1.5 py-0.5 ${running ? 'bg-teal-400/20 text-teal-200' : 'bg-slate-600/40 text-slate-300'}`}>
            {running ? 'Corriendo' : 'Pausado'}
          </span>
        )}
      </summary>

      <div className="mt-3 space-y-3 text-[13px]">
        <p className="text-slate-400 text-[12px]">El bot decide y opera solo en simulación. Acá se define el plan y se lo enciende o apaga; no hay compra ni venta manual.</p>
        {error && <p role="alert" className="rounded-lg border border-rose-400/40 bg-rose-400/10 p-2 text-rose-200">{error}</p>}
        {unsupported ? null : loading ? <p className="text-slate-400">Cargando plan…</p> : (
          <>
            <div role="status" aria-live="polite" className={`rounded-lg p-2 ${missing.length ? 'bg-rose-400/10 text-rose-200' : 'bg-teal-400/10 text-teal-200'}`}>
              {missing.length ? <>Plan incompleto. Faltan: <b>{missing.join(', ')}</b></> : 'Plan completo.'}
              <span className="float-right text-slate-400">{saving === 'pending' ? 'Guardando…' : saving === 'saved' ? 'Guardado' : ''}</span>
            </div>
            {warnings.map((w) => <p key={w} className="text-amber-200">⚠ {w}</p>)}

            <fieldset className="grid sm:grid-cols-3 gap-2">
              <legend className="font-semibold mb-1">Capital</legend>
              <label>Modo
                <select aria-label="Modo de capital" className={input} value={plan.capital.mode}
                  onChange={(e) => edit({ ...plan, capital: { ...plan.capital, mode: e.target.value as CapitalMode } })}>
                  {(Object.keys(CAPITAL) as CapitalMode[]).map((k) => <option key={k} value={k}>{CAPITAL[k]}</option>)}
                </select>
              </label>
              {plan.capital.mode !== 'ALL_IN' && (
                <label>{plan.capital.mode === 'FRACTION' ? 'Fracción (0–1)' : 'Monto'}
                  <input aria-label="Valor del capital" type="number" step="any" className={input + miss('capital.value')}
                    value={plan.capital.value ?? ''} onChange={(e) => edit({ ...plan, capital: { ...plan.capital, value: num(e.target.value) } })} />
                </label>
              )}
              <label>Moneda
                <select aria-label="Moneda" className={input} value={plan.capital.currency}
                  onChange={(e) => edit({ ...plan, capital: { ...plan.capital, currency: e.target.value as 'ARS' | 'USD' } })}>
                  <option>ARS</option><option>USD</option>
                </select>
              </label>
            </fieldset>

            <fieldset className={`space-y-2 rounded-lg ${miss('assets') ? 'ring-1 ring-rose-400/60 p-2' : ''}`}>
              <legend className="font-semibold mb-1">Activos</legend>
              {plan.assets.map((a, i) => (
                <div key={i} className="grid grid-cols-[1fr_1fr_90px_auto] gap-2 items-end">
                  <label>Símbolo<input aria-label={`Símbolo ${i + 1}`} className={input} value={a.symbol}
                    onChange={(e) => setAsset(i, { symbol: e.target.value.toUpperCase() })} /></label>
                  <label>Mercado<select aria-label={`Mercado ${i + 1}`} className={input} value={a.market}
                    onChange={(e) => setAsset(i, { market: e.target.value as Market })}>
                    {MARKETS.map((m) => <option key={m}>{m}</option>)}</select></label>
                  <label>Peso<input aria-label={`Peso ${i + 1}`} type="number" step="any" className={input + (plan.allocation_method === 'MANUAL' && !(a.weight && a.weight > 0) ? bad : '')}
                    value={a.weight ?? ''} placeholder="opcional" onChange={(e) => setAsset(i, { weight: num(e.target.value) })} /></label>
                  <button type="button" aria-label={`Quitar activo ${i + 1}`} className="p-2 mb-0.5 text-rose-300 hover:brightness-125"
                    onClick={() => edit({ ...plan, assets: plan.assets.filter((_, j) => j !== i) })}><Trash2 className="w-4 h-4" /></button>
                </div>
              ))}
              <button type="button" className="inline-flex items-center gap-1 rounded-lg bg-slate-700 px-3 py-1.5 hover:brightness-125"
                onClick={() => edit({ ...plan, assets: [...plan.assets, { symbol: '', market: 'bcba', weight: null }] })}>
                <Plus className="w-4 h-4" /> Agregar activo
              </button>
            </fieldset>

            <div className="grid sm:grid-cols-3 gap-2">
              <label>Reparto
                <select aria-label="Método de reparto" className={input} value={plan.allocation_method}
                  onChange={(e) => edit({ ...plan, allocation_method: e.target.value as AllocationMethod })}>
                  {(Object.keys(ALLOC) as AllocationMethod[]).map((k) => <option key={k} value={k}>{ALLOC[k]}</option>)}</select></label>
              <label>Estrategia
                <select aria-label="Estrategia" className={input + miss('strategy')} value={plan.strategy.id}
                  onChange={(e) => edit({ ...plan, strategy: { id: e.target.value as StrategyId, params: {} } })}>
                  {(Object.keys(STRAT) as StrategyId[]).map((k) => <option key={k} value={k}>{STRAT[k]}</option>)}</select></label>
              <label>Tamaño de posición
                <select aria-label="Sizing" className={input} value={plan.sizing}
                  onChange={(e) => edit({ ...plan, sizing: e.target.value as Sizing })}>
                  {(Object.keys(SIZING) as Sizing[]).map((k) => <option key={k} value={k}>{SIZING[k]}</option>)}</select></label>
            </div>

            <fieldset className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <legend className="font-semibold mb-1">Riesgo</legend>
              {([['max_position_pct', 'Posición máx. %'], ['stop_loss_pct', 'Stop loss %'], ['take_profit_pct', 'Take profit % (opc.)'], ['max_drawdown_pct', 'Drawdown máx. %']] as const).map(([k, label]) => (
                <label key={k}>{label}
                  <input aria-label={label} type="number" step="any" className={input + miss(`risk.${k}`)} value={plan.risk[k] ?? ''}
                    onChange={(e) => setRisk(k, e.target.value)} /></label>
              ))}
            </fieldset>

            <label className="flex items-center gap-2">
              <input type="checkbox" checked={plan.daytrading} onChange={(e) => edit({ ...plan, daytrading: e.target.checked })} />
              Day trading (cerrar posiciones dentro del día)
            </label>

            <div className="flex flex-wrap items-center gap-3 border-t border-white/10 pt-3">
              {running ? (
                <button type="button" disabled={busy} onClick={doStop}
                  className="rounded-lg bg-rose-500/80 px-4 py-2 font-semibold disabled:opacity-40 hover:brightness-110">Apagar bot</button>
              ) : (
                <button type="button" disabled={!canStart} onClick={() => { setAllInOk(false); setConfirmOpen(true); }}
                  className="rounded-lg bg-teal-500/80 px-4 py-2 font-semibold disabled:opacity-40 hover:brightness-110">Encender bot</button>
              )}
              {!running && !canStart && <small className="text-slate-400">{missing.length ? 'Completá el plan para encenderlo.' : saving === 'pending' ? 'Guardando el plan…' : ''}</small>}
            </div>

            <section aria-label="Estado del bot" className="rounded-lg bg-white/[0.04] border border-white/10 p-2.5 space-y-1.5">
              <b>Estado · {running ? 'Corriendo' : 'Pausado'} · PnL {status?.pnl != null ? status.pnl.toLocaleString('es-AR', { maximumFractionDigits: 2 }) : '—'}</b>
              {status?.positions?.length ? (
                <table className="w-full tabular-nums text-[12px]">
                  <thead className="text-slate-400 text-left"><tr><th>Activo</th><th>Cant.</th><th>Precio medio</th><th>PnL</th></tr></thead>
                  <tbody>{status.positions.map((p) => (
                    <tr key={p.symbol} className="border-t border-white/10"><td>{p.symbol}</td><td>{p.qty}</td>
                      <td>{p.avg_price ?? '—'}</td><td className={(p.pnl ?? 0) >= 0 ? 'text-teal-300' : 'text-rose-300'}>{p.pnl ?? '—'}</td></tr>
                  ))}</tbody>
                </table>
              ) : <p className="text-slate-400">Sin posiciones abiertas.</p>}
            </section>
          </>
        )}
      </div>

      {confirmOpen && (
        <div role="dialog" aria-modal="true" aria-label="Confirmar encendido del bot"
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4">
          <div className="macos-glass max-w-md w-full p-4 space-y-3 text-[13px] bg-[#0c1320]">
            <h3 className="m-0 text-[16px] font-semibold">Encender el bot <span className="rounded bg-amber-300/15 text-amber-200 text-[11px] px-1.5 py-0.5">PAPER</span></h3>
            <ul className="space-y-1">
              <li>Capital: {plan.capital.mode === 'ALL_IN' ? 'todo el capital simulado' : plan.capital.mode === 'FRACTION' ? `${pct((plan.capital.value ?? 0) * 100)} del capital` : `${plan.capital.value} ${plan.capital.currency}`} ({plan.capital.currency})</li>
              <li>Activos: {plan.assets.map((a) => `${a.symbol} (${a.market}${a.weight != null ? `, ${a.weight}` : ''})`).join(', ')}</li>
              <li>Reparto: {ALLOC[plan.allocation_method]} · Estrategia: {STRAT[plan.strategy.id]} · Tamaño: {SIZING[plan.sizing]}</li>
              <li>Riesgo: posición máx. {pct(plan.risk.max_position_pct)}, stop {pct(plan.risk.stop_loss_pct)}, take profit {pct(plan.risk.take_profit_pct)}, drawdown máx. {pct(plan.risk.max_drawdown_pct)}</li>
              <li>Day trading: {plan.daytrading ? 'sí' : 'no'}</li>
            </ul>
            {allIn && (
              <label className="flex items-start gap-2 rounded-lg border border-amber-300/40 bg-amber-300/10 p-2 text-amber-100">
                <input type="checkbox" className="mt-0.5" checked={allInOk} onChange={(e) => setAllInOk(e.target.checked)} />
                Entiendo que se invierte todo el capital simulado.
              </label>
            )}
            <div className="flex justify-end gap-2">
              <button type="button" className="rounded-lg bg-slate-700 px-3 py-2" onClick={() => setConfirmOpen(false)}>Cancelar</button>
              <button type="button" disabled={busy || (allIn && !allInOk)} onClick={confirmStart}
                className="rounded-lg bg-teal-500/80 px-3 py-2 font-semibold disabled:opacity-40">Confirmar y encender</button>
            </div>
          </div>
        </div>
      )}
    </details>
  );
}
