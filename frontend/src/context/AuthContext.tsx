'use client';

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import {
  ApiError, authenticate, fetchMe, loadSession, saveSession, type AuthUser, type Session,
} from '@/lib/auth';

type Status = 'loading' | 'anon' | 'authed';

interface AuthValue {
  status: Status;
  user: AuthUser | null;
  token: string | null;
  signIn: (mode: 'login' | 'register', email: string, password: string) => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [status, setStatus] = useState<Status>('loading');

  const update = useCallback((next: Session | null) => {
    saveSession(next);
    setSession(next);
    setStatus(next ? 'authed' : 'anon');
  }, []);

  // Al abrir la app: si hay una sesión guardada se valida y se renueva en silencio.
  useEffect(() => {
    const saved = loadSession();
    if (!saved) { setStatus('anon'); return; }
    setSession(saved);
    setStatus('authed');
    fetchMe(saved.token)
      .then((me) => update({ token: me.token ?? saved.token, user: me.user }))
      .catch((error) => {
        // Solo un rechazo explícito cierra la sesión; sin red se mantiene.
        if (error instanceof ApiError && error.status === 401) update(null);
      });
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

  const value = useMemo<AuthValue>(() => ({
    status, user: session?.user ?? null, token: session?.token ?? null, signIn, signOut,
  }), [status, session, signIn, signOut]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth debe usarse dentro de AuthProvider');
  return ctx;
}
