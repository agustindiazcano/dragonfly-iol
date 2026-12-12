'use client';

import React, { useState } from 'react';
import { Link2, CircleCheck } from 'lucide-react';
import { useTerminal } from '@/context/TerminalContext';

const PAGES = !!process.env.NEXT_PUBLIC_BASE_PATH;
const CONNECT_URL = `http://127.0.0.1:${Number(process.env.NEXT_PUBLIC_WIEL_PORT || 8000)}/iol/connect`;
const REPO_URL = 'https://github.com/agustindiazcano/dragonfly-iol#readme';

/**
 * Botón de vinculación con InvertirOnline, visible apenas se inicia sesión.
 * La sesión de Wiel y la de IOL son independientes: no hace falta verificar el email.
 * La vinculación (OAuth) corre en la terminal local; en el sitio
 * público el botón explica cómo hacerlo.
 */
export function ConnectIolButton() {
  const { argentina } = useTerminal();
  const [open, setOpen] = useState(false);
  const connected = !PAGES && !!argentina.data;

  const style = connected
    ? 'border-[#42dfb1]/50 bg-[#42dfb1]/15 text-[#7ff0cd]'
    : 'border-[#b8a0ff]/50 bg-[#b8a0ff]/15 text-[#c2afff] hover:bg-[#b8a0ff] hover:text-[#140d31]';
  const base = `inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[12px] font-semibold border transition cursor-pointer ${style}`;

  if (!PAGES && !connected) {
    return (
      <form action={CONNECT_URL} method="post" target="_blank" rel="noopener" className="inline">
        <button type="submit" className={base} title="Vincular tu cuenta de InvertirOnline">
          <Link2 className="w-3.5 h-3.5" /> Conectar IOL
        </button>
      </form>
    );
  }

  return (
    <span className="relative inline-block">
      <button type="button" className={base} aria-expanded={open} onClick={() => setOpen((v) => !v)}
        title={connected ? 'Cuenta IOL vinculada' : 'Cómo vincular tu cuenta de InvertirOnline'}>
        {connected ? <CircleCheck className="w-3.5 h-3.5" /> : <Link2 className="w-3.5 h-3.5" />}
        {connected ? 'IOL conectado' : 'Conectar IOL'}
      </button>
      {open && (
        <div role="dialog" aria-label="Conectar IOL"
          className="absolute right-0 top-full mt-2 w-72 z-40 rounded-xl border border-white/15 bg-[#0b1020] p-3 text-left text-[12.5px] font-normal text-[#d5deec] shadow-2xl">
          {connected ? (
            <p className="m-0">Tu cuenta de IOL está vinculada con permiso {argentina.data?.access_mode || "pendiente de verificar"}. El chat local permite preparar compras y confirmar envíos según ese permiso.</p>
          ) : (
            <>
              <p className="m-0 font-semibold text-white/90">Conectar tu cuenta de IOL</p>
              <p className="m-0 mt-1">
                Por seguridad, la vinculación con InvertirOnline se hace desde la terminal local de Wiel,
                con los permisos que elijas en IOL. Tus credenciales de IOL nunca pasan por el sitio público.
              </p>
              <ol className="m-0 mt-2 list-decimal space-y-0.5 pl-4">
                <li>Corré Wiel en tu equipo siguiendo la guía del README.</li>
                <li>Iniciá sesión en la terminal local.</li>
                <li>Tocá «Conectar IOL» y autorizá en la página de IOL.</li>
              </ol>
              <a href={REPO_URL} target="_blank" rel="noopener noreferrer" className="mt-2 inline-block text-[#c2afff] underline">
                Ver la guía
              </a>
            </>
          )}
          <button type="button" onClick={() => setOpen(false)} className="mt-2 block text-[12px] text-[#afbdd1] underline cursor-pointer">
            Cerrar
          </button>
        </div>
      )}
    </span>
  );
}
