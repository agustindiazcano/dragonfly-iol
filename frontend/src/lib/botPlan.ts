import { API_BASE } from '@/lib/auth';

// Contrato del plan del bot (backend: /api/bot/*). Solo PAPER.
export type CapitalMode = 'ALL_IN' | 'FRACTION' | 'AMOUNT';
export type Market = 'bcba' | 'nyse' | 'nasdaq' | 'crypto';
export type AllocationMethod = 'EQUAL' | 'MANUAL' | 'SCORE' | 'VOL_PARITY';
export type StrategyId = 'WEIGHTED_SCORE' | 'QUANT_MOMENTUM' | 'MEAN_REVERSION' | 'CUSTOM_DSL' | 'FIXED';
export type Sizing = 'FIXED' | 'VOL_TARGET' | 'QUARTER_KELLY';

export type BotPlan = {
  capital: { mode: CapitalMode; value: number | null; currency: 'ARS' | 'USD' };
  assets: { symbol: string; market: Market; weight: number | null }[];
  allocation_method: AllocationMethod;
  strategy: { id: StrategyId; params: Record<string, unknown> };
  sizing: Sizing;
  risk: { max_position_pct: number | null; stop_loss_pct: number | null; take_profit_pct: number | null; max_drawdown_pct: number | null };
  daytrading: boolean;
  mode: 'PAPER';
};

export type PlanResponse = { plan: BotPlan; valid: boolean; missing_fields: string[]; warnings: string[] };
export type BotStatus = {
  running: boolean;
  plan?: BotPlan | null;
  positions?: { symbol: string; qty: number; avg_price?: number; price?: number; pnl?: number }[];
  pnl?: number | null;
};

export const EMPTY_PLAN: BotPlan = {
  capital: { mode: 'AMOUNT', value: null, currency: 'ARS' },
  assets: [],
  allocation_method: 'EQUAL',
  strategy: { id: 'WEIGHTED_SCORE', params: {} },
  sizing: 'FIXED',
  risk: { max_position_pct: null, stop_loss_pct: null, take_profit_pct: null, max_drawdown_pct: null },
  daytrading: false,
  mode: 'PAPER',
};

export class BotApiError extends Error {
  constructor(public status: number, message: string, public missing: string[] = []) {
    super(message);
  }
  /** El backend no tiene el endpoint (404/405/501) o no responde con el contrato. */
  get unsupported() { return this.status === 404 || this.status === 405 || this.status === 501; }
}

async function call<T>(path: string, token: string | null, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/bot${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    });
  } catch {
    throw new BotApiError(0, 'No se pudo conectar con el servidor.');
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const d = body?.detail;
    const missing: string[] = Array.isArray(body?.missing_fields) ? body.missing_fields
      : Array.isArray(d?.missing_fields) ? d.missing_fields : [];
    const msg = typeof d === 'string' ? d : typeof d?.message === 'string' ? d.message : `Error ${res.status}`;
    throw new BotApiError(res.status, msg, missing);
  }
  return body as T;
}

export const getPlan = (t: string | null) => call<PlanResponse>('/plan', t);
export const putPlan = (t: string | null, plan: Partial<BotPlan>) =>
  call<PlanResponse>('/plan', t, { method: 'PUT', body: JSON.stringify(plan) });
export const startBot = (t: string | null, confirm_all_in: boolean) =>
  call<BotStatus>('/start', t, { method: 'POST', body: JSON.stringify({ confirm_all_in }) });
export const stopBot = (t: string | null) => call<BotStatus>('/stop', t, { method: 'POST' });
export const getStatus = (t: string | null) => call<BotStatus>('/status', t);

/** Validación local en vivo (espeja lo esencial; el backend manda). */
export function localMissing(p: BotPlan): string[] {
  const m: string[] = [];
  if (p.capital.mode !== 'ALL_IN' && !(p.capital.value && p.capital.value > 0)) m.push('capital.value');
  if (p.capital.mode === 'FRACTION' && p.capital.value && p.capital.value > 1) m.push('capital.value');
  if (!p.assets.length) m.push('assets');
  if (p.assets.some((a) => !a.symbol.trim())) m.push('assets');
  if (p.allocation_method === 'MANUAL') {
    if (p.assets.some((a) => !(a.weight && a.weight > 0))) m.push('assets.weight');
  }
  if (!(p.risk.max_position_pct && p.risk.max_position_pct > 0)) m.push('risk.max_position_pct');
  if (p.risk.stop_loss_pct == null || p.risk.stop_loss_pct <= 0) m.push('risk.stop_loss_pct');
  if (!(p.risk.max_drawdown_pct && p.risk.max_drawdown_pct > 0)) m.push('risk.max_drawdown_pct');
  return [...new Set(m)];
}

/** ¿El campo `field` está marcado como faltante por alguna lista? Tolera prefijos y puntos. */
export function isMissing(list: string[], field: string) {
  return list.some((m) => m === field || m.startsWith(`${field}.`) || m.startsWith(`${field}[`) || field.startsWith(`${m}.`));
}
