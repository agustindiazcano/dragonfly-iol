'use client';

import React, { useEffect, useState } from 'react';
import { Bot, CircleHelp, History, Link2, CircleCheck, Mic, Plus } from 'lucide-react';
import { Wieli } from './Wieli';
import type { AgentUi, AppUi, BotUi } from './tours';

type Props<T> = { ui: T; target: string; pressed: boolean };

const ring = (target: string, key: string, pressed: boolean) =>
  target === key ? `ring-2 ring-[#b8a0ff] ring-offset-2 ring-offset-[#0b1020] ${pressed ? 'scale-95' : 'animate-pulse'}` : '';

function useTyped(value: string) {
  const [shown, setShown] = useState('');
  useEffect(() => {
    if (!value) { setShown(''); return; }
    let n = 0;
    const timer = setInterval(() => {
      n += 1;
      setShown(value.slice(0, n));
      if (n >= value.length) clearInterval(timer);
    }, 38);
    return () => clearInterval(timer);
  }, [value]);
  return shown;
}

const shell = 'relative h-full w-full overflow-hidden rounded-xl border border-white/10 bg-[#0b1020] text-[#eef3fc] text-[12px]';
const chip = 'rounded-full border px-2.5 py-1 text-[11px] font-semibold transition';

export function MockTerminal({ ui, target, pressed }: Props<AppUi>) {
  const watch = [['GGAL', '4.935,00', '+0,97%'], ['YPFD', '5.805,00', '−1,10%'], ['NVDA', '127,65', '+1,66%']];
  const prices: Record<string, string> = { GGAL: '$ 4.935,00', YPFD: '$ 5.805,00', NVDA: 'US$ 127,65' };
  return (
    <div className={shell}>
      <div className="flex flex-wrap items-center gap-1.5 border-b border-white/10 px-3 py-2">
        <span className="mr-2 font-bold text-[#c2afff]">Wiel</span>
        {['Mercado', 'Cartera', 'Operaciones', 'Alertas', 'Trading System'].map((n) => (
          <span key={n} className="hidden rounded px-1.5 py-0.5 text-[#afbdd1] sm:inline">{n}</span>
        ))}
        <span data-tour="tour-btn" className={`rounded px-1.5 py-0.5 text-[#8ee0ff] transition ${ring(target, 'tour-btn', pressed)}`}>Recorrido</span>
        <span className="ml-auto" />
        <span data-tour="connect" className={`relative inline-flex items-center gap-1 ${chip} ${ui.connected ? 'border-[#42dfb1]/50 bg-[#42dfb1]/15 text-[#7ff0cd]' : 'border-[#b8a0ff]/50 bg-[#b8a0ff]/15 text-[#c2afff]'} ${ring(target, 'connect', pressed)}`}>
          {ui.connected ? <CircleCheck className="h-3 w-3" /> : <Link2 className="h-3 w-3" />}
          {ui.connected ? 'IOL conectado' : 'Conectar IOL'}
        </span>
        <span data-tour="account" className={`rounded px-1.5 py-0.5 text-slate-300 ${ring(target, 'account', pressed)}`}>demo@wiel.app · Salir</span>
      </div>
      {ui.popover && (
        <div className="absolute right-3 top-11 z-10 w-56 rounded-lg border border-white/15 bg-[#121a30] p-2.5 shadow-xl">
          Te llevamos a la pantalla de <b>InvertirOnline</b> para autenticarte. Elegís el permiso y volvés a Wiel ya conectado.
        </div>
      )}
      <div className="grid grid-cols-[110px_1fr] gap-2 p-3 sm:grid-cols-[130px_1fr_150px]">
        <div className="space-y-1">
          <p className="m-0 text-[10px] uppercase tracking-wider text-[#8fa0b8]">Seguimiento</p>
          {watch.map(([sym, price, change]) => (
            <div key={sym} data-tour={`watch-${sym}`}
              className={`flex justify-between rounded-md border px-2 py-1.5 transition ${ui.selected === sym ? 'border-[#b8a0ff]/60 bg-[#b8a0ff]/15' : 'border-white/10'} ${ring(target, `watch-${sym}`, pressed)}`}>
              <span className="font-semibold">{sym}</span>
              <span className={change.startsWith('−') ? 'text-rose-300' : 'text-emerald-300'}>{change}</span>
              <span className="sr-only">{price}</span>
            </div>
          ))}
        </div>
        <div data-tour="chart" className={`rounded-lg border border-white/10 p-2 ${ring(target, 'chart', pressed)}`}>
          <div className="flex justify-between"><b>{ui.selected} / ARS</b><b>{prices[ui.selected]}</b></div>
          <svg viewBox="0 0 200 80" className="mt-1 h-24 w-full">
            {[10, 24, 20, 34, 28, 40, 36, 52, 46, 58].map((v, i) => (
              <rect key={i} x={6 + i * 19} y={70 - v - 8} width="9" height="16" rx="1.5" fill={i % 3 === 1 ? '#ff768c' : '#42dfb1'} opacity=".85" />
            ))}
            <polyline fill="none" stroke="#f5c26b" strokeWidth="1.5" points="10,60 30,52 50,54 70,44 90,46 110,36 130,38 150,28 170,30 190,22" />
          </svg>
          <p className="m-0 text-[10px] text-[#8fa0b8]">5m · 15m · 1h · 4h · 1D — MACD · Bollinger · Volumen</p>
        </div>
        <div data-tour="balance" className={`hidden rounded-lg border border-white/10 p-2 sm:block ${ring(target, 'balance', pressed)}`}>
          <p className="m-0 text-[10px] uppercase tracking-wider text-[#8fa0b8]">Cuenta IOL</p>
          {ui.connected ? (
            <>
              <p className="m-0 mt-1 text-[15px] font-bold">$ 1.250.000</p>
              <p className="m-0 text-[#afbdd1]">US$ 480,00</p>
              <p className="m-0 mt-1 text-[#8fa0b8]">Sin posiciones abiertas</p>
            </>
          ) : <p className="m-0 mt-1 text-[#afbdd1]">Conectá IOL para ver tu saldo y tu cartera.</p>}
        </div>
      </div>
      {ui.agentOpen && (
        <div className="absolute bottom-14 right-3 w-44 rounded-lg border border-[#b8a0ff]/40 bg-[#121a30] p-2 shadow-xl">
          <b className="text-[#c2afff]">Wiel</b>
          <p className="m-0 mt-1 text-[#d5deec]">Hola, ¿en qué te ayudo? Preguntame por tu saldo o pedime una operación.</p>
        </div>
      )}
      <span data-tour="agent-btn" className={`absolute bottom-3 right-3 inline-flex items-center gap-1 rounded-full border border-[#b8a0ff]/50 bg-[#16132b] px-3 py-1.5 font-semibold text-[#e8defc] ${ring(target, 'agent-btn', pressed)}`}>
        <Wieli size={24} animated={false} className="-my-1" /> Chat con Wieli
      </span>
    </div>
  );
}

