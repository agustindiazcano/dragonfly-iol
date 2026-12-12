'use client';

import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowLeft, Pause, Play, RotateCcw, SkipBack, SkipForward } from 'lucide-react';
import { Mascot } from './Mascot';
import { MockBot, MockChat, MockTerminal } from './MockScreens';
import { FEATURES, LIMITS, TOURS, agentUi, appUi, botUi, type TourId } from './tours';

const FLIGHT_MS = 950;
const DWELL_MS = 3200;

export function TourLanding() {
  const [tourId, setTourId] = useState<TourId>('app');
  const [step, setStep] = useState(0);
  const [uiStep, setUiStep] = useState(-1);
  const [playing, setPlaying] = useState(true);
  const [moving, setMoving] = useState(false);
  const [pressing, setPressing] = useState(false);
  const [pos, setPos] = useState({ x: 40, y: 40 });
  const stage = useRef<HTMLDivElement>(null);
  const tour = TOURS.find((t) => t.id === tourId) ?? TOURS[0];
  const current = tour.steps[step];
  const last = tour.steps.length - 1;

  const place = useCallback(() => {
    const root = stage.current;
    const el = root?.querySelector<HTMLElement>(`[data-tour="${current.target}"]`);
    if (!root || !el) return;
    const a = root.getBoundingClientRect();
    const b = el.getBoundingClientRect();
    setPos({ x: b.left - a.left + b.width / 2, y: b.top - a.top + b.height / 2 });
  }, [current.target]);

  useLayoutEffect(place, [place, uiStep, tourId]);
  useEffect(() => {
    window.addEventListener('resize', place);
    return () => window.removeEventListener('resize', place);
  }, [place]);

  // Sin animaciones si la persona lo pidió en su sistema: se navega paso a paso a mano.
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) setPlaying(false);
  }, []);

  useEffect(() => {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const timers: ReturnType<typeof setTimeout>[] = [];
    setMoving(true);
    timers.push(setTimeout(() => { setMoving(false); setPressing(true); setUiStep(step); }, reduced ? 0 : FLIGHT_MS));
    timers.push(setTimeout(() => setPressing(false), (reduced ? 0 : FLIGHT_MS) + 380));
    if (playing) {
      timers.push(setTimeout(() => {
        if (step < last) setStep((s) => s + 1); else setPlaying(false);
      }, FLIGHT_MS + DWELL_MS));
    }
    return () => timers.forEach(clearTimeout);
  }, [tourId, step, playing, last]);

  const choose = (id: TourId) => { setTourId(id); setStep(0); setUiStep(-1); setPlaying(true); };
  const restart = () => { setStep(0); setUiStep(-1); setPlaying(true); };
  const go = (i: number) => { setStep(Math.max(0, Math.min(last, i))); setPlaying(false); };
  const shown = uiStep < 0 && tourId !== 'bot' ? -1 : uiStep;

  return (
    <main className="mx-auto min-h-screen max-w-6xl px-4 pb-16 pt-6 text-[#eef3fc]">
      <div className="mb-6 flex items-center justify-between">
        <Link href="/" className="inline-flex items-center gap-1.5 text-[13px] text-[#afbdd1] hover:text-white">
          <ArrowLeft className="h-4 w-4" /> Volver a Wiel
        </Link>
        <span className="text-[13px] font-semibold text-[#c2afff]">Recorrido</span>
      </div>

      <h1 className="m-0 text-3xl font-bold sm:text-4xl">Conocé Wiel en 3 recorridos</h1>
      <p className="mt-2 max-w-2xl text-[15px] text-[#afbdd1]">
        Wieli, nuestro robot volador, te muestra cómo se usa cada parte: aprieta los botones por vos.
        Podés dejar que avance solo o ir paso a paso.
      </p>

      <div className="mt-6 grid gap-3 sm:grid-cols-3" role="tablist" aria-label="Recorridos">
        {TOURS.map((t, i) => (
          <button key={t.id} type="button" role="tab" aria-selected={t.id === tourId} onClick={() => choose(t.id)}
            className={`rounded-xl border p-4 text-left transition cursor-pointer ${t.id === tourId ? 'border-[#b8a0ff]/70 bg-[#b8a0ff]/15' : 'border-white/10 bg-white/[0.03] hover:bg-white/[0.07]'}`}>
            <span className="text-[12px] font-semibold text-[#8ee0ff]">Recorrido {i + 1}</span>
            <span className="mt-0.5 block text-[16px] font-bold">{t.label}</span>
            <span className="mt-1 block text-[13px] text-[#afbdd1]">{t.blurb}</span>
          </button>
        ))}
      </div>

      <section className="mt-6 grid gap-5 lg:grid-cols-[1.35fr_1fr]" aria-label={tour.label}>
        <div ref={stage} className="relative min-h-[340px] rounded-2xl border border-white/10 bg-[#070b14]/80 p-2 sm:min-h-[400px]">
          {tourId === 'app' && <MockTerminal ui={appUi(shown)} target={current.target} pressed={pressing} />}
          {tourId === 'agent' && <MockChat ui={agentUi(shown)} target={current.target} pressed={pressing} />}
          {tourId === 'bot' && <MockBot ui={botUi(shown)} target={current.target} pressed={pressing} />}
          <Mascot x={pos.x} y={pos.y} pressing={pressing} moving={moving} flip={false} />
        </div>

        <div>
          <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4" aria-live="polite">
            <p className="m-0 text-[12px] font-semibold text-[#8ee0ff]">Paso {step + 1} de {tour.steps.length}</p>
            <h2 className="m-0 mt-1 text-xl font-bold">{current.title}</h2>
            <p className="mt-2 text-[14px] leading-relaxed text-[#d5deec]">{current.text}</p>
            <div className="mt-4 flex items-center gap-2">
              <button type="button" onClick={() => go(step - 1)} disabled={step === 0} aria-label="Paso anterior"
                className="rounded-lg border border-white/15 p-2 disabled:opacity-40 cursor-pointer"><SkipBack className="h-4 w-4" /></button>
              <button type="button" onClick={() => setPlaying((p) => !p)} aria-label={playing ? 'Pausar' : 'Reproducir'}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#b8a0ff] px-3 py-2 text-[13px] font-bold text-[#140d31] cursor-pointer">
                {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}{playing ? 'Pausar' : 'Reproducir'}
              </button>
              <button type="button" onClick={() => go(step + 1)} disabled={step === last} aria-label="Paso siguiente"
                className="rounded-lg border border-white/15 p-2 disabled:opacity-40 cursor-pointer"><SkipForward className="h-4 w-4" /></button>
              <button type="button" onClick={restart} aria-label="Repetir el recorrido"
                className="ml-auto rounded-lg border border-white/15 p-2 cursor-pointer"><RotateCcw className="h-4 w-4" /></button>
            </div>
          </div>
          <ol className="m-0 mt-3 list-none space-y-1 p-0">
            {tour.steps.map((s, i) => (
              <li key={s.title + i}>
                <button type="button" onClick={() => go(i)} aria-current={i === step ? 'step' : undefined}
                  className={`flex w-full items-center gap-2 rounded-lg px-3 py-1.5 text-left text-[13px] cursor-pointer ${i === step ? 'bg-[#b8a0ff]/20 font-semibold' : 'text-[#afbdd1] hover:bg-white/[0.05]'}`}>
                  <span className={`grid h-5 w-5 place-items-center rounded-full text-[11px] ${i <= step ? 'bg-[#42dfb1] text-[#07241b]' : 'bg-white/10'}`}>{i + 1}</span>
                  {s.title}
                </button>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="mt-12 grid gap-8 lg:grid-cols-2">
        <div>
          <h2 className="m-0 text-2xl font-bold">Funcionalidades</h2>
          <dl className="mt-4 space-y-3">
            {FEATURES.map(([title, text]) => (
              <div key={title} className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                <dt className="font-semibold text-[#9cf0d8]">{title}</dt>
                <dd className="m-0 mt-0.5 text-[13.5px] text-[#d5deec]">{text}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div>
          <h2 className="m-0 text-2xl font-bold">Límites</h2>
          <dl className="mt-4 space-y-3">
            {LIMITS.map(([title, text]) => (
              <div key={title} className="rounded-xl border border-amber-300/20 bg-amber-300/[0.05] p-3">
                <dt className="font-semibold text-amber-200">{title}</dt>
                <dd className="m-0 mt-0.5 text-[13.5px] text-[#d5deec]">{text}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-4 text-[12.5px] text-[#8fa0b8]">
            Wiel es una herramienta educativa y de análisis. No constituye asesoramiento financiero ni una recomendación personalizada de inversión.
          </p>
        </div>
      </section>

      <div className="mt-10 text-center">
        <Link href="/" className="inline-block rounded-xl bg-[#b8a0ff] px-6 py-3 text-[15px] font-bold text-[#140d31]">
          Probar Wiel ahora
        </Link>
      </div>
    </main>
  );
}
