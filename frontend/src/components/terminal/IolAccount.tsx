import { useEffect, useState } from 'react';
import { fmtPct, fmtQty, money } from '@/lib/format';

type Country = 'argentina' | 'estados_Unidos';
type Currency = 'ARS' | 'USD';
type Cash = { available: { t0: number } };
type Portfolio = {
  currency: Currency;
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

type Result = { account: Portfolio } | { error: string; connect?: boolean };

export function IolAccount() {
  const [country, setCountry] = useState<Country>('argentina');
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<Result | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch(`/api/iol/portfolio?country=${country}`, {
          signal: controller.signal,
          cache: 'no-store',
        });
        const data = await response.json();
        if (!controller.signal.aborted && (response.status === 401 || response.status === 502)) {
          setResult({ error: data.detail, connect: true });
          return;
        }
        if (!response.ok) throw new Error(data.detail ?? 'No se pudo consultar IOL.');
        if (!controller.signal.aborted) setResult({ account: data });
      } catch (error) {
        if (!controller.signal.aborted) {
          setResult({ error: error instanceof Error ? error.message : 'No se pudo consultar IOL.' });
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [country, revision]);

  const account = result && 'account' in result ? result.account : null;
  const cashAccounts = [
    { label: 'ARS disponibles (T0)', currency: 'ARS' as const, cash: account?.balances.arg_ars },
    { label: 'USD disponibles (T0)', currency: 'USD' as const, cash: account?.balances.arg_usd ?? account?.balances.eeuu_usd },
  ];

  return (
    <div className="space-y-3 p-2 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <select
          aria-label="Cuenta IOL"
          value={country}
          className="rounded bg-[#192335] px-2 py-1"
          onChange={(event) => {
            setResult(null);
            setCountry(event.target.value as Country);
          }}
        >
          <option value="argentina">Argentina</option>
          <option value="estados_Unidos">Estados Unidos</option>
        </select>
        <button
          type="button"
          className="rounded bg-[#192335] px-2 py-1 disabled:opacity-50"
          disabled={result === null}
          onClick={() => {
            setResult(null);
            setRevision((value) => value + 1);
          }}
        >
          Actualizar
        </button>
      </div>
      {!result && <p role="status">Consultando la cuenta IOL…</p>}
      {result && 'error' in result && <p role="alert">{result.error}</p>}
      {result && 'error' in result && result.connect && (
        <form action="http://127.0.0.1:8000/iol/connect" method="post" target="_blank" rel="noopener">
          <button className="rounded bg-[#192335] px-3 py-2" type="submit">Vincular IOL · Solo lectura</button>
        </form>
      )}
      {account && (
        <>
          <dl className="flex flex-wrap gap-x-8 gap-y-2 tabular-nums">
            <div><dt>Valor total informado</dt><dd>{money(account.total_valuation, account.currency)}</dd></div>
            {cashAccounts.map(({ label, currency, cash }) => cash && (
              <div key={label}><dt>{label}</dt><dd>{money(cash.available.t0, currency)}</dd></div>
            ))}
          </dl>
          {account.positions.length === 0 ? <p>Sin posiciones en esta cuenta.</p> : (
            <table className="w-full whitespace-nowrap text-right tabular-nums">
              <thead>
                <tr className="border-b border-white/10 text-[#9baac1]">
                  <th className="text-left">Activo</th><th>Cantidad</th><th>Precio unitario</th>
                  <th>Variación diaria</th><th>Valor</th>
                </tr>
              </thead>
              <tbody>
                {account.positions.map((position, index) => (
                  <tr key={`${position.asset.market}:${position.asset.symbol}:${index}`} className="border-b border-white/10">
                    <td className="py-2 text-left" title={position.asset.description}>{position.asset.symbol}</td>
                    <td>{fmtQty(position.quantity)}</td>
                    <td>{money(position.unit_price, account.currency)}</td>
                    <td>{fmtPct(position.daily_change_pct)}</td>
                    <td>{position.valuation === null ? '—' : money(position.valuation, account.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </div>
  );
}
