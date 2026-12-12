import type { Asset } from '@/types/market';
import type { BotStrategyId } from './indicators';
import type { usePaper } from './paper';

type Proposal = { summary: string; apply: () => void } | { error: string } | null;

function normalize(text: string) {
  return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim().replace(/\s+/g, ' ');
}

function strategyFor(name: string): [BotStrategyId, string] | undefined {
  if (/^(confluencia|confluence)$/.test(name)) return ['confluence', 'Confluencia'];
  if (/^(?:cruce )?macd(?:[ _/]+dea)?$/.test(name)) return ['macd_dea', 'Cruce MACD / DEA'];
  if (/^(?:reversion (?:a la media )?)?bollinger(?:_reversion)?$/.test(name)) {
    return ['bollinger_reversion', 'Reversión a la media con Bollinger'];
  }
}

// La interfaz vuelve a proponer con el estado actual antes de confirmar.
// Ningún comando ejecuta acciones mientras se interpreta el mensaje.
export function proposeAction(text: string, asset: Asset, paper: ReturnType<typeof usePaper>): Proposal {
  const input = normalize(text).replace(/[.!]+$/, '').replace(/^(?:por favor,? |quiero )/, '');
  if (/\b(?:real(?:es)?|dinero real|en iol|en vivo|live)\b/.test(input) &&
      /\b(?:comprar?|vender?|abrir?|cerrar?|cerra|cierra|abri|abre|orden(?:es)?|opera(?:r)?)\b/.test(input)) {
    return { error: 'Solo se permiten simulaciones locales. No se envían órdenes a IOL.' };
  }
  const command = input
    .replace(/^simular? (?:una? )?/, '')
    .replace(/^(abri|cerra|compra|vende|saca|quita|cambia|activa|desactiva)me\b/, '$1')
    .replace(/ (?:en simulacion|en paper|simulad[ao])$/, '');
  const label = asset.symbol;
  const ticker = normalize(label).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const target = new RegExp(` (?:en |de |para )?\\$?${ticker}$`);
  const request = command.replace(target, '').replace(/ (?:en |de |para )?(?:el |este )?activo seleccionado$/, '');
  const propose = (summary: string, action: () => void) => {
    let applied = false;
    return {
      summary: `Simulación local · ${label} (${asset.category}) · ${summary}`,
      apply() {
        if (applied) return;
        applied = true;
        action();
      },
    };
  };

  const notices = request.match(/^(activar?|desactivar?|habilitar?|deshabilitar?) (?:las )?(?:notificaciones|avisos|alertas)(?: locales)?(?: de (?:operaciones|compras y ventas|ejecuciones|fills))?$/);
  if (notices) {
    const enabled = !notices[1].startsWith('des');
    return propose(`${enabled ? 'Activar' : 'Desactivar'} avisos de compras y ventas en esta pestaña.`,
      () => paper.setNoticesEnabled(enabled));
  }

  const stop = request.match(/^(?:(?:poner?|poner?le|pon|colocar?|fijar?|cambiar?|ajustar?|activar?) (?:el )?)?stop[ -]?loss (?:al? |en |de )?(\d+(?:[.,]\d+)?)\s*%?$/);
  const removeStop = /^(?:sacar?|quitar?|eliminar?|desactivar?|borrar?) (?:el )?stop[ -]?loss$/.test(request);
  const strategy = request.match(/^(?:(?:cambiar?|usar?|elegir|elegi|poner?) (?:la )?)?estrategia (?:a |por |de )?(.+)$/);
  const trade = request.match(/^(comprar?|abrir?|abre|vender?|venta|cerrar?|cierra)(?: (?:la |una? )?posicion)?(?: (\d+)(?: unidad(?:es)?)?)?$/);

  if (!stop && !removeStop && !strategy && !trade) {
    if (/^(?:comprar?|abrir?|abre|vender?|cerrar?|cierra|stop[ -]?loss|estrategia|simular?)\b/.test(input) ||
        /^(?:poner?|sacar?|quitar?|eliminar?|activar?|desactivar?|habilitar?|deshabilitar?|cambiar?|ajustar?|usar?|fijar?)\b.*\b(?:stop|estrategia|avisos|notificaciones|alertas)\b/.test(command)) {
      return { error: `Pedí una sola acción simulada para ${label}, el activo seleccionado. Probá «comprar ${label}» o «poner stop loss al 2%».` };
    }
    return null;
  }
  if (paper.running) return { error: 'Pausá el bot automático del laboratorio antes de cambiar la simulación.' };
  if (stop || removeStop) {
    const value = stop ? Number(stop[1].replace(',', '.')) : 0;
    if (!Number.isFinite(value) || value >= 100) return { error: 'El stop loss admite de 0 a menos de 100 %. Cero lo desactiva.' };
    return propose(value ? `Fijar stop loss un ${value} % por debajo de la entrada.` : 'Desactivar el stop loss.',
      () => paper.setSettings({ ...paper.settings, sl: String(value) }));
  }
  if (strategy) {
    const selected = strategyFor(strategy[1]);
    if (!selected) return { error: `Para ${label} elegí Confluencia, MACD / DEA o Bollinger.` };
    return propose(`Usar la estrategia ${selected[1]}.`, () => paper.setStrategy(selected[0]));
  }
  if (!trade) return null;
  const buy = /^(?:compra|abr)/.test(trade[1]);
  if (!paper.live || !Number.isFinite(asset.price) || asset.price <= 0) {
    return { error: `Se necesita una cotización vigente de ${label} para simular.` };
  }
  if (!paper.valid) return { error: 'Revisá los parámetros del laboratorio antes de simular.' };
  if (buy && paper.book.entry) return { error: `Ya hay una posición simulada en ${label}.` };
  if (!buy && !paper.book.entry) return { error: `No hay una posición simulada para cerrar en ${label}.` };
  const qty = paper.book.entry?.qty ?? paper.cfg.qty;
  if (trade[2] && Number(trade[2]) !== qty) {
    return { error: buy ? `La cantidad configurada es ${qty}. Cambiala en el laboratorio.` : `Solo se puede cerrar la posición completa de ${qty} unidades.` };
  }
  if (!(buy ? paper.canBuy : paper.canSell)) return { error: 'Revisá el efectivo virtual y la cantidad del laboratorio.' };
  return propose(`${buy ? 'Comprar' : 'Vender'} ${qty} × ${asset.price} ${asset.currency} con comisión de ${paper.cfg.fee} %.`,
    () => paper.execute(buy ? 'COMPRA' : 'VENTA', 'Confirmada en el chat'));
}
