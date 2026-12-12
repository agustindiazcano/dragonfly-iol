'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowLeft, Play } from 'lucide-react';
import { Wieli } from './Wieli';
import { useTour } from './TourProvider';
import { FEATURES, LIMITS, TOURS, tourMs, type TourId } from './tours';

export function TourLanding() {
  const { start, demo, setDemo } = useTour();
  const [hasSession, setHasSession] = useState<boolean | null>(null);

  useEffect(() => {
    try { setHasSession(!!localStorage.getItem('wiel.auth.v1')); } catch { setHasSession(false); }
  }, []);

  // Sin sesión se usa la terminal real en modo demostración DEMO / PAPER; con sesión, la cuenta de la persona.
  const launch = (id: TourId) => {
    if (!hasSession) setDemo(true);
    start(id);
  };

  return (
    <main className="mx-auto min-h-screen max-w-6xl px-4 pb-40 pt-6 text-[#eef3fc]">
      <div className="mb-6 flex items-center justify-between">
        <Link href="/" className="inline-flex items-center gap-1.5 text-[13px] text-[#afbdd1] hover:text-white">
          <ArrowLeft className="h-4 w-4" /> Volver a Wiel
        </Link>
        <span className="text-[13px] font-semibold text-[#c2afff]">Recorrido</span>
      </div>

      <div className="flex items-center gap-4">
        <Wieli size={72} />
        <div>
          <h1 className="m-0 text-3xl font-bold sm:text-4xl">Conocé Wiel en 3 recorridos</h1>
          <p className="mt-2 max-w-2xl text-[15px] text-[#afbdd1]">
            Wieli, nuestro robot volador, maneja la app de verdad: cambia de pantalla, vuela hasta cada botón y te lo explica
            con subtítulos. Cada recorrido dura cerca de un minuto. Es simulación PAPER y no es asesoramiento financiero.
          </p>
        </div>
      </div>

      {hasSession === false && (
        <div className="mt-5 rounded-xl border border-amber-300/40 bg-amber-300/10 p-4 text-[14px]" role="note">
          <b className="text-amber-200">La terminal pide iniciar sesión.</b>{' '}
          <span className="text-[#d5deec]">
            {demo
              ? 'Estás en el modo demostración DEMO / PAPER: la app real con datos de mercado y sin tu cuenta.'
              : 'Podés iniciar sesión para recorrer tu propia cuenta, o probar el modo demostración DEMO / PAPER: la app real sin cuenta, con paneles de cuenta vacíos.'}
          </span>
          <div className="mt-3 flex flex-wrap gap-2">
            <Link href="/" className="rounded-lg border border-white/25 px-3 py-1.5 text-[13px] font-semibold hover:bg-white/10">Iniciar sesión</Link>
            {demo
              ? <button type="button" onClick={() => setDemo(false)} className="rounded-lg border border-white/25 px-3 py-1.5 text-[13px] font-semibold hover:bg-white/10 cursor-pointer">Salir del modo demostración</button>
              : <button type="button" onClick={() => setDemo(true)} className="rounded-lg bg-amber-300 px-3 py-1.5 text-[13px] font-bold text-[#1a1300] cursor-pointer">Usar modo demostración</button>}
          </div>
        </div>
      )}

      <div className="mt-6 grid gap-3 sm:grid-cols-3">
        {TOURS.map((t, i) => (
          <article key={t.id} className="flex flex-col rounded-xl border border-white/10 bg-white/[0.04] p-4">
            <span className="text-[12px] font-semibold text-[#8ee0ff]">Recorrido {i + 1} · ≈ {Math.round(tourMs(t) / 1000)} s · {t.steps.length} pasos</span>
            <h2 className="m-0 mt-0.5 text-[17px] font-bold">{t.label}</h2>
            <p className="mt-1 flex-1 text-[13px] text-[#afbdd1]">{t.blurb}</p>
            <button type="button" onClick={() => launch(t.id)} disabled={hasSession === null}
              className="mt-3 inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#b8a0ff] px-3 py-2 text-[13px] font-bold text-[#140d31] hover:brightness-105 disabled:opacity-60 cursor-pointer">
              <Play className="h-4 w-4" /> {hasSession ? 'Iniciar recorrido' : 'Iniciar en modo demostración'}
            </button>
          </article>
        ))}
      </div>
      <p className="mt-3 text-[12.5px] text-[#8fa0b8]">
        Controles: pausar, anterior y siguiente, velocidad y Salir (tecla Esc). Si tocás la app, el recorrido se pausa solo.
        Los clics del recorrido solo abren pantallas y paneles de lectura: nunca compra, vende ni enciende el bot por vos.
      </p>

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
