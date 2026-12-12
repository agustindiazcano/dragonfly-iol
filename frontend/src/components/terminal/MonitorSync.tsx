'use client';

import { useEffect, useRef, useState } from 'react';
import { useAuth } from '@/context/AuthContext';
import { useIol } from '@/lib/account';
import { useCloudSync } from '@/lib/useCloudSync';

type Monitor = {
  rules: Record<string, unknown>; alerts: Record<string, unknown>; cash: Record<string, number>;
  positions: Record<string, unknown>; events: unknown[]; notices: unknown[];
};

const LOCAL_ONLY = !!process.env.NEXT_PUBLIC_BASE_PATH;

/**
 * Guarda en la cuenta la configuración y el historial del monitor local del bot y, si el
 * monitor está vacío (equipo nuevo o reinstalado), los restaura al iniciar sesión.
 * No renderiza nada. En el sitio público no hay monitor, así que no hace nada.
 */
export function MonitorSync() {
  const { token } = useAuth();
  const feed = useIol<Monitor>('/api/iol/monitor', 15000, !LOCAL_ONLY);
  const m = feed.data;
  const [ready, setReady] = useState(false);
  const decided = useRef(false);

  const cloud = useCloudSync(
    token,
    ready && m ? { monitor: {
      rules: m.rules, alerts: m.alerts, cash: m.cash, positions: m.positions,
      events: m.events.slice(0, 200), notices: m.notices.slice(0, 50),
    } } : {},
    () => {},
    20000,
  );

  useEffect(() => {
    if (!cloud.loaded || !m || decided.current) return;
    decided.current = true;
    const saved = cloud.initial?.monitor?.value;
    const empty = !Object.keys(m.positions ?? {}).length && !m.events?.length;
    if (!saved || !empty) { setReady(true); return; }
    fetch('/api/iol/monitor', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'restore', state: saved }),
    }).then((response) => {
      // 409: el monitor local ya tenía actividad, así que prevalece sobre la cuenta.
      if (response.ok || response.status === 409) { feed.refresh(); setReady(true); }
    }).catch(() => { decided.current = false; });
  }, [cloud.loaded, cloud.initial, m, feed]);

  return null;
}
