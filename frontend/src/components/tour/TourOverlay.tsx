'use client';

import React from 'react';
import { Pause, Play, RotateCcw, SkipBack, SkipForward, X } from 'lucide-react';
import { Wieli } from './Wieli';
import { TOURS, type Tour, type TourId } from './tours';

type Props = {
  tour: Tour;
  index: number;
  sub: string;
  notice: string;
  playing: boolean;
  finished: boolean;
  speed: 1 | 1.25 | 1.5;
  elapsedMs: number;
  totalMs: number;
  pressing: boolean;
  pressKey: number;
  drawerOpen: boolean;
  wieliRef: React.RefObject<HTMLDivElement | null>;
  ringRef: React.RefObject<HTMLDivElement | null>;
  onTogglePlay: () => void;
  onPrev: () => void;
  onNext: () => void;
  onStop: () => void;
  onSpeed: (speed: 1 | 1.25 | 1.5) => void;
  onChoose: (id: TourId) => void;
};

const mmss = (ms: number) => {
  const s = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

const btn = 'grid h-9 w-9 place-items-center rounded-lg border border-[#1f2937]/40 bg-white text-[#0b0b0f] hover:bg-[#eceaf7] disabled:opacity-40 cursor-pointer';

/** Wieli, el aro de resalto y la barra de subtítulos con los controles. Todo vive fuera del flujo de la app. */
export function TourOverlay(p: Props) {
  const remaining = p.totalMs - p.elapsedMs;
  const pct = p.totalMs ? Math.min(100, (p.elapsedMs / p.totalMs) * 100) : 0;
  const last = p.tour.steps.length - 1;

  // Con el agente abierto (panel fijo a la derecha) la barra se corre a la izquierda; en celular va arriba.
  const place = p.drawerOpen
    ? 'bottom-[64px] sm:bottom-3 sm:right-[420px]'
    : 'bottom-[76px] min-[1100px]:bottom-3';

  return (
    <>
      <div
        ref={p.ringRef}
        aria-hidden="true"
        className="tour-ring pointer-events-none fixed left-0 top-0 z-[125] rounded-xl border-[3px] border-[#b8a0ff] opacity-0"
        style={{ boxShadow: '0 0 0 3px rgba(255,255,255,.85), 0 0 22px 4px rgba(184,160,255,.75)' }}
      />
      <div ref={p.wieliRef} aria-hidden="true" className="tour-wieli pointer-events-none fixed left-0 top-0 z-[130] opacity-0" data-moving="0">
        <div className="tour-wieli-body relative -translate-x-[53px] -translate-y-[46px]">
          {p.pressing && <span key={p.pressKey} className="wieli-ripple absolute left-[53px] top-[46px] h-9 w-9 rounded-full border-[3px] border-[#ff7eb6]" />}
          <Wieli size={64} pressing={p.pressing} animated />
        </div>
      </div>

      <div className={`pointer-events-none fixed left-0 right-0 z-[120] flex justify-center px-2 sm:px-3 ${place}`} data-tour-ui>
        <section
          aria-label={`Recorrido: ${p.tour.label}`}
          className="pointer-events-auto w-full max-w-[780px] rounded-2xl border-2 border-[#0b0b0f] bg-white px-4 py-3 text-[#0b0b0f] shadow-[0_12px_40px_rgba(0,0,0,.55)]"
        >
          <p
            role="status"
            aria-live="polite"
            className="m-0 min-h-[3.2em] text-[15px] font-semibold leading-snug text-[#0b0b0f] sm:text-[18px]"
          >
            {p.sub}
          </p>
          {p.notice && <p className="m-0 mt-1 text-[12.5px] font-medium text-[#3f2a8c]">{p.notice}</p>}

          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            <button type="button" className={btn} onClick={p.onPrev} disabled={p.index === 0} aria-label="Paso anterior" title="Anterior (←)"><SkipBack className="h-4 w-4" /></button>
            <button type="button" className={`${btn} !bg-[#0b0b0f] !text-white hover:!bg-[#2a2840]`} onClick={p.onTogglePlay}
              aria-label={p.finished ? 'Repetir el recorrido' : p.playing ? 'Pausar' : 'Reanudar'} title={p.finished ? 'Repetir' : p.playing ? 'Pausar' : 'Reanudar'}>
              {p.finished ? <RotateCcw className="h-4 w-4" /> : p.playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
            </button>
            <button type="button" className={btn} onClick={p.onNext} disabled={p.index === last} aria-label="Paso siguiente" title="Siguiente (→)"><SkipForward className="h-4 w-4" /></button>

            <div className="flex min-w-[120px] flex-1 flex-col gap-1">
              <div className="h-2 overflow-hidden rounded-full bg-[#d8d4ea]" role="progressbar" aria-valuemin={0} aria-valuemax={100}
                aria-valuenow={Math.round(pct)} aria-label="Progreso del recorrido">
                <div className="h-full rounded-full bg-[#4b2fc4]" style={{ width: `${pct}%` }} />
              </div>
              <span className="text-[12px] font-semibold tabular-nums text-[#0b0b0f]">
                Paso {p.index + 1} de {p.tour.steps.length} · {p.finished ? 'Terminado' : `quedan ${mmss(remaining)}`}
              </span>
            </div>

            <label className="sr-only" htmlFor="tour-pick">Elegir recorrido</label>
            <select id="tour-pick" value={p.tour.id} onChange={(e) => p.onChoose(e.target.value as TourId)}
              className="h-9 max-w-[150px] rounded-lg border border-[#1f2937]/40 bg-white px-2 text-[12.5px] font-semibold text-[#0b0b0f] cursor-pointer">
              {TOURS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
            </select>
            <label className="sr-only" htmlFor="tour-speed">Velocidad</label>
            <select id="tour-speed" value={p.speed} onChange={(e) => p.onSpeed(Number(e.target.value) as 1 | 1.25 | 1.5)}
              className="h-9 rounded-lg border border-[#1f2937]/40 bg-white px-1.5 text-[12.5px] font-semibold text-[#0b0b0f] cursor-pointer">
              <option value={1}>1×</option><option value={1.25}>1,25×</option><option value={1.5}>1,5×</option>
            </select>
            <button type="button" className={`${btn} !w-auto gap-1 px-2.5 text-[12.5px] font-bold`} onClick={p.onStop} aria-label="Salir del recorrido (Esc)" title="Salir (Esc)">
              <X className="h-4 w-4" /> Salir
            </button>
          </div>
        </section>
      </div>
    </>
  );
}
