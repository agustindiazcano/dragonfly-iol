import { useState } from 'react';
import { fmtPct, fmtQty, money } from '@/lib/format';
import { useTerminal } from '@/context/TerminalContext';
import { ConnectIolButton } from '@/components/terminal/ConnectIolButton';

export function IolAccount() {
  const [country, setCountry] = useState<'argentina'|'estados_Unidos'>('argentina');
  const { argentina, usa } = useTerminal();
  const {data: account, error, reconnect, refresh, updatedAt} = country === 'argentina' ? argentina : usa;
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
          onChange={event => setCountry(event.target.value as typeof country)}
        >
          <option value="argentina">Argentina</option>
          <option value="estados_Unidos">Estados Unidos</option>
        </select>
        <button
          type="button"
          className="rounded bg-[#192335] px-2 py-1 disabled:opacity-50"
          onClick={refresh}
        >
          Actualizar
        </button>
        {updatedAt && <span className="text-xs text-slate-400">
          Actualizado a las {new Date(updatedAt).toLocaleTimeString('es-AR')}
        </span>}
        {account?.access_mode && (
          <span className="text-xs text-slate-400">Permiso IOL · {account.access_mode} · Wiel solo consulta</span>
        )}
      </div>
      {!account && !error && <p role="status">Consultando la cuenta IOL…</p>}
      {error && <p role="alert">{error}</p>}
      {reconnect && !!process.env.NEXT_PUBLIC_BASE_PATH && <ConnectIolButton />}
      {reconnect && !process.env.NEXT_PUBLIC_BASE_PATH && (
        <form action={`http://127.0.0.1:${Number(process.env.NEXT_PUBLIC_WIEL_PORT || 8000)}/iol/connect`} method="post" target="_blank" rel="noopener">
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
