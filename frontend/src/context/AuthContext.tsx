'use client';

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  ApiError, authenticate, fetchMe, loadSession, saveSession, verifyEmail, type AuthUser, type Session,
} from '@/lib/auth';

type Status = 'loading' | 'anon' | 'authed';

interface AuthValue {
  status: Status;
  user: AuthUser | null;
  token: string | null;
  notice: string;
  dismissNotice: () => void;
  resetToken: string | null;
  finishReset: (message: string) => void;
  signIn: (mode: 'login' | 'register', email: string, password: string) => Promise<void>;
  signOut: () => void;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

// Los enlaces de los emails traen ?verify=TOKEN o ?reset=TOKEN.
function takeLinkParams(): { verify: string | null; reset: string | null; iol: string | null } {
  const params = new URLSearchParams(window.location.search);
  const out = { verify: params.get('verify'), reset: params.get('reset'), iol: params.get('iol') };
  if (out.verify || out.reset || out.iol) {
    params.delete('verify');
    params.delete('reset');
    params.delete('iol');
    const query = params.toString();
    window.history.replaceState(null, '', window.location.pathname + (query ? `?${query}` : '') + window.location.hash);
  }
  return out;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [status, setStatus] = useState<Status>('loading');
  const [notice, setNotice] = useState('');
  const [resetToken, setResetToken] = useState<string | null>(null);
  const sessionRef = useRef<Session | null>(null);
  sessionRef.current = session;

  const update = useCallback((next: Session | null) => {
    saveSession(next);
    setSession(next);
    setStatus(next ? 'authed' : 'anon');
  }, []);

  const refreshUser = useCallback(async () => {
    const current = sessionRef.current;
    if (!current) return;
    const me = await fetchMe(current.token);
    update({ token: me.token ?? current.token, user: me.user });
  }, [update]);

  // Al abrir la app: si hay una sesión guardada se valida y se renueva en silencio.
  useEffect(() => {
    const link = takeLinkParams();
    if (link.reset) setResetToken(link.reset);
    if (link.iol === 'connected') {
      setNotice('Cuenta de IOL conectada.');
      try { sessionStorage.setItem('wiel.iol.check', '1'); } catch { /* sin storage */ }
    }
    if (link.iol === 'error') setNotice('No se pudo conectar IOL. Probá de nuevo con «Conectar IOL».');
    const saved = loadSession();
    if (!saved) {
      setStatus('anon');
    } else {
      setSession(saved);
      setStatus('authed');
      fetchMe(saved.token)
        .then((me) => update({ token: me.token ?? saved.token, user: me.user }))
        .catch((error) => {
          // Solo un rechazo explícito cierra la sesión; sin red se mantiene.
          if (error instanceof ApiError && error.status === 401) update(null);
        });
    }
    if (link.verify) {
      verifyEmail(link.verify)
        .then(() => {
          setNotice('Email verificado. ¡Gracias!');
          const current = sessionRef.current;
          if (current) return fetchMe(current.token).then((me) => update({ token: me.token ?? current.token, user: me.user }));
        })
        .catch((error) => setNotice(error instanceof ApiError ? error.message : 'No se pudo verificar el email.'));
    }
  }, [update]);

  // Si otra pestaña cierra sesión o inicia con otra cuenta, esta se alinea.
  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key !== 'wiel.auth.v1') return;
      const next = loadSession();
      setSession(next);
      setStatus(next ? 'authed' : 'anon');
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, []);

  const signIn = useCallback(async (mode: 'login' | 'register', email: string, password: string) => {
    update(await authenticate(mode, email, password));
  }, [update]);

  const signOut = useCallback(() => update(null), [update]);
  const dismissNotice = useCallback(() => setNotice(''), []);
  const finishReset = useCallback((message: string) => { setResetToken(null); setNotice(message); }, []);

  const value = useMemo<AuthValue>(() => ({
    status, user: session?.user ?? null, token: session?.token ?? null, notice, dismissNotice,
    resetToken, finishReset, signIn, signOut, refreshUser,
  }), [status, session, notice, dismissNotice, resetToken, finishReset, signIn, signOut, refreshUser]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth debe usarse dentro de AuthProvider');
  return ctx;
}

/**
 * Sesión de demostración del recorrido: deja ver la terminal real sin cuenta ni token.
 * No guarda nada en el almacenamiento de sesión y no habla con el backend de cuentas.
 */
export function DemoAuthProvider({ children, onExit }: { children: React.ReactNode; onExit: () => void }) {
  const value = useMemo<AuthValue>(() => ({
    status: 'authed',
    user: { id: 'demo', email: 'DEMO / PAPER', verified: true },
    token: null,
    notice: '',
    dismissNotice: () => undefined,
    resetToken: null,
    finishReset: () => undefined,
    signIn: async () => undefined,
    signOut: onExit,
    refreshUser: async () => undefined,
  }), [onExit]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
