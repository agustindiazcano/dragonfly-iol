import { useEffect, useRef, useState } from 'react';
import { fetchState, putState, type CloudState, type StateKey } from './auth';

const DEBOUNCE_MS = 1500;

/**
 * Carga el estado guardado de la cuenta una vez y luego guarda en el backend
 * (con debounce) cada vez que cambia. No guarda nada antes de terminar la carga,
 * para no pisar los datos de la cuenta con los valores por defecto.
 */
export function useCloudSync(
  token: string | null,
  values: Partial<Record<StateKey, Record<string, unknown>>>,
  onLoaded: (state: CloudState) => void,
) {
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState('');
  const sent = useRef<Partial<Record<StateKey, string>>>({});
  const onLoadedRef = useRef(onLoaded);
  onLoadedRef.current = onLoaded;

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
        setLoaded(true);
      })
      .catch(() => { if (!cancelled) setError('No se pudo cargar tu cuenta. No se guardarán cambios en esta sesión.'); });
    return () => { cancelled = true; };
  }, [token]);

  const serialized = JSON.stringify(values);
  useEffect(() => {
    if (!token || !loaded) return;
    const timer = setTimeout(() => {
      const current = JSON.parse(serialized) as typeof values;
      for (const key of Object.keys(current) as StateKey[]) {
        const body = current[key];
        const text = JSON.stringify(body);
        if (!body || sent.current[key] === text) continue;
        putState(token, key, body)
          .then(() => { sent.current[key] = text; setError(''); })
          .catch(() => setError('No se pudieron guardar los últimos cambios. Reintentando…'));
      }
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [token, loaded, serialized]);

  return { loaded, error };
}