export function MockChat({ ui, target, pressed }: Props<AgentUi>) {
  const typed = useTyped(ui.input);
  return (
    <div className={`${shell} flex flex-col`}>
      <div className="flex items-center gap-1.5 border-b border-white/10 px-3 py-2">
        <b className="mr-auto text-[#c2afff]"><Wieli size={22} animated={false} className="mr-1 inline-block align-middle" />Wieli</b>
        <span data-tour="history" className={`inline-flex items-center gap-1 rounded border border-white/10 px-2 py-1 ${ring(target, 'history', pressed)}`}><History className="h-3 w-3" />Historial</span>
        <span data-tour="guide-btn" className={`rounded border border-white/10 px-1.5 py-1 ${ring(target, 'guide-btn', pressed)}`}><CircleHelp className="h-3 w-3" /></span>
        <span className="inline-flex items-center gap-1 rounded border border-white/10 px-2 py-1"><Plus className="h-3 w-3" />Nuevo chat</span>
      </div>
      <div data-tour="mic" className={`m-2 flex items-center justify-center gap-1.5 rounded-lg py-2 font-semibold transition ${ui.mic ? 'bg-[#42dfb1] text-[#07241b]' : 'bg-[#b8a0ff] text-[#140d31]'} ${ring(target, 'mic', pressed)}`}>
        <Mic className="h-3.5 w-3.5" /> {ui.mic ? 'Escuchando…' : 'Hablar con Wiel'}
      </div>
      <div className="flex-1 space-y-1.5 overflow-hidden px-3">
        {ui.guide && (
          <div className="rounded-lg border border-[#b8a0ff]/30 bg-[#b8a0ff]/10 p-2">
            <b className="text-[#c2afff]">Cómo usar el agente</b>
            <p className="m-0 text-[#afbdd1]">Mercado · Ayuda de IOL · Tu cuenta · Simulador con confirmación · Voz · Historial</p>
            <p className="m-0 text-[#c2afff]">«¿Cuál es mi saldo?» · «Comprá GGAL» · «Poné stop loss al 3%»</p>
          </div>
        )}
        {ui.history && <p className="m-0 rounded border border-white/10 p-1.5 text-[#afbdd1]">Historial · «¿Cuál es mi saldo?» · «Comprá GGAL»</p>}
        {ui.messages.map((m, i) => (
          <div key={i} className={`max-w-[88%] whitespace-pre-line rounded-lg px-2.5 py-1.5 ${m.role === 'user' ? 'ml-auto bg-[#b8a0ff]/25' : 'bg-white/[0.06]'}`}>{m.text}</div>
        ))}
        {ui.proposal !== 'none' && (
          <div className="rounded-lg border border-white/10 bg-white/[0.06] p-2">
            <p className="m-0">Simulación local · GGAL · Comprar 10 × $ 4.935,00 con comisión de 0 %.</p>
            {ui.proposal === 'pending' ? (
              <div className="mt-1.5 flex gap-1.5">
                <span data-tour="confirm" className={`rounded bg-emerald-800 px-2 py-1 ${ring(target, 'confirm', pressed)}`}>Confirmar</span>
                <span className="rounded bg-slate-700 px-2 py-1">Cancelar</span>
              </div>
            ) : <p className="m-0 mt-1 text-emerald-300">✓ Operación simulada aplicada.</p>}
          </div>
        )}
        {ui.proposal === 'pending' && <span data-tour="confirm" className="hidden" />}
      </div>
      <div className="flex items-center gap-1.5 border-t border-white/10 p-2">
        <div data-tour="input" className={`min-h-[28px] flex-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-1.5 ${ring(target, 'input', pressed)}`}>
          {typed || <span className="text-white/40">Escribí tu consulta…</span>}
        </div>
        <span data-tour="send" className={`rounded-md bg-[#b8a0ff] px-3 py-1.5 font-bold text-[#140d31] ${ring(target, 'send', pressed)}`}>Enviar</span>
      </div>
    </div>
  );
}

