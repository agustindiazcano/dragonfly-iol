'use client';

import React, { useState } from 'react';
import { useAuth } from '@/context/AuthContext';
import { ApiError } from '@/lib/auth';

function LoginScreen() {
  const { signIn } = useAuth();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const register = mode === 'register';

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setError('');
    if (register && password.length < 10) {
      setError('La contraseña debe tener al menos 10 caracteres.');
      return;
    }
    setBusy(true);
    try {
      await signIn(mode, email, password);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'No se pudo iniciar sesión.');
      setBusy(false);
    }
  };

  const input = 'w-full rounded-lg bg-[#0d1424] border border-white/15 px-3 py-2.5 text-[14px] text-white outline-none focus:border-[#b8a0ff]';

  return (
    <main className="min-h-screen flex items-center justify-center px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-2xl border border-white/15 bg-[rgba(18,22,36,0.82)] backdrop-blur-xl p-6 shadow-2xl">
        <h1 className="text-2xl font-bold mb-1">Wiel</h1>
        <p className="text-[13px] text-slate-300 mb-5">
          {register ? 'Creá tu cuenta para guardar tu bot y tus estrategias.' : 'Iniciá sesión para continuar.'}
        </p>
        <label className="block text-[12px] text-slate-300 mb-1" htmlFor="email">Email</label>
        <input id="email" type="email" autoComplete="email" required value={email}
          onChange={(e) => setEmail(e.target.value)} className={`${input} mb-3`} />
        <label className="block text-[12px] text-slate-300 mb-1" htmlFor="password">Contraseña</label>
        <input id="password" type="password" required value={password}
          autoComplete={register ? 'new-password' : 'current-password'}
          onChange={(e) => setPassword(e.target.value)} className={input} />
        {register && <p className="text-[11.5px] text-slate-400 mt-1">Mínimo 10 caracteres.</p>}
        {error && <p role="alert" className="text-[13px] text-rose-300 mt-3">{error}</p>}
        <button type="submit" disabled={busy}
          className="w-full mt-5 rounded-lg bg-[#b8a0ff] text-[#140d31] font-semibold py-2.5 disabled:opacity-60 cursor-pointer">
          {busy ? 'Un momento…' : register ? 'Crear cuenta' : 'Iniciar sesión'}
        </button>
        <button type="button" onClick={() => { setMode(register ? 'login' : 'register'); setError(''); }}
          className="w-full mt-3 text-[13px] text-slate-300 hover:text-white cursor-pointer">
          {register ? 'Ya tengo cuenta' : 'No tengo cuenta · Registrarme'}
        </button>
      </form>
    </main>
  );
}

export function AuthGate({ children }: { children: React.ReactNode }) {
  const { status } = useAuth();
  if (status === 'loading') {
    return <main className="min-h-screen flex items-center justify-center text-slate-300" role="status">Cargando…</main>;
  }
  return status === 'authed' ? <>{children}</> : <LoginScreen />;
}
