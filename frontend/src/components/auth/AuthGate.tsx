'use client';

import React, { useState } from 'react';
import { useAuth } from '@/context/AuthContext';
import { ApiError, forgotPassword, resetPassword } from '@/lib/auth';

type Mode = 'login' | 'register' | 'forgot';

const input = 'w-full rounded-lg bg-[#0d1424] border border-white/15 px-3 py-2.5 text-[14px] text-white outline-none focus:border-[#b8a0ff]';
const card = 'w-full max-w-sm rounded-2xl border border-white/15 bg-[rgba(18,22,36,0.82)] backdrop-blur-xl p-6 shadow-2xl';
const primary = 'w-full mt-5 rounded-lg bg-[#b8a0ff] text-[#140d31] font-semibold py-2.5 disabled:opacity-60 cursor-pointer';
const link = 'w-full mt-3 text-[13px] text-slate-300 hover:text-white cursor-pointer';

function messageOf(e: unknown, fallback: string) {
  return e instanceof ApiError ? e.message : fallback;
}

function Notice() {
  const { notice, dismissNotice } = useAuth();
  if (!notice) return null;
  return (
    <p role="status" className="mb-4 rounded-lg border border-[#42dfb1]/40 bg-[#42dfb1]/10 px-3 py-2 text-[13px] text-[#9cf0d8]">
      {notice} <button type="button" onClick={dismissNotice} className="underline cursor-pointer">Cerrar</button>
    </p>
  );
}

function ResetScreen({ token }: { token: string }) {
  const { finishReset } = useAuth();
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    if (password.length < 10) { setError('La contraseña debe tener al menos 10 caracteres.'); return; }
    setBusy(true);
    try {
      await resetPassword(token, password);
      finishReset('Contraseña actualizada. Iniciá sesión con la nueva.');
    } catch (e) {
      setError(messageOf(e, 'No se pudo cambiar la contraseña.'));
      setBusy(false);
    }
  };

  return (
    <main className="min-h-screen flex items-center justify-center px-4">
      <form onSubmit={submit} className={card}>
        <h1 className="text-2xl font-bold mb-1">Nueva contraseña</h1>
        <p className="text-[13px] text-slate-300 mb-5">Elegí una contraseña nueva para tu cuenta de Wiel.</p>
        <label className="block text-[12px] text-slate-300 mb-1" htmlFor="new-password">Contraseña</label>
        <input id="new-password" type="password" required autoComplete="new-password" value={password}
          onChange={(e) => setPassword(e.target.value)} className={input} />
        <p className="text-[11.5px] text-slate-400 mt-1">Mínimo 10 caracteres.</p>
        {error && <p role="alert" className="text-[13px] text-rose-300 mt-3">{error}</p>}
        <button type="submit" disabled={busy} className={primary}>{busy ? 'Un momento…' : 'Guardar contraseña'}</button>
        <button type="button" onClick={() => finishReset('')} className={link}>Cancelar</button>
      </form>
    </main>
  );
}

function LoginScreen() {
  const { signIn } = useAuth();
  const [mode, setMode] = useState<Mode>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [busy, setBusy] = useState(false);
  const register = mode === 'register';
  const forgot = mode === 'forgot';

  const go = (next: Mode) => { setMode(next); setError(''); setInfo(''); };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setError('');
    setInfo('');
    if (register && password.length < 10) {
      setError('La contraseña debe tener al menos 10 caracteres.');
      return;
    }
    setBusy(true);
    try {
      if (forgot) {
        await forgotPassword(email);
        setInfo('Si el email tiene una cuenta, te enviamos un enlace para cambiar la contraseña. Vale 1 hora.');
        setBusy(false);
      } else {
        await signIn(mode, email, password);
      }
    } catch (e) {
      setError(messageOf(e, 'No se pudo completar la acción.'));
      setBusy(false);
    }
  };

  const title = forgot ? 'Recuperar contraseña' : 'Wiel';
  const subtitle = forgot ? 'Te enviamos un enlace por email.'
    : register ? 'Creá tu cuenta para guardar tu bot y tus estrategias.' : 'Iniciá sesión para continuar.';

  return (
    <main className="min-h-screen flex items-center justify-center px-4">
      <form onSubmit={submit} className={card}>
        <Notice />
        <h1 className="text-2xl font-bold mb-1">{title}</h1>
        <p className="text-[13px] text-slate-300 mb-5">{subtitle}</p>
        <label className="block text-[12px] text-slate-300 mb-1" htmlFor="email">Email</label>
        <input id="email" type="email" autoComplete="email" required value={email}
          onChange={(e) => setEmail(e.target.value)} className={`${input} ${forgot ? '' : 'mb-3'}`} />
        {!forgot && <>
          <label className="block text-[12px] text-slate-300 mb-1" htmlFor="password">Contraseña</label>
          <input id="password" type="password" required value={password}
            autoComplete={register ? 'new-password' : 'current-password'}
            onChange={(e) => setPassword(e.target.value)} className={input} />
        </>}
        {register && <p className="text-[11.5px] text-slate-400 mt-1">Mínimo 10 caracteres. Te vamos a mandar un email para verificarlo.</p>}
        {error && <p role="alert" className="text-[13px] text-rose-300 mt-3">{error}</p>}
        {info && <p role="status" className="text-[13px] text-[#9cf0d8] mt-3">{info}</p>}
        <button type="submit" disabled={busy} className={primary}>
          {busy ? 'Un momento…' : forgot ? 'Enviar enlace' : register ? 'Crear cuenta' : 'Iniciar sesión'}
        </button>
        {mode === 'login' && <button type="button" onClick={() => go('forgot')} className={link}>Olvidé mi contraseña</button>}
        <button type="button" onClick={() => go(mode === 'login' ? 'register' : 'login')} className={link}>
          {mode === 'login' ? 'No tengo cuenta · Registrarme' : 'Ya tengo cuenta · Iniciar sesión'}
        </button>
      </form>
    </main>
  );
}

export function AuthGate({ children }: { children: React.ReactNode }) {
  const { status, resetToken } = useAuth();
  if (status === 'loading') {
    return <main className="min-h-screen flex items-center justify-center text-slate-300" role="status">Cargando…</main>;
  }
  if (resetToken) return <ResetScreen token={resetToken} />;
  return status === 'authed' ? <>{children}</> : <LoginScreen />;
}
