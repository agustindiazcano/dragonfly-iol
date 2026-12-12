import { useEffect, useState } from 'react';

type Currency = 'ARS' | 'USD';
type Cash = { available: { t0: number } };
export type Portfolio = {
  currency: Currency;
  access_mode?: string;
  exchange_rate: number | null;
  total_valuation: number;
  balances: Record<'arg_ars' | 'arg_usd' | 'eeuu_usd', Cash | null>;
  positions: Array<{
    asset: { symbol: string; description: string; market: string };
    quantity: number;
    unit_price: number;
    daily_change_pct: number;
    valuation: number | null;
  }>;
};


export function useIol<T>(url: string, interval: number, enabled = true) {
  const [revision, update] = useState(0);
  const [result, setResult] = useState<{url: string; data?: T; pending?: boolean; error?: string; reconnect?: boolean}>();
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const response = await fetch(url, {signal: controller.signal, cache: 'no-store'});
        const data = await response.json();
        if (controller.signal.aborted) return;
        if (response.status === 202) {
          setResult(previous => ({
            url, pending: true,
            data: Array.isArray(previous?.data) && previous.data.length > data.length ? previous.data : data,
          }));
          timer = setTimeout(load, 1000);
          return;
        }
        if (response.ok) setResult({url, data});
        else setResult(previous=>({url, data:url.endsWith("/monitor") ? previous?.data : undefined, error: typeof data.detail === 'string' ? data.detail : 'Consulta sin datos.', reconnect: [401,502].includes(response.status)}));
      } catch {
        if (!controller.signal.aborted) setResult(previous=>({url, data:url.endsWith('/monitor') ? previous?.data : undefined, error:'Sin conexión a IOL.'}));
      }
      if (!controller.signal.aborted && interval) timer = setTimeout(load, interval);
    }
    if (enabled) timer = setTimeout(load, 100);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [url, interval, enabled, revision]);
  return {...(result?.url === url ? result : undefined), refresh: () => update(v => v+1)};
}