export function MockBot({ ui, target, pressed }: Props<BotUi>) {
  const modes: [BotUi['mode'], string][] = [['manual', 'Manual'], ['agent', 'Agente'], ['auto', 'Automático']];
  return (
    <div className={`${shell} p-3`}>
      <div className="mb-2 flex items-center gap-1.5">
        <Bot className="h-4 w-4 text-[#42dfb1]" /><b>Bot · simulación local</b>
        <span className={`ml-auto rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${ui.running ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-500/20 text-slate-300'}`}>
          {ui.running ? 'En marcha' : 'Pausado'}
        </span>
      </div>
      <div data-tour="mode" className={`mb-2 inline-flex overflow-hidden rounded-lg border border-white/10 ${ring(target, 'mode', pressed)}`}>
        {modes.map(([id, label]) => (
          <span key={id} className={`px-3 py-1.5 transition ${ui.mode === id ? 'bg-[#b8a0ff] font-bold text-[#140d31]' : 'text-[#afbdd1]'}`}>{label}</span>
        ))}
      </div>
      <div className="grid grid-cols-2 gap-2">
        <div data-tour="slots" className={`rounded-lg border border-white/10 p-2 ${ring(target, 'slots', pressed)}`}>
          <p className="m-0 text-[10px] uppercase tracking-wider text-[#8fa0b8]">Operaciones a la vez</p>
          <p className="m-0 text-[16px] font-bold">{ui.slots}</p>
          <p className="m-0 text-[#afbdd1]">$ 50.000 · US$ 50 por operación</p>
        </div>
        <div data-tour="stops" className={`rounded-lg border border-white/10 p-2 ${ring(target, 'stops', pressed)}`}>
          <p className="m-0 text-[10px] uppercase tracking-wider text-[#8fa0b8]">Protección</p>
          <p className="m-0 text-[#afbdd1]">Stop 2 % · Objetivo 5 %<br />Trailing 3 %</p>
          <p className={`m-0 font-semibold ${ui.stops ? 'text-emerald-300' : 'text-slate-400'}`}>{ui.stops ? 'Aplicada' : 'Sin definir'}</p>
        </div>
      </div>
      <div className="my-2 flex flex-wrap gap-1.5">
        <span data-tour="start" className={`rounded-lg bg-[#42dfb1] px-3 py-1.5 font-bold text-[#07241b] ${ring(target, 'start', pressed)}`}>Iniciar bot</span>
        <span data-tour="pause" className={`rounded-lg bg-slate-700 px-3 py-1.5 font-semibold ${ring(target, 'pause', pressed)}`}>Apagar bot</span>
        <span data-tour="sellall" className={`rounded-lg bg-rose-400/25 px-3 py-1.5 font-semibold text-rose-200 ${ring(target, 'sellall', pressed)}`}>Vender todo</span>
      </div>
      <div data-tour="positions" className={`rounded-lg border border-white/10 p-2 ${ring(target, 'positions', pressed)}`}>
        {ui.positions.length === 0 ? <p className="m-0 text-[#afbdd1]">No hay operaciones abiertas.</p> : (
          <table className="w-full text-left"><tbody>
            {ui.positions.map((p) => (
              <tr key={p.symbol}><td className="py-0.5 font-semibold">{p.symbol}</td><td className="text-[#afbdd1]">{p.strategy}</td>
                <td className={`text-right ${p.pnl.startsWith('−') ? 'text-rose-300' : 'text-emerald-300'}`}>{p.pnl}</td></tr>
            ))}
          </tbody></table>
        )}
      </div>
      {ui.message && <p className="m-0 mt-1.5 text-[#9cf0d8]">{ui.message}</p>}
      <div data-tour="limits" className={`mt-2 rounded-lg border border-amber-300/30 bg-amber-300/[0.07] p-2 ${ui.limits ? '' : 'opacity-60'} ${ring(target, 'limits', pressed)}`}>
        <b className="text-amber-200">Límites</b>
        <p className="m-0 text-[#d5deec]">Solo simulación · máx. 20 operaciones y 10 por mercado · apalancamiento y opciones apagados</p>
      </div>
    </div>
  );
}
