import type { Portfolio } from './account';

const guide = 'https://iol.invertironline.com/User/Articulo?articleId=4417652784667';
const connect = process.env.NEXT_PUBLIC_BASE_PATH
  ? `Tocá «Conectar IOL» arriba a la derecha y autorizá tu cuenta en IOL. Guía oficial de saldo ${guide}`
  : `Abrí Wiel en la terminal local, vinculá IOL en modo Solo lectura y activá «Cartera IOL» en el chat. Guía oficial de saldo ${guide}`;
const number = new Intl.NumberFormat('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function amount(value: number | undefined, currency: string) {
  return value !== undefined && Number.isFinite(value) ? `${currency} ${number.format(value)}` : 'sin datos';
}

function daily(account: Portfolio): string {
  if (!account.positions.length) return 'sin posiciones abiertas para estimar la variación';
  let total = 0;
  for (const { valuation, daily_change_pct: change } of account.positions) {
    if (valuation === null || !Number.isFinite(valuation) || !Number.isFinite(change) || change <= -100) {
      return 'faltan datos para estimar la variación de todas las posiciones';
    }
    // La variación porcentual se calcula sobre el cierre anterior.
    total += valuation * change / (100 + change);
  }
  return `${total > 0 ? '+' : ''}${amount(total, account.currency)}`;
}

export function accountReply(
  text: string,
  authorized: boolean,
  argentina: Portfolio | undefined | null,
  usa: Portfolio | undefined | null,
): string | null {
  const q = text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, ' ').trim();
  const simulated = /\b(simul\w*|paper|backtest\w*|bot|virtual\w*|demo)\b/.test(q);
  const help = /\b(docs?|documentacion|guia|tutorial|manual|explic\w*|que es|que significa|donde)\b/.test(q)
    || /\bcomo\b.*\b(ver|veo|usar|uso|activar|conectar|consult\w*|vincul\w*|acced\w*|calcul\w*)\b/.test(q);
  if (simulated || help) return null;

  const pnl = /\b(pnl|p l|p y l|ganamos|gane|ganando|perdimos|perdi|perdiendo|ganancias?|perdidas?|rendimiento de mi (?:cuenta|cartera))\b/.test(q);
  const cash = /\b(saldos?|efectivo|disponibles?|cuant[oa]s? (?:guita|plata|dinero|pesos|dolares|tengo|tenemos)|mi salgo|salgo de mi cuenta)\b/.test(q)
    || /^(?:salgo|salgo iol|salgo disponible|cuanto salgo tengo|cual es el salgo)$/.test(q);
  const holdings = /\b(operaciones abiertas|posiciones abiertas|que (?:tengo|tenemos) abiert\w*|mi cartera|mi portafolio|mis (?:posiciones|tenencias|inversiones)|cartera iol|patrimonio|valuacion de mi cuenta|que (?:acciones )?tengo)\b/.test(q);
  if (!pnl && !cash && !holdings) return null;
  if (!authorized) return `Necesito tu autorización para consultar la cuenta. ${connect}`;
  if (!argentina && !usa) return `No recibí datos de la cuenta. ${connect}`;

  const lines: string[] = [];
  const accounts = [['Argentina', argentina], ['EE. UU.', usa]] as const;
  const historical = /\b(ayer|semana\w*|mes\w*|ano\w*|anual|trimestre\w*|desde|histor\w*|acumulad\w*|realizad\w*|total|siempre|\d+ dias?|20\d\d)\b/.test(q);
  if (pnl) {
    if (historical) {
      lines.push('No puedo calcular ese resultado con la cartera actual. Necesito el historial del período, con operaciones, costos y movimientos de fondos.');
    } else {
      lines.push('Variación diaria estimada de las posiciones actuales frente al cierre anterior.');
      for (const [country, account] of accounts) {
        lines.push(`${country} · ${account ? daily(account) : 'sin datos'}`);
      }
      lines.push('Supone que mantuviste las mismas cantidades. No incluye resultados de ventas, comisiones ni movimientos de efectivo.');
    }
  }
  if (cash && (!pnl || /\b(saldos?|efectivo)\b/.test(q))) {
    lines.push('Saldo disponible hoy (T0)',
      `Argentina · ${amount(argentina?.balances.arg_ars?.available.t0, 'ARS')} · ${amount(argentina?.balances.arg_usd?.available.t0, 'USD')}`,
      `EE. UU. · ${amount(usa?.balances.eeuu_usd?.available.t0, 'USD')}`);
  }
  if (holdings && !pnl && !cash) {
    for (const [country, account] of accounts) {
      lines.push(`${country} · ${account ? amount(account.total_valuation, account.currency) : 'sin datos'}`);
      if (!account) continue;
      lines.push(account.positions.map(({ asset, quantity }) => `${asset.symbol} × ${quantity}`).join(', ') || 'No tenés operaciones abiertas.');
    }
  }
  return lines.join('\n');
}
