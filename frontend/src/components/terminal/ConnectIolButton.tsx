'use client';

import React, { useState } from 'react';
import { Link2, CircleCheck } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import { useTerminal } from '@/context/TerminalContext';
import { ApiError, iolConnectStart, iolDisconnect } from '@/lib/auth';

const PAGES = !!process.env.NEXT_PUBLIC_BASE_PATH;
const LOCAL_CONNECT_URL = `http://127.0.0.1:${Number(process.env.NEXT_PUBLIC_WIEL_PORT || 8000)}/iol/connect`;

/**
 * Un clic lleva a la pantalla de autenticación de InvertirOnline. Al volver, los tokens
 * quedan guardados cifrados en el backend, asociados a la cuenta de Wiel. No depende
 * de verificar el email. En la terminal local se mantiene la vinculación local.
 */
export function ConnectIolButton() {
  const { token } = useAuth();
  const { argentina } = useTerminal();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);
  const connected = !!argentina.data;

  const style = connected
    ? 'border-[#42dfb1]/50 bg-[#42dfb1]/15 text-[#7ff0cd]'
    : 'border-[#b8a0ff]/50 bg-[#b8a0ff]/15 text-[#c2afff] hover:bg-[#b8a0ff] hover:text-[#140d31]';
  const base = `inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[12px] font-semibold border transition cursor-pointer disabled:opacity-60 ${style}`;

  if (!PAGES && !connected) {
    return (
      <form action={LOCAL_CONNECT_URL} method="post" target="_blank" rel="noopener" className="inline">
        <button type="submit" className={base} title="Vincular tu cuenta de InvertirOnline (solo lectura)">
          <Link2 className="w-3.5 h-3.5" /> Conectar IOL
        </button>
      </form>
    );
  }

  const start = async () => {
    if (!token || busy) return;
    setBusy(true);
    setError('');
    try {
      const { url } = await iolConnectStart(token);
      window.location.assign(url);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'No se pudo abrir IOL.');
      setBusy(false);
    }
  };

  const disconnect = async () => {
    if (!token) return;
    try {
      await iolDisconnect(token);
      setOpen(false);
      argentina.refresh();
    } catch {
      setError('No se pudo desconectar. Probá de nuevo.');
    }
  };

  if (connected) {
    return (
      <span className="relative inline-block">
        <button type="button" className={base} aria-expanded={open} onClick={() => setOpen((v) => !v)}
          title="Cuenta de IOL conectada">
          <CircleCheck className="w-3.5 h-3.5" /> IOL conectado
        </button>
        {open && (
          <div role="dialog" aria-label="IOL conectado"
            className="absolute right-0 top-full mt-2 w-64 z-40 rounded-xl border border-white/15 bg-[#0b1020] p-3 text-left text-[12.5px] font-normal text-[#d5deec] shadow-2xl">
            <p className="m-0">Tu cuenta de IOL está conectada{argentina.data?.access_mode ? ` con permiso ${argentina.data.access_mode}` : ''}.</p>
            <div className="mt-2 flex gap-3">
              <button type="button" onClick={start} className="underline cursor-pointer">Reconectar</button>
              <button type="button" onClick={disconnect} className="underline text-rose-300 cursor-pointer">Desconectar</button>
              <button type="button" onClick={() => setOpen(false)} className="underline text-[#afbdd1] cursor-pointer">Cerrar</button>
            </div>
            {error && <p role="alert" className="m-0 mt-2 text-rose-300">{error}</p>}
          </div>
        )}
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-2">
      <button type="button" className={base} disabled={busy} onClick={start}
        title="Autenticarte en InvertirOnline">
        <Link2 className="w-3.5 h-3.5" /> {busy ? 'Abriendo IOL…' : 'Conectar IOL'}
      </button>
      {error && <span role="alert" className="text-[11.5px] text-rose-300">{error}</span>}
    </span>
  );
}
