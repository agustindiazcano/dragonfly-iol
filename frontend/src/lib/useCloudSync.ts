import { useEffect, useRef, useState } from 'react';
import { fetchState, putState, type CloudState, type StateKey } from './auth';

/**
 * Carga el estado guardado de la cuenta una vez y luego lo guarda en el backend
 * cada vez que cambia, como máximo una vez cada `intervalMs`. No guarda nada antes
 * de terminar la carga, para no pisar los datos de la cuenta con valores por defecto.
 * Solo se sincronizan las claves presentes en `values`.
 */
export function useCloudSync(
  token: string | null,
  values: Partial<Record<StateKey, Record<string, unknown>>>,
  onLoaded: (state: CloudState) => void,
  intervalMs = 1500,
) {
  const [loaded, setLoaded] = useState(false);
  const [initial, setInitial] = useState<CloudState | null>(null);
  const [error, setError] = useState('');
  const sent = useRef<Partial<Record<StateKey, string>>>({});
  const latest = useRef(values);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onLoadedRef = useRef(onLoaded);
  onLoadedRef.current = onLoaded;
  latest.current = values;

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    fetchState(token)
      .then((state) => {
        if (cancelled) return;
        for (const key of Object.keys(state) as StateKey[]) {
          sent.current[key] = JSON.stringify(state[key]?.value);
        }
        onLoadedRef.current(state);
        setInitial(state);
        setLoaded(true);
      })
      .catch(() => { if (!cancelled) setError('No se pudo cargar tu cuenta. No se guardarán cambios en esta sesión.'); });
    return () => { cancelled = true; };
  }, [token]);

  const serialized = JSON.stringify(values);
  useEffect(() => {
    if (!token || !loaded || timer.current) return;
    const flush = () => {
      timer.current = null;
      const current = latest.current;
      for (const key of Object.keys(current) as StateKey[]) {
        const body = current[key];
        const text = JSON.stringify(body);
        if (!body || sent.current[key] === text) continue;
        putState(token, key, body)
          .then(() => { sent.current[key] = text; setError(''); })
          .catch(() => {
            setError('No se pudieron guardar los últimos cambios. Reintentando…');
            if (!timer.current) timer.current = setTimeout(flush, 10000);
          });
      }
    };
    timer.current = setTimeout(flush, intervalMs);
  }, [token, loaded, serialized, intervalMs]);

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); timer.current = null; }, [token]);

  return { loaded, initial, error };
}
